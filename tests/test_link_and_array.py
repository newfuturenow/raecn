import numpy as np
import pytest

from raecn.models.array import HarvesterArray, half_power_bandwidth_hz
from raecn.models.coil_link import ResonantLink
from raecn.models.electromagnetic import ElectromagneticHarvester
from raecn.models.mechanical import MassSpringDamper
from raecn.signals import sources


def link(k=0.1, load=None):
    lk = ResonantLink.tuned(100e3, 50e-6, 50e-6, 60.0, 60.0, k, 1.0)
    return lk.with_load(load if load is not None else lk.optimal_load_ohm)


def test_link_efficiency_matches_closed_form_maximum():
    lk = link()
    r = lk.steady_state(100e3, 5.0)
    assert r["efficiency"] == pytest.approx(lk.eta_max, rel=1e-9)
    for f in (0.8, 1.25):          # any other load does worse
        assert lk.with_load(f * lk.optimal_load_ohm).steady_state(100e3)["efficiency"] < lk.eta_max
    assert r["p_in_w"] == pytest.approx(r["p_load_w"] + r["p_loss_tx_w"] + r["p_loss_rx_w"],
                                        rel=1e-12)


def test_link_time_domain_matches_phasor_and_balances():
    lk = link(k=0.05)
    res = lk.simulate(1.5e-3, sources.sine(5.0, 100e3), n_out=30000)
    led = res["ledger"]
    led.check(1e-5)
    t_end = led.t[-1]
    p = led.channel_power_w(led.delivered_j, t_end - 50 / 100e3)
    assert p == pytest.approx(lk.steady_state(100e3, 5.0)["p_load_w"], rel=1e-2)
    assert led.delivered_j[-1] < led.input_work_j[-1]


def test_frequency_splitting_above_critical_coupling():
    def peaks(lk):
        f = np.linspace(70e3, 140e3, 3001)
        p = np.array([lk.steady_state(x)["p_load_w"] for x in f])
        return int(np.sum((p[1:-1] > p[:-2]) & (p[1:-1] > p[2:])))
    weak, strong = link(k=0.01, load=1.0), link(k=0.3, load=1.0)
    assert weak.coupling_k < weak.critical_coupling < strong.coupling_k
    assert peaks(weak) == 1 and peaks(strong) == 2


def test_array_of_one_matches_single_harvester():
    arr = HarvesterArray.spread(1, 950.0, 0.0, 0.01, 50.0, 10.0, 50.0, 50.0)
    single = ElectromagneticHarvester(MassSpringDamper.from_frequency(0.01, 950.0, 50.0),
                                      10.0, 50.0, 0.0, 50.0)
    for f in (900.0, 950.0, 1000.0):
        a = arr.steady_state(f, 0.5)
        s = single.steady_state(f, -0.01 * 0.5)
        assert a["p_delivered_w"] == pytest.approx(s["p_delivered_w"], rel=1e-10)


def test_uncoupled_array_is_sum_of_parts_and_coupled_array_balances():
    arr = HarvesterArray.spread(4, 950.0, 0.1, 0.01, 50.0, 5.0, 50.0, 50.0)
    total = arr.steady_state(950.0, 0.5)["p_delivered_w"]
    parts = 0.0
    for i in range(4):
        one = HarvesterArray((arr.masses_kg[i],), (arr.stiffness_n_m[i],),
                             (arr.damping_n_s_m[i],), 0.0, (5.0,), (50.0,), (50.0,))
        parts += one.steady_state(950.0, 0.5)["p_delivered_w"]
    assert total == pytest.approx(parts, rel=1e-10)
    coupled = HarvesterArray.spread(3, 950.0, 0.1, 0.01, 50.0, 5.0, 50.0, 50.0,
                                    coupling_frac=0.05)
    res = coupled.simulate(0.25, sources.sine(0.5, 950.0), n_out=20000)
    res["ledger"].check(1e-5)
    t_end = res["t"][-1]
    p = res["ledger"].channel_power_w(res["ledger"].delivered_j, t_end - 40 / 950)
    assert p == pytest.approx(coupled.steady_state(950.0, 0.5)["p_delivered_w"], rel=2e-2)


def test_spread_array_widens_bandwidth_for_same_total_mass():
    f = np.linspace(800, 1100, 3001)
    single = HarvesterArray.spread(1, 950.0, 0.0, 0.01, 50.0, 5.0, 50.0, 50.0)
    wide = HarvesterArray.spread(5, 950.0, 0.08, 0.01, 50.0, 5.0, 50.0, 50.0)
    bw1 = half_power_bandwidth_hz(f, [single.steady_state(x, 0.5)["p_delivered_w"] for x in f])
    bw5 = half_power_bandwidth_hz(f, [wide.steady_state(x, 0.5)["p_delivered_w"] for x in f])
    assert bw5 > 2 * bw1
