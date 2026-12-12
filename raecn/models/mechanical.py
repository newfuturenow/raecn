"""Basic linear mass-spring-damper model (new recovery starter code)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.integrate import solve_ivp


@dataclass(frozen=True)
class MassSpringDamper:
    mass_kg: float
    damping_n_s_m: float
    stiffness_n_m: float

    def __post_init__(self):
        if self.mass_kg <= 0:
            raise ValueError("mass_kg must be > 0")
        if self.damping_n_s_m < 0:
            raise ValueError("damping_n_s_m must be >= 0")
        if self.stiffness_n_m < 0:
            raise ValueError("stiffness_n_m must be >= 0")

    # ------------------------------------------------------------------
    # Derived quantities (SI units). Added in recovery milestone 1.
    # ------------------------------------------------------------------
    @property
    def natural_frequency_hz(self) -> float:
        """Undamped natural frequency f_n = sqrt(k/m) / (2*pi)  [Hz]."""
        return float(np.sqrt(self.stiffness_n_m / self.mass_kg) / (2.0 * np.pi))

    @property
    def damping_ratio(self) -> float:
        """zeta = c / (2*sqrt(k*m))  [-]. Requires k > 0."""
        if self.stiffness_n_m <= 0:
            raise ValueError("damping_ratio is undefined for k = 0")
        return float(self.damping_n_s_m / (2.0 * np.sqrt(self.stiffness_n_m * self.mass_kg)))

    @property
    def quality_factor(self) -> float:
        """Q = 1 / (2*zeta)  [-]; infinite when undamped."""
        zeta = self.damping_ratio
        return float("inf") if zeta == 0 else 1.0 / (2.0 * zeta)

    @classmethod
    def from_frequency(cls, mass_kg: float, natural_frequency_hz: float,
                       quality_factor: float) -> MassSpringDamper:
        """Build a model from m, f_n and Q (convenient for tuned harvesters)."""
        if natural_frequency_hz <= 0 or quality_factor <= 0:
            raise ValueError("natural_frequency_hz and quality_factor must be > 0")
        k = mass_kg * (2.0 * np.pi * natural_frequency_hz) ** 2
        c = np.sqrt(k * mass_kg) / quality_factor
        return cls(mass_kg=mass_kg, damping_n_s_m=float(c), stiffness_n_m=float(k))

    def receptance(self, frequency_hz):
        """Complex steady-state X/F = 1 / (k - m*w^2 + j*c*w)  [m/N]."""
        w = 2.0 * np.pi * np.asarray(frequency_hz, dtype=float)
        return 1.0 / (self.stiffness_n_m - self.mass_kg * w**2
                      + 1j * self.damping_n_s_m * w)

    def stored_energy_j(self, position_m, velocity_m_s):
        """Kinetic + spring potential energy, 0.5*m*v^2 + 0.5*k*x^2  [J]."""
        x = np.asarray(position_m, dtype=float)
        v = np.asarray(velocity_m_s, dtype=float)
        return 0.5 * self.mass_kg * v**2 + 0.5 * self.stiffness_n_m * x**2

    def simulate(self, time_s, force_n, initial_position_m=0.0,
                 initial_velocity_m_s=0.0, max_step_s=None):
        """Integrate m*x'' + c*x' + k*x = F(t).

        `force_n` may be a callable of time or a scalar constant.
        `max_step_s` optionally limits the integrator step so short events
        (e.g. a shock pulse that starts after t=0) cannot be stepped over.
        Returns (time, position, velocity, acceleration).
        """
        t_eval = np.asarray(time_s, dtype=float)
        if t_eval.ndim != 1 or len(t_eval) < 2:
            raise ValueError("time_s must be a 1-D array with at least two points")
        if np.any(np.diff(t_eval) <= 0):
            raise ValueError("time_s must be strictly increasing")

        def rhs(t, state):
            x, v = state
            force = force_n(t) if callable(force_n) else float(force_n)
            a = (force - self.damping_n_s_m * v -
                 self.stiffness_n_m * x) / self.mass_kg
            return (v, a)

        result = solve_ivp(
            rhs,
            (float(t_eval[0]), float(t_eval[-1])),
            (initial_position_m, initial_velocity_m_s),
            t_eval=t_eval,
            rtol=1e-8,
            atol=1e-10,
            max_step=np.inf if max_step_s is None else float(max_step_s),
        )
        if not result.success:
            raise RuntimeError(result.message)

        x, v = result.y
        force_values = np.array([
            force_n(t) if callable(force_n) else float(force_n)
            for t in t_eval
        ])
        a = (force_values - self.damping_n_s_m * v -
             self.stiffness_n_m * x) / self.mass_kg
        return t_eval, x, v, a
