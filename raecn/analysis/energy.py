"""Conservation-aware energy accounting.

Balance checked at every sample (all terms in joules, cumulative from t0):

    E_stored(t0) + W_in(t) = E_stored(t) + E_dissipated(t) + E_delivered(t) + residual(t)

* W_in        = integral of F * v dt          (work done on the system by the input)
* E_stored    = kinetic + potential           (energy held in the resonator, can be
                                               returned; NOT "gained" energy)
* E_dissipated= integral of c * v^2 dt        (mechanical damping losses -> heat)
* E_delivered = integral of P_out dt          (electrical output; 0 until a
                                               transducer/load is attached)

The residual must stay near zero. A large residual means a numerical or
modelling error -- never extra energy. A large resonant amplitude only raises
E_stored; it cannot make delivered energy exceed input work.

Integrals use the trapezoid rule on the sampled outputs, so accuracy depends
on samples per cycle (>= ~50 per cycle of the highest frequency is advised).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.integrate import cumulative_trapezoid


class EnergyBalanceError(AssertionError):
    pass


@dataclass(frozen=True)
class EnergyLedger:
    t: np.ndarray
    input_work_j: np.ndarray
    kinetic_j: np.ndarray
    potential_j: np.ndarray
    dissipated_j: np.ndarray
    delivered_j: np.ndarray
    # Optional extras (added with the electromagnetic stage):
    magnetic_j: np.ndarray | None = None            # 0.5*L*i^2 stored in the coil
    electric_j: np.ndarray | None = None            # 0.5*Cp*v^2 stored in a piezo
    input_breakdown: dict = field(default_factory=dict)   # name -> cumulative J
    loss_breakdown: dict = field(default_factory=dict)    # name -> cumulative J

    @property
    def stored_j(self) -> np.ndarray:
        total = self.kinetic_j + self.potential_j
        for extra in (self.magnetic_j, self.electric_j):
            if extra is not None:
                total = total + extra
        return total

    @property
    def residual_j(self) -> np.ndarray:
        return (self.stored_j[0] + self.input_work_j
                - self.stored_j - self.dissipated_j - self.delivered_j)

    @property
    def relative_residual(self) -> float:
        """max |residual| relative to the largest energy scale in the run."""
        scale = max(np.max(np.abs(self.input_work_j)), np.max(self.stored_j),
                    np.max(self.dissipated_j), 1e-300)
        return float(np.max(np.abs(self.residual_j)) / scale)

    @property
    def efficiency(self) -> float:
        """Delivered / input work over the whole run (0 with no transducer)."""
        w = self.input_work_j[-1]
        return float(self.delivered_j[-1] / w) if w > 0 else float("nan")

    def average_power_w(self, quantity: str, start_s: float | None = None) -> float:
        """Average power of 'input', 'dissipated' or 'delivered' from start_s to end.

        Use start_s after the start-up transient to get steady-state power.
        """
        series = {"input": self.input_work_j, "dissipated": self.dissipated_j,
                  "delivered": self.delivered_j}[quantity]
        i0 = 0 if start_s is None else int(np.searchsorted(self.t, start_s))
        dt = self.t[-1] - self.t[i0]
        return float((series[-1] - series[i0]) / dt) if dt > 0 else float("nan")

    def channel_power_w(self, series: np.ndarray, start_s: float | None = None) -> float:
        """Average power of any cumulative-energy series from start_s to end."""
        i0 = 0 if start_s is None else int(np.searchsorted(self.t, start_s))
        dt = self.t[-1] - self.t[i0]
        return float((series[-1] - series[i0]) / dt) if dt > 0 else float("nan")

    def summary(self, steady_state_from_s: float | None = None) -> dict:
        extra = {}
        for kind, book in (("in", self.input_breakdown), ("loss", self.loss_breakdown)):
            for name, series in book.items():
                extra[f"{kind}:{name}_J"] = float(series[-1])
                extra[f"{kind}:{name}_avg_W"] = self.channel_power_w(series, steady_state_from_s)
        return extra | {
            "input_work_J": float(self.input_work_j[-1]),
            "stored_final_J": float(self.stored_j[-1]),
            "stored_initial_J": float(self.stored_j[0]),
            "dissipated_J": float(self.dissipated_j[-1]),
            "delivered_J": float(self.delivered_j[-1]),
            "relative_residual": self.relative_residual,
            "avg_input_power_W": self.average_power_w("input", steady_state_from_s),
            "avg_dissipated_power_W": self.average_power_w("dissipated", steady_state_from_s),
            "avg_delivered_power_W": self.average_power_w("delivered", steady_state_from_s),
        }

    def check(self, tolerance: float = 1e-4) -> None:
        """Raise EnergyBalanceError if the balance is violated beyond tolerance."""
        r = self.relative_residual
        if not r <= tolerance:
            raise EnergyBalanceError(
                f"energy balance residual {r:.3e} exceeds tolerance {tolerance:.1e}"
            )


def ledger_for_mass_spring_damper(model, t, position_m, velocity_m_s, force_n) -> EnergyLedger:
    """Build the ledger for a MassSpringDamper run (no electrical output yet)."""
    t = np.asarray(t, dtype=float)
    x = np.asarray(position_m, dtype=float)
    v = np.asarray(velocity_m_s, dtype=float)
    f = np.asarray(force_n, dtype=float)
    return EnergyLedger(
        t=t,
        input_work_j=cumulative_trapezoid(f * v, t, initial=0.0),
        kinetic_j=0.5 * model.mass_kg * v**2,
        potential_j=0.5 * model.stiffness_n_m * x**2,
        dissipated_j=cumulative_trapezoid(model.damping_n_s_m * v**2, t, initial=0.0),
        delivered_j=np.zeros_like(t),
    )
