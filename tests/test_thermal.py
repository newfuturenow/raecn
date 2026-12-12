"""Thermoelectric module: reproduces its datasheet; browser twin agrees."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from raecn.thermal import TEG_PARTS, teg_report

NODE = shutil.which("node")
JS = Path(__file__).resolve().parent.parent / "web" / "physics.js"
TG = "Marlow TG12-4 (30 × 34 mm)"


@pytest.mark.parametrize("hot, voc, p", [(110, 3.28, 0.61), (170, 6.50, 2.12), (230, 9.45, 4.05)])
def test_reproduces_datasheet_rows_with_a_perfect_cold_side(hot, voc, p):
    r = teg_report(TG, hot, 50.0, 0.0)          # datasheet: cold side held at 50 °C
    assert r["voc_v"] == pytest.approx(voc, rel=1e-9)
    assert r["p_w"] == pytest.approx(p, rel=1e-9)


def test_heat_sink_takes_its_share_of_the_temperature_difference():
    r = teg_report(TG, 60.0, 25.0, 10.0)
    assert r["dt_k"] == pytest.approx(35 * 2.37 / 12.37, rel=1e-6)
    assert r["needs_boost"] and not r["too_hot"]
    assert teg_report(TG, 60.0, 25.0, 2.0)["p_w"] > 5 * r["p_w"]
    assert teg_report(TG, 25.0, 25.0, 5.0)["p_w"] == 0
    assert teg_report(TG, 250.0, 25.0, 5.0)["too_hot"]


@pytest.mark.skipif(NODE is None, reason="node not installed")
def test_browser_matches_python():
    cases = [(60, 25, 10), (150, 25, 3), (35, 22, 15), (110, 50, 0)]
    script = (f"const R=require({json.dumps(str(JS))});console.log(JSON.stringify("
              f"{json.dumps(cases)}.map(c=>R.tegReport({json.dumps(TG)},...c))))")
    js = json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True,
                                   check=True).stdout)
    for c, j in zip(cases, js, strict=True):
        py = teg_report(TG, *c)
        for k in ("dt_k", "voc_v", "r_ohm", "p_w", "heat_w"):
            assert j[k] == pytest.approx(py[k], rel=1e-9), (c, k)
    assert list(TEG_PARTS) == [TG]
