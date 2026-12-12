"""Bistable (two-well) harvesters: negative linear spring plus cubic hardening.

Restoring force k x (-1 + x^2/d^2) has wells at x = +-d. Small motion in a well sees stiffness
2k, so it rings at sqrt(2) f_n. Strong excitation drives snap-through between the wells
(Erturk, Hoffmann & Inman, Appl. Phys. Lett. 94 (2009) 254102): output then jumps far more
than the 4x a linear device gives for twice the shaking."""
from dataclasses import replace

import numpy as np
import pytest

from raecn import engine
from raecn.scenarios import PRESETS, evaluate, phasor_applies, plant_and_circuit, warnings

BIM = PRESETS["Piezo: validated bimorph (Erturk & Inman 2009)"]


def test_small_motion_in_a_well_rings_at_root2_fn():
    s = replace(BIM, bistable_well_mm=2.0, piezo_damping_ratio=0.0005, load_resistance_ohm=1.0)
    plant, circ = plant_and_circuit(s)
    fn, q0 = s.natural_frequency_hz, 2e-3 / plant.tip
    res = engine.simulate(plant, circ, 2.0, lambda t: 0.0, n_out=40000,
                          max_step=1 / (60 * fn), initial={"q": 1.002 * q0}, rtol=1e-11)
    x = res.q - q0
    up = np.nonzero(np.diff(np.sign(x)) > 0)[0]
    f = 1.0 / np.diff(res.t[up]).mean()
    assert f == pytest.approx(np.sqrt(2) * fn, rel=1e-3)
    assert res.ledger.relative_residual < 1e-5


def test_resting_well_is_stable_without_excitation():
    s = replace(BIM, bistable_well_mm=1.0, vibration_accel_m_s2=0.0, sim_duration_s=0.5)
    r = evaluate(s)
    assert r["well_hops"] == 0
    assert r["displacement_peak_m"] == pytest.approx(1e-3, rel=1e-9)


def test_snap_through_threshold_and_energy_balance():
    p = {}
    for a in (20.0, 40.0):
        r = evaluate(replace(BIM, bistable_well_mm=1.0, vibration_accel_m_s2=a,
                             vibration_freq_hz=40.0, sim_duration_s=3.0))
        assert r["balance_error"] < 1e-5
        p[a] = r
    assert p[20.0]["well_hops"] == 0                 # stays in its well
    assert p[40.0]["well_hops"] > 50                 # large orbits, snapping every half cycle
    assert p[40.0]["p_delivered_w"] / p[20.0]["p_delivered_w"] > 20   # linear would give 4x


def test_bistable_is_flagged_and_never_uses_the_phasor():
    s = replace(BIM, bistable_well_mm=1.0)
    assert not phasor_applies(s)
    assert any("Bistable" in w for w in warnings(s))
    assert any("replaced" in w for w in warnings(replace(s, duffing_beta_per_mm2=0.1)))
