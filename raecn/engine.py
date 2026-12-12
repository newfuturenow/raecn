"""Unified time-domain engine for single-mode harvesters.

One generalised mechanical coordinate q (electromagnetic: relative displacement
z in metres, mass m; piezo: mass-normalised modal coordinate eta, mass 1):

    M q'' + C q' + K q (1 + beta * (tip*q)^2) + f_coupling = -G * a_base(t)

    electromagnetic: f_coupling = Bl * i,   emf = Bl * q'
    piezo:           f_coupling = theta * v, source current = theta * q'

`beta` [1/m^2] is a Duffing coefficient on the physical (tip) displacement:
positive hardens, negative softens.

Output circuits
  "resistor"  - load resistor (EM: series with coil R and L, optional drive voltage;
                piezo: across Cp).
  "rectifier" - ideal full-bridge with a forward drop Vd per diode (2*Vd in the path)
                charging a storage capacitor Cs, optional DC load across Cs.
                EM: coil inductance is neglected in this mode (current is algebraic).
                Piezo: clamp model - while conducting, |v| = Vs + 2Vd.
  "sshi"      - piezo only: parallel SSHI. At every displacement extremum (q' = 0)
                the piezo voltage is inverted, v -> -gamma*v, losing
                1/2 Cp v^2 (1 - gamma^2) in the inversion circuit.

Power manager (rectifier/SSHI only, enabled when pm_power_w > 0): a regulator
with under-voltage lockout feeds a constant-power device from the storage
capacitor. It switches on when Vs rises to pm_on_v and off when Vs falls to
pm_off_v (hysteresis). While on it draws P/eta from storage (P reaches the
device, P(1/eta - 1) is converter loss); a quiescent current Iq is drawn always.
Switching instants are located exactly as solver events.

All energy flows are integrated as extra ODE states, so the ledger is exact to
integrator accuracy, and an inversion's loss is booked at the instant it happens.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.integrate import solve_ivp

from raecn.analysis.energy import EnergyLedger

CIRCUITS = ("resistor", "rectifier", "sshi")


@dataclass(frozen=True)
class Plant:
    kind: str                  # "em" or "piezo"
    mass: float
    damping: float
    stiffness: float
    forcing: float             # G: modal force = -G * a_base
    tip: float = 1.0           # q -> physical displacement [m]
    beta_m2: float = 0.0       # Duffing coefficient on physical displacement [1/m^2]
    linear_sign: float = 1.0   # -1: bistable (negative linear spring, wells at beta*x^2 = 1)
    drag: float = 0.0          # air drag c2 [N s^2/m^2]: force c2*|u'|*u' on physical velocity
    bl: float = 0.0            # EM
    coil_r: float = 0.0
    coil_l: float = 0.0
    theta: float = 0.0         # piezo
    cp: float = 0.0


@dataclass(frozen=True)
class Circuit:
    kind: str = "resistor"
    load_ohm: float = 1e3      # resistor mode
    diode_v: float = 0.3
    storage_f: float = 10e-6
    storage_v0: float = 0.0
    dc_load_ohm: float = 0.0   # 0 -> no DC load (pure charging)
    inversion: float = 0.7     # SSHI voltage inversion ratio gamma (0..1)
    pm_power_w: float = 0.0    # device power while on (0 = no power manager)
    pm_on_v: float = 3.3       # regulator switches on at this storage voltage
    pm_off_v: float = 2.2      # ...and off at this one
    pm_efficiency: float = 0.8
    pm_quiescent_a: float = 0.0


@dataclass
class EngineResult:
    t: np.ndarray
    q: np.ndarray
    dq: np.ndarray
    displacement: np.ndarray   # physical, m
    accel: np.ndarray
    drive: np.ndarray
    current: np.ndarray        # EM coil current / piezo bridge or load current
    v_piezo: np.ndarray        # piezo terminal voltage (zeros for EM)
    v_load: np.ndarray         # voltage across the useful load (resistor) or storage (DC)
    v_storage: np.ndarray
    ledger: EnergyLedger
    inversions: int = 0
    meta: dict = field(default_factory=dict)


# indices of energy-integral states (appended after the physical states)
_E = ["in_vibration", "in_drive", "loss_mech", "loss_coil", "loss_diode", "dc_load", "ac_load",
      "pm_device", "loss_converter", "loss_quiescent"]


def _layout(plant: Plant, circuit: Circuit):
    """Which physical states exist: q, dq, [x_e], [vs]."""
    if circuit.kind not in CIRCUITS:
        raise ValueError(f"circuit must be one of {CIRCUITS}")
    if plant.kind not in ("em", "piezo"):
        raise ValueError("plant.kind must be 'em' or 'piezo'")
    if plant.kind == "em" and circuit.kind == "sshi":
        raise ValueError("SSHI applies to piezo harvesters only")
    has_xe = (plant.kind == "piezo") or (circuit.kind == "resistor" and plant.coil_l > 0)
    has_vs = circuit.kind in ("rectifier", "sshi")
    if plant.kind == "em" and circuit.kind == "rectifier" and plant.coil_r <= 0:
        raise ValueError("rectifier mode needs coil resistance > 0 (inductance is neglected)")
    if plant.kind == "piezo" and plant.cp <= 0:
        raise ValueError("piezo plant needs cp > 0")
    return has_xe, has_vs


def simulate(plant: Plant, circuit: Circuit, t_end: float, accel_fn, drive_fn=None,
             n_out: int = 20000, max_step: float | None = None,
             rtol: float = 1e-8, atol: float = 1e-14, initial=None) -> EngineResult:
    """initial: optional dict with q, dq, xe (coil current or piezo voltage), vs."""
    has_xe, has_vs = _layout(plant, circuit)
    if drive_fn is not None and not (plant.kind == "em" and circuit.kind == "resistor"):
        raise ValueError("a coil drive voltage needs the EM transducer in resistor mode")
    drive = drive_fn or (lambda t: 0.0)
    p, c = plant, circuit
    n_phys = 2 + int(has_xe) + int(has_vs)
    i_xe = 2 if has_xe else None
    i_vs = (2 + int(has_xe)) if has_vs else None
    vc_extra = 2.0 * c.diode_v
    inv_dc = 1.0 / c.dc_load_ohm if c.dc_load_ohm > 0 else 0.0
    pm = has_vs and c.pm_power_w > 0
    if pm and not (0 < c.pm_off_v < c.pm_on_v and 0 < c.pm_efficiency <= 1):
        raise ValueError("power manager needs 0 < off voltage < on voltage and 0 < efficiency <= 1")
    pm_state = [bool(pm and c.storage_v0 >= c.pm_on_v)]     # mutable: on/off
    pm_p, pm_eta, pm_iq = c.pm_power_w, c.pm_efficiency, c.pm_quiescent_a

    def pm_current(vs):
        """Current drawn from storage by the power manager (quiescent + device)."""
        if not pm and pm_iq == 0:
            return 0.0
        i = pm_iq if vs > 0 else 0.0
        if pm_state[0] and vs > 0:
            i += pm_p / (pm_eta * vs)
        return i

    # Electrical side. Returns a fixed tuple (fast in the ODE inner loop):
    # (coupling force, signed output current, drive V, d(x_e), d(vs),
    #  P_drive_in, P_coil, P_diode, P_dc_load, P_ac_load)
    em, rect = p.kind == "em", c.kind != "resistor"
    bl, rc, lc, rl = p.bl, p.coil_r, p.coil_l, c.load_ohm
    th, cp, cs = p.theta, p.cp, c.storage_f
    rt = rc + rl

    def electrical(t, y):
        dq = y[1]
        if em:
            emf = bl * dq
            if not rect:
                vd = drive(t)
                if has_xe:
                    i = y[i_xe]
                    di = (emf + vd - rt * i) / lc
                else:
                    i, di = (emf + vd) / rt, 0.0
                return bl * i, i, vd, di, 0.0, vd * i, rc * i * i, 0.0, 0.0, rl * i * i
            vs = y[i_vs]
            over = abs(emf) - vs - vc_extra
            if over > 0:
                ia = over / rc
                i = ia if emf > 0 else -ia
            else:
                i = ia = 0.0
            return (bl * i, i, 0.0, 0.0, (ia - vs * inv_dc - pm_current(vs)) / cs, 0.0,
                    rc * i * i, vc_extra * ia, vs * vs * inv_dc, 0.0)
        v = y[i_xe]
        src = th * dq
        if not rect:
            return th * v, v / rl, 0.0, (src - v / rl) / cp, 0.0, 0.0, 0.0, 0.0, 0.0, v * v / rl
        vs = y[i_vs]
        sgn = 1.0 if v >= 0 else -1.0
        ipm = pm_current(vs)
        # conducting (relative tolerance so rounding cannot flip the clamp mid-step)
        if (v if v >= 0 else -v) >= (vs + vc_extra) * (1 - 1e-12) - 1e-15 and src * sgn > 0:
            asrc = src if src > 0 else -src
            dvs = (asrc - vs * inv_dc - ipm) / (cp + cs)
            ir = asrc - cp * dvs
            return th * v, sgn * ir, 0.0, sgn * dvs, dvs, 0.0, 0.0, vc_extra * ir, \
                vs * vs * inv_dc, 0.0
        return (th * v, 0.0, 0.0, src / cp, -(vs * inv_dc + ipm) / cs, 0.0, 0.0, 0.0,
                vs * vs * inv_dc, 0.0)

    p_mass, pc, pk, pg, pb = p.mass, p.damping, p.stiffness, p.forcing, p.beta_m2 * p.tip**2
    ls = p.linear_sign
    pdr = p.drag * p.tip**3                      # modal: tip * c2 * |tip dq| * tip dq

    def rhs(t, y):
        q, dq = y[0], y[1]
        force = -pg * accel_fn(t)
        fc, _i, _vd, dxe, dvs, p_drv, p_coil, p_diode, p_dc, p_ac = electrical(t, y)
        fdr = pdr * abs(dq) * dq
        ddq = (force - pc * dq - fdr - pk * q * (ls + pb * q * q) - fc) / p_mass
        if has_xe and has_vs:
            head = [dq, ddq, dxe, dvs]
        elif has_xe:
            head = [dq, ddq, dxe]
        elif has_vs:
            head = [dq, ddq, dvs]
        else:
            head = [dq, ddq]
        if pm or pm_iq:
            vs_now = y[i_vs]
            on = pm_state[0] and vs_now > 0
            pmx = [pm_p if on else 0.0, pm_p * (1.0 / pm_eta - 1.0) if on else 0.0,
                   pm_iq * vs_now if vs_now > 0 else 0.0]
        else:
            pmx = [0.0, 0.0, 0.0]
        return head + [force * dq, p_drv, pc * dq * dq + fdr * dq, p_coil, p_diode, p_dc,
                       p_ac] + pmx

    y0 = np.zeros(n_phys + len(_E))
    if has_vs:
        y0[i_vs] = c.storage_v0
    if initial:
        y0[0], y0[1] = initial.get("q", 0.0), initial.get("dq", 0.0)
        if has_xe:
            y0[i_xe] = initial.get("xe", 0.0)
        if has_vs and "vs" in initial:
            y0[i_vs] = initial["vs"]
    t_out = np.linspace(0.0, t_end, max(int(n_out), 2))
    method = "LSODA" if p.kind == "piezo" and c.kind == "resistor" else "RK45"
    kw = dict(method=method, rtol=rtol, atol=atol,
              max_step=np.inf if max_step is None else max_step, dense_output=True)

    ys = np.empty((len(y0), len(t_out)))
    inv_times, inv_losses = [], []
    pm_toggles = []                              # (time, new_state)
    if c.kind != "sshi" and not pm:
        sol = solve_ivp(rhs, (0.0, t_end), y0, t_eval=t_out, **{k: v for k, v in kw.items()
                                                                 if k != "dense_output"})
        if not sol.success:
            raise RuntimeError(sol.message)
        ys = sol.y
    else:
        def ev(t, y):
            return y[1]
        ev.terminal = True

        def pm_event():
            thr = c.pm_off_v if pm_state[0] else c.pm_on_v

            def g(t, y):
                return y[i_vs] - thr
            g.terminal = True
            g.direction = -1 if pm_state[0] else 1
            return g
        t0, y = 0.0, y0.copy()
        filled = 0
        guard = 1e-9 * max(t_end, 1e-12)
        while t0 < t_end:
            events = ([ev] if c.kind == "sshi" else []) + ([pm_event()] if pm else [])
            sol = solve_ivp(rhs, (t0, t_end), y, events=events, **kw)
            if not sol.success:
                raise RuntimeError(sol.message)
            t1 = sol.t[-1]
            mask = (t_out >= t0 - 1e-15) & (t_out <= t1 + 1e-15)
            idx = np.nonzero(mask)[0]
            idx = idx[idx >= filled]
            if len(idx):
                ys[:, idx] = sol.sol(t_out[idx])
                filled = idx[-1] + 1
            y = sol.y[:, -1].copy()
            if sol.status == 1 and t1 < t_end:
                hit = [k for k, te in enumerate(sol.t_events) if len(te)]
                which = events[hit[0]] if hit else None
                if which is ev and t1 - t0 > guard:   # genuine displacement extremum
                    v_old = y[i_xe]
                    y[i_xe] = -c.inversion * v_old
                    inv_times.append(t1)
                    inv_losses.append(0.5 * p.cp * v_old * v_old * (1.0 - c.inversion**2))
                    y[1] = 0.0
                elif which is not None and which is not ev:       # regulator switches
                    pm_state[0] = not pm_state[0]
                    pm_toggles.append((t1, pm_state[0]))
                # step a hair past the event so it is not re-detected
                t_next = min(t1 + guard, t_end)
                y = y + np.asarray(rhs(t1, y)) * (t_next - t1)
                t0 = t_next
            else:
                break
        if filled < len(t_out):
            ys[:, filled:] = y[:, None]

    # ---- reconstruct signals --------------------------------------------------
    q, dq = ys[0], ys[1]
    acc = np.array([float(accel_fn(tt)) for tt in t_out])
    drv = np.array([float(drive(tt)) for tt in t_out])
    cur = np.empty_like(t_out)
    for k in range(len(t_out)):
        cur[k] = electrical(t_out[k], ys[:, k])[1]
    v_pz = ys[i_xe] if p.kind == "piezo" else np.zeros_like(t_out)
    v_st = ys[i_vs] if has_vs else np.zeros_like(t_out)
    if c.kind == "resistor":
        v_load = c.load_ohm * cur if p.kind == "em" else v_pz
    else:
        v_load = v_st

    e = {name: ys[n_phys + j] for j, name in enumerate(_E)}
    inv_cum = np.zeros_like(t_out)
    for tt, loss in zip(inv_times, inv_losses, strict=True):
        inv_cum[t_out >= tt] += loss
    kinetic = 0.5 * p.mass * dq**2
    pb_ = p.beta_m2 * p.tip**2
    if p.linear_sign < 0 and pb_ > 0:            # two wells: (pb/4)(q^2 - 1/pb)^2, no cancellation
        potential = 0.25 * p.stiffness * pb_ * (q**2 - 1.0 / pb_) ** 2
    else:
        potential = 0.5 * p.stiffness * q**2 + 0.25 * p.stiffness * pb_ * q**4
    magnetic = 0.5 * p.coil_l * cur**2 if (p.kind == "em" and has_xe) else None
    electric = 0.5 * p.cp * v_pz**2 if p.kind == "piezo" else None
    storage_gain = 0.5 * c.storage_f * (v_st**2 - y0[i_vs] ** 2) if has_vs else 0.0
    delivered = e["ac_load"] + e["dc_load"] + storage_gain + e["pm_device"]
    losses = {"mechanical": e["loss_mech"]}
    if p.kind == "em":
        losses["coil"] = e["loss_coil"]
    if has_vs:
        losses["diodes"] = e["loss_diode"]
    if c.kind == "sshi":
        losses["inversion"] = inv_cum
    if pm or c.pm_quiescent_a:
        losses["converter"] = e["loss_converter"] + e["loss_quiescent"]
    inputs = {"vibration": e["in_vibration"]}
    if p.kind == "em" and c.kind == "resistor":
        inputs["em_drive"] = e["in_drive"]
    ledger = EnergyLedger(
        t=t_out, input_work_j=sum(inputs.values()), kinetic_j=kinetic, potential_j=potential,
        dissipated_j=sum(losses.values()), delivered_j=delivered,
        magnetic_j=magnetic, electric_j=electric,
        input_breakdown=inputs, loss_breakdown=losses)
    return EngineResult(t=t_out, q=q, dq=dq, displacement=p.tip * q, accel=acc, drive=drv,
                        current=cur, v_piezo=v_pz, v_load=v_load, v_storage=v_st,
                        ledger=ledger, inversions=len(inv_times),
                        meta={"dc_load_j": e["dc_load"], "storage_gain_j": storage_gain,
                              "device_j": e["pm_device"], "pm_toggles": pm_toggles,
                              "pm_initial_on": bool(pm and c.storage_v0 >= c.pm_on_v),
                              "ac_load_j": e["ac_load"],
                              "final_state": {"q": float(q[-1]), "dq": float(dq[-1]),
                                              "xe": float(ys[i_xe][-1]) if has_xe else 0.0,
                                              "vs": float(v_st[-1])}})
