"""Reverse design: the smallest piezo beam that meets a power target at a given vibration.

Search: log-uniform random designs (seeded, reproducible) over beam length, width and layer
thicknesses, for each allowed material and layout. Every candidate is tuned to the vibration
frequency (tip mass, or a shorter beam), given its best resistive load, and scored with the
exact steady-state solution. Candidates whose root strain exceeds the material's caution
level are rejected. The best few are then narrowed: width is shrunk until the power just
meets the target, which minimises the envelope for that shape.

Magnet-and-coil devices have no geometry in RAECN, so only piezo beams are designed here."""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
from scipy.optimize import brentq

from raecn.materials import PIEZO_MATERIALS
from raecn.scenarios import Scenario, evaluate, matched_load_ohm, tuned

RANGES = {"beam_length_mm": (5.0, 80.0), "beam_width_mm": (2.0, 40.0),
          "piezo_thickness_mm": (0.1, 0.5), "substrate_thickness_mm": (0.05, 0.5)}


@dataclass(frozen=True)
class Design:
    scenario: Scenario
    power_w: float
    envelope_cm3: float
    strain_ue: float
    moving_mass_g: float


def _score(s: Scenario, why: dict | None = None) -> Design | None:
    def no(reason):
        if why is not None:
            why[reason] = why.get(reason, 0) + 1
        return None
    try:
        s = tuned(s)
        s = replace(s, load_resistance_ohm=matched_load_ohm(s))
        r = evaluate(s, "phasor")
    except (ValueError, RuntimeError):
        return no("cannot be tuned to the frequency")
    mat = PIEZO_MATERIALS[s.piezo_material]
    if mat.strain_caution_ue and r["piezo_strain_peak_ue"] > mat.strain_caution_ue:
        return no("would bend past the crack-risk strain")
    if s.tip_mass_g > 200:                       # not a practical beam any more
        return no("needs a tip mass over 200 g")
    return Design(s, r["p_delivered_w"], r["envelope_cm3"], r["piezo_strain_peak_ue"],
                  r["moving_mass_g"])


def reverse_design(target_w: float, accel_m_s2: float, freq_hz: float,
                   max_envelope_cm3: float | None = None, base: Scenario | None = None,
                   materials=("PZT-5A", "PZT-5H"), layouts=("bimorph_series", "unimorph"),
                   samples: int = 160, seed: int = 0, keep: int = 3,
                   report: dict | None = None) -> list[Design]:
    """Smallest designs meeting target_w; empty list if none found. base supplies damping,
    substrate, temperature and every setting not searched. Pass a dict as report to get
    counts of why candidates were rejected (including 'too little power')."""
    if target_w <= 0 or accel_m_s2 <= 0 or freq_hz <= 0:
        raise ValueError("target power, vibration and frequency must be > 0")
    base = base or Scenario(transducer="piezo")
    base = replace(base, transducer="piezo", vibration_shape="sine", output_circuit="resistor",
                   vibration_accel_m_s2=accel_m_s2, vibration_freq_hz=freq_hz, tip_mass_g=0.0,
                   pm_enabled=False, charging_only=False, duffing_beta_per_mm2=0.0,
                   bistable_well_mm=0.0, air_drag_ns2_m2=0.0, piezo_modes=1)
    rng = np.random.default_rng(seed)
    found: list[Design] = []
    for mat in materials:
        for lay in layouts:
            for _ in range(samples):
                geo = {k: float(np.exp(rng.uniform(np.log(lo), np.log(hi))))
                       for k, (lo, hi) in RANGES.items()}
                d = _score(replace(base, piezo_material=mat, piezo_layout=lay, **geo), report)
                if d and d.power_w >= target_w:
                    found.append(d)
                elif d and report is not None:
                    report["too little power"] = report.get("too little power", 0) + 1
    found.sort(key=lambda d: d.envelope_cm3)
    narrowed = []
    for d in found[: 4 * keep]:
        narrowed.append(_narrow(d, target_w) or d)
    out = sorted(narrowed, key=lambda d: d.envelope_cm3)
    if max_envelope_cm3 is not None:
        out = [d for d in out if d.envelope_cm3 <= max_envelope_cm3]
    return out[:keep]


def _narrow(d: Design, target_w: float) -> Design | None:
    """Shrink the width until power just meets the target (power grows with width)."""
    s = d.scenario
    lo = RANGES["beam_width_mm"][0]

    def gap(b):
        x = _score(replace(s, beam_width_mm=b, tip_mass_g=0.0))
        return (x.power_w if x else 0.0) - target_w
    if gap(lo) >= 0:
        best = _score(replace(s, beam_width_mm=lo, tip_mass_g=0.0))
    else:
        try:
            b = brentq(gap, lo, s.beam_width_mm, xtol=1e-3)
        except ValueError:
            return None
        best = _score(replace(s, beam_width_mm=b * 1.001, tip_mass_g=0.0))
    return best if best and best.power_w >= target_w * 0.999 else None


# ------------------------------------------------------------ several beams for drift
def _element(base: Scenario, n: int, f: float) -> Scenario:
    """One of n equal parts of the design, tuned to f and matched to its own load.
    Piezo: width / n (mass, stiffness and capacitance all scale by 1/n). Magnet and coil:
    mass / n and Bl / sqrt(n), keeping each part's coupling strength the same."""
    if base.is_piezo:
        e = replace(base, beam_width_mm=base.beam_width_mm / n)
    else:
        e = replace(base, mass_g=base.mass_g / n, coupling_bl=base.coupling_bl / n ** 0.5)
    e = replace(tuned(replace(e, vibration_freq_hz=f)), vibration_freq_hz=f)
    return replace(e, load_resistance_ohm=matched_load_ohm(e))


def _array_power(elems: list[Scenario], f: float) -> float:
    from raecn.scenarios import _phasor
    return sum(_phasor(replace(e, vibration_freq_hz=f))["p_delivered_w"] for e in elems)


def broadband_split(s: Scenario, drift_pct: float, n_max: int = 6, n_spreads: int = 12,
                    points: int = 21) -> dict:
    """Best way to split the design into up to n_max beams (each with its own rectifier
    or load) for a source whose frequency wanders evenly over f(1 +- drift).

    Scores the worst-case power across that band: the power a device can count on. (The
    average barely changes: for a linear harvester the power summed over all frequencies
    is set by the moving mass, so splitting it spreads the same total more evenly.)
    Spreads tried are 0.2 to 2.4 times the drift width."""
    from raecn.visual import linear_bench
    d = drift_pct / 100.0
    if d <= 0:
        raise ValueError("set a speed drift above 0 %")
    f0 = s.vibration_freq_hz
    base = replace(linear_bench(s), vibration_drift_pct=0.0)
    band = [f0 * (1 + d * ((k + 0.5) / points * 2 - 1)) for k in range(points)]

    def score(elems):
        p = [_array_power(elems, f) for f in band]
        return sum(p) / len(p), min(p)

    one = [_element(base, 1, f0)]
    m1, w1 = score(one)
    rows = [{"n": 1, "spread": 0.0, "mean_w": m1, "worst_w": w1}]
    best = {"n": 1, "spread": 0.0, "elems": one, "mean_w": m1, "worst_w": w1}
    for n in range(2, n_max + 1):
        top = None
        for j in range(1, n_spreads + 1):
            sp = 2.4 * d * j / n_spreads
            elems = [_element(base, n, f0 * (1 + sp * (i / (n - 1) - 0.5))) for i in range(n)]
            m, w = score(elems)
            if top is None or (w, m) > (top["worst_w"], top["mean_w"]):
                top = {"n": n, "spread": sp, "elems": elems, "mean_w": m, "worst_w": w}
        rows.append({k: top[k] for k in ("n", "spread", "mean_w", "worst_w")})
        if (top["worst_w"], top["mean_w"]) > (best["worst_w"], best["mean_w"]):
            best = top
    fc = [f0 * (1 + 1.6 * d * (k / 80 * 2 - 1)) for k in range(81)]
    return {"f0_hz": f0, "drift_pct": drift_pct, "band_hz": (f0 * (1 - d), f0 * (1 + d)),
            "single": {"mean_w": m1, "worst_w": w1, "elems": one},
            "best": best, "by_n": rows, "f_hz": fc,
            "single_curve": [_array_power(one, f) for f in fc],
            "best_curve": [_array_power(best["elems"], f) for f in fc],
            "element_curves": [[_array_power([e], f) for f in fc] for e in best["elems"]]}
