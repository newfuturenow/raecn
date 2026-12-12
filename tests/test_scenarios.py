import numpy as np
import pytest

from raecn.scenarios import PRESETS, Scenario, evaluate, simulate, sweep


def test_phasor_and_time_agree_on_default():
    s = Scenario()
    a = evaluate(s, "phasor")
    b = evaluate(s, "time")
    for key in ("p_in_vibration_w", "p_delivered_w", "p_mech_loss_w", "p_coil_loss_w"):
        assert b[key] == pytest.approx(a[key], rel=1e-2), key
    assert b["balance_error"] < 1e-4


def test_two_frequency_superposition_agrees():
    s = Scenario(em_drive_voltage_v=0.05, em_drive_freq_hz=900.0)
    a = evaluate(s, "phasor")
    b = evaluate(s, "time")
    assert b["p_delivered_w"] == pytest.approx(a["p_delivered_w"], rel=3e-2)
    assert b["p_in_em_drive_w"] == pytest.approx(a["p_in_em_drive_w"], rel=3e-2)


def test_all_presets_run_and_balance():
    for name, s in PRESETS.items():
        _, m = simulate(s)
        assert m["balance_error"] < 1e-3, name
        assert m["efficiency"] < 1.0, name


def test_shock_needs_time_method():
    with pytest.raises(ValueError):
        evaluate(PRESETS["Pallet drop (shock)"], "phasor")


def test_sweep_finds_resonance():
    df = sweep(Scenario(), resonant_freq_hz=np.arange(850, 1051, 5))
    best = df.loc[df.p_delivered_w.idxmax(), "resonant_freq_hz"]
    assert best == pytest.approx(950, abs=5)
    assert (df.balance_error < 1e-9).all()


def test_sweep_cartesian_and_unknown_field():
    df = sweep(Scenario(), coupling_bl=[1, 5], load_resistance_ohm=[10, 50, 100])
    assert len(df) == 6
    with pytest.raises(ValueError):
        sweep(Scenario(), not_a_field=[1])
