import pytest

from raecn.scenarios import (
    PRESETS,
    Scenario,
    evaluate,
    matched_load_ohm,
    phasor_applies,
    sweep,
    tuned,
    warnings,
)

PIEZO = {k: v for k, v in PRESETS.items() if v.transducer == "piezo"}
LINEAR = {k: v for k, v in PIEZO.items() if phasor_applies(v)}


@pytest.mark.parametrize("name", list(LINEAR))
def test_piezo_presets_time_matches_phasor_and_balances(name):
    s = LINEAR[name]
    a, b = evaluate(s, "phasor"), evaluate(s, "time")
    for k in ("p_in_vibration_w", "p_delivered_w", "p_mech_loss_w", "displacement_peak_m"):
        assert b[k] == pytest.approx(a[k], rel=1e-2), (name, k)
    assert b["balance_error"] < 1e-4
    assert 0 < b["efficiency"] < 1


def test_validated_preset_reproduces_paper_power():
    s = PRESETS["Piezo: validated bimorph (Erturk & Inman 2009)"]
    peak_power_per_g2 = 2 * evaluate(s)["p_delivered_w"]      # 1 g input, peak convention
    assert peak_power_per_g2 * 1e3 == pytest.approx(23.9, rel=0.03)


def test_tuning_and_matching_improve_output():
    s = Scenario(transducer="piezo", vibration_freq_hz=60.0, vibration_accel_m_s2=2.0,
                 load_resistance_ohm=1e3)
    base = evaluate(s)["p_delivered_w"]
    t = tuned(s)
    assert t.natural_frequency_hz == pytest.approx(60.0, rel=1e-6)
    m = Scenario(**{**t.__dict__, "load_resistance_ohm": matched_load_ohm(t)})
    assert evaluate(t)["p_delivered_w"] > base
    assert evaluate(m)["p_delivered_w"] >= evaluate(t)["p_delivered_w"]


def test_tuning_falls_back_to_length_when_tip_mass_cannot():
    s = Scenario(transducer="piezo", vibration_freq_hz=2000.0)
    t = tuned(s)
    assert t.tip_mass_g == 0.0 and t.natural_frequency_hz == pytest.approx(2000.0, rel=1e-6)


def test_piezo_sweep_over_geometry_and_material():
    df = sweep(PRESETS["Piezo: validated bimorph (Erturk & Inman 2009)"],
               piezo_material=["PZT-5A", "PZT-5H", "PVDF film"], load_resistance_ohm=[1e4, 1e5])
    assert len(df) == 6
    by = df.groupby("piezo_material").p_delivered_w.max()
    assert by["PVDF film"] < by["PZT-5A"]


def test_warnings():
    hot = PRESETS["Piezo: PVDF strip (60 Hz)"]
    assert any("operating" in w for w in warnings(Scenario(**{**hot.__dict__,
                                                               "temperature_c": 90.0})))
    assert any("Curie" in w for w in warnings(Scenario(transducer="piezo",
                                                       piezo_material="PZT-5H",
                                                       temperature_c=130.0)))
    assert any("approximate" in w for w in warnings(Scenario(transducer="piezo",
                                                             piezo_material="MFC P2 (approx.)")))
    assert warnings(Scenario()) == []
    with pytest.raises(ValueError):
        evaluate(Scenario(transducer="magic"))
