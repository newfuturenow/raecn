"""Power manager (regulator with on/off thresholds) and the piezo root-strain check."""
from dataclasses import replace

import numpy as np
import pytest

from raecn.materials import PIEZO_MATERIALS, SUBSTRATES
from raecn.models.piezo import PiezoCantilever
from raecn.scenarios import PRESETS, evaluate, simulate, strain_check

BIMORPH = PRESETS["Piezo: validated bimorph (Erturk & Inman 2009)"]
PM = replace(BIMORPH, output_circuit="rectifier", pm_enabled=True, pm_load_power_uw=2000.0,
             vibration_accel_m_s2=2.0, storage_capacitance_uf=100.0, sim_duration_s=4.0)


def test_cold_start_time_equals_plain_charging_time():
    """Before its first switch-on the regulator only draws its quiescent current, so with
    Iq = 0 the first power-up must happen exactly when plain charging reaches pm_on_v."""
    s = replace(PM, pm_quiescent_ua=0.0)
    _, m = simulate(s)
    _, c = simulate(replace(s, pm_enabled=False, charging_only=True, charge_target_v=s.pm_on_v))
    assert m["device_first_on_s"] == pytest.approx(c["charge_time_s"], rel=2e-3)


def test_regulator_cycles_between_thresholds_and_ledger_closes():
    res, m = simulate(PM)
    vs, on = res.bus["storage.voltage"].values, res.bus["device.on"].values
    t = res.bus["storage.voltage"].t
    assert m["device_turn_ons"] >= 2 and 0 < m["device_on_fraction"] < 1
    edges = np.nonzero(np.diff(on))[0]
    for k in edges:                      # switch-on near pm_on_v, switch-off near pm_off_v
        v_edge = np.interp(t[k] + 0.5 * (t[k + 1] - t[k]), t, vs)
        target = PM.pm_on_v if on[k + 1] > on[k] else PM.pm_off_v
        assert v_edge == pytest.approx(target, abs=0.05)
    # device energy is exactly P x time-on
    assert m["device_energy_j"] == pytest.approx(PM.pm_load_power_uw * 1e-6
                                                 * m["device_on_fraction"] * 4.0, rel=1e-3)
    assert m["balance_error"] < 1e-5
    assert m["p_converter_loss_w"] > 0


def test_power_manager_validation():
    with pytest.raises(ValueError):
        simulate(replace(PM, pm_off_v=4.0))


def test_root_strain_limits_match_beam_theory():
    """Huge tip mass -> static tip-load shape: strain = 3 c z / L^2.
    No tip mass -> first clamped-free mode: strain = lambda1^2 c z / L^2 (phi(L) = 2)."""
    base = PiezoCantilever(PIEZO_MATERIALS["PZT-5A"], SUBSTRATES["Brass"], 50.8e-3, 31.8e-3,
                           0.26e-3, 0.14e-3, 0.012)
    c, L = base.section["c_outer"], base.length_m
    heavy = replace(base, tip_mass_kg=10.0)
    assert heavy.root_strain_per_tip == pytest.approx(3 * c / L**2, rel=2e-3)
    bare = replace(base, tip_mass_kg=0.0)
    assert bare.root_strain_per_tip == pytest.approx(1.875104**2 * c / L**2, rel=1e-5)


def test_strain_check_messages():
    r = evaluate(BIMORPH)                                  # 1 g: ~530 microstrain
    assert 450 < r["piezo_strain_peak_ue"] < 620
    assert "approaching" in strain_check(BIMORPH, r)[0]
    hard = replace(BIMORPH, vibration_accel_m_s2=15.0)
    assert "at or above" in strain_check(hard, evaluate(hard))[0]
    assert strain_check(replace(BIMORPH, vibration_accel_m_s2=2.0),
                        evaluate(replace(BIMORPH, vibration_accel_m_s2=2.0))) == []
    pvdf = PRESETS["Piezo: PVDF strip (60 Hz)"]
    assert strain_check(pvdf, evaluate(pvdf)) == []        # no sourced limit for PVDF
    assert strain_check(PRESETS["Crypto mining farm"], {}) == []


def test_stroke_check_and_versioned_json():
    from dataclasses import replace as _r

    from raecn import __version__
    from raecn.scenarios import Scenario, evaluate, from_json, stroke_check, to_json
    s = Scenario()
    d_mm = evaluate(s)["displacement_peak_m"] * 1e3
    assert stroke_check(s, evaluate(s)) == []                       # unchecked by default
    tight = _r(s, max_stroke_mm=0.5 * d_mm)
    assert "end stops" in stroke_check(tight, evaluate(tight))[0]
    near = _r(s, max_stroke_mm=1.1 * d_mm)
    assert "close to" in stroke_check(near, evaluate(near))[0]
    assert _r(s, max_stroke_mm=2 * d_mm) and stroke_check(_r(s, max_stroke_mm=2 * d_mm),
                                                          evaluate(s)) == []
    j = to_json(s)
    assert f'"raecn_version": "{__version__}"' in j and from_json(j) == s


def test_lifetime_note_uses_published_endurance_only():
    from dataclasses import replace as _r

    from raecn.scenarios import PRESETS, Scenario, evaluate, lifetime_note
    b = PRESETS["Piezo: validated bimorph (Erturk & Inman 2009)"]
    ok = lifetime_note(b, evaluate(b))
    assert "inside the published endurance tests" in ok
    days = 20e6 / (b.vibration_freq_hz * 86400)
    assert f"{days:.3g} days" in ok                      # 20 M cycles at 45.6 Hz = 5.08 days
    hard = _r(b, vibration_accel_m_s2=20.0)
    assert "beyond the published clean tests" in lifetime_note(hard, evaluate(hard))
    assert lifetime_note(Scenario(), evaluate(Scenario())) is None             # magnet & coil
    pv = PRESETS["Piezo: PVDF strip (60 Hz)"]
    assert lifetime_note(pv, evaluate(pv)) is None                             # no PZT data
