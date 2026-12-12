import numpy as np
import pytest

from raecn.analysis import amplitude_spectrum, bode_analytic, bode_simulated
from raecn.models.mechanical import MassSpringDamper
from raecn.signals import Signal


def _tone(freqs_amps, fs=10_000.0, n=10_000):
    t = np.arange(n) / fs
    y = sum(a * np.sin(2 * np.pi * f * t) for f, a in freqs_amps)
    return Signal("probe", "m/s^2", t, y)


def test_fft_bin_centred_tone_amplitude_and_frequency():
    spec = amplitude_spectrum(_tone([(950.0, 0.5)]))
    assert spec.dominant_frequency_hz == pytest.approx(950.0)
    assert spec.amplitude.max() == pytest.approx(0.5, rel=1e-9)
    assert spec.resolution_hz == pytest.approx(1.0)


def test_fft_off_bin_amplitude_with_flattop():
    spec = amplitude_spectrum(_tone([(950.5, 0.5)]), window="flattop")
    assert spec.amplitude.max() == pytest.approx(0.5, rel=5e-3)


def test_fft_two_tones():
    spec = amplitude_spectrum(_tone([(800.0, 1.0), (950.0, 0.25)]))
    i950 = np.argmin(abs(spec.frequency_hz - 950))
    assert spec.dominant_frequency_hz == pytest.approx(800.0)
    assert spec.amplitude[i950] == pytest.approx(0.25, rel=1e-6)


def test_fft_rejects_nonuniform():
    with pytest.raises(ValueError):
        amplitude_spectrum(Signal("x", "m", [0, 0.1, 0.3, 0.4], [0, 1, 0, 1]))


@pytest.mark.parametrize("input", ["force", "base_acceleration"])
def test_bode_simulated_matches_analytic(input):
    m = MassSpringDamper.from_frequency(1.0, 10.0, 10.0)
    freqs = np.array([3.0, 8.0, 9.5, 10.0, 10.5, 12.0, 30.0])
    an = bode_analytic(m, freqs, input=input)
    sim = bode_simulated(m, freqs, input=input)
    np.testing.assert_allclose(sim.magnitude, an.magnitude, rtol=5e-3)
    dphase = np.degrees(np.angle(sim.response / an.response))
    assert np.max(np.abs(dphase)) < 0.5


def test_bode_base_excitation_static_limit():
    m = MassSpringDamper.from_frequency(0.01, 950.0, 50.0)
    an = bode_analytic(m, [0.01], input="base_acceleration")
    # relative displacement per unit base acceleration -> m/k = 1/w_n^2
    assert an.magnitude[0] == pytest.approx(1 / (2 * np.pi * 950.0) ** 2, rel=1e-6)


def test_bode_velocity_output_peaks_at_resonance():
    m = MassSpringDamper.from_frequency(1.0, 10.0, 10.0)
    f = np.linspace(1, 100, 9901)
    an = bode_analytic(m, f, output="velocity")
    assert f[np.argmax(an.magnitude)] == pytest.approx(10.0, abs=0.01)


def test_bode_simulated_rejects_undamped():
    with pytest.raises(ValueError):
        bode_simulated(MassSpringDamper(1.0, 0.0, 1.0), [1.0])
