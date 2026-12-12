"""Validation of the linear mass-spring-damper against closed-form results."""
import numpy as np
import pytest

from raecn.models.mechanical import MassSpringDamper
from raecn.pipeline import run_mass_spring_damper
from raecn.signals import sources


@pytest.fixture
def harvester():
    # 10 g proof mass tuned to 950 Hz, Q = 50 (illustrative, not a measured device)
    return MassSpringDamper.from_frequency(0.010, 950.0, 50.0)


def test_derived_quantities_round_trip(harvester):
    assert harvester.natural_frequency_hz == pytest.approx(950.0, rel=1e-12)
    assert harvester.quality_factor == pytest.approx(50.0, rel=1e-12)
    assert harvester.damping_ratio == pytest.approx(0.01, rel=1e-12)


def test_undamped_has_infinite_q():
    assert MassSpringDamper(1.0, 0.0, 10.0).quality_factor == float("inf")


def test_receptance_limits(harvester):
    k, m = harvester.stiffness_n_m, harvester.mass_kg
    # quasi-static: X/F -> 1/k
    assert abs(harvester.receptance(1e-3)) == pytest.approx(1.0 / k, rel=1e-6)
    # mass-controlled: X/F -> 1/(m w^2)
    f = 1e6
    assert abs(harvester.receptance(f)) == pytest.approx(1.0 / (m * (2 * np.pi * f) ** 2), rel=1e-4)
    # at resonance: |X/F| = Q/k and phase = -90 deg
    h = harvester.receptance(harvester.natural_frequency_hz)
    assert abs(h) == pytest.approx(harvester.quality_factor / k, rel=1e-9)
    assert np.degrees(np.angle(h)) == pytest.approx(-90.0, abs=1e-9)


def test_simulated_resonant_amplitude_matches_analytic(harvester):
    f = harvester.natural_frequency_hz
    tau = 2 * harvester.mass_kg / harvester.damping_n_s_m
    res = run_mass_spring_damper(harvester, duration_s=12 * tau, sample_rate_hz=100 * f,
                                 force_n=sources.sine(1e-3, f))
    x = res.bus["mass.displacement"]
    steady = x.window(x.t[-1] - 10 / f, x.t[-1]).values
    expected = 1e-3 * abs(harvester.receptance(f))
    assert np.max(np.abs(steady)) == pytest.approx(expected, rel=2e-3)


def test_undamped_free_vibration_conserves_energy_and_period():
    m = MassSpringDamper(1.0, 0.0, (2 * np.pi * 5.0) ** 2)
    t = np.linspace(0.0, 20.0, 40001)
    _, x, v, _ = m.simulate(t, 0.0, initial_position_m=0.01)
    e = m.stored_energy_j(x, v)
    assert np.max(np.abs(e - e[0])) / e[0] < 1e-5
    # 100 periods later, back at the start position
    assert x[-1] == pytest.approx(0.01, rel=1e-4)


def test_late_shock_pulse_is_not_stepped_over():
    m = MassSpringDamper.from_frequency(0.01, 200.0, 20.0)
    pulse = sources.half_sine_pulse(50.0, width_s=1e-3, start_s=0.05)
    res = run_mass_spring_damper(m, 0.1, sample_rate_hz=50_000, base_accel_m_s2=pulse)
    x = res.bus["mass.displacement"]
    assert np.max(np.abs(x.window(0.0, 0.0499).values)) == 0.0
    assert np.max(np.abs(x.window(0.05, 0.1).values)) > 1e-7
    res.energy.check(1e-3)
