"""Piezo model vs the published experiment of Erturk & Inman (2009).

Reference: A. Erturk & D. J. Inman, "An experimentally validated bimorph cantilever
model for piezoelectric energy harvesting from base excitations",
Smart Mater. Struct. 18 (2009) 025009. Device: PZT-5A/brass/PZT-5A series bimorph,
L 50.8 mm, b 31.8 mm, h_p 0.26 mm (each), h_s 0.14 mm, tip mass 12 g, zeta 0.027.
Results are per unit base acceleration in g; their power is the PEAK value |V|^2/R.

Measured                          -> what this test requires
  short-circuit resonance 45.6 Hz -> within 0.5 %
  open-circuit resonance 48.4 Hz  -> within 0.5 %
  1.57 V/g at 1 kOhm, 45.6 Hz     -> within 3 %
  84 V/g at 470 kOhm, 48.4 Hz     -> model over-predicts (~94 V/g); kept as a known
                                     gap and bounded at +15 % so a regression is caught
Reported (their model, consistent with experiment):
  optimal load ~35 kOhm @45.6 Hz, ~186 kOhm @48.4 Hz -> within 3 %
  max power ~23.9 mW/g^2 (peak)                        -> within 3 %
"""
import numpy as np
import pytest

from raecn.materials import PIEZO_MATERIALS, SUBSTRATES
from raecn.models.piezo import PiezoCantilever

G = 9.81


@pytest.fixture(scope="module")
def beam():
    return PiezoCantilever(PIEZO_MATERIALS["PZT-5A"], SUBSTRATES["Brass"], 50.8e-3, 31.8e-3,
                           0.26e-3, 0.14e-3, 0.012, "bimorph_series", 0.027)


def v_per_g(h, f, r):
    return abs(h.with_load(r).steady_state(f, G)["voltage_v"])


def test_resonances_match_experiment(beam):
    h = beam.harvester(1e3)
    assert h.natural_frequency_hz == pytest.approx(45.6, rel=5e-3)
    assert h.open_circuit_frequency_hz == pytest.approx(48.4, rel=5e-3)


def test_voltage_near_short_circuit_matches_experiment(beam):
    assert v_per_g(beam.harvester(1e3), 45.6, 1e3) == pytest.approx(1.57, rel=0.03)


def test_known_open_circuit_overprediction_is_bounded(beam):
    v = v_per_g(beam.harvester(1e3), 48.4, 470e3)
    assert 84.0 <= v <= 84.0 * 1.15


def test_optimal_loads_and_peak_power(beam):
    h = beam.harvester(1e3)
    for f, r_ref in ((45.6, 35e3), (48.4, 186e3)):
        r = h.optimal_load_ohm(f)
        assert r == pytest.approx(r_ref, rel=0.03)
        p_peak = 2.0 * h.with_load(r).steady_state(f, G)["p_delivered_w"]
        assert p_peak * 1e3 == pytest.approx(23.9, rel=0.03)


def test_layouts_and_tuning(beam):
    from dataclasses import replace
    hs = beam.harvester(1e4)
    hp = replace(beam, layout="bimorph_parallel").harvester(1e4)
    # parallel: 2x coupling, 4x capacitance -> same coupling k^2 and frequencies
    assert hp.theta == pytest.approx(2 * hs.theta) and hp.capacitance_f == pytest.approx(
        4 * hs.capacitance_f)
    assert hp.coupling_k2 == pytest.approx(hs.coupling_k2, rel=1e-12)
    uni = replace(beam, layout="unimorph")
    assert 0 < uni.harvester(1e4).coupling_k2 < hs.coupling_k2 * 1.5
    mt = beam.tip_mass_for(60.0)
    assert replace(beam, tip_mass_kg=mt).natural_frequency_hz == pytest.approx(60.0, rel=1e-9)
    ln = replace(beam, tip_mass_kg=0.0).length_for(950.0)
    assert replace(beam, tip_mass_kg=0.0, length_m=ln).natural_frequency_hz == pytest.approx(950.0)
    with pytest.raises(ValueError):
        replace(beam, tip_mass_kg=0.0).tip_mass_for(1e5)


def test_no_tip_mass_matches_clamped_free_beam(beam):
    from dataclasses import replace
    b0 = replace(beam, tip_mass_kg=0.0)
    sec = b0.section
    expect = 1.875104**2 / b0.length_m**2 * np.sqrt(sec["EI"] / sec["m"]) / (2 * np.pi)
    assert b0.natural_frequency_hz == pytest.approx(expect, rel=1e-6)


# ---------------------------------------------------------------- second experiment
def test_pzt5h_bimorph_without_tip_mass_matches_experiment():
    """Erturk & Inman, Piezoelectric Energy Harvesting (Wiley 2011): PZT-5H bimorph, no tip
    mass, series. Measured: 502.5 Hz short circuit, 524.7 Hz open circuit; peak voltage
    0.15 V/g at 470 ohm and 11.0 V/g at 1 Mohm (values as tabulated in AIP Adv. 9 (2019)
    095067, Table VI). Book model: 502.6 / 525.7 Hz, 0.149 / 11.14 V."""
    from dataclasses import replace as _r

    from raecn.scenarios import PRESETS as _P
    from raecn.scenarios import evaluate
    s = _P["Piezo: validated 5H bimorph, no tip mass (502 Hz)"]
    c = s.cantilever()
    assert c.natural_frequency_hz == pytest.approx(502.5, rel=1e-3)
    assert c.harvester(1e6).open_circuit_frequency_hz == pytest.approx(524.7, rel=3e-3)
    for r_load, v_meas in ((470.0, 0.15), (1e6, 11.0)):
        h = c.harvester(r_load)
        fr = np.linspace(495.0, 535.0, 8001)
        v = max(abs(h.steady_state(f, 9.81)["voltage_v"]) for f in fr)
        assert v == pytest.approx(v_meas, rel=0.02), r_load
    assert evaluate(_r(s, use_temperature_data=False))["p_delivered_w"] == pytest.approx(
        evaluate(s)["p_delivered_w"], rel=1e-12)       # 25 C: data has no effect


def test_higher_modes():
    """Clamped-free roots; one mode = single-mode model; ledger closes with many modes."""
    from dataclasses import replace as _r

    from raecn.scenarios import PRESETS as _P
    from raecn.scenarios import evaluate
    b = _P["Piezo: validated bimorph (Erturk & Inman 2009)"]
    bare = _r(b.cantilever(), tip_mass_kg=0.0)
    lams = [d["lambda"] for d in bare.modes(4)]
    assert lams == pytest.approx([1.875104, 4.694091, 7.854757, 10.995541], rel=1e-6)
    one, single = b.cantilever().multimode(35e3, 1), b.piezo_harvester()
    for f in (20.0, 45.6, 300.0):
        assert abs(one.steady_state(f, 9.81)["voltage_v"]) == pytest.approx(
            abs(single.steady_state(f, 9.81)["voltage_v"]), rel=1e-12)
    for f in (45.6, 540.0, 1700.0, 3000.0):
        r = evaluate(_r(b, piezo_modes=4, vibration_freq_hz=f))
        assert r["balance_error"] < 1e-12
    # near mode 1 the extra modes change little; at mode 2 they dominate
    p1 = evaluate(b)["p_delivered_w"]
    assert evaluate(_r(b, piezo_modes=3))["p_delivered_w"] == pytest.approx(p1, rel=0.01)
    at2 = _r(b, vibration_freq_hz=540.0)
    assert evaluate(_r(at2, piezo_modes=2))["p_delivered_w"] > 100 * evaluate(at2)[
        "p_delivered_w"]
    # root strain: the multi-mode sum equals the single-mode conversion with one mode
    assert evaluate(_r(b, piezo_modes=2))["piezo_strain_peak_ue"] == pytest.approx(
        evaluate(b)["piezo_strain_peak_ue"], rel=0.02)
