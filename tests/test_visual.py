"""Design map, charge timeline and several-beam split (Python and browser twin)."""
import json
import math
import shutil
import subprocess
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from raecn.design import broadband_split
from raecn.scenarios import PRESETS, _phasor
from raecn.visual import charge_timeline, design_map, linear_bench

NODE = shutil.which("node")
JS = Path(__file__).resolve().parent.parent / "web" / "physics.js"
BIMORPH = PRESETS["Piezo: validated bimorph (Erturk & Inman 2009)"]
BEEBY = PRESETS["Magnet & coil: Beeby 2007 micro-generator (52 Hz)"]
CAP = "Supercapacitor 0.47 F, 5.5 V (Abracon ADCV-S05R5SA474Q)"
CELL = "Rechargeable coin cell 65 mAh, 3 V (ML2032)"


def test_design_map_matches_direct_runs_and_flags_strain():
    xs, ys = [30.0, 50.8, 80.0], [2.0, 12.0, 40.0]
    m = design_map(BIMORPH, "beam_length_mm", xs, "tip_mass_g", ys)
    p = _phasor(replace(linear_bench(BIMORPH), beam_length_mm=50.8, tip_mass_g=12.0))
    assert m["power_w"][1][1] == pytest.approx(p["p_delivered_w"])
    loud = replace(BIMORPH, vibration_accel_m_s2=60.0)
    m2 = design_map(loud, "beam_length_mm", xs, "tip_mass_g", ys)
    assert not all(all(r) for r in m2["ok"]) and any(any(r) for r in m2["ok"])


def test_charge_timeline_fills_like_the_energy_balance():
    c = charge_timeline(BIMORPH, 1e-3, CAP)
    e_full = 0.5 * 0.47 * 5.5 ** 2
    assert c["level"][-1] == pytest.approx(5.5, rel=1e-3)
    assert c["full_s"] == pytest.approx(0.99 * e_full / (1e-3 - 6e-6 * 5.5), rel=0.05)
    starved = charge_timeline(BIMORPH, 1e-3, CAP, need_w=2e-3)
    assert 0.3 < starved["on_share"] < 0.7          # runs about half the time
    assert max(starved["level"]) < 2.0
    cell = charge_timeline(BIMORPH, 1e-3, CELL, horizon_s=3600.0)
    assert cell["unit"] == "%" and cell["level"][-1] == pytest.approx(100 * 3.6 / 702, rel=0.01)


@pytest.mark.parametrize("scen, drift", [(BIMORPH, 15.0), (BEEBY, 5.0)])
def test_several_beams_raise_the_worst_case_power(scen, drift):
    b = broadband_split(scen, drift, n_max=4, n_spreads=6)
    assert b["best"]["n"] > 1
    assert b["best"]["worst_w"] > 2 * b["single"]["worst_w"]
    # the total over frequency is set by the mass: splitting never raises the average much
    assert b["best"]["mean_w"] < 1.1 * b["single"]["mean_w"]
    assert len(b["element_curves"]) == b["best"]["n"]


def test_mode_shape_known_values():
    # clamped-free first mode: beta*L = 1.8751
    assert 1.8751040687 ** 4 == pytest.approx(12.362, rel=1e-4)


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_browser_visual_data_matches_python():
    xs, ys = [30.0, 50.8, 80.0], [2.0, 12.0, 40.0]
    script = (f"const R=require({json.dumps(str(JS))});const S={json.dumps(asdict(BIMORPH))};"
              f"const E={json.dumps(asdict(BEEBY))};"
              f"const m=R.designMap({{...S,vibration_accel_m_s2:60}},'beam_length_mm',{xs},"
              f"'tip_mass_g',{ys});"
              f"const c=R.chargeTimeline(S,1e-3,{json.dumps(CAP)},2e-3);"
              "const b=R.broadbandSplit(E,5,4,6);"
              "console.log(JSON.stringify({m,c:{level:c.level,on:c.on_share,first:c.first_on_s},"
              "b:{n:b.best.n,sp:b.best.spread,w:b.best.worst_w,m:b.best.mean_w,"
              "curve:b.best_curve},ms:[R.modeShape(1),R.modeShape(0),R.modeCurvature(0),"
              "R.modeCurvature(1)]}))")
    js = json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True,
                                   check=True).stdout)
    m = design_map(replace(BIMORPH, vibration_accel_m_s2=60.0), "beam_length_mm", xs,
                   "tip_mass_g", ys)
    assert js["m"]["ok"] == m["ok"]
    for a, b in zip(sum(js["m"]["power_w"], []), sum(m["power_w"], []), strict=True):
        assert a == pytest.approx(b, rel=1e-6)
    c = charge_timeline(BIMORPH, 1e-3, CAP, 2e-3)
    assert js["c"]["on"] == pytest.approx(c["on_share"], abs=0.01)
    assert js["c"]["first"] == pytest.approx(c["first_on_s"], rel=1e-6)
    b = broadband_split(BEEBY, 5, n_max=4, n_spreads=6)
    assert js["b"]["n"] == b["best"]["n"]
    assert js["b"]["sp"] == pytest.approx(b["best"]["spread"])
    assert js["b"]["w"] == pytest.approx(b["best"]["worst_w"], rel=1e-4)
    for a, bb in zip(js["b"]["curve"], b["best_curve"], strict=True):
        assert a == pytest.approx(bb, rel=1e-4)
    assert js["ms"][0] == pytest.approx(1.0) and js["ms"][1] == pytest.approx(0.0, abs=1e-12)
    assert js["ms"][2] == pytest.approx(1.0) and abs(js["ms"][3]) < 1e-9
    assert math.isfinite(js["b"]["m"])
