"""Piezoelectric cantilever harvester: geometry + materials -> single-mode coupled model.

Method: Erturk & Inman single-mode distributed-parameter solution for a
uniform Euler-Bernoulli cantilever with a tip mass under base excitation
(J. Vib. Acoust. 130 (2008) 041002; Smart Mater. Struct. 18 (2009) 025009).

Modal equations (mass-normalised mode, eta = modal coordinate):

    eta'' + 2*zeta*w*eta' + w^2*eta + theta*v = -gamma * a_base(t)
    Cp*v' + v/R_load                          =  theta * eta'

  w      short-circuit natural frequency from the clamped-free + tip-mass eigenproblem
  gamma  = m*int(phi) + M_tip*phi(L)       (modal forcing factor, kg^0.5)
  theta  = e31 * b * h_pc * phi'(L)        (per piezo layer; x1 series, x2 parallel)
  Cp     = eps33_bar * b * L / h_p         (per layer; /2 series, x2 parallel)
  tip displacement (relative to base) = phi(L) * eta

Energy balance (exact): F*eta' = d/dt(1/2 eta'^2 + 1/2 w^2 eta^2 + 1/2 Cp v^2)
                                 + 2 zeta w eta'^2 + v^2/R

Assumptions / limits: linear (small strain), single mode, uniform beam fully
covered by piezo, tip mass treated as a point (no rotary inertia), mechanical
damping as a modal ratio zeta (Erturk & Inman identified 0.027 for their device).
Known gap: near open circuit the linear model over-predicts voltage (see
tests/test_piezo_validation.py: 94 V/g predicted vs 84 V/g measured at 470 kOhm).
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

import numpy as np
from scipy.integrate import simpson, solve_ivp
from scipy.optimize import brentq, minimize_scalar

from raecn.materials import PiezoMaterial, StructuralMaterial

LAYOUTS = ("bimorph_series", "bimorph_parallel", "unimorph")


@dataclass(frozen=True)
class PiezoHarvester:
    """Single-mode electromechanical model (modal coordinates)."""

    natural_frequency_hz: float      # short-circuit
    damping_ratio: float
    theta: float                     # modal electromechanical coupling
    capacitance_f: float
    forcing_factor: float            # gamma
    tip_factor: float                # phi(L): eta -> tip displacement [m]
    load_resistance_ohm: float

    def __post_init__(self):
        if self.load_resistance_ohm <= 0:
            raise ValueError("load_resistance_ohm must be > 0")
        if self.capacitance_f <= 0 or self.natural_frequency_hz <= 0:
            raise ValueError("capacitance and natural frequency must be > 0")

    @property
    def omega_n(self) -> float:
        return 2.0 * np.pi * self.natural_frequency_hz

    @property
    def open_circuit_frequency_hz(self) -> float:
        return float(np.sqrt(self.omega_n**2 + self.theta**2 / self.capacitance_f)
                     / (2.0 * np.pi))

    @property
    def coupling_k2(self) -> float:
        """Effective coupling k^2 = (w_oc^2 - w_sc^2) / w_oc^2."""
        woc2 = self.omega_n**2 + self.theta**2 / self.capacitance_f
        return float((woc2 - self.omega_n**2) / woc2)

    def with_load(self, r: float) -> PiezoHarvester:
        from dataclasses import replace
        return replace(self, load_resistance_ohm=float(r))

    def steady_state(self, frequency_hz: float, base_accel_amplitude: float) -> dict:
        w, wn, z = 2.0 * np.pi * frequency_hz, self.omega_n, self.damping_ratio
        ye = 1.0 / self.load_resistance_ohm + 1j * w * self.capacitance_f
        force = -self.forcing_factor * base_accel_amplitude
        eta = force / (wn**2 - w**2 + 2j * z * wn * w + 1j * w * self.theta**2 / ye)
        deta = 1j * w * eta
        v = self.theta * deta / ye
        return {
            "eta": eta, "voltage_v": v,
            "displacement_m": abs(self.tip_factor * eta),
            "p_mech_loss_w": 0.5 * 2.0 * z * wn * abs(deta) ** 2,
            "p_delivered_w": 0.5 * abs(v) ** 2 / self.load_resistance_ohm,
            "p_in_force_w": 0.5 * float(np.real(force * np.conj(deta))),
        }

    def optimal_load_ohm(self, frequency_hz: float) -> float:
        """Load that maximises delivered power at this excitation frequency."""
        def neg(logr):
            return -self.with_load(10.0**logr).steady_state(frequency_hz, 1.0)["p_delivered_w"]
        res = minimize_scalar(neg, bounds=(0.0, 9.0), method="bounded",
                              options={"xatol": 1e-6})
        return float(10.0**res.x)

    def simulate(self, time_s, base_accel=None, initial_state=(0.0, 0.0, 0.0),
                 max_step_s=None):
        """Integrate (LSODA handles the stiff small-R*Cp case). Returns (t, eta, eta', v)."""
        t_eval = np.asarray(time_s, dtype=float)
        if t_eval.ndim != 1 or len(t_eval) < 2 or np.any(np.diff(t_eval) <= 0):
            raise ValueError("time_s must be a strictly increasing 1-D array")
        if base_accel is None:
            def a_fn(t):
                return 0.0
        elif callable(base_accel):
            a_fn = base_accel
        else:
            def a_fn(t, a=float(base_accel)):
                return a
        wn, z, th, cp, r, g = (self.omega_n, self.damping_ratio, self.theta,
                               self.capacitance_f, self.load_resistance_ohm, self.forcing_factor)

        def rhs(t, s):
            eta, deta, v = s
            dd = -g * a_fn(t) - 2.0 * z * wn * deta - wn**2 * eta - th * v
            dv = (th * deta - v / r) / cp
            return (deta, dd, dv)

        sol = solve_ivp(rhs, (t_eval[0], t_eval[-1]), initial_state, t_eval=t_eval,
                        method="LSODA", rtol=1e-9, atol=1e-13,
                        max_step=np.inf if max_step_s is None else float(max_step_s))
        if not sol.success:
            raise RuntimeError(sol.message)
        eta, deta, v = sol.y
        return t_eval, eta, deta, v


@dataclass(frozen=True)
class MultiModePiezo:
    """N bending modes sharing one electrode pair (phasor steady state, resistive load).

    eta_r'' + 2 z_r w_r eta_r' + w_r^2 eta_r + theta_r v = -gamma_r a
    Cp v' + v / R = sum_r theta_r eta_r'
    Signs are kept: theta_r * gamma_r decides whether neighbouring modes add or cancel."""
    omegas: tuple[float, ...]
    zetas: tuple[float, ...]
    thetas: tuple[float, ...]
    gammas: tuple[float, ...]
    phi_ls: tuple[float, ...]
    capacitance_f: float
    load_resistance_ohm: float
    root_strain_per_eta: tuple[float, ...] = ()   # outer-surface strain at the root per eta_r

    @property
    def frequencies_hz(self) -> list[float]:
        return [w / (2.0 * np.pi) for w in self.omegas]

    def steady_state(self, frequency_hz: float, base_accel_amplitude: float) -> dict:
        w = 2.0 * np.pi * frequency_hz
        wr, z, th, g = (np.asarray(v) for v in (self.omegas, self.zetas, self.thetas,
                                                 self.gammas))
        den = wr**2 - w**2 + 2j * z * wr * w
        ye = 1.0 / self.load_resistance_ohm + 1j * w * self.capacitance_f
        force = -g * base_accel_amplitude
        v = np.sum(1j * w * th * force / den) / (ye + np.sum(1j * w * th**2 / den))
        eta = (force - th * v) / den
        deta = 1j * w * eta
        tip = complex(np.sum(np.asarray(self.phi_ls) * eta))
        return {
            "voltage_v": complex(v), "eta": eta, "displacement_m": abs(tip),
            "root_strain": (abs(complex(np.sum(np.asarray(self.root_strain_per_eta) * eta)))
                            if self.root_strain_per_eta else float("nan")),
            "p_mech_loss_w": float(np.sum(0.5 * 2.0 * z * wr * np.abs(deta) ** 2)),
            "p_delivered_w": 0.5 * abs(v) ** 2 / self.load_resistance_ohm,
            "p_in_force_w": float(np.sum(0.5 * np.real(force * np.conj(deta)))),
        }


@dataclass(frozen=True)
class PiezoCantilever:
    """A cantilever fully covered by piezo layer(s), with a tip mass."""

    piezo: PiezoMaterial
    substrate: StructuralMaterial
    length_m: float
    width_m: float
    piezo_thickness_m: float          # per piezo layer
    substrate_thickness_m: float
    tip_mass_kg: float
    layout: str = "bimorph_series"
    damping_ratio: float = 0.027

    def __post_init__(self):
        if self.layout not in LAYOUTS:
            raise ValueError(f"layout must be one of {LAYOUTS}")
        for name in ("length_m", "width_m", "piezo_thickness_m"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be > 0")
        if self.substrate_thickness_m < 0 or self.tip_mass_kg < 0 or self.damping_ratio <= 0:
            raise ValueError("substrate thickness and tip mass must be >= 0, damping > 0")

    # ---------------------------------------------------------- cross-section
    @cached_property
    def section(self) -> dict:
        """Bending stiffness EI [N m^2], mass per length [kg/m], and the distance
        from the neutral axis to the centre of a piezo layer h_pc [m]."""
        b, hp, hs = self.width_m, self.piezo_thickness_m, self.substrate_thickness_m
        yp, ys = self.piezo.youngs_modulus_pa, self.substrate.youngs_modulus_pa
        if self.layout == "unimorph":
            layers = [(0.0, hs, ys, self.substrate.density_kg_m3),
                      (hs, hs + hp, yp, self.piezo.density_kg_m3)]
        else:
            layers = [(0.0, hp, yp, self.piezo.density_kg_m3),
                      (hp, hp + hs, ys, self.substrate.density_kg_m3),
                      (hp + hs, 2 * hp + hs, yp, self.piezo.density_kg_m3)]
        layers = [ly for ly in layers if ly[1] > ly[0]]
        ea = sum(y * (z1 - z0) for z0, z1, y, _ in layers)
        zn = sum(y * (z1 - z0) * (z0 + z1) / 2 for z0, z1, y, _ in layers) / ea
        ei = b * sum(y * ((z1 - z0) ** 3 / 12 + (z1 - z0) * ((z0 + z1) / 2 - zn) ** 2)
                     for z0, z1, y, _ in layers)
        mass = b * sum(rho * (z1 - z0) for z0, z1, _, rho in layers)
        pz = layers[-1]                      # the top piezo layer
        h_pc = abs((pz[0] + pz[1]) / 2 - zn)
        return {"EI": ei, "m": mass, "h_pc": h_pc, "neutral_axis_m": zn,
                "c_outer": abs(pz[1] - zn)}  # neutral axis -> outer piezo surface

    @property
    def beam_mass_kg(self) -> float:
        return self.section["m"] * self.length_m

    # ---------------------------------------------------------- modal solution
    @cached_property
    def _mode(self) -> dict:
        L, ei, m = self.length_m, self.section["EI"], self.section["m"]
        mu = self.tip_mass_kg / (m * L)

        def char(lam):
            return (1 + np.cos(lam) * np.cosh(lam)
                    + lam * mu * (np.cos(lam) * np.sinh(lam) - np.sin(lam) * np.cosh(lam)))

        lam = brentq(char, 1e-6, 1.88, xtol=1e-14)
        w = lam**2 / L**2 * np.sqrt(ei / m)
        sig = ((np.sin(lam) - np.sinh(lam) + lam * mu * (np.cos(lam) - np.cosh(lam)))
               / (np.cos(lam) + np.cosh(lam) - lam * mu * (np.sin(lam) - np.sinh(lam))))
        x = np.linspace(0.0, L, 4001)
        s = lam * x / L
        phi0 = np.cos(s) - np.cosh(s) + sig * (np.sin(s) - np.sinh(s))
        dphi0_l = lam / L * (-np.sin(lam) - np.sinh(lam) + sig * (np.cos(lam) - np.cosh(lam)))
        norm = m * simpson(phi0**2, x=x) + self.tip_mass_kg * phi0[-1] ** 2
        a = 1.0 / np.sqrt(norm)
        return {"lambda": lam, "omega": w, "phi_L": a * phi0[-1], "dphi_L": a * dphi0_l,
                "phi0_L": phi0[-1],
                "gamma": m * a * simpson(phi0, x=x) + self.tip_mass_kg * a * phi0[-1]}

    def modes(self, n: int) -> list[dict]:
        """First n bending modes (signed, mass-normalised), tip mass included.

        Roots of the clamped-free-with-tip-mass characteristic equation are found by a
        sign scan of char/cosh (bounded), then refined with brentq."""
        if n < 1:
            raise ValueError("need at least one mode")
        L, ei, m = self.length_m, self.section["EI"], self.section["m"]
        mu = self.tip_mass_kg / (m * L)

        def char(lam):
            c, s_, th = np.cos(lam), np.sin(lam), np.tanh(lam)
            return 1.0 / np.cosh(lam) + c + lam * mu * (c * th - s_)

        grid = np.linspace(1e-6, (n + 1.5) * np.pi, 4000 * (n + 2))
        vals = char(grid)
        roots = [brentq(char, grid[i], grid[i + 1], xtol=1e-14)
                 for i in np.nonzero(np.sign(vals[:-1]) * np.sign(vals[1:]) < 0)[0]][:n]
        if len(roots) < n:
            raise RuntimeError("mode search failed")
        x = np.linspace(0.0, L, 8001)
        out = []
        for lam in roots:
            sig = ((np.sin(lam) - np.sinh(lam) + lam * mu * (np.cos(lam) - np.cosh(lam)))
                   / (np.cos(lam) + np.cosh(lam) - lam * mu * (np.sin(lam) - np.sinh(lam))))
            sx = lam * x / L
            phi0 = np.cos(sx) - np.cosh(sx) + sig * (np.sin(sx) - np.sinh(sx))
            dphi0_l = lam / L * (-np.sin(lam) - np.sinh(lam) + sig * (np.cos(lam) - np.cosh(lam)))
            a = 1.0 / np.sqrt(m * simpson(phi0**2, x=x) + self.tip_mass_kg * phi0[-1] ** 2)
            out.append({"lambda": float(lam), "omega": float(lam**2 / L**2 * np.sqrt(ei / m)),
                        "phi_L": float(a * phi0[-1]), "dphi_L": float(a * dphi0_l),
                        "curv0": float(-2.0 * a * (lam / L) ** 2),
                        "gamma": float(m * a * simpson(phi0, x=x)
                                       + self.tip_mass_kg * a * phi0[-1])})
        return out

    def multimode(self, load_resistance_ohm: float, n: int,
                  damping_ratios: tuple[float, ...] | None = None) -> MultiModePiezo:
        """Erturk & Inman multi-mode model (same damping ratio for all modes unless given)."""
        md, sec, pz = self.modes(n), self.section, self.piezo
        k = {"bimorph_series": (1.0, 0.5), "bimorph_parallel": (2.0, 2.0),
             "unimorph": (1.0, 1.0)}[self.layout]
        cp = k[1] * pz.permittivity_f_m * self.width_m * self.length_m / self.piezo_thickness_m
        zs = damping_ratios or tuple(self.damping_ratio for _ in md)
        if len(zs) != n:
            raise ValueError("one damping ratio per mode")
        return MultiModePiezo(
            tuple(d["omega"] for d in md), tuple(float(z) for z in zs),
            tuple(k[0] * pz.e31_c_per_m2 * self.width_m * sec["h_pc"] * d["dphi_L"] for d in md),
            tuple(d["gamma"] for d in md), tuple(d["phi_L"] for d in md), float(cp),
            float(load_resistance_ohm), tuple(d["curv0"] * sec["c_outer"] for d in md))

    @property
    def natural_frequency_hz(self) -> float:
        return float(self._mode["omega"] / (2.0 * np.pi))

    @property
    def root_strain_per_tip(self) -> float:
        """Peak surface strain in the outer piezo layer at the clamped root, per metre of
        tip displacement: |phi''(0)| c_outer / |phi(L)| with phi''(0) = -2 (lambda/L)^2
        for the clamped-free mode (the curvature is largest at the root)."""
        md = self._mode
        return float(2.0 * (md["lambda"] / self.length_m) ** 2 * self.section["c_outer"]
                     / abs(md["phi0_L"]))

    def harvester(self, load_resistance_ohm: float) -> PiezoHarvester:
        md, sec, pz = self._mode, self.section, self.piezo
        theta1 = pz.e31_c_per_m2 * self.width_m * sec["h_pc"] * md["dphi_L"]
        cp1 = pz.permittivity_f_m * self.width_m * self.length_m / self.piezo_thickness_m
        theta, cp = {"bimorph_series": (theta1, cp1 / 2),
                     "bimorph_parallel": (2 * theta1, 2 * cp1),
                     "unimorph": (theta1, cp1)}[self.layout]
        # Signs of theta/gamma depend on mode-shape orientation only; power does not.
        return PiezoHarvester(self.natural_frequency_hz, self.damping_ratio, float(abs(theta)),
                              float(cp), float(abs(md["gamma"])), float(abs(md["phi_L"])),
                              float(load_resistance_ohm))

    # ---------------------------------------------------------- design helpers
    def tip_mass_for(self, target_hz: float) -> float:
        """Tip mass [kg] that puts the short-circuit resonance at target_hz."""
        from dataclasses import replace

        def f(mt):
            return replace(self, tip_mass_kg=mt).natural_frequency_hz - target_hz
        if f(0.0) < 0:
            raise ValueError(
                f"{target_hz:g} Hz is above this beam's frequency with no tip mass "
                f"({replace(self, tip_mass_kg=0.0).natural_frequency_hz:.4g} Hz); "
                "shorten or thicken the beam")
        hi = max(self.tip_mass_kg, 1e-4)
        while f(hi) > 0:
            hi *= 2
            if hi > 1e3:
                raise ValueError("target frequency needs an unrealistic tip mass")
        return float(brentq(f, 0.0, hi, xtol=1e-12))

    def length_for(self, target_hz: float) -> float:
        """Beam length [m] that puts the short-circuit resonance at target_hz."""
        from dataclasses import replace

        def f(length):
            return replace(self, length_m=length).natural_frequency_hz - target_hz
        lo, hi = 1e-4, 2.0
        if f(lo) < 0 or f(hi) > 0:
            raise ValueError("no beam length between 0.1 mm and 2 m reaches that frequency")
        return float(brentq(f, lo, hi, xtol=1e-9))
