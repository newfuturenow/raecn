"""Simulation pipeline: model -> signal bus -> energy ledger.

This is the single entry point the dashboard, examples and (later) HIL
replay should call, so every run is measured the same way.

Two excitation styles:

* force_n:          a force applied to the mass, m x'' + c x' + k x = F(t)
* base_accel_m_s2:  the frame/host structure shakes (vibration harvesting).
                    Solved in relative coordinates z = x_mass - x_base:
                    m z'' + c z' + k z = -m a_base(t).
                    Energy terms then refer to relative motion; c*z'^2 is the
                    power available for conversion (Williams & Yates 1996).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from raecn.analysis.energy import EnergyLedger, ledger_for_mass_spring_damper
from raecn.signals.bus import Signal, SignalBus


@dataclass
class SimulationResult:
    bus: SignalBus
    energy: EnergyLedger


def run_mass_spring_damper(model, duration_s: float, sample_rate_hz: float,
                           force_n=None, base_accel_m_s2=None,
                           initial_position_m: float = 0.0,
                           initial_velocity_m_s: float = 0.0) -> SimulationResult:
    if (force_n is None) == (base_accel_m_s2 is None):
        raise ValueError("give exactly one of force_n or base_accel_m_s2")
    if duration_s <= 0 or sample_rate_hz <= 0:
        raise ValueError("duration_s and sample_rate_hz must be > 0")

    source = force_n if force_n is not None else base_accel_m_s2
    f_max = getattr(source, "max_frequency_hz", None)
    if f_max is not None and sample_rate_hz < 20.0 * f_max:
        raise ValueError(
            f"sample_rate_hz={sample_rate_hz:g} is below 20x the excitation "
            f"frequency ({f_max:g} Hz); results would be aliased/inaccurate")
    # Keep the integrator from stepping over short events.
    max_step = None if f_max is None else 1.0 / (20.0 * f_max)

    n = int(round(duration_s * sample_rate_hz)) + 1
    t = np.linspace(0.0, duration_s, n)

    if force_n is not None:
        force_fn = force_n if callable(force_n) else (lambda tt, F=float(force_n): F)
    else:
        a_fn = base_accel_m_s2 if callable(base_accel_m_s2) else (
            lambda tt, A=float(base_accel_m_s2): A)
        force_fn = lambda tt: -model.mass_kg * a_fn(tt)  # noqa: E731  (closure over a_fn)

    _, x, v, a = model.simulate(t, force_fn, initial_position_m,
                                initial_velocity_m_s, max_step_s=max_step)
    force = np.array([float(force_fn(tt)) for tt in t])

    bus = SignalBus(metadata={
        "model": type(model).__name__,
        "mass_kg": model.mass_kg,
        "damping_n_s_m": model.damping_n_s_m,
        "stiffness_n_m": model.stiffness_n_m,
        "excitation": "force" if force_n is not None else "base_acceleration",
        "sample_rate_hz": sample_rate_hz,
        "duration_s": duration_s,
    })
    rel = "" if force_n is not None else " (relative to base)"
    if base_accel_m_s2 is not None:
        bus.publish(Signal("base.acceleration", "m/s^2", t, -force / model.mass_kg,
                           "base (host structure) acceleration"))
    bus.publish(Signal("input.force", "N", t, force,
                       "force on mass" + (" (effective, -m*a_base)" if rel else "")))
    bus.publish(Signal("mass.displacement", "m", t, x, "displacement" + rel))
    bus.publish(Signal("mass.velocity", "m/s", t, v, "velocity" + rel))
    bus.publish(Signal("mass.acceleration", "m/s^2", t, a, "acceleration" + rel))

    ledger = ledger_for_mass_spring_damper(model, t, x, v, force)
    return SimulationResult(bus=bus, energy=ledger)


def run_electromagnetic(harvester, duration_s: float, sample_rate_hz: float,
                        base_accel_m_s2=None, force_n=None, drive_voltage_v=None,
                        initial_state=(0.0, 0.0, 0.0)) -> SimulationResult:
    """Run an ElectromagneticHarvester and build a fully broken-down ledger.

    Inputs:  vibration (base acceleration or direct force) and/or a coil drive voltage.
    Outputs: energy delivered to the load resistor.
    Losses:  mechanical damping and coil (copper) resistance.
    """
    from scipy.integrate import cumulative_trapezoid

    from raecn.analysis.energy import EnergyLedger

    if base_accel_m_s2 is not None and force_n is not None:
        raise ValueError("give at most one of base_accel_m_s2 or force_n")
    if duration_s <= 0 or sample_rate_hz <= 0:
        raise ValueError("duration_s and sample_rate_hz must be > 0")
    m = harvester.mechanics

    f_max = max([getattr(s, "max_frequency_hz", 0.0)
                 for s in (base_accel_m_s2, force_n, drive_voltage_v) if s is not None]
                or [0.0])
    if f_max and sample_rate_hz < 20.0 * f_max:
        raise ValueError(f"sample_rate_hz={sample_rate_hz:g} is below 20x the highest "
                         f"excitation frequency ({f_max:g} Hz)")
    max_step = 1.0 / (20.0 * f_max) if f_max else None

    def const(value):
        return lambda tt: value

    if base_accel_m_s2 is not None:
        a_fn = base_accel_m_s2 if callable(base_accel_m_s2) else const(float(base_accel_m_s2))
        force_fn = lambda tt: -m.mass_kg * a_fn(tt)  # noqa: E731
    elif force_n is not None:
        force_fn = force_n if callable(force_n) else const(float(force_n))
    else:
        force_fn = const(0.0)
    if drive_voltage_v is None:
        volt_fn = const(0.0)
    else:
        volt_fn = drive_voltage_v if callable(drive_voltage_v) else const(float(drive_voltage_v))

    n = int(round(duration_s * sample_rate_hz)) + 1
    t = np.linspace(0.0, duration_s, n)
    _, z, v, i = harvester.simulate(t, force_fn, volt_fn, initial_state, max_step_s=max_step)
    force = np.array([float(force_fn(tt)) for tt in t])
    volt = np.array([float(volt_fn(tt)) for tt in t])

    def cum(p):
        return cumulative_trapezoid(p, t, initial=0.0)

    in_vib = cum(force * v)
    in_drive = cum(volt * i)
    loss_mech = cum(m.damping_n_s_m * v**2)
    loss_coil = cum(harvester.coil_resistance_ohm * i**2)
    delivered = cum(harvester.load_resistance_ohm * i**2)
    ledger = EnergyLedger(
        t=t,
        input_work_j=in_vib + in_drive,
        kinetic_j=0.5 * m.mass_kg * v**2,
        potential_j=0.5 * m.stiffness_n_m * z**2,
        dissipated_j=loss_mech + loss_coil,
        delivered_j=delivered,
        magnetic_j=0.5 * harvester.coil_inductance_h * i**2,
        input_breakdown={"vibration": in_vib, "em_drive": in_drive},
        loss_breakdown={"mechanical": loss_mech, "coil": loss_coil},
    )

    bus = SignalBus(metadata={
        "model": type(harvester).__name__,
        "mass_kg": m.mass_kg, "damping_n_s_m": m.damping_n_s_m,
        "stiffness_n_m": m.stiffness_n_m,
        "coupling_bl_n_per_a": harvester.coupling_bl_n_per_a,
        "coil_resistance_ohm": harvester.coil_resistance_ohm,
        "coil_inductance_h": harvester.coil_inductance_h,
        "load_resistance_ohm": harvester.load_resistance_ohm,
        "sample_rate_hz": sample_rate_hz, "duration_s": duration_s,
    })
    if base_accel_m_s2 is not None:
        bus.publish(Signal("base.acceleration", "m/s^2", t, -force / m.mass_kg))
    bus.publish(Signal("input.force", "N", t, force))
    bus.publish(Signal("coil.drive_voltage", "V", t, volt))
    bus.publish(Signal("mass.displacement", "m", t, z))
    bus.publish(Signal("mass.velocity", "m/s", t, v))
    bus.publish(Signal("coil.current", "A", t, i))
    bus.publish(Signal("load.voltage", "V", t, harvester.load_resistance_ohm * i))
    bus.publish(Signal("load.power", "W", t, harvester.load_resistance_ohm * i**2))
    return SimulationResult(bus=bus, energy=ledger)


def run_piezo(harvester, duration_s: float, sample_rate_hz: float,
              base_accel_m_s2=None) -> SimulationResult:
    """Run a PiezoHarvester (single-mode modal model) and build its ledger.

    Signals on the bus are physical: tip displacement/velocity relative to the
    base, load voltage and power. Energies are exact in modal coordinates
    (mass-normalised mode): kinetic 1/2 eta'^2, strain 1/2 w^2 eta^2, electric 1/2 Cp v^2.
    """
    from scipy.integrate import cumulative_trapezoid

    from raecn.analysis.energy import EnergyLedger

    if duration_s <= 0 or sample_rate_hz <= 0:
        raise ValueError("duration_s and sample_rate_hz must be > 0")
    f_max = getattr(base_accel_m_s2, "max_frequency_hz", 0.0) or 0.0
    f_max = max(f_max, harvester.open_circuit_frequency_hz)
    if sample_rate_hz < 20.0 * f_max:
        raise ValueError(f"sample_rate_hz={sample_rate_hz:g} is below 20x the highest "
                         f"relevant frequency ({f_max:g} Hz)")
    if base_accel_m_s2 is None:
        def a_fn(t):
            return 0.0
    elif callable(base_accel_m_s2):
        a_fn = base_accel_m_s2
    else:
        def a_fn(t, a=float(base_accel_m_s2)):
            return a

    n = int(round(duration_s * sample_rate_hz)) + 1
    t = np.linspace(0.0, duration_s, n)
    _, eta, deta, v = harvester.simulate(t, a_fn, max_step_s=1.0 / (20.0 * f_max))
    accel = np.array([float(a_fn(tt)) for tt in t])
    force = -harvester.forcing_factor * accel
    wn, z = harvester.omega_n, harvester.damping_ratio

    def cum(p):
        return cumulative_trapezoid(p, t, initial=0.0)

    in_vib = cum(force * deta)
    loss_mech = cum(2.0 * z * wn * deta**2)
    delivered = cum(v**2 / harvester.load_resistance_ohm)
    ledger = EnergyLedger(
        t=t, input_work_j=in_vib, kinetic_j=0.5 * deta**2, potential_j=0.5 * wn**2 * eta**2,
        dissipated_j=loss_mech, delivered_j=delivered,
        electric_j=0.5 * harvester.capacitance_f * v**2,
        input_breakdown={"vibration": in_vib}, loss_breakdown={"mechanical": loss_mech})

    bus = SignalBus(metadata={
        "model": type(harvester).__name__,
        "natural_frequency_hz": harvester.natural_frequency_hz,
        "open_circuit_frequency_hz": harvester.open_circuit_frequency_hz,
        "damping_ratio": z, "theta": harvester.theta, "capacitance_f": harvester.capacitance_f,
        "load_resistance_ohm": harvester.load_resistance_ohm,
        "sample_rate_hz": sample_rate_hz, "duration_s": duration_s,
    })
    bus.publish(Signal("base.acceleration", "m/s^2", t, accel))
    bus.publish(Signal("input.force", "N*", t, force, "modal force -gamma*a_base"))
    bus.publish(Signal("piezo.modal_coordinate", "kg^0.5*m", t, eta))
    bus.publish(Signal("mass.displacement", "m", t, harvester.tip_factor * eta,
                       "tip displacement relative to base"))
    bus.publish(Signal("mass.velocity", "m/s", t, harvester.tip_factor * deta,
                       "tip velocity relative to base"))
    bus.publish(Signal("load.voltage", "V", t, v))
    bus.publish(Signal("load.power", "W", t, v**2 / harvester.load_resistance_ohm))
    return SimulationResult(bus=bus, energy=ledger)
