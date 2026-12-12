"""Real products (Mide/Piezo.com PPA datasheet): structure predicted, power calibrated.

What is predicted (not fitted): capacitance, and the resonance with a 9.3 g tip mass from a
length fitted only to the bare resonance. What is fitted: two damping numbers per tip-mass
configuration (viscous zeta + air drag c2). The test pins how well the fitted model then
reproduces every measured row, and that drag explains the rows far better than constant
damping (the datasheet power grows more slowly than g^2)."""
from dataclasses import replace

import numpy as np
import pytest
from scipy.optimize import minimize_scalar

from raecn.library import HARVESTER_PARTS, apply_harvester_part
from raecn.scenarios import PRESETS, evaluate

BASE = PRESETS["Piezo: validated bimorph (Erturk & Inman 2009)"]
K38 = 8 / (3 * np.pi)
ROWS = {  # datasheet: (g, Hz, RMS mW, load kohm)
    "Mide PPA-1011, light tip mass (60 Hz)": [(0.5, 60, 1.1, 15.8), (1, 60, 3.2, 19.5),
                                              (2, 60, 9.6, 17.3)],
    "Mide PPA-1011, heavy tip mass (21 Hz)": [(0.25, 20.8, 2.5, 76.6), (0.5, 21, 5.4, 41.2),
                                              (1, 21, 16.0, 33.7)],
    "Mide PPA-2011, heavy tip mass (24 Hz)": [(0.25, 24, 4.1, 24.0), (0.5, 24, 11.5, 39.4),
                                              (1, 23.8, 31.0, 30.9)],
}
TOL = {"Mide PPA-1011, light tip mass (60 Hz)": 0.15,
       "Mide PPA-1011, heavy tip mass (21 Hz)": 0.20, "Mide PPA-2011, heavy tip mass (24 Hz)": 0.25}


def peak_power(s, drag=None):
    """Equivalent-linear drag (exact energy per cycle), peak over frequency, as measured."""
    c2 = s.air_drag_ns2_m2 if drag is None else drag
    h0 = s.piezo_harvester()
    z1 = h0.damping_ratio

    def p_at(f):
        z = z1
        for _ in range(400):
            st = replace(h0, damping_ratio=z).steady_state(f, s.vibration_accel_m_s2)
            zn = z1 + K38 * c2 * h0.tip_factor**2 * 2 * np.pi * f * st["displacement_m"] / (
                2 * h0.omega_n)
            if abs(zn - z) <= 1e-12 * max(z, 1e-9):
                break
            z = 0.5 * (z + zn)
        return st["p_delivered_w"]
    f0 = h0.natural_frequency_hz
    r = minimize_scalar(lambda f: -p_at(f), bounds=(0.9 * f0, 1.15 * f0), method="bounded",
                        options={"xatol": 1e-5 * f0})
    return -r.fun


def test_structure_is_predicted_from_the_datasheet():
    one = apply_harvester_part(BASE, "Mide PPA-1011, light tip mass (60 Hz)")
    assert one.piezo_harvester().capacitance_f == pytest.approx(100e-9, rel=0.03)
    two = apply_harvester_part(BASE, "Mide PPA-2011, heavy tip mass (24 Hz)")
    assert two.piezo_harvester().capacitance_f == pytest.approx(190e-9, rel=0.04)
    # bare 133.7 Hz (fitted) -> 9.3 g tip predicted 32.9 Hz vs 32.1 Hz measured (middle clamp)
    assert replace(one, tip_mass_g=0.0).natural_frequency_hz == pytest.approx(133.7, rel=0.01)
    assert replace(one, tip_mass_g=9.3).natural_frequency_hz == pytest.approx(32.1, rel=0.03)
    for name, part in HARVESTER_PARTS.items():
        s = apply_harvester_part(BASE, name)
        assert s.natural_frequency_hz == pytest.approx(part.tuned_hz, rel=0.01), name


@pytest.mark.parametrize("name", list(ROWS))
def test_calibrated_parts_reproduce_the_datasheet(name):
    s0 = apply_harvester_part(BASE, name)
    for g, _f, p_mw, r_k in ROWS[name]:
        s = replace(s0, vibration_accel_m_s2=g * 9.81, load_resistance_ohm=r_k * 1e3)
        assert peak_power(s) * 1e3 == pytest.approx(p_mw, rel=TOL[name]), (name, g)


def test_drag_explains_the_rows_better_than_constant_damping():
    """Best single zeta (no drag) vs the calibrated drag model, PPA-1011 light tip."""
    name = "Mide PPA-1011, light tip mass (60 Hz)"
    s0 = apply_harvester_part(BASE, name)
    def worst(s_base, drag):
        return max(abs(np.log(peak_power(replace(s_base, vibration_accel_m_s2=g * 9.81,
                                                 load_resistance_ohm=r * 1e3), drag) * 1e3 / p))
                   for g, _f, p, r in ROWS[name])
    with_drag = worst(s0, None)
    best_const = min(worst(replace(s0, piezo_damping_ratio=z), 0.0)
                     for z in np.geomspace(0.003, 0.05, 25))
    assert with_drag < 0.15 and best_const > 0.25


def test_time_domain_drag_matches_the_equivalent_linear_power():
    s = apply_harvester_part(BASE, "Mide PPA-1011, light tip mass (60 Hz)")
    s = replace(s, vibration_accel_m_s2=9.81)
    h0 = s.piezo_harvester()
    r = evaluate(s)
    z1, z = h0.damping_ratio, h0.damping_ratio
    for _ in range(400):
        st = replace(h0, damping_ratio=z).steady_state(s.vibration_freq_hz, 9.81)
        z = 0.5 * (z + z1 + K38 * s.air_drag_ns2_m2 * h0.tip_factor**2 * 2 * np.pi
                   * s.vibration_freq_hz * st["displacement_m"] / (2 * h0.omega_n))
    assert r["p_delivered_w"] == pytest.approx(st["p_delivered_w"], rel=5e-3)
    assert r["balance_error"] < 1e-5
