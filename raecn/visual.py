"""Data behind the sandbox's pictures: the design map and the storage charge timeline.
Mirrored by web/physics.js (designMap, chargeTimeline); tests check they agree."""
from __future__ import annotations

import math
from dataclasses import replace

from .library import LOWEST_USEFUL_V, STORAGE_PARTS, YEAR_S
from .materials import PIEZO_MATERIALS
from .report import bench_scenario
from .scenarios import Scenario, _phasor, open_circuit_voltage, strain_metrics

MAP_KEYS = {
    "piezo": ("beam_length_mm", "beam_width_mm", "tip_mass_g", "piezo_thickness_mm",
              "substrate_thickness_mm", "load_resistance_ohm", "vibration_freq_hz",
              "piezo_damping_ratio"),
    "electromagnetic": ("resonant_freq_hz", "mass_g", "quality_factor", "coupling_bl",
                        "coil_resistance_ohm", "load_resistance_ohm", "vibration_freq_hz"),
}


def linear_bench(s: Scenario) -> Scenario:
    """The scenario as a linear harvester on a steady sine into a resistor."""
    return replace(bench_scenario(s), air_drag_ns2_m2=0.0, duffing_beta_per_mm2=0.0,
                   bistable_well_mm=0.0)


def design_map(s: Scenario, x_key: str, xs: list[float], y_key: str,
               ys: list[float]) -> dict:
    """Power (W) over a grid of two settings, and whether each design stays within its
    strain caution (piezo) or stroke (magnet and coil). Rows follow ys, columns xs."""
    b = linear_bench(s)
    lim = PIEZO_MATERIALS[b.piezo_material].strain_caution_ue if b.is_piezo else None
    power, ok, strain = [], [], []
    for y in ys:
        prow, orow, srow = [], [], []
        for x in xs:
            t = replace(b, **{x_key: x, y_key: y})
            try:
                r = _phasor(t)
                p = r["p_delivered_w"]
                if t.is_piezo:
                    e = strain_metrics(t, r)["piezo_strain_peak_ue"]
                    good = not lim or e <= lim
                else:
                    e = None
                    good = t.max_stroke_mm <= 0 or r["displacement_peak_m"] * 1e3 <= t.max_stroke_mm
            except (ValueError, ZeroDivisionError, FloatingPointError):
                p, e, good = float("nan"), None, False
            prow.append(p)
            orow.append(good)
            srow.append(e)
        power.append(prow)
        ok.append(orow)
        strain.append(srow)
    return {"power_w": power, "ok": ok, "strain_ue": strain, "limit_ue": lim}


def charge_timeline(s: Scenario, harvest_w: float, name: str, need_w: float = 0.0,
                    horizon_s: float | None = None, steps: int = 300, sub: int = 40) -> dict:
    """Storage filling from empty under a steady harvest, with leakage and a device.

    Supercap: charges to min(rating, the harvester's peak DC voltage); the device runs
    from when the voltage reaches the regulator's turn-on until it falls below turn-off
    (without a regulator, while it is at least 1.8 V); leakage current is the datasheet
    maximum at every voltage. Battery: charges only if the harvester reaches its charge
    voltage; the device runs while any charge is left; self-discharge is proportional to
    the charge held. need_w is what the device takes from storage (after the converter).
    Explicit steps of horizon/(steps*sub)."""
    p = STORAGE_PARTS[name]
    v_dc = max(open_circuit_voltage(s) - 2 * s.diode_drop_v, 0.0)
    cap = p.kind == "supercap"
    if cap:
        top = min(p.v_max, v_dc)
        e_full = 0.5 * p.capacitance_f * top * top
        on_v = s.pm_on_v if s.pm_enabled else LOWEST_USEFUL_V
        off_v = s.pm_off_v if s.pm_enabled else LOWEST_USEFUL_V
        charges = top > 0
    else:
        top = p.v_max
        e_full = p.capacity_uah * 1e-6 * 3600.0 * p.v_nominal
        charges = v_dc >= p.v_max
    rate = p.self_discharge_pct_year / 100.0 / YEAR_S

    def leak(e: float) -> float:
        if cap:
            return p.leak_ua * 1e-6 * math.sqrt(2 * e / p.capacitance_f)
        return e * rate

    p_in = harvest_w if charges else 0.0
    if horizon_s is None:
        net = p_in - leak(e_full)
        fill = e_full / net if net > 0 else 86400.0
        horizon_s = min(max(3 * fill, 60.0), 30 * 86400.0)
    dt = horizon_s / (steps * sub)
    e, on = 0.0, False
    t_out, level, frac = [0.0], [0.0], [0.0]
    first_on = full_at = None
    on_total = 0
    for k in range(steps):
        n_on = 0
        for j in range(sub):
            if cap:
                v = math.sqrt(2 * e / p.capacitance_f)
                on = v >= on_v if not on else v >= off_v
            else:
                on = e > 0
            if on and need_w > 0:
                n_on += 1
                if first_on is None:
                    first_on = (k * sub + j) * dt
            de = (p_in if e < e_full else 0.0) - leak(e) - (need_w if on else 0.0)
            e = min(max(e + de * dt, 0.0), e_full)
            if full_at is None and e_full > 0 and e >= 0.99 * e_full:
                full_at = (k * sub + j + 1) * dt
        on_total += n_on
        t_out.append((k + 1) * sub * dt)
        level.append(math.sqrt(2 * e / p.capacitance_f) if cap else
                     (100.0 * e / e_full if e_full > 0 else 0.0))
        frac.append(n_on / sub)
    return {"t_s": t_out, "level": level, "on_frac": frac, "unit": "V" if cap else "%",
            "top": top if cap else 100.0, "on_v": on_v if cap else None,
            "off_v": off_v if cap else None, "first_on_s": first_on, "full_s": full_at,
            "on_share": on_total / (steps * sub) if need_w > 0 else None,
            "horizon_s": horizon_s, "charges": charges}
