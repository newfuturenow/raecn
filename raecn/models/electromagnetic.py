"""Electromagnetic (magnet + coil) transducer coupled to the mass-spring-damper.

Lumped model (SI units), relative coordinate z for base excitation:

    mechanical:  m z'' + c_m z' + k z + Bl*i = F(t)
    electrical:  L i'  + (R_coil + R_load) i  = Bl*z' + V_drive(t)

* Bl [T*m = N/A = V*s/m] is the electromechanical coupling factor
  (flux density x effective wire length). Moving the magnet induces the
  back-EMF Bl*z'; current in the coil pushes back on the mass with Bl*i.
* V_drive is an optional voltage source in series with the coil -- the
  "electromagnetic input". It can pump energy in (actuator) or, if driven
  out of phase, take energy out; the ledger reports the sign honestly.
* R_load is the useful output. Energy delivered = integral of R_load*i^2.

Power balance (exact for this model):
    F z' + V_drive i = d/dt(1/2 m z'^2 + 1/2 k z^2 + 1/2 L i^2)
                       + c_m z'^2 + R_coil i^2 + R_load i^2

All parameter values used in examples are illustrative, not a measured device.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.integrate import solve_ivp

from raecn.models.mechanical import MassSpringDamper


def _as_fn(source):
    if source is None:
        return lambda t: 0.0
    if callable(source):
        return source
    value = float(source)
    return lambda t: value


@dataclass(frozen=True)
class ElectromagneticHarvester:
    mechanics: MassSpringDamper
    coupling_bl_n_per_a: float
    coil_resistance_ohm: float
    coil_inductance_h: float
    load_resistance_ohm: float

    def __post_init__(self):
        if self.coupling_bl_n_per_a < 0:
            raise ValueError("coupling_bl_n_per_a must be >= 0")
        if self.coil_resistance_ohm < 0 or self.load_resistance_ohm < 0:
            raise ValueError("resistances must be >= 0")
        if self.coil_resistance_ohm + self.load_resistance_ohm <= 0:
            raise ValueError("total circuit resistance must be > 0")
        if self.coil_inductance_h < 0:
            raise ValueError("coil_inductance_h must be >= 0")

    # convenience pass-throughs
    @property
    def mass_kg(self):
        return self.mechanics.mass_kg

    @property
    def total_resistance_ohm(self) -> float:
        return self.coil_resistance_ohm + self.load_resistance_ohm

    @property
    def electrical_damping_n_s_m(self) -> float:
        """Low-frequency equivalent damping added by the coil, Bl^2 / R_total."""
        return self.coupling_bl_n_per_a**2 / self.total_resistance_ohm

    @property
    def optimal_load_ohm(self) -> float:
        """Load that maximises delivered power at resonance (L ignored):
        R_load = R_coil + Bl^2 / c_m  (standard impedance-matching result)."""
        c_m = self.mechanics.damping_n_s_m
        if c_m <= 0:
            return float("inf")
        return self.coil_resistance_ohm + self.coupling_bl_n_per_a**2 / c_m

    def steady_state(self, frequency_hz: float, force_amplitude_n: float = 0.0,
                     drive_voltage_amplitude_v: float = 0.0):
        """Exact phasor solution for sinusoidal F and V_drive at ONE frequency
        (both sine, in phase). Returns dict of complex amplitudes and powers."""
        m = self.mechanics
        w = 2.0 * np.pi * frequency_hz
        ze = self.total_resistance_ohm + 1j * w * self.coil_inductance_h
        bl = self.coupling_bl_n_per_a
        zm = m.stiffness_n_m - m.mass_kg * w**2 + 1j * w * m.damping_n_s_m
        # sin(wt) phasor convention: amplitude A -> complex A (common reference)
        disp = ((force_amplitude_n - bl * drive_voltage_amplitude_v / ze)
                / (zm + 1j * w * bl**2 / ze))
        vel = 1j * w * disp
        cur = (bl * vel + drive_voltage_amplitude_v) / ze
        return {
            "displacement_m": disp,
            "velocity_m_s": vel,
            "current_a": cur,
            "p_mech_loss_w": 0.5 * m.damping_n_s_m * abs(vel) ** 2,
            "p_coil_loss_w": 0.5 * self.coil_resistance_ohm * abs(cur) ** 2,
            "p_delivered_w": 0.5 * self.load_resistance_ohm * abs(cur) ** 2,
            "p_in_force_w": 0.5 * np.real(force_amplitude_n * np.conj(vel)),
            "p_in_drive_w": 0.5 * np.real(drive_voltage_amplitude_v * np.conj(cur)),
        }

    def simulate(self, time_s, force_n=None, drive_voltage_v=None,
                 initial_state=(0.0, 0.0, 0.0), max_step_s=None):
        """Integrate the coupled system. Returns (t, z, z', i)."""
        t_eval = np.asarray(time_s, dtype=float)
        if t_eval.ndim != 1 or len(t_eval) < 2 or np.any(np.diff(t_eval) <= 0):
            raise ValueError("time_s must be a strictly increasing 1-D array")
        f_fn, v_fn = _as_fn(force_n), _as_fn(drive_voltage_v)
        m = self.mechanics
        bl, r, ind = self.coupling_bl_n_per_a, self.total_resistance_ohm, self.coil_inductance_h

        if ind > 0:
            def rhs(t, s):
                z, v, i = s
                a = (f_fn(t) - m.damping_n_s_m * v - m.stiffness_n_m * z - bl * i) / m.mass_kg
                di = (bl * v + v_fn(t) - r * i) / ind
                return (v, a, di)
            y0 = initial_state
        else:  # purely resistive coil: current is algebraic
            def rhs(t, s):
                z, v = s
                i = (bl * v + v_fn(t)) / r
                a = (f_fn(t) - m.damping_n_s_m * v - m.stiffness_n_m * z - bl * i) / m.mass_kg
                return (v, a)
            y0 = initial_state[:2]

        sol = solve_ivp(rhs, (t_eval[0], t_eval[-1]), y0, t_eval=t_eval,
                        rtol=1e-8, atol=1e-12,
                        max_step=np.inf if max_step_s is None else float(max_step_s))
        if not sol.success:
            raise RuntimeError(sol.message)
        if ind > 0:
            z, v, i = sol.y
        else:
            z, v = sol.y
            vd = np.array([float(v_fn(tt)) for tt in t_eval])
            i = (bl * v + vd) / r
        return t_eval, z, v, i
