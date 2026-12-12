"""Recalibration from lab data, and energy-storage parts (Python and browser twin)."""
import json
import math
import shutil
import subprocess
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from raecn.calibrate import (
    _peak_power,
    calibrate,
    load_sweep_best,
    ringdown_zeta,
    sweep_peak,
)
from raecn.library import STORAGE_PARTS, storage_report
from raecn.report import bench_scenario
from raecn.scenarios import PRESETS, evaluate

NODE = shutil.which("node")
JS = Path(__file__).resolve().parent.parent / "web" / "physics.js"
BIMORPH = PRESETS["Piezo: validated bimorph (Erturk & Inman 2009)"]
BEEBY = PRESETS["Magnet & coil: Beeby 2007 micro-generator (52 Hz)"]


def test_ringdown_matches_log_decrement():
    z = 0.02
    d = 2 * math.pi * z / math.sqrt(1 - z * z)
    assert ringdown_zeta([math.exp(-d * k) for k in range(6)]) == pytest.approx(z, rel=1e-9)
    with pytest.raises(ValueError):
        ringdown_zeta([1.0, 1.2])


def test_sweep_peak_finds_resonance_and_damping():
    h = replace(BIMORPH, piezo_damping_ratio=0.02).piezo_harvester().with_load(1e9)
    f = [40 + 12 * k / 48 for k in range(49)]
    v = [abs(h.steady_state(x, 9.81)["voltage_v"]) for x in f]
    out = sweep_peak(f, v)
    assert out["f_peak_hz"] == pytest.approx(h.open_circuit_frequency_hz, rel=2e-3)
    # the open circuit rings at f_oc, so the measured ratio is zeta * f_sc / f_oc
    zoc = 0.02 * h.natural_frequency_hz / h.open_circuit_frequency_hz
    assert out["zeta"] == pytest.approx(zoc, rel=0.01)
    coarse = sweep_peak(f[::8], v[::8])
    assert coarse["coarse"] and not out["coarse"]


def test_load_sweep_best_near_true_optimum():
    h = BIMORPH.piezo_harvester()
    r = [3.5e3, 7.1e3, 18e3, 35e3, 71e3, 180e3]
    v = [abs(h.with_load(x).steady_state(45.6, 9.81)["voltage_v"]) / 2 ** 0.5 for x in r]
    best = load_sweep_best(r, v)
    assert not best["edge"]
    assert best["p_best_w"] == pytest.approx(evaluate(BIMORPH)["p_delivered_w"], rel=0.05)


def test_calibration_recovers_a_known_piezo():
    truth = replace(BIMORPH, piezo_damping_ratio=0.02, piezo_d31_scale=0.85, tip_mass_g=13.0,
                    piezo_eps_scale=1.1)
    h = truth.piezo_harvester()
    p = _peak_power(replace(bench_scenario(truth), load_resistance_ohm=35e3))
    zoc = 0.02 * h.natural_frequency_hz / h.open_circuit_frequency_hz
    c, notes = calibrate(BIMORPH, freq_hz=h.open_circuit_frequency_hz, zeta=zoc,
                         capacitance_f=h.capacitance_f, power_w=p, load_ohm=35e3,
                         accel_m_s2=9.81)
    assert c.piezo_eps_scale == pytest.approx(1.1)
    assert c.piezo_damping_ratio == pytest.approx(0.02, rel=2e-3)
    assert c.tip_mass_g == pytest.approx(13.0, rel=2e-3)
    assert c.piezo_d31_scale == pytest.approx(0.85, rel=5e-3)
    assert len(notes) >= 4


@pytest.mark.parametrize("mul", [1.3, 3.0])
def test_calibration_uses_other_load_points_to_pick_the_coupling(mul):
    truth = replace(BEEBY, quality_factor=150, coupling_bl=BEEBY.coupling_bl * mul,
                    resonant_freq_hz=51.0, coil_resistance_ohm=1600.0)
    b = bench_scenario(truth)
    p = _peak_power(replace(b, load_resistance_ohm=4000))
    extra = [(r, _peak_power(replace(b, load_resistance_ohm=r))) for r in (1e3, 2e3, 8e3, 16e3)]
    c, notes = calibrate(BEEBY, freq_hz=51.0, zeta=1 / 300, coil_ohm=1600.0, power_w=p,
                         load_ohm=4000, accel_m_s2=BEEBY.vibration_accel_m_s2,
                         load_points=extra)
    assert c.coupling_bl == pytest.approx(truth.coupling_bl, rel=1e-4)
    assert c.resonant_freq_hz == pytest.approx(51.0)
    assert any("picked" in n for n in notes)


def test_calibration_switches_off_drag_and_reports_unreachable_power():
    s = replace(BIMORPH, air_drag_ns2_m2=0.5)
    c, notes = calibrate(s, power_w=10.0, load_ohm=35e3, accel_m_s2=9.81)
    assert c.air_drag_ns2_m2 == 0 and c.piezo_d31_scale == 1.0
    assert "switched off" in notes[0] and "out of reach" in notes[-1]
    assert calibrate(BIMORPH)[1] == ["Nothing entered, so nothing changed."]


def test_storage_report_energy_leakage_and_limits():
    r = evaluate(BIMORPH)
    sc = storage_report(BIMORPH, r, "Supercapacitor 0.47 F, 5.5 V (Abracon ADCV-S05R5SA474Q)")
    assert sc["energy_j"] == pytest.approx(0.5 * 0.47 * 5.5 ** 2)
    assert sc["leak_w"] == pytest.approx(6e-6 * 5.5)
    assert sc["fill_s"] == pytest.approx(sc["energy_j"] / (r["p_delivered_w"] - sc["leak_w"]))
    ml = storage_report(BIMORPH, r, "Rechargeable coin cell 65 mAh, 3 V (ML2032)", need_w=1e-4)
    assert ml["energy_j"] == pytest.approx(0.065 * 3600 * 3.0)
    assert ml["leak_w"] == pytest.approx(702 * 0.02 / (365.25 * 86400))
    weak = replace(BIMORPH, vibration_accel_m_s2=0.05)
    rw = evaluate(weak)
    thin = storage_report(weak, rw, "Thin-film battery 50 µAh, 3.8 V (Cymbet EnerChip CBC050)")
    assert not thin["can_charge"] and thin["fill_s"] == float("inf")
    low = storage_report(weak, rw, "Supercapacitor 0.1 F, 5.5 V (Abracon ADCV-S05R5SA104X)")
    assert low["too_low"] and not sc["too_low"]
    pm = replace(BIMORPH, pm_enabled=True, pm_on_v=5.05, pm_off_v=3.67,
                 output_circuit="rectifier")
    s1 = storage_report(pm, r, "Supercapacitor 0.1 F, 5.5 V (Abracon ADCV-S05R5SA104X)")
    assert s1["energy_j"] == pytest.approx(0.05 * (5.5 ** 2 - 3.67 ** 2)) and s1["starts"]


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_browser_calibration_and_storage_match_python():
    truth = replace(BIMORPH, piezo_damping_ratio=0.02, piezo_d31_scale=0.85, tip_mass_g=13.0,
                    piezo_eps_scale=1.1)
    h = truth.piezo_harvester()
    p = _peak_power(replace(bench_scenario(truth), load_resistance_ohm=35e3))
    opt = {"freq_hz": h.open_circuit_frequency_hz,
           "zeta": 0.02 * h.natural_frequency_hz / h.open_circuit_frequency_hz,
           "capacitance_f": h.capacitance_f, "power_w": p, "load_ohm": 35e3,
           "accel_m_s2": 9.81}
    tb = replace(BEEBY, coupling_bl=BEEBY.coupling_bl * 3.0)
    bb = bench_scenario(tb)
    eopt = {"freq_hz": 53.2, "power_w": _peak_power(replace(bb, load_resistance_ohm=4000)),
            "load_ohm": 4000, "accel_m_s2": BEEBY.vibration_accel_m_s2,
            "load_points": [[r, _peak_power(replace(bb, load_resistance_ohm=r))]
                            for r in (1e3, 16e3)]}
    names = list(STORAGE_PARTS)
    script = (f"const R=require({json.dumps(str(JS))});const S={json.dumps(asdict(BIMORPH))};"
              f"const E={json.dumps(asdict(BEEBY))};const r=R.evaluate(S);"
              f"const st={json.dumps(names)}.map(n=>R.storageReport(S,r,n,1e-4));"
              f"console.log(JSON.stringify({{pz:R.calibrate(S,{json.dumps(opt)}),"
              f"em:R.calibrate(E,{json.dumps(eopt)}),st,"
              "pk:R.peakPower({...S,load_resistance_ohm:35e3})}))")
    js = json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True,
                                   check=True).stdout)
    c, notes = calibrate(BIMORPH, **opt)
    for k in ("piezo_eps_scale", "tip_mass_g", "piezo_d31_scale", "piezo_damping_ratio"):
        assert js["pz"][0][k] == pytest.approx(getattr(c, k), rel=2e-3), k
    assert len(js["pz"][1]) == len(notes)
    e, enotes = calibrate(BEEBY, **{**eopt, "load_points": [tuple(x) for x in
                                                             eopt["load_points"]]})
    assert js["em"][0]["coupling_bl"] == pytest.approx(e.coupling_bl, rel=1e-6)
    assert js["em"][1] == enotes
    assert js["pk"] == pytest.approx(_peak_power(replace(BIMORPH, load_resistance_ohm=35e3)),
                                     rel=1e-6)
    r = evaluate(BIMORPH)
    for n, sj in zip(names, js["st"], strict=True):
        sp = storage_report(BIMORPH, r, n, 1e-4)
        for k in ("energy_j", "leak_w", "net_w", "fill_s", "backup_s", "top_v"):
            if math.isinf(sp[k]):
                assert sj[k] is None, (n, k)
            else:
                assert sj[k] == pytest.approx(sp[k], rel=1e-6), (n, k)
        assert sj["can_charge"] == sp["can_charge"] and sj["too_low"] == sp["too_low"]
