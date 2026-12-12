"""Engine features checked against closed-form physics."""
from dataclasses import replace

import numpy as np
import pytest
from scipy.integrate import trapezoid

from raecn.engine import Circuit, Plant, simulate
from raecn.scenarios import (
    PRESETS,
    Scenario,
    evaluate,
    frequency_sweep,
    from_json,
    phasor_applies,
    power_budget,
    to_json,
    tolerance,
)
from raecn.scenarios import simulate as sim_scenario
from raecn.signals import sources

BIMORPH = PRESETS["Piezo: validated bimorph (Erturk & Inman 2009)"]


def weak_piezo():
    h = BIMORPH.piezo_harvester()
    return Plant("piezo", 1.0, 2 * h.damping_ratio * h.omega_n, h.omega_n**2, h.forcing_factor,
                 tip=h.tip_factor, theta=0.02 * h.theta, cp=h.capacitance_f)


@pytest.mark.parametrize("kind,gamma,r_dc,cs", [("rectifier", -1.0, 2e4, 1e-5),
                                                ("sshi", 0.7, 2e5, 1e-6)])
def test_rectifier_and_sshi_match_textbook_dc_voltage(kind, gamma, r_dc, cs):
    """Weakly coupled piezo = sinusoidal current source I0 with Cp in parallel.
    Ideal bridge (Vd = 0) into Cs || R:  Vs = 2 I0 R / (pi + w Cp (1 - gamma) R),
    gamma = -1 for the plain bridge (Guyomar et al. 2005; Lefeuvre et al. 2006)."""
    p = weak_piezo()
    w = 2 * np.pi * 45.6
    eta = abs(p.forcing * 9.81 / (p.stiffness - w**2 + 1j * p.damping * w))
    i0 = p.theta * w * eta
    res = simulate(p, Circuit(kind, diode_v=0.0, storage_f=cs, dc_load_ohm=r_dc,
                              inversion=max(gamma, 0.0)),
                   2.5, sources.sine(9.81, 45.6), n_out=20000, max_step=1 / (40 * 48.4))
    pred = 2 * i0 * r_dc / (np.pi + w * p.cp * (1 - gamma) * r_dc)
    assert res.v_storage[res.t > 1.5].mean() == pytest.approx(pred, rel=5e-3)
    assert res.ledger.relative_residual < 1e-5
    if kind == "sshi":
        assert res.inversions > 150


def test_sshi_beats_plain_bridge_and_losses_are_booked():
    base = replace(BIMORPH, output_circuit="rectifier", load_resistance_ohm=5e5,
                   storage_capacitance_uf=1.0, diode_drop_v=0.3, sim_duration_s=0)
    rect = evaluate(base, "time")
    sshi = evaluate(replace(base, output_circuit="sshi"), "time")
    assert sshi["p_delivered_w"] > rect["p_delivered_w"]
    assert rect["p_diode_loss_w"] > 0 and sshi["p_inversion_loss_w"] > 0
    for r in (rect, sshi):
        assert r["balance_error"] < 1e-4 and 0 < r["efficiency"] < 1


def test_charging_only_reports_charge_time_and_em_rectifier_balances():
    s = replace(BIMORPH, output_circuit="rectifier", charging_only=True,
                storage_capacitance_uf=10.0, charge_target_v=3.3, sim_duration_s=1.5)
    res, r = sim_scenario(s)
    vs = res.bus["storage.voltage"].values
    assert np.all(np.diff(vs) >= -1e-6 * vs.max())   # never discharges without a load
    assert 0 < r["charge_time_s"] < 1.5
    em = replace(PRESETS["Crypto mining farm"], output_circuit="rectifier",
                 vibration_accel_m_s2=5.0, diode_drop_v=0.05, load_resistance_ohm=2e3,
                 storage_capacitance_uf=1.0)
    r2 = evaluate(em, "time")
    assert r2["balance_error"] < 1e-4 and r2["p_delivered_w"] > 0 and r2["p_diode_loss_w"] > 0


def test_random_vibration_power_matches_band_limited_theory():
    """Flat base-acceleration PSD G over [f1, f2]: expected absorbed power is
    the integral of 2*G*P1(f) df, where P1 is the steady-state input power for a
    unit-amplitude sine (linear superposition of uncorrelated tones). For a band
    much wider than the resonance this tends to m*G/4 (Crandall & Mark)."""
    s = Scenario(vibration_shape="random", random_psd=0.01, random_f_lo_hz=500,
                 random_f_hi_hz=1400, random_duration_s=2.0, quality_factor=20,
                 coil_inductance_mh=0.0, random_seed=3)
    r = evaluate(s)
    absorbed = r["p_mech_loss_w"] + r["p_coil_loss_w"] + r["p_delivered_w"]
    f = np.linspace(500, 1400, 4001)
    p1 = [evaluate(replace(s, vibration_shape="sine", vibration_freq_hz=x,
                           vibration_accel_m_s2=1.0))["p_in_vibration_w"] for x in f]
    expected = trapezoid(2 * 0.01 * np.asarray(p1), f)
    assert absorbed == pytest.approx(expected, rel=0.06)
    assert expected == pytest.approx(0.010 * 0.01 / 4, rel=0.08)   # near the wide-band limit
    assert r["balance_error"] < 1e-4


def test_random_samples_have_requested_rms_and_are_reproducible():
    t, a = sources.random_vibration_samples(0.02, 50, 500, 1.0, seed=9)
    assert np.sqrt(np.mean(a**2)) == pytest.approx(np.sqrt(0.02 * 450), rel=2e-3)
    t2, a2 = sources.random_vibration_samples(0.02, 50, 500, 1.0, seed=9)
    assert np.array_equal(a, a2)
    r = sources.mulberry32(1)
    assert r() == pytest.approx(0.6270739405881613, abs=1e-15)   # reference JS value


def test_recording_csv_reproduces_sine_scenario():
    s = PRESETS["Crypto mining farm"]
    tt = np.arange(0, 0.3, 1 / 40000)
    rows = (f"{x:.7f},{0.5 * np.sin(2 * np.pi * 950 * x) / 9.80665:.9f}" for x in tt)
    text = "time_s,accel_g\n" + "\n".join(rows)
    t, a = sources.parse_recording_csv(text, accel_unit="g")
    rec = sources.from_samples(t, a)
    r = evaluate(replace(s, vibration_shape="recording"), recording=rec)
    ref = evaluate(replace(s, sim_duration_s=0.3), "time")
    assert r["energy_delivered_j"] == pytest.approx(ref["energy_delivered_j"], rel=2e-2)
    with pytest.raises(ValueError):
        sources.parse_recording_csv("1\n2\n3")


def _hb_roots(m, c, k, beta, a, f):
    """First-order harmonic balance for m x'' + c x' + k x (1 + beta x^2) = -m a sin(wt)."""
    w = 2 * np.pi * f
    # X^2 * [(k - m w^2 + 0.75 k beta X^2)^2 + (c w)^2] = (m a)^2  -> cubic in u = X^2
    p = k - m * w**2
    q = 0.75 * k * beta
    coeffs = [q**2, 2 * p * q, p**2 + (c * w) ** 2, -(m * a) ** 2]
    u = np.roots(coeffs)
    return sorted(np.sqrt(x.real) for x in u if abs(x.imag) < 1e-9 * abs(x) and x.real > 0)


def test_duffing_up_down_sweeps_follow_harmonic_balance_branches():
    s = Scenario(vibration_accel_m_s2=10.0, vibration_freq_hz=50.0, resonant_freq_hz=50.0,
                 quality_factor=50.0, coupling_bl=0.0, duffing_beta_per_mm2=0.05)
    assert not phasor_applies(s)
    freqs = np.arange(44.0, 77.0, 2.0)
    up = frequency_sweep(s, freqs)
    down = frequency_sweep(s, freqs[::-1]).iloc[::-1].reset_index(drop=True)
    h = s.harvester().mechanics
    beta = 0.05e6
    gaps = 0
    xu_all = up.displacement_peak_m.to_numpy()
    jump = int(np.argmax(xu_all[1:] < 0.5 * xu_all[:-1])) + 1   # upper branch lost here
    for i, f in enumerate(freqs):
        if i == jump:      # just after the jump the response is still ringing down
            continue
        roots = _hb_roots(h.mass_kg, h.damping_n_s_m, h.stiffness_n_m, beta, 10.0, f)
        xu, xd = up.displacement_peak_m[i], down.displacement_peak_m[i]
        assert min(abs(xu / r - 1) for r in roots) < 0.02, f
        assert min(abs(xd / r - 1) for r in roots) < 0.02, f
        if len(roots) == 3 and xu > 1.5 * xd:
            gaps += 1
            assert xu == pytest.approx(roots[-1], rel=0.02)
            assert xd == pytest.approx(roots[0], rel=0.02)
    assert gaps >= 3       # a genuine hysteresis band was crossed


def test_linear_frequency_sweep_matches_phasor():
    s = PRESETS["Server rack"]
    df = frequency_sweep(s, [780.0, 800.0, 820.0])
    for f, x in zip(df.frequency_hz, df.displacement_peak_m, strict=True):
        ref = evaluate(replace(s, vibration_freq_hz=f))["displacement_peak_m"]
        assert x == pytest.approx(ref, rel=1e-2)


def test_temperature_coefficients_shift_resonance():
    em = Scenario(tc_stiffness_pct_per_c=-0.04, temperature_c=75.0)
    assert em.natural_frequency_hz == pytest.approx(950 * np.sqrt(1 - 0.02), rel=1e-12)
    pz = replace(BIMORPH, tc_youngs_pct_per_c=-0.05, temperature_c=65.0)
    assert pz.natural_frequency_hz < BIMORPH.natural_frequency_hz
    with pytest.raises(ValueError):
        Scenario(tc_stiffness_pct_per_c=-5, temperature_c=100).harvester()


def test_tolerance_bands_and_budget_and_json():
    t = tolerance(BIMORPH, n=150, seed=2)
    assert t["p10_w"] < t["p50_w"] < t["p90_w"]
    assert t["frequency_p10_hz"] < BIMORPH.natural_frequency_hz < t["frequency_p90_hz"]
    with pytest.raises(ValueError):
        tolerance(BIMORPH, spreads={"nope": 0.1})
    b = power_budget(100e-6, need_avg_w=20e-6, event_energy_j=100e-6, event_interval_s=10)
    assert b["supported"] and b["margin"] == pytest.approx(100 / 30)
    assert b["fastest_event_interval_s"] == pytest.approx(100e-6 / 80e-6)
    assert not power_budget(1e-6, need_avg_w=2e-6)["supported"]
    s = replace(BIMORPH, output_circuit="sshi", duffing_beta_per_mm2=-0.01)
    assert from_json(to_json(s)) == s
    with pytest.raises(ValueError):
        from_json('{"bogus": 1}')


def test_figures_of_merit():
    r = evaluate(BIMORPH)
    assert r["power_per_g2_w"] == pytest.approx(r["p_delivered_w"] / (9.81 / 9.80665) ** 2)
    vol = 50.8 * 31.8 * (2 * 0.26 + 0.14) / 1000
    assert r["device_volume_cm3"] == pytest.approx(vol)
    assert r["npd_w_per_g2_cm3"] == pytest.approx(r["power_per_g2_w"] / vol)


@pytest.mark.parametrize("label", ["rectifier", "sshi", "power manager", "em resistor"])
def test_time_step_convergence(label):
    """Analyst check: tightening the solver tolerance 100x and halving the step must not move
    the answer. Compares storage voltage (or coil current) over the whole run."""
    from dataclasses import replace as _r

    from raecn.scenarios import PRESETS, Scenario, plant_and_circuit
    bim = PRESETS["Piezo: validated bimorph (Erturk & Inman 2009)"]
    s = {"rectifier": _r(bim, output_circuit="rectifier", charging_only=True),
         "sshi": _r(bim, output_circuit="sshi", charging_only=True),
         "power manager": _r(bim, output_circuit="rectifier", pm_enabled=True,
                             storage_capacitance_uf=10.0, pm_load_power_uw=500.0),
         "em resistor": Scenario()}[label]
    plant, circ = plant_and_circuit(s)
    f = s.vibration_freq_hz
    acc = sources.sine(s.vibration_accel_m_s2, f)
    base = simulate(plant, circ, 1.0, acc, n_out=4000, max_step=1 / (40 * f))
    fine = simulate(plant, circ, 1.0, acc, n_out=4000, max_step=1 / (80 * f), rtol=1e-10)
    for a, b in ((base.v_storage, fine.v_storage), (base.q, fine.q)):
        if a is None:
            continue
        scale = np.max(np.abs(b)) or 1.0
        assert np.max(np.abs(a - b)) / scale < 2e-3, label
    assert base.ledger.relative_residual < 1e-5
