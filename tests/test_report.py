"""Bench test plan, slow speed drift and build yield (Python and browser twin)."""
import json
import shutil
import subprocess
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pytest

from raecn import __version__
from raecn.library import HARVESTER_PARTS, apply_harvester_part
from raecn.report import bench_plan, bench_plan_data, eng
from raecn.scenarios import PRESETS, Scenario, drift_average, evaluate, tolerance

NODE = shutil.which("node")
JS = Path(__file__).resolve().parent.parent / "web" / "physics.js"
BIMORPH = PRESETS["Piezo: validated bimorph (Erturk & Inman 2009)"]


def test_engineering_notation():
    assert eng(35300, "Ω") == "35.3 kΩ"
    assert eng(1.2e-5, "W") == "12 µW"
    assert eng(999.96, "Hz") == "1 kHz"
    assert eng(0, "V") == "0 V"
    assert eng(float("nan"), "V") == "n/a"


def test_drift_average_is_mean_of_steady_states_and_below_peak():
    s = replace(BIMORPH, vibration_drift_pct=5.0)
    d = drift_average(s)
    f = s.vibration_freq_hz * (1 + 0.05 * ((np.arange(9) + 0.5) / 9 * 2 - 1))
    p = [evaluate(replace(s, vibration_freq_hz=float(x)))["p_delivered_w"] for x in f]
    assert d["mean_w"] == pytest.approx(np.mean(p))
    assert d["worst_w"] < d["mean_w"] < evaluate(s)["p_delivered_w"]
    assert drift_average(BIMORPH) is None
    assert drift_average(replace(s, vibration_shape="shock")) is None


def test_tolerance_reports_yield():
    t = tolerance(BIMORPH, n=40, need_w=1e-3)
    assert 0 <= t["yield"] <= 1
    assert tolerance(BIMORPH, n=40, need_w=1.0)["yield"] == 0
    assert tolerance(BIMORPH, n=10)["yield"] is None


def test_plan_predicts_matched_load_and_safe_level():
    d = bench_plan_data(BIMORPH)
    assert d["p_opt"] >= max(d["sweep"]) > 0.999 * d["p_opt"]
    assert d["level"] <= d["accel"]
    assert d["safe"] == pytest.approx(d["accel"] * d["limit"] / d["strain"])
    text = bench_plan(BIMORPH)
    assert f"RAECN {__version__}" in text and "Justin Coup" in text
    for sec in ("## 1.", "## 2.", "## 3.", "## 4.", "## 5.", "## 6.", "## 7."):
        assert sec in text


def test_plan_bench_uses_plain_resistor_even_for_power_manager():
    s = replace(BIMORPH, output_circuit="rectifier", pm_enabled=True)
    assert "Test the bare harvester" in bench_plan(s)
    assert bench_plan_data(s)["p_opt"] == pytest.approx(bench_plan_data(BIMORPH)["p_opt"])


CASES = {
    "bimorph": replace(BIMORPH, vibration_drift_pct=3.0),
    "beeby": PRESETS["Magnet & coil: Beeby 2007 micro-generator (52 Hz)"],
    "hot": PRESETS["Piezo: PZT-5H on the mining farm (950 Hz, 75 C)"],
    "pvdf": PRESETS["Piezo: PVDF strip (60 Hz)"],
    "em_default": Scenario(max_stroke_mm=0.5),
    "part": apply_harvester_part(Scenario(), list(HARVESTER_PARTS)[2]),
}


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_browser_test_plan_is_identical_to_python():
    scen = {n: asdict(s) for n, s in CASES.items()}
    script = (f"const R=require({json.dumps(str(JS))});const S={json.dumps(scen)};const o={{}};"
              "for(const[n,s]of Object.entries(S)){o[n]={plan:R.benchPlan(s),"
              "drift:R.driftAverage(s),v:R.VERSION}}console.log(JSON.stringify(o))")
    js = json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True,
                                   check=True).stdout)
    for n, s in CASES.items():
        assert js[n]["v"] == __version__
        assert js[n]["plan"] == bench_plan(s), n
        d = drift_average(s)
        if d is None:
            assert js[n]["drift"] is None
        else:
            assert js[n]["drift"]["mean_w"] == pytest.approx(d["mean_w"], rel=1e-6)
