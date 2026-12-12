"""Signal bus: one consistent container for every time series in RAECN.

Every signal carries its name, SI unit, time base and values, so downstream
analysis (FFT, Bode, energy accounting, plots, HIL logging) never has to
guess units or sample rates.

Naming convention (dot-separated, source first):
    input.force            [N]
    base.acceleration      [m/s^2]
    mass.displacement      [m]
    mass.velocity          [m/s]
    mass.acceleration      [m/s^2]
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True)
class Signal:
    name: str
    unit: str
    t: np.ndarray
    values: np.ndarray
    description: str = ""

    def __post_init__(self):
        t = np.array(self.t, dtype=float)
        v = np.array(self.values, dtype=float)
        if t.ndim != 1 or v.ndim != 1:
            raise ValueError(f"{self.name}: t and values must be 1-D")
        if len(t) != len(v):
            raise ValueError(f"{self.name}: t and values must have equal length")
        if len(t) < 2:
            raise ValueError(f"{self.name}: need at least two samples")
        if np.any(np.diff(t) <= 0):
            raise ValueError(f"{self.name}: time must be strictly increasing")
        if not np.all(np.isfinite(v)):
            raise ValueError(f"{self.name}: values contain NaN or inf")
        t.flags.writeable = False
        v.flags.writeable = False
        object.__setattr__(self, "t", t)
        object.__setattr__(self, "values", v)

    @property
    def is_uniform(self) -> bool:
        dt = np.diff(self.t)
        return bool(np.allclose(dt, dt[0], rtol=1e-6, atol=0.0))

    @property
    def sample_rate_hz(self) -> float:
        """Sample rate [Hz]. Raises if the time base is not uniform."""
        if not self.is_uniform:
            raise ValueError(f"{self.name}: non-uniform sampling has no single sample rate")
        return float(1.0 / (self.t[1] - self.t[0]))

    @property
    def duration_s(self) -> float:
        return float(self.t[-1] - self.t[0])

    def window(self, start_s: float, stop_s: float) -> Signal:
        """Return the part of the signal with start_s <= t <= stop_s."""
        mask = (self.t >= start_s) & (self.t <= stop_s)
        return Signal(self.name, self.unit, self.t[mask], self.values[mask], self.description)


@dataclass
class SignalBus:
    """Named collection of signals plus free-form run metadata."""

    metadata: dict[str, object] = field(default_factory=dict)
    _signals: dict[str, Signal] = field(default_factory=dict, repr=False)

    def publish(self, signal: Signal, overwrite: bool = False) -> None:
        if signal.name in self._signals and not overwrite:
            raise KeyError(f"signal '{signal.name}' already on bus (use overwrite=True)")
        self._signals[signal.name] = signal

    def get(self, name: str) -> Signal:
        try:
            return self._signals[name]
        except KeyError:
            raise KeyError(f"no signal '{name}' on bus; have {sorted(self._signals)}") from None

    __getitem__ = get

    def __contains__(self, name: str) -> bool:
        return name in self._signals

    def __iter__(self) -> Iterator[Signal]:
        return iter(self._signals.values())

    def __len__(self) -> int:
        return len(self._signals)

    @property
    def names(self):
        return sorted(self._signals)

    def to_dataframe(self):
        """All signals as one pandas DataFrame (requires a shared time base)."""
        import pandas as pd

        sigs = list(self._signals.values())
        if not sigs:
            return pd.DataFrame()
        t0 = sigs[0].t
        for s in sigs[1:]:
            if len(s.t) != len(t0) or not np.allclose(s.t, t0):
                raise ValueError("signals do not share a time base")
        cols = {"t [s]": t0}
        cols.update({f"{s.name} [{s.unit}]": s.values for s in sigs})
        return pd.DataFrame(cols)

    def to_hdf5(self, path) -> None:
        """Save every signal (with unit attributes) and metadata to HDF5."""
        import h5py

        with h5py.File(path, "w") as f:
            for key, value in self.metadata.items():
                try:
                    f.attrs[key] = value
                except TypeError:
                    f.attrs[key] = str(value)
            for s in self._signals.values():
                g = f.create_group(s.name)
                g.create_dataset("t", data=s.t)
                g.create_dataset("values", data=s.values)
                g.attrs["unit"] = s.unit
                g.attrs["description"] = s.description
