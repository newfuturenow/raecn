"""Arrays of electromagnetic harvesters on one vibrating base (broadband harvesting
and the coupled-resonator / metamaterial track).

N masses, each on its own spring to the base and optionally linked to its
neighbours by coupling springs; each has its own magnet-coil (Bl, coil R) into
its own load resistor (coil inductance neglected). Relative coordinates z:

    M z'' + (C_m + C_e) z' + K z = -M 1 a_base(t)
    C_e = diag(Bl^2 / (R_coil + R_load)),  K = diag(k_i) + chain coupling springs

Delivered power of element i = R_load i^2 with i = Bl z_i' / (R_coil + R_load).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.integrate import solve_ivp

from raecn.analysis.energy import EnergyLedger


@dataclass(frozen=True)
class HarvesterArray:
    masses_kg: tuple
    stiffness_n_m: tuple
    damping_n_s_m: tuple
    coupling_n_m: float          # spring between neighbours (0 = independent)
    bl: tuple
    coil_r_ohm: tuple
    load_ohm: tuple

    def __post_init__(self):
        n = len(self.masses_kg)
        if n < 1 or any(len(x) != n for x in (self.stiffness_n_m, self.damping_n_s_m,
                                                self.bl, self.coil_r_ohm, self.load_ohm)):
            raise ValueError("all per-element tuples need the same length >= 1")
        if min(self.masses_kg) <= 0 or self.coupling_n_m < 0:
            raise ValueError("masses > 0 and coupling >= 0 required")

    @classmethod
    def spread(cls, n: int, center_hz: float, spread_frac: float, total_mass_kg: float,
               quality_factor: float, bl: float, coil_r: float, load: float,
               coupling_frac: float = 0.0) -> HarvesterArray:
        """n equal masses (same total mass as one device) tuned evenly across
        center*(1 +/- spread/2); coupling springs = coupling_frac * mean stiffness."""
        m = total_mass_kg / n
        fr = (np.array([center_hz]) if n == 1 else
              center_hz * (1 + spread_frac * (np.arange(n) / (n - 1) - 0.5)))
        k = m * (2 * np.pi * fr) ** 2
        c = np.sqrt(k * m) / quality_factor
        return cls(tuple([m] * n), tuple(k), tuple(c), float(coupling_frac * k.mean()),
                   tuple([bl] * n), tuple([coil_r] * n), tuple([load] * n))

    @property
    def n(self) -> int:
        return len(self.masses_kg)

    def matrices(self):
        n = self.n
        m = np.diag(self.masses_kg)
        k = np.diag(np.array(self.stiffness_n_m, dtype=float))
        for i in range(n - 1):
            k[i, i] += self.coupling_n_m
            k[i + 1, i + 1] += self.coupling_n_m
            k[i, i + 1] -= self.coupling_n_m
            k[i + 1, i] -= self.coupling_n_m
        rt = np.array(self.coil_r_ohm) + np.array(self.load_ohm)
        ce = np.array(self.bl) ** 2 / rt
        c_mech = np.diag(self.damping_n_s_m)
        return m, k, c_mech, np.diag(ce), rt

    def steady_state(self, frequency_hz: float, base_accel_amp: float) -> dict:
        m, k, cm, ce, rt = self.matrices()
        w = 2 * np.pi * frequency_hz
        f = -np.diag(m) * base_accel_amp
        z = np.linalg.solve(k - w * w * m + 1j * w * (cm + ce), f.astype(complex))
        v = 1j * w * z
        cur = np.array(self.bl) * v / rt
        p_load = 0.5 * np.array(self.load_ohm) * np.abs(cur) ** 2
        p_in = 0.5 * float(np.real(np.sum(f * np.conj(v))))
        return {"displacement_m": np.abs(z), "p_load_each_w": p_load,
                "p_delivered_w": float(p_load.sum()), "p_in_w": p_in,
                "p_mech_loss_w": float(0.5 * np.sum(np.diag(cm) * np.abs(v) ** 2)),
                "p_coil_loss_w": float(0.5 * np.sum(np.array(self.coil_r_ohm) * np.abs(cur) ** 2))}

    def simulate(self, t_end: float, accel_fn, n_out: int = 20000, rtol: float = 1e-8):
        m, k, cm, ce, rt = self.matrices()
        n = self.n
        minv = 1 / np.diag(m)
        ctot = cm + ce
        bl, rc, rl = np.array(self.bl), np.array(self.coil_r_ohm), np.array(self.load_ohm)
        fmax = np.sqrt(np.max(np.linalg.eigvalsh(k * minv[:, None]))) / (2 * np.pi)

        def rhs(t, y):
            z, v = y[:n], y[n:2 * n]
            a = accel_fn(t)
            f = -np.diag(m) * a
            dv = minv * (f - ctot @ v - k @ z)
            i = bl * v / rt
            return np.concatenate([v, dv, [float(f @ v), float(np.diag(cm) @ (v * v)),
                                          float(rc @ (i * i)), float(rl @ (i * i))]])

        t = np.linspace(0, t_end, n_out)
        sol = solve_ivp(rhs, (0, t_end), np.zeros(2 * n + 4), t_eval=t, rtol=rtol,
                        atol=1e-15, max_step=1 / (20 * fmax))
        if not sol.success:
            raise RuntimeError(sol.message)
        z, v = sol.y[:n], sol.y[n:2 * n]
        e_in, l_m, l_c, e_d = sol.y[2 * n:]
        kin = 0.5 * np.sum(np.diag(m)[:, None] * v**2, axis=0)
        pot = 0.5 * np.einsum("it,ij,jt->t", z, k, z)
        ledger = EnergyLedger(t=t, input_work_j=e_in, kinetic_j=kin, potential_j=pot,
                              dissipated_j=l_m + l_c, delivered_j=e_d,
                              input_breakdown={"vibration": e_in},
                              loss_breakdown={"mechanical": l_m, "coil": l_c})
        return {"t": t, "z": z, "v": v, "ledger": ledger}


def half_power_bandwidth_hz(freqs, power) -> float:
    """Width of the frequency span where power >= half its peak (contiguous around the peak)."""
    f, p = np.asarray(freqs), np.asarray(power)
    i = int(np.argmax(p))
    half = p[i] / 2
    lo = i
    while lo > 0 and p[lo - 1] >= half:
        lo -= 1
    hi = i
    while hi < len(p) - 1 and p[hi + 1] >= half:
        hi += 1
    return float(f[hi] - f[lo])
