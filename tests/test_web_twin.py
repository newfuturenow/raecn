"""The browser sandbox (web/physics.js) must agree with the Python package.

Linear resistive cases must match tightly; switched (rectifier/SSHI), nonlinear and
random cases use a looser bound because the browser uses fixed-step RK4 and applies
diode/inversion switching at the nearest step, while Python locates them adaptively.
Skipped when Node.js is not installed.
"""
import json
import shutil
import subprocess
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from raecn.scenarios import (
    PRESETS,
    Scenario,
    evaluate,
    matched_load_ohm,
    open_circuit_voltage,
    phasor_applies,
    simulate,
    strain_check,
    tuned,
    warnings,
)

NODE = shutil.which("node")
JS = Path(__file__).resolve().parent.parent / "web" / "physics.js"
KEYS = ["p_in_vibration_w", "p_in_em_drive_w", "p_delivered_w", "p_mech_loss_w",
        "p_coil_loss_w", "efficiency", "displacement_peak_m"]
BIMORPH = PRESETS["Piezo: validated bimorph (Erturk & Inman 2009)"]


def run_js(cases: dict, expr: str) -> dict:
    scen = {n: asdict(s) for n, s in cases.items()}
    script = (f"const R=require({json.dumps(str(JS))});const S={json.dumps(scen)};const o={{}};"
              f"for(const[n,s]of Object.entries(S)){{o[n]=({expr})}}"
              "console.log(JSON.stringify(o))")
    out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


TIGHT = dict(PRESETS)
TIGHT["two-frequency drive"] = Scenario(em_drive_voltage_v=0.05, em_drive_freq_hz=900.0)
TIGHT["no inductance"] = Scenario(coil_inductance_mh=0.0)
TIGHT["warm piezo, coefficients"] = replace(BIMORPH, temperature_c=60, tc_youngs_pct_per_c=-0.05,
                                            tc_d31_pct_per_c=0.1, piezo_eps_scale=1.05)
TIGHT["warm coil spring"] = Scenario(temperature_c=70, tc_stiffness_pct_per_c=-0.03)
TIGHT["cold 5H on aluminium"] = replace(PRESETS["Piezo: PZT-5H on the mining farm (950 Hz, 75 C)"],
                                       temperature_c=-30, substrate_material="Aluminium")
TIGHT["hot MFC on steel, outside data"] = replace(BIMORPH, piezo_material="MFC P2 (approx.)",
                                                  substrate_material="Steel", temperature_c=95)
TIGHT["bimorph, 3 modes at mode 2"] = replace(BIMORPH, piezo_modes=3, vibration_freq_hz=540.0)
TIGHT["5H no tip, 4 modes off-resonance"] = replace(
    PRESETS["Piezo: validated 5H bimorph, no tip mass (502 Hz)"], piezo_modes=4,
    vibration_freq_hz=2500.0, load_resistance_ohm=1e5)
TIGHT["hot coil, cramped"] = Scenario(temperature_c=95.0, max_stroke_mm=0.001)
TIGHT["Beeby micro-generator"] = PRESETS["Magnet & coil: Beeby 2007 micro-generator (52 Hz)"]
TIGHT["bistable, inside a well"] = replace(BIMORPH, bistable_well_mm=1.0, vibration_accel_m_s2=10.0,
                                         vibration_freq_hz=40.0, sim_duration_s=2.0)
TIGHT["dryer + LTC3588-1 that cannot start"] = replace(
    BIMORPH, vibration_accel_m_s2=3.5, vibration_freq_hz=121.0, beam_length_mm=50.29279407907015,
    tip_mass_g=0.0, output_circuit="rectifier", pm_enabled=True, pm_on_v=5.05, pm_off_v=3.67,
    pm_quiescent_ua=0.95, diode_drop_v=0.2, sim_duration_s=2.0)
TIGHT["Mide PPA-1011 with air drag"] = replace(
    BIMORPH, piezo_material="PZT-5H (Mide PPA)", substrate_material="FR4", piezo_layout="unimorph",
    beam_length_mm=53.9, beam_width_mm=20.8, piezo_thickness_mm=0.15, substrate_thickness_mm=0.56,
    tip_mass_g=2.4, piezo_damping_ratio=0.00358, air_drag_ns2_m2=0.10682, vibration_freq_hz=60.0,
    vibration_accel_m_s2=9.81, load_resistance_ohm=17.3e3)
TIGHT["temperature data off"] = replace(BIMORPH, temperature_c=80, use_temperature_data=False)

LOOSE = {
    "piezo rectifier": replace(BIMORPH, output_circuit="rectifier", load_resistance_ohm=2e5,
                               storage_capacitance_uf=1.0),
    "piezo SSHI": replace(BIMORPH, output_circuit="sshi", load_resistance_ohm=5e5,
                          storage_capacitance_uf=1.0),
    "piezo charging": replace(BIMORPH, output_circuit="rectifier", charging_only=True,
                              sim_duration_s=1.0),
    "EM rectifier": replace(PRESETS["Crypto mining farm"], output_circuit="rectifier",
                            vibration_accel_m_s2=5.0, diode_drop_v=0.05, load_resistance_ohm=2e3,
                            storage_capacitance_uf=1.0),
    "Duffing hardening": Scenario(vibration_accel_m_s2=5.0, vibration_freq_hz=52.0,
                                  resonant_freq_hz=50.0, quality_factor=30.0, coupling_bl=0.5,
                                  duffing_beta_per_mm2=0.05),
    "power manager": replace(BIMORPH, output_circuit="rectifier", pm_enabled=True,
                             pm_load_power_uw=2000.0, vibration_accel_m_s2=2.0,
                             storage_capacitance_uf=100.0, sim_duration_s=4.0),
    "random vibration": Scenario(vibration_shape="random", random_psd=0.01, random_f_lo_hz=500,
                                 random_f_hi_hz=1400, random_duration_s=1.0, quality_factor=20,
                                 coil_inductance_mh=0.0),
}


@pytest.mark.skipif(NODE is None, reason="node not installed")
@pytest.mark.parametrize("group,rel", [("tight", 3e-3), ("loose", 3e-2)])
def test_browser_twin_matches_python(group, rel):
    cases = TIGHT if group == "tight" else LOOSE
    out = run_js(cases, "{time:R.simulate(s).metrics, phasor:R.phasorApplies(s)?R.phasor(s):null}")
    for name, s in cases.items():
        py_t = simulate(s)[1]
        for k in KEYS:
            assert out[name]["time"][k] == pytest.approx(py_t[k], rel=rel, abs=1e-15), (name, k)
        assert out[name]["time"]["balance_error"] < 1e-4, name
        if s.output_circuit != "resistor":
            assert out[name]["time"]["storage_v_final"] == pytest.approx(
                py_t["storage_v_final"], rel=rel), name
        if s.pm_enabled:
            for k in ("device_first_on_s", "device_on_fraction", "device_energy_j"):
                if py_t[k] != py_t[k]:                       # NaN (never on) -> JSON null
                    assert out[name]["time"][k] is None, (name, k)
                    continue
                assert out[name]["time"][k] == pytest.approx(py_t[k], rel=rel), (name, k)
            assert out[name]["time"]["device_turn_ons"] == py_t["device_turn_ons"], name
        if s.is_piezo:
            assert out[name]["time"]["piezo_strain_peak_ue"] == pytest.approx(
                py_t["piezo_strain_peak_ue"], rel=rel), name
        if phasor_applies(s):
            py_p = evaluate(s, "phasor")
            for k in KEYS + ["power_per_g2_w"]:
                if py_p[k] != py_p[k]:          # NaN in Python -> null/NaN in JSON
                    assert out[name]["phasor"][k] is None, (name, k)
                    continue
                assert out[name]["phasor"][k] == pytest.approx(py_p[k], rel=1e-9, abs=1e-18), (
                    name, k)


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_browser_twin_design_helpers_match_python():
    cases = {n: replace(s, vibration_freq_hz=80.0, temperature_c=95.0)
             for n, s in PRESETS.items() if s.transducer == "piezo"}
    cases["too fast for tip mass"] = Scenario(transducer="piezo", vibration_freq_hz=3000.0)
    cases["warm coil"] = Scenario(temperature_c=70, tc_stiffness_pct_per_c=-0.03)
    cases["piezo sshi"] = replace(BIMORPH, output_circuit="sshi")
    cases["weak coil rectifier"] = replace(PRESETS["Crypto mining farm"],
                                           output_circuit="rectifier")
    out = run_js(cases, "(()=>{const t=R.tuned(s);return {tip:t.tip_mass_g,len:t.beam_length_mm,"
                        "res:t.resonant_freq_hz,r:R.matchedLoad(s),w:R.warnings(s).length,"
                        "voc:R.openCircuitVoltage(s),"
                        "sc:R.strainCheck(s,R.simulate(s).metrics).length}})()")
    for name, s in cases.items():
        t = tuned(s)
        assert out[name]["tip"] == pytest.approx(t.tip_mass_g, rel=1e-3, abs=1e-9), name
        assert out[name]["len"] == pytest.approx(t.beam_length_mm, rel=1e-3), name
        assert out[name]["res"] == pytest.approx(t.resonant_freq_hz, rel=1e-9), name
        assert out[name]["r"] == pytest.approx(matched_load_ohm(s), rel=1e-3), name
        assert out[name]["w"] == len(warnings(s)), name
        assert out[name]["voc"] == pytest.approx(open_circuit_voltage(s), rel=1e-6), name
        assert out[name]["sc"] == len(strain_check(s, simulate(s)[1])), name


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_browser_random_signal_is_identical_to_python():
    from raecn.signals.sources import random_vibration_samples
    t, a = random_vibration_samples(0.02, 50, 500, 1.0, seed=9)
    script = (f"const R=require({json.dumps(str(JS))});const x=R.randomSamples(0.02,50,500,1.0,9);"
              "console.log(JSON.stringify(Array.from(x.a.slice(0,2000))))")
    js = json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True,
                                   check=True).stdout)
    assert max(abs(x - y) for x, y in zip(js, a[:2000], strict=True)) < 1e-12


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_page_scenario_fields_and_presets_match_python():
    page = JS.parent / "page.html"
    script = (f"const h=require('fs').readFileSync({json.dumps(str(page))},'utf8');"
              "const cut=(a,b)=>{const i=h.indexOf(a)+a.length;return h.slice(i,h.indexOf(b,i));};"
              "const DEF=eval('('+cut('const DEF = ',';\\n')+')');"
              "const P=eval('['+cut('const PRESETS = [','].map(')+']');"
              "console.log(JSON.stringify({def:DEF,presets:P.map(([n,o])=>({...DEF,...o}))}))")
    out = json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True,
                                    check=True).stdout)
    assert set(out["def"]) == set(asdict(Scenario()))
    py = list(PRESETS.values())
    assert len(out["presets"]) == len(py)
    for js, s in zip(out["presets"], py, strict=True):
        for k, v in asdict(s).items():
            if k != "name":
                ok = js[k] == pytest.approx(v) if isinstance(v, float) else js[k] == v
                assert ok, (s.name, k)


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_temperature_tables_and_notes_match_python():
    from raecn.materials import PIEZO_MATERIALS
    from raecn.scenarios import temperature_notes
    script = (f"const R = require({json.dumps(str(JS))});"
              "console.log(JSON.stringify(R.TEMP_DATA))")
    js = json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True,
                                   check=True).stdout)
    for name, m in PIEZO_MATERIALS.items():
        if m.temperature is None:
            assert name not in js
            continue
        t = m.temperature
        assert js[name]["T"] == list(t.temps_c)
        for key, col in (("d", t.d31), ("e", t.eps_t), ("y", t.youngs)):
            assert js[name][key] == pytest.approx(col, rel=1e-11), (name, key)
    cases = [replace(BIMORPH, temperature_c=t, piezo_material=mat)
             for t in (-50, 0, 25, 60, 150, 250) for mat in PIEZO_MATERIALS]
    script = (f"const R = require({json.dumps(str(JS))});"
              f"const C = {json.dumps([asdict(c) for c in cases])};"
              "console.log(JSON.stringify(C.map(s => R.temperatureNotes(s))))")
    js_notes = json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True,
                                         check=True).stdout)
    for c, jn in zip(cases, js_notes, strict=True):
        assert jn == temperature_notes(c), (c.piezo_material, c.temperature_c)


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_size_and_battery_readout_matches_python():
    from raecn.scenarios import evaluate
    cases = {k: v for k, v in PRESETS.items() if phasor_applies(v)}
    out = run_js(cases, "R.phasor(s)")
    keys = ("moving_mass_g", "envelope_cm3", "power_density_uw_cm3", "days_per_coin_cell")
    for name, s in cases.items():
        py = evaluate(s, "phasor")
        for k in keys:
            if py[k] != py[k]:
                assert out[name][k] is None, (name, k)
            else:
                assert out[name][k] == pytest.approx(py[k], rel=1e-6), (name, k)


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_browser_reverse_design_is_feasible_and_close_to_python():
    from raecn.design import reverse_design
    base = Scenario(transducer="piezo")
    out = run_js({"c": base}, "R.reverseDesign(100e-6, 3.5, 121, {base: s})")["c"]
    assert out
    py = reverse_design(100e-6, 3.5, 121.0, base=base, samples=60)
    for d in out:
        assert d["power_w"] >= 0.999 * 100e-6
        assert d["strain_ue"] <= 620.0 + 1e-9
    assert out[0]["envelope_cm3"] == pytest.approx(py[0].envelope_cm3, rel=0.25)


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_lifetime_note_matches_python():
    from raecn.scenarios import evaluate, lifetime_note
    cases = {"ok": BIMORPH, "hard": replace(BIMORPH, vibration_accel_m_s2=20.0),
             "em": Scenario(), "pvdf": PRESETS["Piezo: PVDF strip (60 Hz)"]}
    out = run_js(cases, "R.lifetimeNote(s, R.phasor(s))")
    for name, s in cases.items():
        assert out[name] == lifetime_note(s, evaluate(s, "phasor")), name
