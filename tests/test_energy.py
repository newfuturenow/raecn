"""Energy accounting: balance must close, and nothing comes out of nowhere."""
from dataclasses import replace

import numpy as np
import pytest

from raecn.analysis import EnergyBalanceError
from raecn.models.mechanical import MassSpringDamper
from raecn.pipeline import run_mass_spring_damper
from raecn.signals import sources


@pytest.fixture
def harvester():
    return MassSpringDamper.from_frequency(0.010, 950.0, 50.0)


def _resonant_run(model, base_accel=0.5):
    f = model.natural_frequency_hz
    tau = 2 * model.mass_kg / model.damping_n_s_m
    return run_mass_spring_damper(model, duration_s=12 * tau, sample_rate_hz=100 * f,
                                  base_accel_m_s2=sources.sine(base_accel, f))


def test_balance_closes_at_resonance(harvester):
    res = _resonant_run(harvester)
    res.energy.check(tolerance=1e-4)


def test_no_energy_from_nowhere(harvester):
    led = _resonant_run(harvester).energy
    # everything stored + lost is accounted for by input work (+ initial store)
    assert np.all(led.stored_j + led.dissipated_j
                  <= led.stored_j[0] + led.input_work_j + 1e-4 * led.input_work_j.max())
    assert led.efficiency == 0.0  # no transducer attached yet


def test_steady_state_power_matches_closed_form(harvester):
    a0 = 0.5
    res = _resonant_run(harvester, a0)
    f = harvester.natural_frequency_hz
    w = 2 * np.pi * f
    z = a0 * abs(harvester.receptance(f)) * harvester.mass_kg   # relative amplitude
    p_expected = 0.5 * harvester.damping_n_s_m * (w * z) ** 2
    t_end = res.energy.t[-1]
    p_sim = res.energy.average_power_w("dissipated", start_s=t_end - 50 / f)
    assert p_sim == pytest.approx(p_expected, rel=5e-3)
    # in steady state, input power equals dissipated power
    p_in = res.energy.average_power_w("input", start_s=t_end - 50 / f)
    assert p_in == pytest.approx(p_sim, rel=5e-3)


def test_free_decay_dissipates_initial_energy():
    m = MassSpringDamper.from_frequency(1.0, 10.0, 5.0)
    res = run_mass_spring_damper(m, 5.0, 5_000.0, force_n=0.0, initial_position_m=0.01)
    led = res.energy
    assert led.input_work_j[-1] == 0.0
    assert led.dissipated_j[-1] == pytest.approx(led.stored_j[0] - led.stored_j[-1], rel=1e-4)
    led.check(1e-4)


def test_check_catches_a_broken_ledger(harvester):
    led = _resonant_run(harvester).energy
    broken = replace(led, delivered_j=led.delivered_j + 0.1 * led.input_work_j.max())
    with pytest.raises(EnergyBalanceError):
        broken.check(1e-4)


def test_pipeline_guards():
    m = MassSpringDamper.from_frequency(0.01, 950.0, 50.0)
    with pytest.raises(ValueError):
        run_mass_spring_damper(m, 0.1, 5_000.0, base_accel_m_s2=sources.sine(0.5, 950.0))
    with pytest.raises(ValueError):
        run_mass_spring_damper(m, 0.1, 100_000.0)
    with pytest.raises(ValueError):
        run_mass_spring_damper(m, 0.1, 100_000.0, force_n=1.0, base_accel_m_s2=1.0)
