"""FFT and Bode analysis.

Assumptions (documented so results are reproducible):
* FFT needs a uniformly sampled Signal; the sample rate comes from the signal.
* The single-sided amplitude spectrum is scaled so a sinusoid of peak amplitude
  A reads A at its bin, corrected for the window's coherent gain.
* Hann (default) gives good frequency resolution but can read up to ~15% low
  when a tone falls between bins; use window="flattop" for accurate amplitudes.
* Simulated Bode points are measured by stepped-sine excitation: wait for the
  transient to decay (settle_time_constants * 2m/c), then lock-in demodulate
  input and output over an integer number of cycles.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.signal import get_window

from raecn.signals.bus import Signal


@dataclass(frozen=True)
class Spectrum:
    frequency_hz: np.ndarray
    amplitude: np.ndarray
    phase_rad: np.ndarray
    unit: str
    window: str
    sample_rate_hz: float

    @property
    def resolution_hz(self) -> float:
        return float(self.frequency_hz[1] - self.frequency_hz[0])

    @property
    def dominant_frequency_hz(self) -> float:
        """Frequency of the largest non-DC component."""
        return float(self.frequency_hz[1:][np.argmax(self.amplitude[1:])])


def amplitude_spectrum(signal: Signal, window: str = "hann",
                       remove_mean: bool = True) -> Spectrum:
    fs = signal.sample_rate_hz
    x = np.array(signal.values, dtype=float)
    if remove_mean:
        x = x - x.mean()
    n = len(x)
    w = get_window(window, n, fftbins=True)
    spec = np.fft.rfft(x * w)
    amp = 2.0 * np.abs(spec) / np.sum(w)
    amp[0] /= 2.0
    if n % 2 == 0:
        amp[-1] /= 2.0
    return Spectrum(
        frequency_hz=np.fft.rfftfreq(n, d=1.0 / fs),
        amplitude=amp,
        phase_rad=np.angle(spec),
        unit=signal.unit,
        window=window,
        sample_rate_hz=fs,
    )


@dataclass(frozen=True)
class BodeResult:
    frequency_hz: np.ndarray
    response: np.ndarray          # complex output/input ratio
    unit: str                     # e.g. "m/N"
    method: str                   # "analytic" or "simulated"

    @property
    def magnitude(self) -> np.ndarray:
        return np.abs(self.response)

    @property
    def magnitude_db(self) -> np.ndarray:
        """20*log10(|H| / (1 unit)). Reference is 1 of the stated unit."""
        return 20.0 * np.log10(self.magnitude)

    @property
    def phase_deg(self) -> np.ndarray:
        return np.degrees(np.unwrap(np.angle(self.response)))


_INPUTS = {"force": ("N", 1.0), "base_acceleration": ("m/s^2", None)}
_OUTPUTS = {"displacement": ("m", 0), "velocity": ("m/s", 1), "acceleration": ("m/s^2", 2)}


def _ratio_unit(output, input):
    num, den = _OUTPUTS[output][0], _INPUTS[input][0]
    return f"{num}/({den})" if "/" in den else f"{num}/{den}"


def _check_io(input, output):
    if input not in _INPUTS:
        raise ValueError(f"input must be one of {list(_INPUTS)}")
    if output not in _OUTPUTS:
        raise ValueError(f"output must be one of {list(_OUTPUTS)}")


def bode_analytic(model, frequency_hz, input: str = "force",
                  output: str = "displacement") -> BodeResult:
    """Exact linear steady-state response of a MassSpringDamper.

    input="force":             H = (jw)^n / (k - m w^2 + j c w)
    input="base_acceleration": relative motion, H = -m (jw)^n / (k - m w^2 + j c w)
    where n = 0, 1, 2 for displacement, velocity, acceleration.
    """
    _check_io(input, output)
    f = np.asarray(frequency_hz, dtype=float)
    w = 2.0 * np.pi * f
    h = model.receptance(f) * (1j * w) ** _OUTPUTS[output][1]
    if input == "base_acceleration":
        h = -model.mass_kg * h
    unit = _ratio_unit(output, input)
    return BodeResult(f, h, unit, "analytic")


def _lock_in(t, y, w):
    """Complex amplitude of the component at angular frequency w (phasor of e^{jwt})."""
    return 2.0 * np.mean(y * np.exp(-1j * w * t))


def bode_simulated(model, frequency_hz, input: str = "force",
                   output: str = "displacement", amplitude: float = 1.0,
                   settle_time_constants: float = 10.0, measure_cycles: int = 20,
                   samples_per_cycle: int = 64) -> BodeResult:
    """Measure the frequency response by time-domain simulation (stepped sine).

    This is an independent check on the solver: it should agree with
    bode_analytic for a linear model. Later nonlinear models (Duffing,
    thermal drift) only have this simulated version.
    """
    _check_io(input, output)
    if model.damping_n_s_m <= 0:
        raise ValueError("undamped model never reaches steady state; use bode_analytic")
    tau = 2.0 * model.mass_kg / model.damping_n_s_m  # amplitude decay time constant
    freqs = np.asarray(frequency_hz, dtype=float)
    out = np.empty(len(freqs), dtype=complex)
    for i, f in enumerate(freqs):
        w = 2.0 * np.pi * f
        period = 1.0 / f
        settle = np.ceil(settle_time_constants * tau / period) * period
        t_end = settle + measure_cycles * period
        n = int(round(t_end * f * samples_per_cycle)) + 1
        t = np.linspace(0.0, t_end, n)
        u = amplitude * np.sin(w * t)            # the input signal itself
        # Base excitation acts on relative motion as an effective force -m*a_base.
        force_amp = amplitude if input == "force" else -model.mass_kg * amplitude
        _, x, v, a = model.simulate(t, lambda tt, w=w, fa=force_amp: fa * np.sin(w * tt))
        y = {"displacement": x, "velocity": v, "acceleration": a}[output]
        sel = t >= settle - 1e-12
        # drop final sample so the window spans exactly measure_cycles periods
        ts, ys, us = t[sel][:-1], y[sel][:-1], u[sel][:-1]
        out[i] = _lock_in(ts, ys, w) / _lock_in(ts, us, w)
    unit = _ratio_unit(output, input)
    return BodeResult(freqs, out, unit, "simulated")
