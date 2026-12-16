"""Beeby, Torah, Tudor et al., J. Micromech. Microeng. 17 (2007) 1257: partial validation.

Published: moving mass 0.66 g; Q_m = 232 (open circuit), Q_e = 243, Q_T = 119 at 20 mg with
coil A (100 ohm coil, 200 ohm load, 52.1 Hz), as tabulated by Khan, Stoeber & Sassani (2014,
doi:10.1155/2014/742580, Table 1). Coils A/B/C: 600/1200/2300 turns, 100/400/1500 ohm.
Measured at 0.59 m/s^2 (60 mg): 44.7 / 45.8 / 45.7 uW into 200 / 500 / 4000 ohm.
Abstract: 30 % of the power supplied by the environment reaches the load.

Coupling is identified from Q_e: G^2 = (R_L + R_C) * 2 pi m f / Q_e, and scaled with turns.
What RAECN reproduces: the efficiency, and that best-load power is the same for every coil.
What it does not: the absolute power (38-51 % low at the measured loads, about 34 % low at
the best load), because the quality factors were measured at 20 mg, a third of the test level,
and the paper's decay tests give Q of 274-520.
These tests pin both, so the known gap cannot drift unnoticed."""
from dataclasses import replace

import numpy as np
import pytest

from raecn.scenarios import PRESETS, Scenario, evaluate, matched_load_ohm

M, QM, QE = 0.66e-3, 232.0, 243.0
G_A = np.sqrt((200.0 + 100.0) * 2 * np.pi * 52.1 * M / QE)
COILS = {"A": (600, 100.0, 52.1, 200.0, 44.7e-6), "B": (1200, 400.0, 51.64, 500.0, 45.8e-6),
         "C": (2300, 1500.0, 53.2, 4000.0, 45.7e-6)}
A_PEAK = 0.59 * np.sqrt(2)          # 0.59 m/s^2 read as RMS (the larger, kinder reading)


def coil(name: str) -> Scenario:
    n, rc, f, rl, _ = COILS[name]
    return Scenario(transducer="electromagnetic", mass_g=0.66, resonant_freq_hz=f,
                    quality_factor=QM, coupling_bl=G_A * n / 600, coil_resistance_ohm=rc,
                    coil_inductance_mh=0.0, load_resistance_ohm=rl, vibration_freq_hz=f,
                    vibration_accel_m_s2=A_PEAK)


def test_identified_parameters_reproduce_loaded_q():
    s = coil("A")
    c_m = M * 2 * np.pi * 52.1 / QM
    c_e = s.coupling_bl**2 / (200.0 + 100.0)
    assert M * 2 * np.pi * 52.1 / (c_m + c_e) == pytest.approx(119, rel=5e-3)


def test_efficiency_matches_the_stated_30_percent():
    for name in COILS:
        r = evaluate(coil(name))
        assert r["p_delivered_w"] / r["p_in_vibration_w"] == pytest.approx(0.30, abs=0.035)


def test_best_load_power_is_the_same_for_every_coil():
    """Measured spread 44.7-45.8 uW (+-1.3 %): coupling^2 and coil resistance both scale ~N^2."""
    p = []
    for name in COILS:
        s = coil(name)
        p.append(evaluate(replace(s, load_resistance_ohm=matched_load_ohm(s)))["p_delivered_w"])
    assert max(p) / min(p) == pytest.approx(1.0, abs=0.05)


def test_known_gap_in_absolute_power_is_pinned():
    for name, (_, _, _, _, p_meas) in COILS.items():
        ratio = evaluate(coil(name))["p_delivered_w"] / p_meas
        assert 0.45 < ratio < 0.70, (name, ratio)       # currently 0.49-0.62


def test_preset_is_coil_c():
    s = PRESETS["Magnet & coil: Beeby 2007 micro-generator (52 Hz)"]
    assert s.coupling_bl == pytest.approx(coil("C").coupling_bl, rel=1e-12)
    assert evaluate(s)["p_delivered_w"] == pytest.approx(evaluate(coil("C"))["p_delivered_w"],
                                                         rel=1e-9)
