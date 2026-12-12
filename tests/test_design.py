"""Reverse design: results meet the target, respect strain, are tuned, and obey physics."""
from dataclasses import replace

import numpy as np
import pytest

from raecn.design import reverse_design
from raecn.materials import PIEZO_MATERIALS
from raecn.scenarios import evaluate, matched_load_ohm

CASE = dict(target_w=100e-6, accel_m_s2=3.5, freq_hz=121.0)


@pytest.fixture(scope="module")
def designs():
    return reverse_design(**CASE, samples=60)


def test_designs_meet_target_and_limits(designs):
    assert designs, "no design found"
    for d in designs:
        s = d.scenario
        r = evaluate(s, "phasor")
        assert r["p_delivered_w"] >= 0.999 * CASE["target_w"]
        assert r["p_delivered_w"] <= 1.02 * CASE["target_w"]          # narrowed to the target
        assert s.natural_frequency_hz == pytest.approx(CASE["freq_hz"], rel=1e-3)
        assert s.load_resistance_ohm == pytest.approx(matched_load_ohm(s), rel=1e-6)
        assert d.strain_ue <= PIEZO_MATERIALS[s.piezo_material].strain_caution_ue
    env = [d.envelope_cm3 for d in designs]
    assert env == sorted(env)


def test_williams_yates_bound(designs):
    """A linear resonant harvester cannot beat P = M a^2 / (16 zeta omega) (Williams & Yates
    1996, matched electrical damping); gamma^2 <= total moving mass, so the bound holds."""
    for d in designs:
        s = d.scenario
        w = 2 * np.pi * s.vibration_freq_hz
        bound = d.moving_mass_g * 1e-3 * s.vibration_accel_m_s2**2 / (
            16 * s.piezo_damping_ratio * w)
        assert d.power_w <= bound * 1.0001


def test_reproducible_and_size_filter(designs):
    again = reverse_design(**CASE, samples=60)
    assert [d.envelope_cm3 for d in again] == pytest.approx([d.envelope_cm3 for d in designs])
    tiny = reverse_design(**CASE, samples=60, max_envelope_cm3=1e-6)
    assert tiny == []


def test_harder_targets_need_bigger_devices():
    small = reverse_design(50e-6, 3.5, 121.0, samples=40)[0]
    big = reverse_design(500e-6, 3.5, 121.0, samples=40)[0]
    assert big.envelope_cm3 > small.envelope_cm3
    assert big.moving_mass_g > small.moving_mass_g
    assert evaluate(replace(big.scenario, vibration_accel_m_s2=1.75), "phasor")[
        "p_delivered_w"] == pytest.approx(big.power_w / 4, rel=1e-6)   # linear: P ~ a^2


def test_reverse_design_reports_why_nothing_fits():
    from dataclasses import replace

    from raecn.design import reverse_design
    from raecn.library import HARVESTER_PARTS, apply_harvester_part
    from raecn.scenarios import Scenario
    base = apply_harvester_part(Scenario(), next(iter(HARVESTER_PARTS)))
    base = replace(base, vibration_accel_m_s2=10.0, vibration_freq_hz=70.0)
    why: dict = {}
    out = reverse_design(200e-6, 10.0, 70.0, base=base, samples=20, report=why)
    if not out:
        assert why and sum(why.values()) > 0
