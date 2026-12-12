"""Recalibrate a design from lab measurements (the loop the bench test plan starts).

Read the simple numbers out of raw data (frequency sweep, ring-down, load sweep), then
adjust the model in a fixed order, each step changing one parameter:
  1. capacitance -> piezo permittivity scale; coil resistance -> coil_resistance_ohm
  2. resonance   -> tip mass (piezo, via tuned) or resonant_freq_hz (magnet and coil)
  3. damping     -> piezo_damping_ratio, or Q = 1 / (2 zeta)
  4. best power  -> piezo_d31_scale or coupling_bl, so the model's peak power at the tested
                    load and shaking level matches (solution nearest the current value)
The calibrated model is linear: air drag and nonlinear springs are switched off, so the
measured damping stands in for them at the tested level. Mirrored by web/physics.js.
"""
from __future__ import annotations

import math
from dataclasses import replace

from .report import bench_scenario
from .scenarios import Scenario, _phasor, tuned


def ringdown_zeta(peaks: list[float]) -> float:
    """Damping ratio from successive peak heights of a free ring-down (one per cycle)."""
    a = [float(x) for x in peaks if x > 0]
    if len(a) < 2:
        raise ValueError("need at least two positive peak heights")
    n = len(a)
    xm = (n - 1) / 2
    ym = sum(math.log(v) for v in a) / n
    slope = (sum((i - xm) * (math.log(v) - ym) for i, v in enumerate(a))
             / sum((i - xm) ** 2 for i in range(n)))
    d = -slope
    if d <= 0:
        raise ValueError("the peaks do not decay")
    return d / math.sqrt(4 * math.pi ** 2 + d * d)


def _vertex(x, y, i):
    x0, x1, x2 = x[i - 1], x[i], x[i + 1]
    y0, y1, y2 = y[i - 1], y[i], y[i + 1]
    den = (x0 - x1) * (x0 - x2) * (x1 - x2)
    a = (x2 * (y1 - y0) + x1 * (y0 - y2) + x0 * (y2 - y1)) / den
    b = (x2 * x2 * (y0 - y1) + x1 * x1 * (y2 - y0) + x0 * x0 * (y1 - y2)) / den
    if a >= 0:
        return x1, y1
    xv = -b / (2 * a)
    c = y1 - a * x1 * x1 - b * x1
    return xv, a * xv * xv + b * xv + c


def sweep_peak(freqs: list[float], volts: list[float]) -> dict:
    """Resonance and half-power bandwidth from a frequency sweep (Hz, volts)."""
    pts = sorted(zip(freqs, volts, strict=True))
    f = [p[0] for p in pts]
    v = [abs(p[1]) for p in pts]
    if len(f) < 3:
        raise ValueError("need at least three points")
    i = max(range(len(v)), key=v.__getitem__)
    f0, v0 = _vertex(f, v, i) if 0 < i < len(f) - 1 else (f[i], v[i])
    half = v0 / math.sqrt(2)
    lo = hi = None
    for j in range(i, 0, -1):
        if v[j - 1] < half <= v[j]:
            lo = f[j - 1] + (half - v[j - 1]) / (v[j] - v[j - 1]) * (f[j] - f[j - 1])
            break
    for j in range(i, len(f) - 1):
        if v[j + 1] < half <= v[j]:
            hi = f[j] + (v[j] - half) / (v[j] - v[j + 1]) * (f[j + 1] - f[j])
            break
    bw = hi - lo if lo is not None and hi is not None else None
    step = f[min(i + 1, len(f) - 1)] - f[max(i - 1, 0)]
    return {"f_peak_hz": f0, "v_peak": v0, "bandwidth_hz": bw,
            "zeta": bw / (2 * f0) if bw else None,
            "coarse": bool(bw) and step / 2 > bw / 3}


def load_sweep_best(ohms: list[float], vrms: list[float]) -> dict:
    """Best resistor and power from a load sweep (ohms, volts RMS)."""
    pts = sorted(zip(ohms, vrms, strict=True))
    if len(pts) < 2 or pts[0][0] <= 0:
        raise ValueError("need at least two positive resistances")
    x = [math.log10(p[0]) for p in pts]
    y = [p[1] ** 2 / p[0] for p in pts]
    i = max(range(len(y)), key=y.__getitem__)
    xb, pb = _vertex(x, y, i) if 0 < i < len(x) - 1 else (x[i], y[i])
    return {"r_best_ohm": 10 ** xb, "p_best_w": pb, "edge": not 0 < i < len(x) - 1}


def _golden_max(fun, lo: float, hi: float, iters: int) -> tuple[float, float]:
    g = (math.sqrt(5) - 1) / 2
    c, d = hi - g * (hi - lo), lo + g * (hi - lo)
    fc, fd = fun(c), fun(d)
    for _ in range(iters):
        if fc > fd:
            hi, d, fd = d, c, fc
            c = hi - g * (hi - lo)
            fc = fun(c)
        else:
            lo, c, fc = c, d, fd
            d = lo + g * (hi - lo)
            fd = fun(d)
    return (c, fc) if fc > fd else (d, fd)


def _peak_power(s: Scenario) -> float:
    """Highest power over frequency near resonance (21-point scan, then golden section)."""
    if s.is_piezo:
        h = s.piezo_harvester()
        a, b = 0.9 * h.natural_frequency_hz, 1.1 * h.open_circuit_frequency_hz
    else:
        fn = s.natural_frequency_hz
        a, b = 0.9 * fn, 1.1 * fn
    p = lambda f: _phasor(replace(s, vibration_freq_hz=f))["p_delivered_w"]  # noqa: E731
    grid = [a + (b - a) * k / 20 for k in range(21)]
    vals = [p(f) for f in grid]
    i = max(range(21), key=vals.__getitem__)
    _, pm = _golden_max(p, grid[max(i - 1, 0)], grid[min(i + 1, 20)], 20)
    return max(vals[i], pm)


def _g(x: float) -> str:
    return format(float(f"{x:.3g}"), "g")


def _match_power(s: Scenario, key: str, power_w: float, load_ohm: float, accel_m_s2: float,
                 span: float = 1.0, steps: int = 20,
                 extra: list | None = None) -> tuple[Scenario, str]:
    """Scale the coupling so the peak power at this load and level equals power_w.
    Power rises and then falls as coupling grows, so up to two couplings fit: take the
    one nearest the current value and say so."""
    v0 = getattr(s, key)
    b = replace(bench_scenario(s), load_resistance_ohm=load_ohm, vibration_accel_m_s2=accel_m_s2)
    gap = lambda x: _peak_power(replace(b, **{key: v0 * 10 ** x})) - power_w  # noqa: E731
    xs = [-span + 2 * span * k / steps for k in range(steps + 1)]
    gs = [gap(x) for x in xs]
    brackets = [(xs[k], xs[k + 1], gs[k]) for k in range(steps)
                if (gs[k] <= 0) != (gs[k + 1] <= 0)]
    if not brackets:            # the peak may sit between grid points
        k = max(range(steps + 1), key=gs.__getitem__)
        xm, gm = _golden_max(gap, xs[max(k - 1, 0)], xs[min(k + 1, steps)], 30)
        if gm >= 0:
            brackets = [(xs[max(k - 1, 0)], xm, gs[max(k - 1, 0)]),
                        (xm, xs[min(k + 1, steps)], gm)]
            brackets = [br for br in brackets if (br[2] <= 0) != (gap(br[1]) <= 0)
                        or br[0] == xm]
    if not brackets:
        if span < 1.0:
            return _match_power(s, key, power_w, load_ohm, accel_m_s2, extra=extra)
        top = max(gs) + power_w
        why = (f"at most {_g(top * 1e6)} µW" if power_w > top
               else "it gives more even at a tenth of the coupling")
        return s, (f"Measured power {_g(power_w * 1e6)} µW is out of reach of this design "
                   f"({why}); check the load, shaking level and units. Coupling left "
                   "unchanged.")
    def solve(br):
        lo, hi, glo = br
        for _ in range(25):
            m = (lo + hi) / 2
            if (gap(m) <= 0) == (glo <= 0):
                lo = m
            else:
                hi = m
        return (lo + hi) / 2

    brackets.sort(key=lambda br: abs(br[0] + br[1]))
    if len(brackets) > 1 and extra:
        def misfit(x):
            t = replace(b, **{key: v0 * 10 ** x})
            return sum(math.log(_peak_power(replace(t, load_resistance_ohm=r)) / pw) ** 2
                       for r, pw in extra if r > 0 and pw > 0)
        x = min((solve(br) for br in brackets[:2]), key=misfit)
        return replace(s, **{key: v0 * 10 ** x}), "picked"
    two = len(brackets) > 1 and span >= 1.0
    return replace(s, **{key: v0 * 10 ** solve(brackets[0])}), "two" if two else "ok"


def calibrate(s: Scenario, *, freq_hz: float | None = None, freq_open: bool = True,
              zeta: float | None = None, capacitance_f: float | None = None,
              coil_ohm: float | None = None, power_w: float | None = None,
              load_ohm: float | None = None, accel_m_s2: float | None = None,
              load_points: list | None = None) -> tuple[Scenario, list[str]]:
    """Return the recalibrated scenario and a plain-language list of what changed.
    freq_open: resonance and damping were measured with the output open (as the test plan
    asks); for a piezo both are converted to the short-circuit values the model uses.
    load_points: other (ohms, watts) points of the load sweep, used only to choose between
    two couplings that both give power_w."""
    notes: list[str] = []
    pz = s.is_piezo
    if s.air_drag_ns2_m2 > 0 or s.duffing_beta_per_mm2 or s.bistable_well_mm > 0:
        notes.append("Air drag and nonlinear springs switched off: the measured damping "
                     "stands in for them at the tested shaking level.")
        s = replace(s, air_drag_ns2_m2=0.0, duffing_beta_per_mm2=0.0, bistable_well_mm=0.0)
    if pz and capacitance_f:
        c0 = s.piezo_harvester().capacitance_f
        s = replace(s, piezo_eps_scale=s.piezo_eps_scale * capacitance_f / c0)
        notes.append(f"Capacitance {_g(c0 * 1e9)} → {_g(capacitance_f * 1e9)} nF "
                     f"(permittivity scale now {_g(s.piezo_eps_scale)}).")
    if not pz and coil_ohm:
        notes.append(f"Coil resistance {_g(s.coil_resistance_ohm)} → {_g(coil_ohm)} Ω.")
        s = replace(s, coil_resistance_ohm=coil_ohm)
    f0, m0, l0, z0, q0 = (s.natural_frequency_hz, s.tip_mass_g, s.beam_length_mm,
                          s.piezo_damping_ratio, s.quality_factor)
    key = "piezo_d31_scale" if pz else "coupling_bl"
    k0, f_target, power_note = getattr(s, key), None, None
    # The open- to short-circuit frequency ratio depends on the coupling, which the power
    # step sets, so repeat frequency -> damping -> power until the coupling settles.
    for _ in range(6):
        k_before = getattr(s, key)
        if freq_hz:
            f_target = freq_hz
            if pz and freq_open:
                h = s.piezo_harvester()
                f_target = freq_hz * h.natural_frequency_hz / h.open_circuit_frequency_hz
            t = tuned(replace(s, vibration_freq_hz=f_target))
            s = replace(t, vibration_freq_hz=s.vibration_freq_hz)
        if zeta:
            z_mech = zeta
            if pz and freq_open:    # open circuit rings at f_oc: zeta_oc = zeta * f_sc / f_oc
                h = s.piezo_harvester()
                z_mech = zeta * h.open_circuit_frequency_hz / h.natural_frequency_hz
            s = (replace(s, piezo_damping_ratio=z_mech) if pz
                 else replace(s, quality_factor=1 / (2 * zeta)))
        if not (power_w and load_ohm and accel_m_s2):
            break
        first = power_note is None
        s, note = _match_power(s, key, power_w, load_ohm, accel_m_s2,
                               *(() if first else (0.05, 4)), extra=load_points)
        power_note = note if first or note not in ("ok", "two", "picked") else power_note
        if abs(getattr(s, key) / k_before - 1) < 1e-4 or not (freq_hz and pz and freq_open):
            break
    if freq_hz:
        if pz:
            what = (f"tip mass {_g(m0)} → {_g(s.tip_mass_g)} g" if s.beam_length_mm == l0
                    else f"beam length {_g(l0)} → {_g(s.beam_length_mm)} mm")
            notes.append(f"Resonance {_g(f0)} → {_g(f_target)} Hz (short circuit) by changing "
                         f"the {what}. That stands in for whatever moved it: clamp, "
                         "thickness or mass.")
        else:
            notes.append(f"Resonance {_g(f0)} → {_g(f_target)} Hz.")
    if zeta:
        notes.append(f"Damping ratio {_g(z0)} → {_g(s.piezo_damping_ratio)}"
                     + (f" (measured {_g(zeta)} with the output open, where it rings faster)."
                        if freq_open and abs(s.piezo_damping_ratio / zeta - 1) > 5e-4 else ".")
                     if pz
                     else f"Mechanical Q {_g(q0)} → {_g(1 / (2 * zeta))}.")
    if power_note in ("ok", "two", "picked"):
        name = "piezo coupling (d31) scale" if pz else "coupling Bl"
        notes.append(f"Power matched to {_g(power_w * 1e6)} µW at {_g(load_ohm)} Ω and "
                     f"{_g(accel_m_s2)} m/s²: {name} {_g(k0)} → {_g(getattr(s, key))}.")
        if power_note == "two":
            notes.append("Two couplings give that power (a weaker and a stronger one); this "
                         "is the one nearer the design. A second load resistor's power "
                         "would tell them apart.")
        if power_note == "picked":
            notes.append("Two couplings give that power; the other load-sweep points "
                         "picked this one.")
    elif power_note:
        notes.append(power_note)
    if not notes:
        notes.append("Nothing entered, so nothing changed.")
    return s, notes
