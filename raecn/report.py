"""Bench test plan: turns the current design into a one-page plan a lab can run.

Everything the plan states is a model prediction. The bench test uses a sine on a
shaker into plain resistors (the raw harvester), whatever circuit the design uses, so
the lab's numbers can be compared straight against the model. The browser twin
(web/physics.js, benchPlan) renders the same text; tests check they match.
"""

from __future__ import annotations

import math
from dataclasses import replace

from . import __version__
from .materials import PIEZO_MATERIALS
from .scenarios import (
    Scenario,
    drift_average,
    evaluate,
    matched_load_ohm,
    open_circuit_voltage,
    phasor_applies,
    warnings,
)

G0 = 9.80665
_PREFIX = {-4: "p", -3: "n", -2: "µ", -1: "m", 0: "", 1: "k", 2: "M", 3: "G"}
_STEPS = (0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0)
_LAYOUT = {"bimorph_series": "bimorph (layers in series)",
           "bimorph_parallel": "bimorph (layers in parallel)", "unimorph": "unimorph"}


def _num(x: float, sig: int = 3) -> str:
    return format(float(f"{x:.{sig}g}"), "g")


def eng(x: float | None, unit: str, sig: int = 3) -> str:
    """Engineering notation: 35000, 'Ω' -> '35 kΩ'."""
    if x is None or not math.isfinite(x):
        return "n/a"
    if x == 0:
        return f"0 {unit}"
    e = max(-4, min(3, math.floor(math.log10(abs(x)) / 3)))
    m = float(f"{x * 10 ** (-3 * e):.{sig}g}")
    if abs(m) >= 1000 and e < 3:
        e += 1
        m = float(f"{x * 10 ** (-3 * e):.{sig}g}")
    return f"{format(m, 'g')} {_PREFIX[e]}{unit}"


def bench_scenario(s: Scenario) -> Scenario:
    """The raw harvester on a shaker: steady sine into a resistor, no extra circuitry."""
    return replace(s, vibration_shape="sine", output_circuit="resistor", pm_enabled=False,
                   vibration_drift_pct=0.0, em_drive_voltage_v=0.0, charging_only=False)


def bench_plan_data(s: Scenario, tol: dict | None = None) -> dict:
    """Numbers behind the plan (compared against the browser twin in the tests)."""
    b = bench_scenario(s)
    a = b.vibration_accel_m_s2
    r_opt = matched_load_ohm(b)
    rb = replace(b, load_resistance_ohm=r_opt)
    r = evaluate(rb)
    fn = b.natural_frequency_hz
    if b.is_piezo:
        bw = 2 * b.piezo_damping_ratio * fn
        cp = b.piezo_harvester().capacitance_f
        mat = PIEZO_MATERIALS[b.piezo_material]
        limit = mat.strain_caution_ue
        strain = r["piezo_strain_peak_ue"]
        safe = a * limit / strain if limit and strain > 0 else None
    else:
        bw = fn / b.quality_factor
        cp, limit, strain = None, None, None
        disp = r["displacement_peak_m"]
        safe = (a * b.max_stroke_mm * 1e-3 / disp
                if b.max_stroke_mm > 0 and disp > 0 else None)
    level = min(a, 0.8 * safe) if safe else a
    loads = [float(f"{r_opt * k:.2g}") for k in _STEPS]
    if phasor_applies(rb):
        sweep = [evaluate(replace(rb, load_resistance_ohm=x))["p_delivered_w"] for x in loads]
    else:
        sweep = [None] * len(loads)
    dr = drift_average(s) if s.vibration_shape == "sine" else None
    return {
        "version": __version__, "name": s.name, "piezo": b.is_piezo, "accel": a,
        "freq": b.vibration_freq_hz, "temp": b.temperature_c, "fn": fn, "bw": bw,
        "cp": cp, "voc": open_circuit_voltage(rb), "r_opt": r_opt,
        "p_opt": r["p_delivered_w"], "v_rms": r["load_voltage_rms_v"],
        "disp": r["displacement_peak_m"], "strain": strain, "limit": limit, "safe": safe,
        "level": level, "loads": loads, "sweep": sweep,
        "drift": dr, "tol": tol, "circuit": s.output_circuit, "pm": s.pm_enabled,
        "notes": warnings(s),
    }


def _design_rows(s: Scenario) -> list[tuple[str, str]]:
    if s.is_piezo:
        rows = [("Harvester", f"Piezo cantilever, {_LAYOUT.get(s.piezo_layout, s.piezo_layout)}"),
                ("Piezo material", s.piezo_material),
                ("Substrate", f"{s.substrate_material}, {_num(s.substrate_thickness_mm)} mm"),
                ("Beam (free length × width)",
                 f"{_num(s.beam_length_mm)} mm × {_num(s.beam_width_mm)} mm"),
                ("Piezo layer thickness", f"{_num(s.piezo_thickness_mm)} mm each"),
                ("Tip mass", f"{_num(s.tip_mass_g)} g"),
                ("Damping ratio assumed", _num(s.piezo_damping_ratio))]
    else:
        rows = [("Harvester", "Magnet and coil on a spring"),
                ("Resonance", eng(s.resonant_freq_hz, "Hz")),
                ("Mechanical Q assumed", _num(s.quality_factor)),
                ("Moving mass", f"{_num(s.mass_g)} g"),
                ("Coupling (Bl)", f"{_num(s.coupling_bl)} N/A"),
                ("Coil", f"{eng(s.coil_resistance_ohm, 'Ω')}, {_num(s.coil_inductance_mh)} mH")]
    if s.air_drag_ns2_m2 > 0:
        rows.append(("Air drag coefficient", f"{_num(s.air_drag_ns2_m2)} N·s²/m²"))
    if s.bistable_well_mm > 0:
        rows.append(("Bistable wells", f"±{_num(s.bistable_well_mm)} mm"))
    return rows


def _table(rows, head=("Item", "Value")) -> list[str]:
    out = [f"| {' | '.join(head)} |", "|" + "---|" * len(head)]
    out += [f"| {' | '.join(r)} |" for r in rows]
    return out


def bench_plan(s: Scenario, tol: dict | None = None) -> str:
    """Markdown bench test plan for the current design."""
    d = bench_plan_data(s, tol)
    pz = d["piezo"]
    a, lv = d["accel"], d["level"]
    at = "" if s.temperature_c == 25 else (f" at {_num(s.temperature_c)} °C" if pz else " at 25 °C")
    L = [f"# Bench test plan: {d['name']}", "",
         f"Made with RAECN {d['version']} (Justin Coup, New Future Now Studios). Every "
         "number here is a model prediction to be checked, not a measurement.", "",
         "## 1. The design", ""]
    L += _table(_design_rows(s))
    cond = [("Vibration", f"{_num(a)} m/s² peak ({_num(a / G0)} g), sine at "
             f"{eng(d['freq'], 'Hz')}"), ("Temperature", f"{_num(d['temp'])} °C")]
    if s.vibration_drift_pct > 0 and s.vibration_shape == "sine":
        cond.append(("Speed drift in the field", f"±{_num(s.vibration_drift_pct)} %"))
    L += ["", "## 2. Test conditions", ""] + _table(cond)
    pred = [("Natural frequency" + (" (short circuit)" if pz else ""), eng(d["fn"], "Hz")),
            ("Half-power bandwidth", eng(d["bw"], "Hz"))]
    if pz:
        pred.append((f"Capacitance{at} (LCR meter, 1 kHz)", eng(d["cp"], "F")))
    else:
        pred.append((f"Coil resistance{at} (DC)", eng(s.coil_resistance_ohm, "Ω")))
    pred += [("Open-circuit voltage, peak", eng(d["voc"], "V")),
             ("Best load resistor", eng(d["r_opt"], "Ω")),
             ("Power into the best load", eng(d["p_opt"], "W")),
             ("Voltage across it, RMS", eng(d["v_rms"], "V")),
             ("Tip motion, peak" if pz else "Mass motion, peak",
              f"{_num(d['disp'] * 1e3)} mm")]
    if pz:
        lim = f" (caution limit {round(d['limit'])} µε)" if d["limit"] else ""
        pred.append(("Peak strain in the piezo", f"{round(d['strain'])} µε{lim}"))
    if d["drift"]:
        dr = d["drift"]
        pred.append((f"Average power with ±{_num(s.vibration_drift_pct)} % drift",
                     f"{eng(dr['mean_w'], 'W')} (worst {eng(dr['worst_w'], 'W')})"))
    if tol:
        pred.append(("Spread across builds (P10 to P90)",
                     f"{eng(tol['p10_w'], 'W')} to {eng(tol['p90_w'], 'W')}"))
    L += ["", "## 3. What the model predicts", "",
          f"At {_num(a)} m/s² and {eng(d['freq'], 'Hz')}, into a plain resistor:", ""]
    L += _table(pred)
    if d["circuit"] != "resistor" or d["pm"]:
        L += ["", "The design uses a rectifier or power manager. Test the bare harvester "
              "with resistors first, as below, then add the circuit."]
    L += ["", "## 4. Equipment", "",
          "- Electrodynamic shaker with a controller, and a reference accelerometer on "
          "the shaker table",
          "- Oscilloscope or data logger with a 10 MΩ probe"
          + (" (a 1 MΩ input loads a piezo noticeably)" if pz else ""),
          f"- Resistance decade box covering {eng(d['loads'][0], 'Ω')} to "
          f"{eng(d['loads'][-1], 'Ω')}",
          "- LCR meter" + (" (capacitance)" if pz else " (coil resistance and inductance)"),
          "- Thermometer or thermocouple near the device"]
    if s.temperature_c != 25:
        L.append(f"- Temperature chamber that holds {_num(s.temperature_c)} °C")
    if pz:
        L.append("- Optional: laser vibrometer for tip motion")
    L += ["", "## 5. Procedure", ""]
    steps = []
    if pz:
        steps.append(f"Clamp the beam rigidly so the free length is exactly "
                     f"{_num(s.beam_length_mm)} mm. A loose clamp lowers the frequency "
                     "and adds damping.")
        steps.append(f"Before shaking, measure the capacitance: expect about "
                     f"{eng(d['cp'], 'F')}{at}. More than 10 % off means the material or "
                     "thickness differs from the model; note it.")
    else:
        steps.append("Mount the device firmly on the shaker table, with its motion along "
                     "the shaking axis.")
        steps.append(f"Measure the coil's DC resistance: expect about "
                     f"{eng(s.coil_resistance_ohm, 'Ω')}{at}.")
    steps.append(f"Find the resonance: with the output open (probe only), sweep slowly from "
                 f"{eng(d['fn'] * 0.8, 'Hz')} to {eng(d['fn'] * 1.2, 'Hz')} at "
                 f"{_num(lv / 4)} m/s² and note the peak. The model expects "
                 f"{eng(d['fn'], 'Hz')}" + (", and a little higher with the output open."
                                           if pz else "."))
    steps.append(f"Measure the damping at the peak: the half-power bandwidth (the two "
                 f"frequencies where the voltage falls to 71 %) should be about "
                 f"{eng(d['bw'], 'Hz')}. Or let it ring down and use "
                 "ζ = ln(A₀/Aₙ) / (2πn). This is the number the model is least sure of.")
    steps.append(f"Load sweep at resonance and {_num(lv)} m/s²: connect each resistor in the "
                 "table below, record the RMS voltage, and work out power = V² / R.")
    steps.append(f"Amplitude check: repeat the best-load point at {_num(lv / 4)}, "
                 f"{_num(lv / 2)} and {_num(lv)} m/s². Power should rise four times for "
                 "each doubling. Less than that means damping grows with amplitude "
                 "(air drag or a slipping clamp).")
    if d["safe"]:
        what = "the piezo reaches its caution strain" if pz else "the mass uses its full stroke"
        steps.append(f"Do not exceed {_num(d['safe'])} m/s² at resonance: the model says "
                     f"{what} there.")
    if s.temperature_c != 25:
        steps.append(f"Repeat the resonance and load sweep at {_num(s.temperature_c)} °C.")
    steps.append("Bring back the measured frequency, damping, "
                 + ("capacitance" if pz else "coil resistance")
                 + " and best-load power, and enter them in the sandbox to recalibrate.")
    L += [f"{i}. {t}" for i, t in enumerate(steps, 1)]
    rows = [(eng(x, "Ω"), "", "", eng(p, "W") if p is not None else "n/a")
            for x, p in zip(d["loads"], d["sweep"], strict=True)]
    L += ["", f"## 6. Data sheet: load sweep at {_num(lv)} m/s²", ""]
    L += _table(rows, ("Resistor", "Measured V rms", "Measured power", "Predicted power"))
    if lv != a:
        L += ["", f"Predicted powers are at {_num(a)} m/s². At {_num(lv)} m/s², scale them "
              f"by ({_num(lv)}/{_num(a)})²."]
    L += ["", "## 7. Assumptions and model limits", "",
          "- The model is linear unless the design sets air drag, a nonlinear spring or "
          "bistable wells.",
          "- Material values are datasheet or published values; individual parts vary."]
    L += [f"- {n}" for n in d["notes"]]
    return "\n".join(L) + "\n"
