"""Real-world libraries: every entry sourced; applying one changes only what it should."""
import json
import subprocess
from dataclasses import replace

import pytest

from raecn.library import (
    HARVESTER_PARTS,
    POWER_CHIPS,
    VIBRATION_SOURCES,
    apply_power_chip,
    apply_vibration,
)
from raecn.scenarios import PRESETS, evaluate, open_circuit_voltage, warnings

BIM = PRESETS["Piezo: validated bimorph (Erturk & Inman 2009)"]


def test_every_entry_has_a_source_and_sane_values():
    for name, v in VIBRATION_SOURCES.items():
        assert v.source and 0 < v.accel_m_s2 < 100 and 0 < v.freq_hz < 1e4, name
    for name, c in POWER_CHIPS.items():
        assert c.source and c.off_v < c.on_v and 0 < c.efficiency <= 1, name
    # values copied from Roundy et al. 2003, Table 2 and the LTC3588-1 datasheet
    assert VIBRATION_SOURCES["Car engine compartment"].accel_m_s2 == 12.0
    assert VIBRATION_SOURCES["Clothes dryer"].freq_hz == 121.0
    ltc = POWER_CHIPS["LTC3588-1, 3.3 V out"]
    assert (ltc.on_v, ltc.off_v, ltc.quiescent_ua) == (5.05, 3.67, 0.95)


def test_apply_vibration_and_retune():
    s = apply_vibration(BIM, "Clothes dryer", tune=True)
    assert (s.vibration_accel_m_s2, s.vibration_freq_hz) == (3.5, 121.0)
    assert s.natural_frequency_hz == pytest.approx(121.0, rel=1e-4)
    assert apply_vibration(BIM, "Clothes dryer").beam_length_mm == BIM.beam_length_mm


def test_chip_that_cannot_start_is_caught_before_running():
    """Clothes-dryer bimorph: storage tops out ~4.2 V, below the 5.05 V LTC3588-1 (3.3 V)
    start; the 1.8 V version (4.04 V start) runs."""
    s = apply_vibration(BIM, "Clothes dryer", tune=True)
    hi = apply_power_chip(s, "LTC3588-1, 3.3 V out")
    lo = apply_power_chip(s, "LTC3588-1, 1.8 V out")
    assert open_circuit_voltage(hi) - 2 * hi.diode_drop_v < hi.pm_on_v
    assert any("never switch on" in w for w in warnings(hi))
    assert evaluate(hi)["device_turn_ons"] == 0
    assert not any("never switch on" in w for w in warnings(lo))
    assert evaluate(replace(lo, pm_load_power_uw=50.0))["device_turn_ons"] >= 1


def test_browser_library_matches_python(tmp_path):
    from pathlib import Path
    js = Path(__file__).resolve().parent.parent / "web" / "physics.js"
    script = f"console.log(JSON.stringify(require({json.dumps(str(js))}).LIBRARY))"
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True,
                         check=True).stdout
    lib = json.loads(out)
    assert set(lib["vibration"]) == set(VIBRATION_SOURCES)
    for k, v in VIBRATION_SOURCES.items():
        assert (lib["vibration"][k]["a"], lib["vibration"][k]["f"]) == (v.accel_m_s2, v.freq_hz)
    for k, c in POWER_CHIPS.items():
        j = lib["chips"][k]
        assert (j["on"], j["off"], j["iq"], j["eta"], j["vd"]) == (
            c.on_v, c.off_v, c.quiescent_ua, c.efficiency, c.diode_drop_v)
    for k, h in HARVESTER_PARTS.items():
        j = lib["parts"][k]
        assert (j["L"], j["tip"], j["zeta"], j["drag"], j["f"], j["R"], j["layout"]) == (
            h.length_mm, h.tip_mass_g, h.damping_ratio, h.air_drag, h.tuned_hz, h.load_ohm,
            h.layout)
