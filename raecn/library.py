"""Real-world libraries: vibration sources and power-management chips, each value sourced.

apply_vibration(s, name) and apply_power_chip(s, name) return a new Scenario; nothing else
in the scenario changes. Every entry carries its source so the UI can show it."""
from __future__ import annotations

from dataclasses import dataclass, replace

from raecn.scenarios import Scenario

ROUNDY = ("Roundy, Wright & Rabaey, Computer Communications 26 (2003) 1131, Table 2 "
          "(magnitude of the fundamental vibration mode)")


@dataclass(frozen=True)
class VibrationSource:
    accel_m_s2: float           # amplitude (peak) of the dominant sine
    freq_hz: float
    source: str
    note: str = ""


VIBRATION_SOURCES: dict[str, VibrationSource] = {
    "Car engine compartment": VibrationSource(12.0, 200.0, ROUNDY),
    "Base of a 3-axis machine tool": VibrationSource(10.0, 70.0, ROUNDY),
    "Blender casing": VibrationSource(6.4, 121.0, ROUNDY),
    "Clothes dryer": VibrationSource(3.5, 121.0, ROUNDY),
    "Person tapping their heel": VibrationSource(3.0, 1.0, ROUNDY,
                                                 "1 Hz is far below most harvesters"),
    "Car instrument panel": VibrationSource(3.0, 13.0, ROUNDY),
    "Door frame just after the door closes": VibrationSource(
        3.0, 125.0, ROUNDY, "a short burst, not continuous"),
    "Small microwave oven": VibrationSource(2.5, 121.0, ROUNDY),
    "HVAC vent in an office (strong)": VibrationSource(1.5, 60.0, ROUNDY,
                                                       "reported range 0.2-1.5 m/s²"),
    "HVAC vent in an office (weak)": VibrationSource(0.2, 60.0, ROUNDY,
                                                     "reported range 0.2-1.5 m/s²"),
    "Window next to a busy road": VibrationSource(0.7, 100.0, ROUNDY),
    "CD drive in a notebook computer": VibrationSource(0.6, 75.0, ROUNDY),
    "Second-story floor of a busy office": VibrationSource(0.2, 100.0, ROUNDY),
    "Car hood above the engine": VibrationSource(
        9.81, 44.0, "Measured with MEMS accelerometers: about 44 Hz, 0.5-2.5 g "
        "(Sensors 23 (2023), PMC10223881)", "1 g used, middle of the reported 0.5-2.5 g"),
}


def apply_vibration(s: Scenario, name: str, tune: bool = False) -> Scenario:
    """Shake the device with a library source; optionally retune it to the source."""
    v = VIBRATION_SOURCES[name]
    out = replace(s, vibration_shape="sine", vibration_accel_m_s2=v.accel_m_s2,
                  vibration_freq_hz=v.freq_hz)
    if tune:
        from raecn.scenarios import tuned
        out = tuned(out)
    return out


@dataclass(frozen=True)
class PowerChip:
    on_v: float                 # storage voltage where the regulator starts
    off_v: float                # ...and where it stops
    quiescent_ua: float
    efficiency: float
    diode_drop_v: float         # per diode of its bridge (half the bridge loss)
    source: str
    note: str = ""
    price_usd_1k: float | None = None   # manufacturer list price per unit at 1,000


LTC = "Analog Devices LTC3588-1 datasheet (Rev C): UVLO, 950 nA quiescent in regulation, "
LTC_BRIDGE = "bridge loss 400 mV typ at 10 µA"
POWER_CHIPS: dict[str, PowerChip] = {
    "LTC3588-1, 3.3 V out": PowerChip(
        5.05, 3.67, 0.95, 0.8, 0.2, LTC + "UVLO 5.05 V rising / 3.67 V falling, " + LTC_BRIDGE,
        "built-in bridge; efficiency is an assumption (datasheet gives curves, not one number)",
        3.89),
    "LTC3588-1, 1.8 V out": PowerChip(
        4.04, 2.87, 0.95, 0.8, 0.2, LTC + "UVLO 4.04 V rising / 2.87 V falling, " + LTC_BRIDGE,
        "built-in bridge; efficiency is an assumption", 3.89),
    "LTC3588-2, 5 V out": PowerChip(
        16.0, 14.0, 1.5, 0.8, 0.2, "Analog Devices LTC3588-2: UVLO 16 V rising / 14 V falling, "
        "1500 nA quiescent in regulation", "for high-voltage piezos; efficiency is an assumption",
        4.48),
    "bq25570 (example thresholds)": PowerChip(
        3.3, 2.8, 0.488, 0.8, 0.3, "Texas Instruments bq25570 datasheet: 488 nA quiescent, "
        "buck efficiency up to 93 %, thresholds set by resistors",
        "needs an external bridge (Schottky assumed); thresholds are example settings; "
        "0.8 efficiency assumed at microwatt levels"),
}


def apply_power_chip(s: Scenario, name: str) -> Scenario:
    """Route the harvester through a real chip: rectifier + its thresholds and losses."""
    c = POWER_CHIPS[name]
    oc = s.output_circuit if s.output_circuit != "resistor" else "rectifier"
    return replace(s, output_circuit=oc, pm_enabled=True, charging_only=False,
                   pm_on_v=c.on_v, pm_off_v=c.off_v, pm_quiescent_ua=c.quiescent_ua,
                   pm_efficiency=c.efficiency, diode_drop_v=c.diode_drop_v)


MIDE = ("Mide / Piezo.com PPA Products datasheet & user manual (2016): construction, "
        "capacitance, resonance vs tip mass, and RMS power at 0.25-2 g")


@dataclass(frozen=True)
class HarvesterPart:
    """A real product, modelled from its datasheet and calibrated on its measured power.

    Geometry and layers come from the datasheet; the free length is fitted to the bare
    resonance; damping (viscous zeta + air drag c2) is fitted to the measured power rows of
    one tip-mass configuration. tip_mass_g is the model's mass for the stated tuning."""
    layout: str
    length_mm: float
    width_mm: float
    piezo_mm: float
    substrate_mm: float
    tip_mass_g: float
    damping_ratio: float
    air_drag: float
    tuned_hz: float
    load_ohm: float
    datasheet_tip_g: float
    source: str
    note: str = ""


HARVESTER_PARTS: dict[str, HarvesterPart] = {
    "Mide PPA-1011, light tip mass (60 Hz)": HarvesterPart(
        "unimorph", 53.9, 20.8, 0.15, 0.56, 2.4, 0.00358, 0.10682, 60.0, 17.3e3, 2.6, MIDE,
        "single PZT-5H layer on FR4; matches the datasheet rows within about 13 %"),
    "Mide PPA-1011, heavy tip mass (21 Hz)": HarvesterPart(
        "unimorph", 53.9, 20.8, 0.15, 0.56, 23.7, 0.01481, 0.84755, 21.0, 33.7e3, 25.3, MIDE,
        "single PZT-5H layer on FR4; matches the datasheet rows within about 15 %"),
    "Mide PPA-2011, heavy tip mass (24 Hz)": HarvesterPart(
        "bimorph_parallel", 53.9, 20.8, 0.15, 0.46, 33.4, 1e-5, 1.56394, 24.0, 30.9e3, 25.3, MIDE,
        "two PZT-5H layers on FR4; matches the datasheet rows within about 20 %; the model "
        "needs 33 g where the datasheet used 25 g to reach 24 Hz"),
}


def apply_harvester_part(s: Scenario, name: str) -> Scenario:
    """Swap in a real product; keeps the vibration level, sets its tuned frequency and load."""
    h = HARVESTER_PARTS[name]
    return replace(s, transducer="piezo", piezo_material="PZT-5H (Mide PPA)",
                   substrate_material="FR4", piezo_layout=h.layout, beam_length_mm=h.length_mm,
                   beam_width_mm=h.width_mm, piezo_thickness_mm=h.piezo_mm,
                   substrate_thickness_mm=h.substrate_mm, tip_mass_g=h.tip_mass_g,
                   piezo_damping_ratio=h.damping_ratio, air_drag_ns2_m2=h.air_drag,
                   vibration_freq_hz=h.tuned_hz, load_resistance_ohm=h.load_ohm,
                   piezo_modes=1, duffing_beta_per_mm2=0.0, bistable_well_mm=0.0)


# ---------------------------------------------------------------- energy storage
ABRACON = ("Abracon ADCV-S05R5S datasheet (5.5 V coin supercapacitors): maximum leakage "
           "measured after 72 h at 5.5 V, 25 °C (IEC 62391-1)")
CYMBET = ("Cymbet EnerChip datasheets (DS-72-01, DS-72-02): self-discharge 5-year average at "
          "25 °C, 2.5 %/year non-recoverable + 1.5 %/year recoverable; charge from 4.1 V")
ML = ("Maxell/Panasonic ML2032 datasheets: 65 mAh nominal at 3 V; charge at 3.0-3.3 V; "
      "self-discharge no more than 2 %/year at 20 °C")


@dataclass(frozen=True)
class StoragePart:
    kind: str                   # "supercap" or "battery"
    v_max: float                # supercap rating, or battery charge voltage
    capacitance_f: float = 0.0  # supercap
    leak_ua: float = 0.0        # supercap: datasheet maximum leakage at v_max
    capacity_uah: float = 0.0   # battery
    v_nominal: float = 0.0      # battery
    self_discharge_pct_year: float = 0.0
    volume_cm3: float = float("nan")
    source: str = ""
    note: str = ""


STORAGE_PARTS: dict[str, StoragePart] = {
    "Supercapacitor 0.1 F, 5.5 V (Abracon ADCV-S05R5SA104X)": StoragePart(
        "supercap", 5.5, capacitance_f=0.1, leak_ua=3.0, volume_cm3=1.28, source=ABRACON,
        note="11.5 mm × 12.3 mm"),
    "Supercapacitor 0.47 F, 5.5 V (Abracon ADCV-S05R5SA474Q)": StoragePart(
        "supercap", 5.5, capacitance_f=0.47, leak_ua=6.0, volume_cm3=1.28, source=ABRACON,
        note="11.5 mm × 12.3 mm"),
    "Supercapacitor 1 F, 5.5 V (Abracon ADCV-S05R5SA105R)": StoragePart(
        "supercap", 5.5, capacitance_f=1.0, leak_ua=8.0, volume_cm3=5.55, source=ABRACON,
        note="18.7 mm × 20.2 mm"),
    "Thin-film battery 12 µAh, 3.8 V (Cymbet EnerChip CBC012)": StoragePart(
        "battery", 4.1, capacity_uah=12.0, v_nominal=3.8, self_discharge_pct_year=4.0,
        source=CYMBET,
        note="solid state, surface mount; first month loses about 4 % (recoverable)"),
    "Thin-film battery 50 µAh, 3.8 V (Cymbet EnerChip CBC050)": StoragePart(
        "battery", 4.1, capacity_uah=50.0, v_nominal=3.8, self_discharge_pct_year=4.0,
        source=CYMBET, note="discontinued, not for new designs; first month loses about 5 % "
                            "(recoverable)"),
    "Rechargeable coin cell 65 mAh, 3 V (ML2032)": StoragePart(
        "battery", 3.0, capacity_uah=65000.0, v_nominal=3.0, self_discharge_pct_year=2.0,
        volume_cm3=1.0, source=ML, note="20 mm × 3.2 mm, the size of a CR2032"),
}

YEAR_S = 365.25 * 86400.0
LOWEST_USEFUL_V = 1.8   # the lowest common supply for low-power microcontrollers and radios


def storage_report(s: Scenario, r: dict, name: str, need_w: float = 0.0) -> dict:
    """How a storage part behaves on this harvester.

    Harvest = p_delivered_w (DC into storage with a rectifier; with a plain resistor this
    assumes a lossless rectifier). Highest charge = peak open-circuit voltage minus two
    bridge diode drops, capped at the part's rating. A supercap is usable down to the
    regulator's switch-off voltage (or 0 V without one); its leakage is taken as the
    datasheet maximum at the voltage it sits at (real parts usually leak less, and less
    again as they age in). Battery self-discharge is spread evenly over the year."""
    from raecn.scenarios import open_circuit_voltage

    p = STORAGE_PARTS[name]
    harvest = r.get("p_delivered_w", 0.0)
    harvest = harvest if harvest == harvest else 0.0
    v_dc = max(open_circuit_voltage(s) - 2 * s.diode_drop_v, 0.0)
    if p.kind == "supercap":
        top = min(p.v_max, v_dc)
        bottom = s.pm_off_v if s.pm_enabled else 0.0
        energy = 0.5 * p.capacitance_f * max(top * top - bottom * bottom, 0.0)
        leak = p.leak_ua * 1e-6 * top
        can_charge = top > bottom
    else:
        top = p.v_max
        energy = p.capacity_uah * 1e-6 * 3600.0 * p.v_nominal
        leak = energy * p.self_discharge_pct_year / 100.0 / YEAR_S
        can_charge = v_dc >= p.v_max
    net = harvest - leak
    starts = (not s.pm_enabled) or top >= s.pm_on_v
    too_low = p.kind == "supercap" and not s.pm_enabled and top < LOWEST_USEFUL_V
    inf = float("inf")
    return {"energy_j": energy, "leak_w": leak, "harvest_w": harvest, "net_w": net,
            "top_v": top, "dc_max_v": v_dc, "can_charge": can_charge, "starts": starts,
            "too_low": too_low,
            "fill_s": energy / net if net > 0 and can_charge and energy > 0 else inf,
            "backup_s": energy / (need_w + leak) if need_w + leak > 0 else inf,
            "leak_share": leak / harvest if harvest > 0 else inf, "kind": p.kind}
