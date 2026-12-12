"""Electromagnetic stage: checked against the exact phasor solution and the energy balance."""
import pytest

from raecn.models.electromagnetic import ElectromagneticHarvester
from raecn.models.mechanical import MassSpringDamper
from raecn.pipeline import run_electromagnetic
from raecn.signals import sources


def make(bl=5.0, rl=50.0, ind=1e-3):
    mech = MassSpringDamper.from_frequency(0.010, 950.0, 50.0)
    return ElectromagneticHarvester(mech, bl, 50.0, ind, rl)


def steady_window(res, f, cycles=50):
    return res.energy.t[-1] - cycles / f


def _run(h, f, a0=0.5, vd=0.0, cycles_settle=None):
    tau = 2 * h.mass_kg / (h.mechanics.damping_n_s_m + h.electrical_damping_n_s_m)
    dur = 12 * tau + 60 / f
    return run_electromagnetic(
        h, dur, 100 * f, base_accel_m_s2=sources.sine(a0, f),
        drive_voltage_v=sources.sine(vd, f) if vd else None)


@pytest.mark.parametrize("ind", [1e-3, 0.0])
def test_delivered_power_matches_phasor(ind):
    h = make(ind=ind)
    f = 950.0
    res = _run(h, f)
    ss = h.steady_state(f, force_amplitude_n=-h.mass_kg * 0.5)
    t0 = steady_window(res, f)
    led = res.energy
    assert led.average_power_w("delivered", t0) == pytest.approx(ss["p_delivered_w"], rel=5e-3)
    assert led.channel_power_w(led.loss_breakdown["coil"], t0) == pytest.approx(
        ss["p_coil_loss_w"], rel=5e-3)
    assert led.channel_power_w(led.loss_breakdown["mechanical"], t0) == pytest.approx(
        ss["p_mech_loss_w"], rel=5e-3)
    led.check(1e-4)


def test_balance_with_em_drive_and_vibration():
    h = make()
    res = _run(h, 950.0, a0=0.5, vd=0.05)
    led = res.energy
    led.check(1e-4)
    ss = h.steady_state(950.0, -h.mass_kg * 0.5, 0.05)
    t0 = steady_window(res, 950.0)
    p_drive = led.channel_power_w(led.input_breakdown["em_drive"], t0)
    assert p_drive == pytest.approx(ss["p_in_drive_w"], rel=1e-2, abs=1e-9)


def test_output_never_exceeds_input():
    for bl in (0.5, 5.0, 20.0):
        for rl in (5.0, 50.0, 500.0):
            led = _run(make(bl=bl, rl=rl), 950.0).energy
            assert led.delivered_j[-1] <= led.input_work_j[-1]
            assert 0.0 <= led.efficiency < 1.0


def test_zero_coupling_delivers_nothing():
    led = _run(make(bl=0.0), 950.0).energy
    assert led.delivered_j[-1] == 0.0


def test_optimal_load_is_a_maximum():
    h = make(bl=5.0, ind=0.0)
    r_opt = h.optimal_load_ohm
    f = 950.0
    def p(rl):
        hh = ElectromagneticHarvester(h.mechanics, 5.0, 50.0, 0.0, rl)
        return hh.steady_state(f, -h.mass_kg * 0.5)["p_delivered_w"]
    assert p(r_opt) > p(0.8 * r_opt) and p(r_opt) > p(1.25 * r_opt)


def test_mistuned_harvester_collects_less():
    h = make()
    on = h.steady_state(950.0, -h.mass_kg * 0.5)["p_delivered_w"]
    off = h.steady_state(800.0, -h.mass_kg * 0.5)["p_delivered_w"]
    assert off < 0.05 * on


def test_validation():
    mech = MassSpringDamper(1.0, 1.0, 1.0)
    with pytest.raises(ValueError):
        ElectromagneticHarvester(mech, 1.0, 0.0, 0.0, 0.0)
    with pytest.raises(ValueError):
        ElectromagneticHarvester(mech, -1.0, 1.0, 0.0, 1.0)
