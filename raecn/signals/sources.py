"""Excitation sources: callables f(t) usable as forces or base accelerations.

All return a function of time [s] that accepts scalars or arrays. Units are
whatever the caller passes as amplitude (N for forces, m/s^2 for base
acceleration).
"""
from __future__ import annotations

import numpy as np


def sine(amplitude: float, frequency_hz: float, phase_rad: float = 0.0):
    """A * sin(2*pi*f*t + phi)."""
    w = 2.0 * np.pi * frequency_hz

    def f(t):
        return amplitude * np.sin(w * np.asarray(t, dtype=float) + phase_rad)

    f.max_frequency_hz = float(frequency_hz)
    return f


def chirp(amplitude: float, f0_hz: float, f1_hz: float, duration_s: float):
    """Linear sweep from f0 to f1 over duration_s, constant amplitude.

    Note: a sweep through a high-Q resonance shows a lower, shifted peak than
    the steady-state response if the sweep rate is too fast.
    """
    rate = (f1_hz - f0_hz) / duration_s

    def f(t):
        t = np.asarray(t, dtype=float)
        return amplitude * np.sin(2.0 * np.pi * (f0_hz * t + 0.5 * rate * t**2))

    f.max_frequency_hz = float(max(f0_hz, f1_hz))
    return f


def half_sine_pulse(amplitude: float, width_s: float, start_s: float = 0.0):
    """Single half-sine shock pulse (common drop/shock test shape).

    Pulse amplitude and width for a real pallet drop must come from
    measurement or a test standard; none are assumed here.
    """
    if width_s <= 0:
        raise ValueError("width_s must be > 0")

    def f(t):
        t = np.asarray(t, dtype=float)
        tau = t - start_s
        inside = (tau >= 0.0) & (tau <= width_s)
        return np.where(inside, amplitude * np.sin(np.pi * tau / width_s), 0.0)

    # Rough bandwidth of a half-sine pulse, used to pick integrator step.
    f.max_frequency_hz = 1.5 / width_s
    return f


# ---------------------------------------------------------------------------
# Real-world inputs
# ---------------------------------------------------------------------------
def mulberry32(seed: int):
    """Tiny deterministic PRNG (same algorithm in web/physics.js) -> floats in [0, 1)."""
    state = seed & 0xFFFFFFFF

    def nxt():
        nonlocal state
        state = (state + 0x6D2B79F5) & 0xFFFFFFFF
        t = state
        t = ((t ^ (t >> 15)) * (t | 1)) & 0xFFFFFFFF
        t ^= (t + (((t ^ (t >> 7)) * (t | 61)) & 0xFFFFFFFF)) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0
    return nxt


def random_vibration_samples(psd: float, f_lo_hz: float, f_hi_hz: float, duration_s: float,
                             seed: int = 1, oversample: float = 25.0):
    """Band-limited random vibration with a flat one-sided PSD [(m/s^2)^2/Hz].

    Spectral synthesis: every FFT bin inside [f_lo, f_hi] gets amplitude
    sqrt(2*PSD*df) and a random phase, so the band power is exactly PSD*(f_hi-f_lo)
    and the RMS acceleration is sqrt(PSD*(f_hi-f_lo)). Bin spacing df = 1/length
    is far finer than any harvester bandwidth. Returns (t, a).
    """
    if not (0 < f_lo_hz < f_hi_hz) or psd < 0 or duration_s <= 0:
        raise ValueError("need 0 < f_lo < f_hi, psd >= 0, duration > 0")
    fs = oversample * f_hi_hz
    n = 1 << int(np.ceil(np.log2(max(duration_s * fs, 16))))
    df = fs / n
    k = np.arange(n // 2 + 1)
    f = k * df
    band = (f >= f_lo_hz) & (f <= f_hi_hz) & (k > 0) & (k < n // 2)
    rnd = mulberry32(int(seed))
    phases = np.array([2 * np.pi * rnd() for _ in range(int(band.sum()))])
    spec = np.zeros(n // 2 + 1, dtype=complex)
    spec[band] = np.sqrt(2.0 * psd * df) * n / 2.0 * np.exp(1j * phases)
    a = np.fft.irfft(spec, n=n)
    t = np.arange(n) / fs
    return t, a


def from_samples(t, a, max_frequency_hz: float | None = None):
    """Wrap sampled data (e.g. an accelerometer recording) as f(t); 0 outside the record."""
    t = np.asarray(t, dtype=float)
    a = np.asarray(a, dtype=float)
    if t.ndim != 1 or t.shape != a.shape or len(t) < 2 or np.any(np.diff(t) <= 0):
        raise ValueError("samples need matching 1-D arrays with strictly increasing time")
    t0, t1 = float(t[0]), float(t[-1])
    dt = np.diff(t)
    uniform = bool(np.allclose(dt, dt[0], rtol=1e-9, atol=0.0))
    if uniform:
        inv = 1.0 / float(dt[0])
        al = a.tolist()
        last = len(al) - 1

    def f(tt):
        if uniform and np.ndim(tt) == 0:       # fast scalar path for the ODE solver
            x = (float(tt) - t0) * inv
            if x < 0.0 or x > last:
                return 0.0
            k = min(int(x), last - 1)
            frac = x - k
            return al[k] + (al[k + 1] - al[k]) * frac
        tt = np.asarray(tt, dtype=float)
        out = np.interp(tt, t, a)
        return np.where((tt < t0) | (tt > t1), 0.0, out)

    f.max_frequency_hz = float(max_frequency_hz or 0.5 / np.median(np.diff(t)))
    f.duration_s = float(t1 - t0)
    return f


def random_vibration(psd: float, f_lo_hz: float, f_hi_hz: float, duration_s: float,
                     seed: int = 1):
    t, a = random_vibration_samples(psd, f_lo_hz, f_hi_hz, duration_s, seed)
    f = from_samples(t, a, max_frequency_hz=f_hi_hz)
    f.duration_s = float(duration_s)
    return f


def parse_recording_csv(text: str, accel_unit: str = "m/s^2", sample_rate_hz: float | None = None):
    """Parse 'time, acceleration' CSV text (header optional; comma/semicolon/tab/space).

    With a single numeric column, sample_rate_hz must be given. accel_unit is
    "m/s^2" or "g". Returns (t starting at 0, a in m/s^2).
    """
    import re
    rows = []
    for line in text.splitlines():
        parts = [p for p in re.split(r"[,;\t ]+", line.strip()) if p]
        if not parts:
            continue
        try:
            rows.append([float(p) for p in parts])
        except ValueError:
            if rows:
                raise ValueError(f"non-numeric data line: {line[:60]!r}") from None
            continue  # header
    if len(rows) < 2:
        raise ValueError("need at least two numeric rows")
    width = min(len(r) for r in rows)
    arr = np.array([r[:width] for r in rows])
    if width == 1:
        if not sample_rate_hz:
            raise ValueError("one column of data: give the sample rate")
        a = arr[:, 0]
        t = np.arange(len(a)) / sample_rate_hz
    else:
        t, a = arr[:, 0] - arr[0, 0], arr[:, 1]
    if accel_unit == "g":
        a = a * 9.80665
    elif accel_unit != "m/s^2":
        raise ValueError("accel_unit must be 'm/s^2' or 'g'")
    if np.any(np.diff(t) <= 0):
        raise ValueError("time column must be strictly increasing")
    return t, a
