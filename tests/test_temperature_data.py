"""Reported temperature data: each number traces back to its source."""
from dataclasses import replace

import numpy as np
import pytest

from raecn.materials import PIEZO_MATERIALS, SUBSTRATES
from raecn.scenarios import PRESETS, Scenario, evaluate, temperature_notes, warnings

BIMORPH = PRESETS["Piezo: validated bimorph (Erturk & Inman 2009)"]
P5A, P5H = PIEZO_MATERIALS["PZT-5A"], PIEZO_MATERIALS["PZT-5H"]


def test_25c_is_unchanged():
    for m in PIEZO_MATERIALS.values():
        assert m.at_temperature(25.0) is m
    off = replace(BIMORPH, use_temperature_data=False)
    assert evaluate(BIMORPH)["p_delivered_w"] == evaluate(off)["p_delivered_w"]


def test_pzt5a_follows_han_2026_table():
    """Han et al., Sensors 26 (2026) 5947, Table 1, at the tabulated 60 and 120 C points."""
    d25 = np.interp(25, [20, 40], [-169.9, -189.5])
    e25 = np.interp(25, [20, 40], [1723.7, 1832.6])
    s25 = np.interp(25, [20, 40], [15.4833, 15.5414])
    for t, d, e, s in ((60, -206.7, 1951.2, 15.5766), (120, -244.1, 2364.3, 15.5442)):
        m = P5A.at_temperature(t)
        assert m.d31_c_per_n / P5A.d31_c_per_n == pytest.approx(d / d25, rel=1e-12)
        assert m.eps33_t_rel / P5A.eps33_t_rel == pytest.approx(e / e25, rel=1e-12)
        assert m.youngs_modulus_pa / P5A.youngs_modulus_pa == pytest.approx(s25 / s, rel=1e-12)


def test_pzt5h_follows_wang_1998_fits():
    """Wang, Fotinich & Carman (1998): d31 = -366.1869 - 1.3979 T; eps33 quartic."""
    def eps(t):
        return (3227.49 + 18.11 * t - 0.1086035 * t**2 - 0.78142667e-3 * t**3
                + 0.1241328e-4 * t**4)
    for t in (-60, -40, 0, 24.0, 26.0, 50, 75):     # grid points and in between
        m = P5H.at_temperature(t)
        tol = 1e-12 if t % 10 == 0 else 2e-3
        assert m.d31_c_per_n / P5H.d31_c_per_n == pytest.approx(
            (-366.1869 - 1.3979 * t) / (-366.1869 - 1.3979 * 25), rel=tol)
        assert m.eps33_t_rel / P5H.eps33_t_rel == pytest.approx(eps(t) / eps(25), rel=tol)
        assert m.youngs_modulus_pa == P5H.youngs_modulus_pa
    # independent cross-checks named in the source string
    assert P5H.at_temperature(-40).eps33_t_rel / P5H.eps33_t_rel == pytest.approx(0.72, abs=0.06)


def test_pzt5a_room_temperature_values_are_consistent_with_datasheet():
    assert P5A.eps33_t_rel == pytest.approx(1800, rel=0.03)   # PSI-5A4E KT3


def test_substrate_coefficients():
    for name, tc in (("Brass", -4.8e-4), ("Aluminium", -5.3e-4), ("Steel", -2.3e-4)):
        sub = SUBSTRATES[name]
        assert sub.at_temperature(75.0).youngs_modulus_pa == pytest.approx(
            sub.youngs_modulus_pa * (1 + 50 * tc), rel=1e-12)


def test_edges_are_held_and_flagged():
    hot = replace(BIMORPH, temperature_c=260)
    assert P5A.at_temperature(260).d31_c_per_n == P5A.at_temperature(200).d31_c_per_n
    assert "outside the reported data" in temperature_notes(hot)[0]
    assert any("Curie" in w for w in warnings(hot))
    mfc = replace(BIMORPH, piezo_material="MFC P2 (approx.)", temperature_c=-40)
    assert any("minimum operating temperature" in w for w in warnings(mfc))
    pvdf = replace(PRESETS["Piezo: PVDF strip (60 Hz)"], temperature_c=60)
    assert "Faust & Lakes" in temperature_notes(pvdf)[0]
    em = temperature_notes(Scenario(temperature_c=60))
    assert len(em) == 1 and "copper" in em[0]
    assert len(temperature_notes(Scenario(temperature_c=95))) == 2     # above N-grade rating


def test_em_coil_and_magnet_follow_sourced_coefficients():
    """Copper 0.393 %/C referenced to 20 C (IACS); N-grade NdFeB Br -0.12 %/C."""
    from raecn.materials import em_temperature_factors
    f_bl, f_r = em_temperature_factors(75.0)
    assert f_bl == pytest.approx(1 - 0.0012 * 50, rel=1e-12)
    assert f_r == pytest.approx((1 + 0.00393 * 55) / (1 + 0.00393 * 5), rel=1e-12)
    s = Scenario(temperature_c=75.0)
    h, h0 = s.harvester(), replace(s, use_temperature_data=False).harvester()
    assert h.coupling_bl_n_per_a == pytest.approx(h0.coupling_bl_n_per_a * f_bl, rel=1e-12)
    assert h.coil_resistance_ohm == pytest.approx(h0.coil_resistance_ohm * f_r, rel=1e-12)
    assert evaluate(s)["p_delivered_w"] < evaluate(replace(s, use_temperature_data=False))[
        "p_delivered_w"]


def test_temperature_moves_resonance_and_output_in_the_reported_direction():
    """Softer PZT and brass when warm -> lower resonance; d31 rises -> stronger coupling."""
    cold, warm = (replace(BIMORPH, temperature_c=t) for t in (5.0, 90.0))
    assert warm.natural_frequency_hz < BIMORPH.natural_frequency_hz < cold.natural_frequency_hz
    k2 = [replace(BIMORPH, temperature_c=t).piezo_harvester().coupling_k2
          for t in (5.0, 25.0, 90.0)]
    assert k2[0] < k2[1] < k2[2]
