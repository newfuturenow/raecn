"""Scenarios: every adjustable knob in one place, plus sweeps over many of them.

A Scenario describes the environment (vibration level/frequency or a shock),
the transducer and the load. Two transducers are available:

* transducer="electromagnetic": tuned mass-spring-damper (resonant frequency, Q,
  mass) + magnet/coil (Bl, coil R and L) + optional coil drive voltage.
* transducer="piezo": a piezoelectric cantilever defined by its materials and
  geometry (validated against Erturk & Inman 2009). Its resonant frequency
  follows from the geometry; resonant_freq_hz / quality_factor / mass_g and the
  coil fields are ignored. The coil drive does not apply to piezo.

Two ways to evaluate:
* method="phasor": exact steady-state result for sinusoidal inputs, instant --
  use for large sweeps. Inputs at different frequencies are superposed
  (valid because the model is linear; cross-terms average to zero).
* method="time":   full time-domain simulation with transients and the
  per-sample energy ledger (balance error reported). Required for shocks.

Preset numbers come from earlier project notes (950 Hz mining farm, 800 Hz
server rack). Device parameters and the pallet-drop shock level are
ILLUSTRATIVE placeholders, not measurements.
"""
from __future__ import annotations

import itertools
import json
from dataclasses import asdict, dataclass, replace

import numpy as np

from raecn import __version__, engine
from raecn.materials import (
    EM_TEMPERATURE_SOURCE,
    NDFEB_N_MAX_C,
    PIEZO_MATERIALS,
    PVDF_TEMPERATURE_NOTE,
    PZT_STRAIN_NOTE,
    SUBSTRATES,
    PiezoMaterial,
    em_temperature_factors,
)
from raecn.models.electromagnetic import ElectromagneticHarvester
from raecn.models.mechanical import MassSpringDamper
from raecn.models.piezo import PiezoCantilever, PiezoHarvester
from raecn.pipeline import SimulationResult
from raecn.signals import Signal, SignalBus, sources

G0 = 9.80665  # standard gravity, for "per g" figures


@dataclass(frozen=True)
class Scenario:
    name: str = "custom"
    # environment / energy input
    vibration_shape: str = "sine"           # "sine" or "shock"
    vibration_accel_m_s2: float = 0.5       # sine amplitude, or shock peak
    vibration_freq_hz: float = 950.0        # sine only
    vibration_drift_pct: float = 0.0        # sine only: speed wanders slowly +-this %
    shock_width_ms: float = 10.0            # shock only
    temperature_c: float = 25.0             # ambient; drives reported material data
    use_temperature_data: bool = True       # apply each material's reported T curves
    piezo_modes: int = 1                    # bending modes in steady-state sine runs (1-4)
    max_stroke_mm: float = 0.0              # room to move (+-), 0 = not checked
    bistable_well_mm: float = 0.0           # >0: two wells at +-this tip position
    air_drag_ns2_m2: float = 0.0            # c2: drag force c2*|v|*v on the tip/mass
    # harvester
    resonant_freq_hz: float = 950.0
    quality_factor: float = 50.0            # mechanical Q (before electrical loading)
    mass_g: float = 10.0
    # electromagnetic stage
    coupling_bl: float = 10.0               # N/A (= V*s/m)
    coil_resistance_ohm: float = 50.0
    coil_inductance_mh: float = 1.0
    load_resistance_ohm: float = 50.0
    # electromagnetic input (voltage source in series with the coil)
    em_drive_voltage_v: float = 0.0
    em_drive_freq_hz: float | None = None   # None -> same as vibration frequency
    # transducer choice and piezo cantilever (used when transducer == "piezo")
    transducer: str = "electromagnetic"     # "electromagnetic" or "piezo"
    piezo_material: str = "PZT-5A"
    substrate_material: str = "Brass"
    piezo_layout: str = "bimorph_series"    # bimorph_series, bimorph_parallel, unimorph
    beam_length_mm: float = 50.8
    beam_width_mm: float = 31.8
    piezo_thickness_mm: float = 0.26        # per piezo layer
    substrate_thickness_mm: float = 0.14
    tip_mass_g: float = 12.0
    piezo_damping_ratio: float = 0.027
    # real-world inputs: vibration_shape "random" (flat PSD band) or "recording"
    random_psd: float = 0.01                # one-sided, (m/s^2)^2/Hz
    random_f_lo_hz: float = 20.0
    random_f_hi_hz: float = 2000.0
    random_duration_s: float = 2.0
    random_seed: int = 1
    # output circuit: "resistor", "rectifier" (full bridge + storage C), "sshi" (piezo)
    output_circuit: str = "resistor"        # rectifier modes use load_resistance_ohm as DC load
    diode_drop_v: float = 0.3               # per diode (illustrative Schottky-like default)
    storage_capacitance_uf: float = 10.0
    storage_initial_v: float = 0.0
    charging_only: bool = False             # no DC load: watch the storage capacitor charge
    charge_target_v: float = 3.3
    inversion_quality: float = 0.7          # SSHI inversion ratio gamma (illustrative)
    sim_duration_s: float = 0.0             # 0 = automatic
    # nonlinearity, manufacturing spread and temperature (user-supplied coefficients)
    duffing_beta_per_mm2: float = 0.0       # stiffness change per mm^2 of tip motion (+ hardens)
    piezo_d31_scale: float = 1.0
    piezo_youngs_scale: float = 1.0
    piezo_eps_scale: float = 1.0
    tc_d31_pct_per_c: float = 0.0           # % change per degree C away from 25 C
    tc_youngs_pct_per_c: float = 0.0
    tc_eps_pct_per_c: float = 0.0
    tc_stiffness_pct_per_c: float = 0.0     # electromagnetic spring
    # power manager after the rectifier: regulator with on/off thresholds feeding a device
    pm_enabled: bool = False
    pm_on_v: float = 3.3                    # switches on when storage reaches this
    pm_off_v: float = 2.2                   # ...and off when it falls to this
    pm_load_power_uw: float = 100.0         # device power while running (user input)
    pm_efficiency: float = 0.8              # regulator efficiency (illustrative)
    pm_quiescent_ua: float = 0.5            # always-on regulator draw (illustrative)

    @property
    def is_piezo(self) -> bool:
        if self.transducer not in ("electromagnetic", "piezo"):
            raise ValueError("transducer must be 'electromagnetic' or 'piezo'")
        return self.transducer == "piezo"

    def _tf(self, pct_per_c: float) -> float:
        return 1.0 + pct_per_c / 100.0 * (self.temperature_c - 25.0)

    def piezo_material_effective(self) -> PiezoMaterial:
        """Library material with manufacturing scale factors and temperature coefficients."""
        m = PIEZO_MATERIALS[self.piezo_material]
        if self.use_temperature_data:
            m = m.at_temperature(self.temperature_c)
        f_d = self.piezo_d31_scale * self._tf(self.tc_d31_pct_per_c)
        f_y = self.piezo_youngs_scale * self._tf(self.tc_youngs_pct_per_c)
        f_e = self.piezo_eps_scale * self._tf(self.tc_eps_pct_per_c)
        if min(f_d, f_y, f_e) <= 0:
            raise ValueError("material scale/temperature factors must stay positive")
        if (f_d, f_y, f_e) == (1.0, 1.0, 1.0):
            return m
        return replace(m, d31_c_per_n=m.d31_c_per_n * f_d,
                       youngs_modulus_pa=m.youngs_modulus_pa * f_y,
                       eps33_bar_rel=m.eps33_bar_rel * f_e)

    def substrate_effective(self):
        sub = SUBSTRATES[self.substrate_material]
        return sub.at_temperature(self.temperature_c) if self.use_temperature_data else sub

    def cantilever(self) -> PiezoCantilever:
        return PiezoCantilever(
            self.piezo_material_effective(), self.substrate_effective(),
            self.beam_length_mm / 1000.0, self.beam_width_mm / 1000.0,
            self.piezo_thickness_mm / 1000.0, self.substrate_thickness_mm / 1000.0,
            self.tip_mass_g / 1000.0, self.piezo_layout, self.piezo_damping_ratio)

    def piezo_harvester(self) -> PiezoHarvester:
        return self.cantilever().harvester(self.load_resistance_ohm)

    @property
    def natural_frequency_hz(self) -> float:
        """Resonant frequency of the device (piezo: short-circuit, from geometry)."""
        if self.is_piezo:
            return self.cantilever().natural_frequency_hz
        return self.resonant_freq_hz * float(np.sqrt(self._tf(self.tc_stiffness_pct_per_c)))

    def harvester(self) -> ElectromagneticHarvester:
        mech = MassSpringDamper.from_frequency(self.mass_g / 1000.0, self.resonant_freq_hz,
                                               self.quality_factor)
        k_scale = self._tf(self.tc_stiffness_pct_per_c)
        if k_scale <= 0:
            raise ValueError("stiffness temperature factor must stay positive")
        if k_scale != 1.0:
            mech = MassSpringDamper(mech.mass_kg, mech.damping_n_s_m, mech.stiffness_n_m * k_scale)
        f_bl, f_r = (em_temperature_factors(self.temperature_c) if self.use_temperature_data
                     else (1.0, 1.0))
        return ElectromagneticHarvester(mech, self.coupling_bl * f_bl,
                                        self.coil_resistance_ohm * f_r,
                                        self.coil_inductance_mh / 1000.0,
                                        self.load_resistance_ohm)

    @property
    def drive_freq_hz(self) -> float:
        return self.em_drive_freq_hz or self.vibration_freq_hz


PRESETS = {
    "Crypto mining farm": Scenario(name="Crypto mining farm", vibration_freq_hz=950.0,
                                   resonant_freq_hz=950.0, temperature_c=75.0),
    "Server rack": Scenario(name="Server rack", vibration_freq_hz=800.0,
                            resonant_freq_hz=800.0, vibration_accel_m_s2=0.3),
    "Pallet drop (shock)": Scenario(name="Pallet drop (shock)", vibration_shape="shock",
                                    vibration_accel_m_s2=50.0, shock_width_ms=10.0,
                                    resonant_freq_hz=100.0, quality_factor=20.0,
                                    mass_g=20.0),
    "Mistuned (800 Hz input, 950 Hz device)": Scenario(
        name="Mistuned", vibration_freq_hz=800.0, resonant_freq_hz=950.0),
    # Beeby et al., J. Micromech. Microeng. 17 (2007) 1257, coil C. Coupling identified from the
    # published Q_e (Khan et al. 2014 method); 0.59 m/s^2 taken as RMS. Partial validation:
    # see docs/VALIDATION.md (shape and efficiency match; absolute power 38-51% low at the
    # measured loads, ~34% low at the best load).
    "Magnet & coil: Beeby 2007 micro-generator (52 Hz)": Scenario(
        name="Beeby 2007 micro-generator", mass_g=0.66, resonant_freq_hz=53.2,
        quality_factor=232.0, coupling_bl=0.5164618590158621 * 2300 / 600,
        coil_resistance_ohm=1500.0, coil_inductance_mh=0.0, load_resistance_ohm=4000.0,
        vibration_freq_hz=53.2, vibration_accel_m_s2=0.59 * 2**0.5),
    "EM drive only (no vibration)": Scenario(name="EM drive only", vibration_accel_m_s2=0.0,
                                             em_drive_voltage_v=0.1),
    # Piezo. The first reproduces a published experiment (1 g = 9.81 m/s^2).
    "Piezo: validated bimorph (Erturk & Inman 2009)": Scenario(
        name="Validated piezo bimorph", transducer="piezo", vibration_accel_m_s2=9.81,
        vibration_freq_hz=45.6, load_resistance_ohm=35e3),
    # Second experiment: no tip mass (Erturk & Inman 2011; zeta from loss factor 0.01748).
    "Piezo: validated 5H bimorph, no tip mass (502 Hz)": Scenario(
        name="Validated 5H bimorph, no tip mass", transducer="piezo",
        piezo_material="PZT-5H (E&I bimorph)", beam_length_mm=24.53, beam_width_mm=6.4,
        piezo_thickness_mm=0.265, substrate_thickness_mm=0.14, tip_mass_g=0.0,
        piezo_damping_ratio=0.00874, vibration_accel_m_s2=9.81, vibration_freq_hz=502.6,
        load_resistance_ohm=470.0),
    # Two wells at +-1 mm: at 40 m/s^2 it snaps through on every half cycle (large orbits).
    "Piezo: bistable bimorph, snapping (40 Hz)": Scenario(
        name="Bistable bimorph", transducer="piezo", bistable_well_mm=1.0,
        vibration_accel_m_s2=40.0, vibration_freq_hz=40.0, load_resistance_ohm=35e3,
        sim_duration_s=3.0),
    "Piezo: PZT-5H on the mining farm (950 Hz, 75 C)": Scenario(
        name="Piezo mining farm", transducer="piezo", piezo_material="PZT-5H",
        beam_length_mm=10.0, beam_width_mm=10.0, piezo_thickness_mm=0.2,
        substrate_thickness_mm=0.1, tip_mass_g=0.45, vibration_freq_hz=950.0,
        temperature_c=75.0, load_resistance_ohm=8400.0),
    "Piezo: PVDF strip (60 Hz)": Scenario(
        name="PVDF strip", transducer="piezo", piezo_material="PVDF film",
        substrate_material="Aluminium", piezo_layout="unimorph", beam_length_mm=30.0,
        beam_width_mm=15.0, piezo_thickness_mm=0.052, substrate_thickness_mm=0.1,
        tip_mass_g=0.04, piezo_damping_ratio=0.02, vibration_accel_m_s2=2.0,
        vibration_freq_hz=60.0, load_resistance_ohm=2.9e6),
}


def tuned(s: Scenario) -> Scenario:
    """Move the device resonance onto the vibration frequency.

    Electromagnetic: set resonant_freq_hz. Piezo: solve the tip mass; if even
    zero tip mass is too heavy/slow, remove it and solve the beam length."""
    if not s.is_piezo:   # undo any temperature shift of the spring
        return replace(s, resonant_freq_hz=s.vibration_freq_hz
                       / float(np.sqrt(s._tf(s.tc_stiffness_pct_per_c))))
    beam = s.cantilever()
    try:
        return replace(s, tip_mass_g=beam.tip_mass_for(s.vibration_freq_hz) * 1000.0)
    except ValueError:
        light = replace(beam, tip_mass_kg=0.0)
        return replace(s, tip_mass_g=0.0,
                       beam_length_mm=light.length_for(s.vibration_freq_hz) * 1000.0)


def matched_load_ohm(s: Scenario) -> float:
    """Load resistance that maximises delivered power for this scenario.

    Resistor: exact optimum. Piezo + rectifier/SSHI: weak-coupling optimum
    R = pi / (w Cp (1 - gamma)), gamma = -1 for a plain bridge (approximate when
    coupling is strong). EM + rectifier: the resistive optimum (approximate)."""
    if s.is_piezo:
        h = s.piezo_harvester()
        if s.output_circuit == "resistor":
            return h.optimal_load_ohm(s.vibration_freq_hz)
        g = -1.0 if s.output_circuit == "rectifier" else s.inversion_quality
        return float(np.pi / (2 * np.pi * s.vibration_freq_hz * h.capacitance_f * (1 - g)))
    return s.harvester().optimal_load_ohm


def temperature_notes(s: Scenario) -> list[str]:
    """What the temperature setting does to the materials, and where the data runs out."""
    if s.temperature_c == 25.0:
        return []
    if not s.is_piezo:
        if not s.use_temperature_data:
            return ["Reported temperature data is switched off, so the coil and magnet keep "
                    "their 25 °C values (plus any coefficients you entered)."]
        f_bl, f_r = em_temperature_factors(s.temperature_c)
        out = [f"At {s.temperature_c:g} °C the coil resistance is {100 * (f_r - 1):+.0f}% and "
               f"the magnet coupling (Bl) {100 * (f_bl - 1):+.0f}% versus 25 °C. "
               + EM_TEMPERATURE_SOURCE]
        if s.temperature_c > NDFEB_N_MAX_C:
            out.append(f"{s.temperature_c:g} °C is above the {NDFEB_N_MAX_C:g} °C rating of "
                       "standard N-grade NdFeB magnets: they can lose strength permanently. "
                       "High-temperature grades (H, SH, UH) are rated to 120-180 °C.")
        return out
    mat = PIEZO_MATERIALS[s.piezo_material]
    if not s.use_temperature_data:
        return ["Reported temperature data is switched off, so the materials keep their "
                "25 °C values (plus any coefficients you entered)."]
    out = []
    td = mat.temperature
    if td is None:
        out.append(PVDF_TEMPERATURE_NOTE if mat.name == "PVDF film" else
                   f"No reported temperature data for {mat.name}; 25 °C values are used.")
    elif not td.in_range(s.temperature_c):
        lo, hi = td.range_c
        out.append(f"{s.temperature_c:g} °C is outside the reported data for {mat.name} "
                   f"({lo:g} to {hi:g} °C), so its {hi if s.temperature_c > hi else lo:g} °C "
                   "values are used. Treat results as rough.")
    else:
        eff = mat.at_temperature(s.temperature_c)
        tag = "" if td.confidence == "reported" else ", approximate"
        out.append(f"At {s.temperature_c:g} °C, {mat.name}'s d31 is "
                   f"{100 * (eff.d31_c_per_n / mat.d31_c_per_n - 1):+.0f}% and its "
                   f"permittivity {100 * (eff.eps33_t_rel / mat.eps33_t_rel - 1):+.0f}% versus "
                   f"25 °C (reported data{tag}).")
    return out


def warnings(s: Scenario) -> list[str]:
    """Plain-language validity warnings (materials, temperature, model limits)."""
    out = []
    if not s.is_piezo:
        out += temperature_notes(s)
    if s.is_piezo:
        mat = PIEZO_MATERIALS[s.piezo_material]
        out += temperature_notes(s)
        if mat.confidence == "approximate":
            out.append(f"{mat.name} values are approximate. Check them against the "
                       "supplier datasheet before trusting the numbers.")
        if mat.max_temp_c is not None:
            if mat.max_temp_kind == "Curie":
                limit = 0.5 * mat.max_temp_c
                if s.temperature_c >= limit:
                    out.append(
                        f"{s.temperature_c:g} °C is at or above half of {mat.name}'s Curie "
                        f"temperature ({mat.max_temp_c:g} °C). As a rule of thumb, "
                        "performance drifts and depoling risk grows above that.")
            elif s.temperature_c >= mat.max_temp_c:
                out.append(f"{s.temperature_c:g} °C exceeds {mat.name}'s maximum operating "
                           f"temperature ({mat.max_temp_c:g} °C).")
            elif s.temperature_c >= mat.max_temp_c - 25:
                out.append(f"{s.temperature_c:g} °C is within 25 °C of {mat.name}'s maximum "
                           f"operating temperature ({mat.max_temp_c:g} °C). Expect drift.")
        if mat.min_temp_c is not None and s.temperature_c < mat.min_temp_c:
            out.append(f"{s.temperature_c:g} °C is below {mat.name}'s minimum operating "
                       f"temperature ({mat.min_temp_c:g} °C).")
        if s.piezo_modes > 1 and not phasor_applies(s):
            out.append("Higher bending modes are only included for a steady sine into a "
                       "resistor. This run uses the first mode only.")
        if s.em_drive_voltage_v:
            out.append("The coil drive doesn't apply to a piezo harvester and is ignored.")
    if s.output_circuit != "resistor" and s.vibration_shape == "sine":
        v_oc = open_circuit_voltage(s)
        if v_oc < 2 * s.diode_drop_v:
            out.append(f"The harvester's open-circuit voltage (~{v_oc:.3g} V peak) is below the "
                       f"two diode drops ({2 * s.diode_drop_v:.3g} V), so almost nothing gets "
                       "through the rectifier.")
        elif s.pm_enabled and v_oc - 2 * s.diode_drop_v < s.pm_on_v:
            out.append(f"The storage can charge to at most about {v_oc - 2 * s.diode_drop_v:.3g} V "
                       f"(open-circuit {v_oc:.3g} V minus the bridge), below the {s.pm_on_v:g} V "
                       "the regulator needs to start, so the device will never switch on. Use a "
                       "chip with a lower start voltage, more vibration, or a better-tuned "
                       "harvester.")
    if s.bistable_well_mm > 0:
        out.append(f"Bistable: the device rests in one of two wells at ±{s.bistable_well_mm:g} mm "
                   f"(small motion there runs at {np.sqrt(2) * s.natural_frequency_hz:.4g} Hz). "
                   "Strong enough shaking makes it snap between wells, which can be chaotic, "
                   "so results depend on the start and on run length."
                   + (" The spring nonlinearity setting is replaced by the two-well spring."
                      if s.duffing_beta_per_mm2 else ""))
    elif s.duffing_beta_per_mm2:
        out.append("Nonlinear spring: the result depends on how the frequency was reached. "
                   "Run an up/down sweep to see the jumps.")
    return out


def open_circuit_voltage(s: Scenario) -> float:
    """Peak open-circuit voltage at the vibration frequency (linear estimate)."""
    if s.is_piezo:
        h = s.piezo_harvester().with_load(1e12)
        return float(abs(h.steady_state(s.vibration_freq_hz, s.vibration_accel_m_s2)["voltage_v"]))
    h = s.harvester()
    open_coil = ElectromagneticHarvester(h.mechanics, h.coupling_bl_n_per_a, h.coil_resistance_ohm,
                                         0.0, 1e12)
    st = open_coil.steady_state(s.vibration_freq_hz, -h.mass_kg * s.vibration_accel_m_s2)
    return float(h.coupling_bl_n_per_a * abs(st["velocity_m_s"]))


def _metrics_template():
    return dict.fromkeys(
        ["p_in_vibration_w", "p_in_em_drive_w", "p_delivered_w", "p_mech_loss_w",
         "p_coil_loss_w", "efficiency", "displacement_peak_m", "load_voltage_rms_v",
         "energy_in_j", "energy_delivered_j", "energy_lost_j", "energy_stored_j",
         "balance_error", "p_diode_loss_w", "p_inversion_loss_w", "storage_v_final",
         "charge_time_s"], float("nan")) | {"p_diode_loss_w": 0.0, "p_inversion_loss_w": 0.0}


def _efficiency(delivered, inputs):
    total_in = sum(max(p, 0.0) for p in inputs)
    return delivered / total_in if total_in > 0 else 0.0


def _phasor_piezo(s: Scenario) -> dict:
    n = int(round(s.piezo_modes))
    if not 1 <= n <= 4:
        raise ValueError("piezo_modes must be 1 to 4")
    h = (s.cantilever().multimode(s.load_resistance_ohm, n) if n > 1
         else s.piezo_harvester())
    a = h.steady_state(s.vibration_freq_hz, s.vibration_accel_m_s2)
    r = _metrics_template()
    if n > 1:
        r["root_strain_ue"] = float(a["root_strain"] * 1e6)
    pin = a["p_in_force_w"]
    r.update(p_in_vibration_w=float(pin), p_in_em_drive_w=0.0,
             p_delivered_w=float(a["p_delivered_w"]), p_mech_loss_w=float(a["p_mech_loss_w"]),
             p_coil_loss_w=0.0, displacement_peak_m=float(a["displacement_m"]),
             load_voltage_rms_v=float(abs(a["voltage_v"]) / np.sqrt(2.0)),
             balance_error=abs(pin - a["p_delivered_w"] - a["p_mech_loss_w"])
             / max(abs(pin), 1e-300))
    r["efficiency"] = _efficiency(r["p_delivered_w"], [r["p_in_vibration_w"]])
    return r


def piezo_mode_frequencies(s: Scenario, n: int = 4) -> list[float]:
    """Short-circuit frequencies of the first n bending modes [Hz]."""
    return [d["omega"] / (2.0 * np.pi) for d in s.cantilever().modes(n)]


def phasor_applies(s: Scenario) -> bool:
    """Exact steady-state solution exists: sine input, resistive load, linear spring."""
    return (s.vibration_shape == "sine" and s.output_circuit == "resistor"
            and s.duffing_beta_per_mm2 == 0 and not s.bistable_well_mm > 0
            and not s.air_drag_ns2_m2 > 0)


def _phasor(s: Scenario) -> dict:
    if s.vibration_shape != "sine":
        raise ValueError("phasor method needs a sinusoidal input; use method='time'")
    if not phasor_applies(s):
        raise ValueError("phasor method needs a resistive load and a linear spring; "
                         "use method='time'")
    if s.is_piezo:
        return _phasor_piezo(s)
    h = s.harvester()
    r = _metrics_template()
    f_force = -h.mass_kg * s.vibration_accel_m_s2
    if s.em_drive_voltage_v and abs(s.drive_freq_hz - s.vibration_freq_hz) > 1e-9:
        a = h.steady_state(s.vibration_freq_hz, f_force, 0.0)
        b = h.steady_state(s.drive_freq_hz, 0.0, s.em_drive_voltage_v)
        parts = [a, b]
        disp_peak = abs(a["displacement_m"]) + abs(b["displacement_m"])  # upper bound
    else:
        a = h.steady_state(s.vibration_freq_hz, f_force, s.em_drive_voltage_v)
        parts = [a]
        disp_peak = abs(a["displacement_m"])
    def tot(key):
        return float(sum(p[key] for p in parts))
    r.update(
        p_in_vibration_w=tot("p_in_force_w"), p_in_em_drive_w=tot("p_in_drive_w"),
        p_delivered_w=tot("p_delivered_w"), p_mech_loss_w=tot("p_mech_loss_w"),
        p_coil_loss_w=tot("p_coil_loss_w"), displacement_peak_m=float(disp_peak),
        load_voltage_rms_v=float(np.sqrt(tot("p_delivered_w") * h.load_resistance_ohm)),
        balance_error=abs(tot("p_in_force_w") + tot("p_in_drive_w") - tot("p_delivered_w")
                          - tot("p_mech_loss_w") - tot("p_coil_loss_w"))
        / max(abs(tot("p_in_force_w")) + abs(tot("p_in_drive_w")), 1e-300),
    )
    r["efficiency"] = _efficiency(r["p_delivered_w"], [r["p_in_vibration_w"],
                                                       r["p_in_em_drive_w"]])
    return r


def plant_and_circuit(s: Scenario) -> tuple[engine.Plant, engine.Circuit]:
    """Translate a scenario into the engine's plant and output circuit."""
    beta = s.duffing_beta_per_mm2 * 1e6          # per mm^2 -> per m^2
    sign = 1.0
    if s.bistable_well_mm > 0:                   # wells where beta * x^2 = 1
        beta, sign = 1.0 / (s.bistable_well_mm * 1e-3) ** 2, -1.0
    if s.is_piezo:
        h = s.piezo_harvester()
        plant = engine.Plant("piezo", 1.0, 2.0 * h.damping_ratio * h.omega_n, h.omega_n**2,
                             h.forcing_factor, tip=h.tip_factor, beta_m2=beta,
                             linear_sign=sign, drag=s.air_drag_ns2_m2, theta=h.theta,
                             cp=h.capacitance_f)
    else:
        if s.output_circuit == "sshi":
            raise ValueError("SSHI applies to piezo harvesters only")
        h = s.harvester()
        m = h.mechanics
        plant = engine.Plant("em", m.mass_kg, m.damping_n_s_m, m.stiffness_n_m, m.mass_kg,
                             beta_m2=beta, linear_sign=sign, drag=s.air_drag_ns2_m2,
                             bl=h.coupling_bl_n_per_a,
                             coil_r=h.coil_resistance_ohm, coil_l=h.coil_inductance_h)
    circuit = engine.Circuit(
        s.output_circuit, load_ohm=s.load_resistance_ohm, diode_v=s.diode_drop_v,
        storage_f=s.storage_capacitance_uf * 1e-6, storage_v0=s.storage_initial_v,
        dc_load_ohm=0.0 if (s.charging_only or s.pm_enabled) else s.load_resistance_ohm,
        inversion=s.inversion_quality,
        pm_power_w=s.pm_load_power_uw * 1e-6 if s.pm_enabled else 0.0,
        pm_on_v=s.pm_on_v, pm_off_v=s.pm_off_v, pm_efficiency=s.pm_efficiency,
        pm_quiescent_a=s.pm_quiescent_ua * 1e-6 if s.pm_enabled else 0.0)
    return plant, circuit


def _tau(s: Scenario, plant: engine.Plant) -> float:
    """Amplitude decay time constant of the mechanics (conservative)."""
    c = plant.damping
    if plant.kind == "em" and s.output_circuit == "resistor":
        c += plant.bl**2 / (plant.coil_r + s.load_resistance_ohm)
    return 2.0 * plant.mass / c


def simulate(s: Scenario, recording=None, max_settle_s: float = 3.0, measure_cycles: int = 50,
             samples_per_cycle: int = 60, max_points: int = 60000
             ) -> tuple[SimulationResult, dict]:
    """Time-domain run through the unified engine. Returns (bus + ledger, metrics).

    recording: for vibration_shape == "recording", a callable from
    sources.from_samples (e.g. built from parse_recording_csv)."""
    plant, circuit = plant_and_circuit(s)
    tau = _tau(s, plant)
    freqs = [s.natural_frequency_hz]
    if s.bistable_well_mm > 0:
        freqs.append(np.sqrt(2.0) * s.natural_frequency_hz)   # small motion inside a well
    if s.is_piezo:
        freqs.append(s.piezo_harvester().open_circuit_frequency_hz)
    drive = None
    shape = s.vibration_shape
    settle = min(10.0 * tau, max_settle_s)
    pm_on = s.pm_enabled and circuit.kind != "resistor"
    if circuit.kind != "resistor" and not s.charging_only and not pm_on:
        tau_store = s.load_resistance_ohm * circuit.storage_f
        settle = min(max(settle, 5.0 * tau_store), max_settle_s)
    if shape == "sine":
        base = sources.sine(s.vibration_accel_m_s2, s.vibration_freq_hz)
        freqs.append(s.vibration_freq_hz)
        if s.em_drive_voltage_v and not s.is_piezo and circuit.kind == "resistor":
            drive = sources.sine(s.em_drive_voltage_v, s.drive_freq_hz)
            freqs.append(s.drive_freq_hz)
        if pm_on:
            duration, measure_from = (s.sim_duration_s or 5.0), 0.0
        elif s.charging_only:
            duration, measure_from = (s.sim_duration_s or 2.0), 0.0
        else:
            measure = measure_cycles / min(freqs)
            beat = abs(s.vibration_freq_hz - s.drive_freq_hz) if drive else 0.0
            if beat > 1e-9:  # whole beat periods so cross terms cancel
                measure = min(max(measure, 10.0 / beat), 5.0)
                measure = max(1, round(measure * beat)) / beat
            duration, measure_from = settle + measure, settle
    elif shape == "shock":
        width = s.shock_width_ms / 1000.0
        base = sources.half_sine_pulse(s.vibration_accel_m_s2, width, start_s=0.0)
        freqs.append(1.5 / width)
        duration, measure_from = width + min(10.0 * tau, max_settle_s), 0.0
    elif shape == "random":
        base = sources.random_vibration(s.random_psd, s.random_f_lo_hz, s.random_f_hi_hz,
                                        s.random_duration_s, s.random_seed)
        freqs.append(s.random_f_hi_hz)
        duration = s.random_duration_s
        measure_from = min(3.0 * tau, 0.3 * duration)
    elif shape == "recording":
        if recording is None:
            raise ValueError("vibration_shape 'recording' needs "
                             "recording=sources.from_samples(...)")
        base = recording
        freqs.append(recording.max_frequency_hz)
        duration, measure_from = recording.duration_s, 0.0
    else:
        raise ValueError("vibration_shape must be sine, shock, random or recording")
    if s.sim_duration_s and shape in ("sine", "shock") and not (s.charging_only or pm_on):
        duration = s.sim_duration_s
        measure_from = min(measure_from, 0.5 * duration)
    f_hi = max(freqs)
    n_out = int(min(max_points, max(2000, duration * samples_per_cycle * f_hi)))
    # Statistical inputs (random, recordings) use a looser tolerance: ~4x faster,
    # results change by < 1e-4 and the energy balance stays < 1e-5.
    rtol = 1e-6 if shape in ("random", "recording") else 1e-8
    init = ({"q": s.bistable_well_mm * 1e-3 / plant.tip} if s.bistable_well_mm > 0 else None)
    res = engine.simulate(plant, circuit, duration, base, drive, n_out=n_out,
                          max_step=1.0 / (20.0 * f_hi), rtol=rtol, initial=init)
    led = res.ledger
    t = res.t

    bus = SignalBus(metadata=asdict(s) | {"duration_s": duration})
    bus.publish(Signal("base.acceleration", "m/s^2", t, res.accel))
    bus.publish(Signal("input.force", "N", t, -plant.forcing * res.accel,
                       "modal force -G*a_base" if s.is_piezo else "-m*a_base"))
    bus.publish(Signal("mass.displacement", "m", t, res.displacement,
                       "tip displacement relative to base" if s.is_piezo
                       else "relative displacement"))
    bus.publish(Signal("mass.velocity", "m/s", t, plant.tip * res.dq))
    bus.publish(Signal("load.voltage", "V", t, res.v_load))
    if s.is_piezo:
        bus.publish(Signal("piezo.voltage", "V", t, res.v_piezo))
    else:
        bus.publish(Signal("coil.current", "A", t, res.current))
        bus.publish(Signal("coil.drive_voltage", "V", t, res.drive))
    if circuit.kind != "resistor":
        bus.publish(Signal("storage.voltage", "V", t, res.v_storage))
    device_on = np.zeros_like(t)
    if pm_on:
        state, last_t = res.meta["pm_initial_on"], 0.0
        on_time, first_on = 0.0, (0.0 if state else float("nan"))
        for tt, new in res.meta["pm_toggles"] + [(duration, None)]:
            if state:
                device_on[(t >= last_t) & (t < tt)] = 1.0
                on_time += tt - last_t
            if new is not None:
                state, last_t = new, tt
                if new and first_on != first_on:
                    first_on = tt
        bus.publish(Signal("device.on", "-", t, device_on))

    zero = np.zeros_like(t)
    p = led.channel_power_w
    win = t >= measure_from - 1e-15
    r = _metrics_template()
    r.update(
        p_in_vibration_w=p(led.input_breakdown["vibration"], measure_from),
        p_in_em_drive_w=p(led.input_breakdown.get("em_drive", zero), measure_from),
        p_delivered_w=p(led.delivered_j, measure_from),
        p_mech_loss_w=p(led.loss_breakdown["mechanical"], measure_from),
        p_coil_loss_w=p(led.loss_breakdown.get("coil", zero), measure_from),
        p_diode_loss_w=p(led.loss_breakdown.get("diodes", zero), measure_from),
        p_inversion_loss_w=p(led.loss_breakdown.get("inversion", zero), measure_from),
        displacement_peak_m=float(np.max(np.abs(res.displacement[win]))),
        load_voltage_rms_v=float(np.sqrt(np.mean(res.v_load[win] ** 2))),
        energy_in_j=float(led.input_work_j[-1]),
        energy_delivered_j=float(led.delivered_j[-1]),
        energy_lost_j=float(led.dissipated_j[-1]),
        energy_stored_j=float(led.stored_j[-1]),
        balance_error=led.relative_residual,
        inversions=res.inversions,
    )
    if s.bistable_well_mm > 0:                   # snap-throughs between the two wells
        sg = np.sign(res.q[t >= measure_from - 1e-12])
        sg = sg[sg != 0]
        r["well_hops"] = int(np.count_nonzero(sg[1:] != sg[:-1]))
    if circuit.kind != "resistor":
        vs = res.v_storage
        r["storage_v_final"] = float(vs[-1])
        hit = np.nonzero(vs >= s.charge_target_v)[0]
        r["charge_time_s"] = float(t[hit[0]]) if len(hit) else float("nan")
        if not len(hit) and r["p_delivered_w"] > 0 and s.charging_only:
            need = 0.5 * circuit.storage_f * (s.charge_target_v**2 - vs[-1] ** 2)
            r["charge_time_estimate_s"] = float(duration + need / r["p_delivered_w"])
    if pm_on:
        r["device_energy_j"] = float(res.meta["device_j"][-1])
        r["p_device_w"] = r["device_energy_j"] / duration
        r["device_on_fraction"] = on_time / duration
        r["device_first_on_s"] = first_on
        r["device_turn_ons"] = sum(1 for _, new in res.meta["pm_toggles"] if new)
        r["p_converter_loss_w"] = p(led.loss_breakdown["converter"], 0.0)
    if shape == "sine" and not (s.charging_only or pm_on):
        r["efficiency"] = _efficiency(r["p_delivered_w"], [r["p_in_vibration_w"],
                                                           r["p_in_em_drive_w"]])
    else:
        r["efficiency"] = (led.delivered_j[-1] / led.input_work_j[-1]
                           if led.input_work_j[-1] > 0 else 0.0)
    r["settled"] = bool(shape != "sine" or s.charging_only or pm_on
                        or settle >= 10.0 * tau - 1e-12)
    r.update(figures_of_merit(s, r))
    r.update(strain_metrics(s, r))
    r.update(size_and_battery(s, r))
    return SimulationResult(bus=bus, energy=led), r


def figures_of_merit(s: Scenario, r: dict) -> dict:
    """Standard comparison figures: power per g^2 and, for piezo beams, normalised
    power density NPD = P / (a_g^2 * V) using the beam volume (tip mass and housing
    excluded - state this when comparing with published NPD values)."""
    out = {"power_per_g2_w": float("nan"), "npd_w_per_g2_cm3": float("nan"),
           "device_volume_cm3": float("nan")}
    if s.vibration_shape != "sine" or s.vibration_accel_m_s2 <= 0:
        return out
    a_g = s.vibration_accel_m_s2 / G0
    out["power_per_g2_w"] = r["p_delivered_w"] / a_g**2
    if s.is_piezo:
        layers = 2 if s.piezo_layout.startswith("bimorph") else 1
        vol = (s.beam_length_mm * s.beam_width_mm
               * (layers * s.piezo_thickness_mm + s.substrate_thickness_mm)) / 1000.0
        out["device_volume_cm3"] = vol
        out["npd_w_per_g2_cm3"] = out["power_per_g2_w"] / vol
    return out


CR2032_J = 0.235 * 3600.0 * 3.0     # Energizer CR2032: 235 mAh to 2.0 V, 3.0 V nominal
CR2032_CM3 = 1.0                    # ...typical volume 1.0 cm^3, 3.0 g
TIP_DENSITY_G_CM3 = 19.3            # tip mass assumed tungsten (densest common choice)


def size_and_battery(s: Scenario, r: dict) -> dict:
    """Moving mass, swept envelope, power density and a coin-cell comparison.

    Piezo envelope = beam footprint x (beam thickness + 2 x peak tip swing) plus a tungsten
    tip block; housing and clamp excluded. Magnet-and-coil devices have no geometry in RAECN,
    so only their moving mass is reported. Useful power = device power when a regulator runs
    one, otherwise power into the load or storage."""
    nan = float("nan")
    p_use = r.get("p_device_w") if s.pm_enabled and r.get("p_device_w") is not None else \
        r.get("p_delivered_w", nan)
    out = {"moving_mass_g": nan, "envelope_cm3": nan, "power_density_uw_cm3": nan,
           "days_per_coin_cell": nan, "useful_power_w": float(p_use)}
    if s.is_piezo:
        layers = 2 if s.piezo_layout.startswith("bimorph") else 1
        pz, sub = s.piezo_material_effective(), s.substrate_effective()
        area = s.beam_length_mm * s.beam_width_mm / 100.0                     # cm^2
        t_cm = (layers * s.piezo_thickness_mm + s.substrate_thickness_mm) / 10.0
        beam_g = area * (layers * s.piezo_thickness_mm * pz.density_kg_m3
                         + s.substrate_thickness_mm * sub.density_kg_m3) / 10.0 / 1000.0
        out["moving_mass_g"] = beam_g + s.tip_mass_g
        swing_cm = 2.0 * r.get("displacement_peak_m", 0.0) * 100.0
        env = area * (t_cm + swing_cm) + s.tip_mass_g / TIP_DENSITY_G_CM3
        out["envelope_cm3"] = env
        if p_use == p_use and env > 0:
            out["power_density_uw_cm3"] = p_use * 1e6 / env
    else:
        out["moving_mass_g"] = s.mass_g
    if p_use == p_use and p_use > 0:
        out["days_per_coin_cell"] = CR2032_J / p_use / 86400.0
    return out


def strain_metrics(s: Scenario, r: dict) -> dict:
    """Peak tensile surface strain in the piezo at the beam root (microstrain)."""
    if not s.is_piezo or not np.isfinite(r.get("displacement_peak_m", float("nan"))):
        return {"piezo_strain_peak_ue": float("nan")}
    if "root_strain_ue" in r:                       # multi-mode: summed root curvature
        return {"piezo_strain_peak_ue": r.pop("root_strain_ue")}
    return {"piezo_strain_peak_ue":
            float(s.cantilever().root_strain_per_tip * r["displacement_peak_m"] * 1e6)}


TESTED_CYCLES = 20e6        # Pillatsch et al. 2017: no damage reported after 20 M cycles at 620 ue


def lifetime_note(s: Scenario, r: dict) -> str | None:
    """How far the published endurance tests cover this design.

    No trustworthy strain-life (S-N) curve for PZT harvesters was found, so RAECN does not
    predict a lifetime. It converts the longest published clean test into running time at
    this frequency, and says plainly when the design is beyond any published test."""
    mat = PIEZO_MATERIALS.get(s.piezo_material) if s.is_piezo else None
    ue = r.get("piezo_strain_peak_ue", float("nan"))
    if not mat or not mat.strain_caution_ue or mat.strain_note != PZT_STRAIN_NOTE or ue != ue:
        return None
    f = s.vibration_freq_hz if s.vibration_shape == "sine" else s.natural_frequency_hz
    days = TESTED_CYCLES / (f * 86400.0)
    span = f"{days * 24:.3g} hours" if days < 1 else (f"{days:.3g} days" if days < 365
                                                         else f"{days / 365:.3g} years")
    if ue <= mat.strain_caution_ue:
        return (f"Lifetime: at {ue:.0f} µε this beam is inside the published endurance tests "
                f"(no damage after 20 million cycles at 620 µε, Pillatsch et al. 2017). At "
                f"{f:.4g} Hz that covers only {span} of running; longer life at lower strain is "
                "likely but unproven, so plan an endurance test before relying on it for years.")
    return (f"Lifetime: at {ue:.0f} µε this beam is beyond the published clean tests. In those "
            "tests damage came within about a million cycles (a crack at about 0.7 million in a "
            "shaker test; a beam at 730 µε ended its test at 1.2 million; Pillatsch et al. "
            f"2017). A million cycles is about {1e6 / (f * 3600):.3g} hours at {f:.4g} Hz.")


def stroke_check(s: Scenario, r: dict) -> list[str]:
    """Does the moving mass (or beam tip) need more room than the design has?"""
    d = r.get("displacement_peak_m", float("nan"))
    if not s.max_stroke_mm > 0 or not np.isfinite(d):
        return []
    mm = d * 1e3
    if mm > s.max_stroke_mm:
        return [f"Peak motion is ±{mm:.3g} mm but there is only ±{s.max_stroke_mm:g} mm of room: "
                "the mass will hit its end stops. Real output will be lower than shown, with "
                "impacts and wear. Reduce the vibration level or Q, or add room."]
    if mm >= 0.8 * s.max_stroke_mm:
        return [f"Peak motion is ±{mm:.3g} mm, close to the ±{s.max_stroke_mm:g} mm of room."]
    return []


def strain_check(s: Scenario, r: dict) -> list[str]:
    """Physical limits after a run: end stops (any device) and 'Will it crack?' (piezo)."""
    return _strain_only(s, r) + stroke_check(s, r)


def _strain_only(s: Scenario, r: dict) -> list[str]:
    if not s.is_piezo:
        return []
    ue = r.get("piezo_strain_peak_ue", float("nan"))
    mat = PIEZO_MATERIALS[s.piezo_material]
    if not np.isfinite(ue) or mat.strain_caution_ue is None:
        return []
    if ue >= mat.strain_caution_ue:
        return [f"Peak strain at the beam root is about {ue:.0f} microstrain, at or above the "
                f"~{mat.strain_caution_ue:.0f} microstrain where trouble is reported for "
                f"{mat.name}. {mat.strain_note} Expect a shortened life: reduce the vibration "
                "level, add a stopper, or use a longer or thinner beam."]
    if ue >= 0.75 * mat.strain_caution_ue:
        return [f"Peak strain at the beam root is about {ue:.0f} microstrain, approaching the "
                f"~{mat.strain_caution_ue:.0f} microstrain where trouble is reported for "
                f"{mat.name}."]
    return []


def evaluate(s: Scenario, method: str = "auto", recording=None) -> dict:
    """method: "phasor" (exact steady state), "time" (engine) or "auto"."""
    if method == "auto":
        method = "phasor" if phasor_applies(s) else "time"
    if method == "phasor":
        r = _phasor(s)
        r.update(figures_of_merit(s, r))
        r.update(strain_metrics(s, r))
        r.update(size_and_battery(s, r))
        return r
    if method == "time":
        return simulate(s, recording=recording)[1]
    raise ValueError("method must be 'auto', 'phasor' or 'time'")


def sweep(base: Scenario, method: str = "auto", **vary):
    """Evaluate every combination of the given parameter lists.

    Example: sweep(PRESETS["Server rack"], resonant_freq_hz=range(700, 901, 10),
                   load_resistance_ohm=[10, 50, 200])
    Returns a pandas DataFrame (one row per scenario: inputs + results).
    """
    import pandas as pd

    unknown = set(vary) - set(asdict(base))
    if unknown:
        raise ValueError(f"unknown scenario fields: {sorted(unknown)}")
    keys = list(vary)
    rows = []
    for combo in itertools.product(*(list(vary[k]) for k in keys)):
        s = replace(base, **dict(zip(keys, combo, strict=True)))
        rows.append(asdict(s) | evaluate(s, method))
    return pd.DataFrame(rows)


def frequency_sweep(s: Scenario, freqs, settle_cycles: int | None = None,
                    measure_cycles: int = 10):
    """Stepped-sine sweep that carries the state from one frequency to the next,
    as a shaker test does. Run it up and down to reveal nonlinear jumps/hysteresis.
    Returns a DataFrame of frequency, peak tip/relative displacement and delivered power."""
    import pandas as pd

    plant, circuit = plant_and_circuit(s)
    tau = _tau(s, plant)
    state, rows = None, []
    for f in freqs:
        f = float(f)
        n_set = settle_cycles or int(np.clip(np.ceil(6.0 * tau * f), 20, 600))
        dur = (n_set + measure_cycles) / f
        res = engine.simulate(plant, circuit, dur, sources.sine(s.vibration_accel_m_s2, f),
                              n_out=int((n_set + measure_cycles) * 40) + 1,
                              max_step=1.0 / (20.0 * max(f, s.natural_frequency_hz)),
                              initial=state)
        state = res.meta["final_state"]
        t0 = dur - measure_cycles / f
        win = res.t >= t0
        rows.append({"frequency_hz": f,
                     "displacement_peak_m": float(np.max(np.abs(res.displacement[win]))),
                     "p_delivered_w": res.ledger.channel_power_w(res.ledger.delivered_j, t0)})
    return pd.DataFrame(rows)


DEFAULT_TOLERANCES = {
    "electromagnetic": {"resonant_freq_hz": 0.01, "quality_factor": 0.2, "coupling_bl": 0.1,
                        "coil_resistance_ohm": 0.05, "mass_g": 0.02},
    "piezo": {"piezo_d31_scale": 0.1, "piezo_youngs_scale": 0.05, "piezo_thickness_mm": 0.05,
              "beam_length_mm": 0.01, "tip_mass_g": 0.02, "piezo_damping_ratio": 0.2},
}


def drift_average(s: Scenario, points: int = 9, method: str = "auto") -> dict | None:
    """Slow frequency drift: the source's frequency wanders evenly over
    f*(1 +- vibration_drift_pct/100), slowly enough for the harvester to settle at each
    frequency (drift slower than about Q cycles). Average power is then the mean of the
    steady-state powers across the band. None unless a sine with drift > 0."""
    d = s.vibration_drift_pct / 100.0
    if s.vibration_shape != "sine" or d <= 0:
        return None
    u = (np.arange(points) + 0.5) / points * 2 - 1           # midpoints across [-1, 1]
    freqs = s.vibration_freq_hz * (1 + d * u)
    p = [evaluate(replace(s, vibration_freq_hz=float(f)), method)["p_delivered_w"]
         for f in freqs]
    return {"mean_w": float(np.mean(p)), "worst_w": float(np.min(p)),
            "best_w": float(np.max(p)), "f_lo_hz": float(s.vibration_freq_hz * (1 - d)),
            "f_hi_hz": float(s.vibration_freq_hz * (1 + d)), "points": int(points)}


def tolerance(s: Scenario, n: int = 400, seed: int = 1, spreads: dict | None = None,
              method: str = "auto", need_w: float | None = None) -> dict:
    """Monte Carlo over manufacturing/material spread (relative 1-sigma, normal,
    truncated at 3 sigma). Default spreads are ILLUSTRATIVE - set your own.
    Returns P10/P50/P90 of delivered power and the samples; with need_w, also the
    share of builds delivering at least that ("yield")."""
    import pandas as pd

    spreads = spreads or DEFAULT_TOLERANCES[s.transducer]
    unknown = set(spreads) - set(asdict(s))
    if unknown:
        raise ValueError(f"unknown scenario fields: {sorted(unknown)}")
    rng = np.random.default_rng(seed)
    rows = []
    for _ in range(int(n)):
        changes = {k: getattr(s, k) * (1.0 + sd * float(np.clip(rng.standard_normal(), -3, 3)))
                   for k, sd in spreads.items()}
        si = replace(s, **changes)
        r = evaluate(si, method)
        rows.append(changes | {"natural_frequency_hz": si.natural_frequency_hz,
                               "p_delivered_w": r["p_delivered_w"],
                               "efficiency": r["efficiency"]})
    df = pd.DataFrame(rows)
    q = df.p_delivered_w.quantile([0.1, 0.5, 0.9]).to_numpy()
    return {"p10_w": float(q[0]), "p50_w": float(q[1]), "p90_w": float(q[2]),
            "nominal_w": float(evaluate(s, method)["p_delivered_w"]),
            "frequency_p10_hz": float(df.natural_frequency_hz.quantile(0.1)),
            "frequency_p90_hz": float(df.natural_frequency_hz.quantile(0.9)),
            "yield": (float((df.p_delivered_w >= need_w).mean()) if need_w else None),
            "samples": df, "spreads": spreads}


def power_budget(available_w: float, need_avg_w: float = 0.0, event_energy_j: float = 0.0,
                 event_interval_s: float = 0.0, converter_efficiency: float = 1.0) -> dict:
    """Can this harvester run a device? Compare usable power with the device's
    average draw plus periodic events (e.g. a radio packet every N seconds).
    All device numbers are user inputs."""
    usable = max(available_w, 0.0) * converter_efficiency
    event_w = event_energy_j / event_interval_s if event_interval_s > 0 else 0.0
    need = need_avg_w + event_w
    spare = usable - need_avg_w
    out = {"usable_w": usable, "need_w": need, "supported": usable >= need and need > 0,
           "margin": usable / need if need > 0 else float("inf"),
           "fastest_event_interval_s": (event_energy_j / spare if spare > 0 and event_energy_j > 0
                                        else float("inf"))}
    return out


def to_json(s: Scenario) -> str:
    """Scenario as JSON (shareable, version-tagged)."""
    return json.dumps({"raecn_scenario": 1, "raecn_version": __version__, **asdict(s)},
                      indent=2)


def from_json(text: str) -> Scenario:
    data = json.loads(text)
    data.pop("raecn_scenario", None)
    data.pop("raecn_version", None)
    unknown = set(data) - set(asdict(Scenario()))
    if unknown:
        raise ValueError(f"unknown scenario fields: {sorted(unknown)}")
    return replace(Scenario(), **data)
