"""Resonant inductive link: two coupled series-RLC circuits (the "Tesla / LC coil" track).

    TX:  V(t) = R1 i1 + L1 i1' + q1/C1 + M i2'
    RX:  0    = (R2 + R_load) i2 + L2 i2' + q2/C2 + M i1'      M = k sqrt(L1 L2)

R1 includes the source resistance. Resonance lets a weakly coupled pair move
energy efficiently; it never creates energy. Every joule is traced:
input = coil/capacitor storage + R1 and R2 heating + delivered to R_load.

Closed-form check (both tuned to w0, unloaded Q1 = w0 L1/R1, Q2 = w0 L2/R2):
    best efficiency  eta_max = k^2 Q1 Q2 / (1 + sqrt(1 + k^2 Q1 Q2))^2
    at R_load        = R2 * sqrt(1 + k^2 Q1 Q2)
Above critical coupling the single resonance splits into two peaks
("frequency splitting"), a classic and often surprising effect.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np
from scipy.integrate import solve_ivp

from raecn.analysis.energy import EnergyLedger


@dataclass(frozen=True)
class ResonantLink:
    l1_h: float
    c1_f: float
    r1_ohm: float
    l2_h: float
    c2_f: float
    r2_ohm: float
    coupling_k: float
    load_ohm: float

    def __post_init__(self):
        if min(self.l1_h, self.c1_f, self.l2_h, self.c2_f) <= 0:
            raise ValueError("inductances and capacitances must be > 0")
        if min(self.r1_ohm, self.r2_ohm) < 0 or self.load_ohm < 0:
            raise ValueError("resistances must be >= 0")
        if not 0 <= self.coupling_k < 1:
            raise ValueError("coupling k must be in [0, 1)")

    @classmethod
    def tuned(cls, f0_hz: float, l1_h: float, l2_h: float, q1: float, q2: float,
              coupling_k: float, load_ohm: float) -> ResonantLink:
        """Both coils resonant at f0 with the given unloaded quality factors."""
        w = 2 * np.pi * f0_hz
        return cls(l1_h, 1 / (w * w * l1_h), w * l1_h / q1, l2_h, 1 / (w * w * l2_h),
                   w * l2_h / q2, coupling_k, load_ohm)

    @property
    def mutual_h(self) -> float:
        return self.coupling_k * np.sqrt(self.l1_h * self.l2_h)

    @property
    def f1_hz(self) -> float:
        return 1 / (2 * np.pi * np.sqrt(self.l1_h * self.c1_f))

    @property
    def f2_hz(self) -> float:
        return 1 / (2 * np.pi * np.sqrt(self.l2_h * self.c2_f))

    def q_unloaded(self) -> tuple[float, float]:
        w1, w2 = 2 * np.pi * self.f1_hz, 2 * np.pi * self.f2_hz
        return w1 * self.l1_h / self.r1_ohm, w2 * self.l2_h / self.r2_ohm

    @property
    def figure_of_merit(self) -> float:
        """k^2 Q1 Q2 - the single number that sets the best achievable efficiency."""
        q1, q2 = self.q_unloaded()
        return self.coupling_k**2 * q1 * q2

    @property
    def eta_max(self) -> float:
        u = self.figure_of_merit
        return u / (1 + np.sqrt(1 + u)) ** 2

    @property
    def optimal_load_ohm(self) -> float:
        return self.r2_ohm * np.sqrt(1 + self.figure_of_merit)

    @property
    def critical_coupling(self) -> float:
        """Coupling above which the transfer peak splits in two (loaded, equal coils):
        k_c ~ 1/sqrt(Q1 Q2_loaded)."""
        w = 2 * np.pi * self.f1_hz
        q1 = w * self.l1_h / self.r1_ohm
        q2l = w * self.l2_h / (self.r2_ohm + self.load_ohm)
        return 1 / np.sqrt(q1 * q2l)

    def steady_state(self, frequency_hz: float, v_amp: float = 1.0) -> dict:
        w = 2 * np.pi * frequency_hz
        z1 = self.r1_ohm + 1j * (w * self.l1_h - 1 / (w * self.c1_f))
        z2 = self.r2_ohm + self.load_ohm + 1j * (w * self.l2_h - 1 / (w * self.c2_f))
        zm = 1j * w * self.mutual_h
        i1 = v_amp * z2 / (z1 * z2 - zm * zm)
        i2 = -zm * i1 / z2
        p_in = 0.5 * float(np.real(v_amp * np.conj(i1)))
        p_load = 0.5 * self.load_ohm * abs(i2) ** 2
        return {"i1": i1, "i2": i2, "p_in_w": p_in, "p_load_w": p_load,
                "p_loss_tx_w": 0.5 * self.r1_ohm * abs(i1) ** 2,
                "p_loss_rx_w": 0.5 * self.r2_ohm * abs(i2) ** 2,
                "efficiency": p_load / p_in if p_in > 0 else 0.0,
                "v_load_amp": self.load_ohm * abs(i2),
                "voltage_gain": self.load_ohm * abs(i2) / v_amp if v_amp else 0.0}

    def with_load(self, r: float) -> ResonantLink:
        return replace(self, load_ohm=float(r))

    def simulate(self, t_end: float, v_fn, n_out: int = 20000, rtol: float = 1e-9):
        """Time-domain run with the energy ledger. v_fn: source voltage V(t)."""
        lm = np.array([[self.l1_h, self.mutual_h], [self.mutual_h, self.l2_h]])
        li = np.linalg.inv(lm)
        r1, r2, rl, c1, c2 = self.r1_ohm, self.r2_ohm, self.load_ohm, self.c1_f, self.c2_f

        def rhs(t, y):
            i1, i2, q1, q2 = y[:4]
            v = v_fn(t)
            rhs_v = np.array([v - r1 * i1 - q1 / c1, -(r2 + rl) * i2 - q2 / c2])
            di1, di2 = li @ rhs_v
            return [di1, di2, i1, i2, v * i1, r1 * i1 * i1, r2 * i2 * i2, rl * i2 * i2]

        f_hi = max(self.f1_hz, self.f2_hz) * 2
        t = np.linspace(0, t_end, n_out)
        sol = solve_ivp(rhs, (0, t_end), np.zeros(8), t_eval=t, method="DOP853",
                        rtol=rtol, atol=1e-15, max_step=1 / (20 * f_hi))
        if not sol.success:
            raise RuntimeError(sol.message)
        i1, i2, q1, q2, e_in, l1, l2, e_load = sol.y
        mag = 0.5 * self.l1_h * i1**2 + 0.5 * self.l2_h * i2**2 + self.mutual_h * i1 * i2
        elec = q1**2 / (2 * c1) + q2**2 / (2 * c2)
        ledger = EnergyLedger(t=t, input_work_j=e_in, kinetic_j=np.zeros_like(t),
                              potential_j=np.zeros_like(t), dissipated_j=l1 + l2,
                              delivered_j=e_load, magnetic_j=mag, electric_j=elec,
                              input_breakdown={"source": e_in},
                              loss_breakdown={"tx_coil": l1, "rx_coil": l2})
        return {"t": t, "i1": i1, "i2": i2, "v_load": rl * i2, "ledger": ledger}
