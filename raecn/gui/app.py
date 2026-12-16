"""RAECN Sandbox dashboard — Simple and Scientific modes on the real pipeline.

Run from the project root (so the dark theme in .streamlit/config.toml loads):
    streamlit run raecn/gui/app.py
"""
from __future__ import annotations

import io
from dataclasses import asdict, fields, replace

import altair as alt
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from raecn.analysis import amplitude_spectrum  # noqa: E402
from raecn.calibrate import calibrate, load_sweep_best, ringdown_zeta, sweep_peak  # noqa: E402
from raecn.design import broadband_split, reverse_design
from raecn.library import (
    HARVESTER_PARTS,
    POWER_CHIPS,
    STORAGE_PARTS,
    VIBRATION_SOURCES,
    apply_harvester_part,
    apply_power_chip,
    apply_vibration,
    storage_report,
)
from raecn.materials import PIEZO_MATERIALS, SUBSTRATES  # noqa: E402
from raecn.models.array import HarvesterArray, half_power_bandwidth_hz  # noqa: E402
from raecn.models.coil_link import ResonantLink  # noqa: E402
from raecn.report import bench_plan  # noqa: E402
from raecn.scenarios import (
    PRESETS,
    Scenario,
    drift_average,
    evaluate,
    frequency_sweep,
    lifetime_note,  # noqa: E402
    matched_load_ohm,
    phasor_applies,
    piezo_mode_frequencies,
    power_budget,
    simulate,
    strain_check,
    sweep,
    to_json,
    tolerance,
    tuned,
    warnings,
)
from raecn.signals import sources  # noqa: E402
from raecn.thermal import TEG_PARTS, teg_report  # noqa: E402
from raecn.visual import MAP_KEYS, charge_timeline, design_map  # noqa: E402
from raecn.viz import instruments as ins  # noqa: E402

st.set_page_config(page_title="RAECN Sandbox", page_icon="⚡", layout="wide")


# ---------------------------------------------------------------- helpers
def fmt_power(w: float) -> str:
    if not np.isfinite(w):
        return "—"
    for unit, scale in (("W", 1), ("mW", 1e-3), ("µW", 1e-6), ("nW", 1e-9)):
        if abs(w) >= scale:
            return f"{w / scale:.3g} {unit}"
    return f"{w * 1e12:.3g} pW"


def fmt_energy(j: float) -> str:
    return fmt_power(j).replace("W", "J")


def fmt_len(m: float) -> str:
    for unit, scale in (("mm", 1e-3), ("µm", 1e-6), ("nm", 1e-9)):
        if abs(m) >= scale:
            return f"{m / scale:.3g} {unit}"
    return f"{m * 1e12:.3g} pm"


# Widget keys == Scenario field names, so presets can fill every control.
FIELD_NAMES = [f.name for f in fields(Scenario)]


def load_preset():
    s = PRESETS[st.session_state["preset"]]
    for k, v in asdict(s).items():
        if k == "em_drive_freq_hz":
            v = v if v is not None else s.vibration_freq_hz
        st.session_state[k] = v


def _session_scenario() -> Scenario:
    vals = {k: st.session_state[k] for k in FIELD_NAMES if k in st.session_state and k != "name"}
    return replace(Scenario(), **vals)


def _is_num(x: str) -> bool:
    try:
        float(x)
    except ValueError:
        return False
    return True


def _write_back(s: Scenario):
    for k, v in asdict(s).items():
        if k in st.session_state or k in FIELD_NAMES:
            st.session_state[k] = v


def _vib_label(k: str) -> str:
    if not k:
        return "Choose…"
    v = VIBRATION_SOURCES[k]
    return f"{k} — {v.accel_m_s2} m/s², {v.freq_hz:g} Hz"


def pick_vibration():
    name = st.session_state.get("lib_vib")
    if name:
        _write_back(apply_vibration(_session_scenario(), name,
                                    tune=st.session_state.get("lib_tune", True)))


def pick_part():
    name = st.session_state.get("lib_part")
    if name:
        _write_back(apply_harvester_part(_session_scenario(), name))


def pick_chip():
    name = st.session_state.get("lib_chip")
    if name:
        s = apply_power_chip(_session_scenario(), name)
        _write_back(replace(s, sim_duration_s=s.sim_duration_s or 5.0))


if "vibration_accel_m_s2" not in st.session_state:
    st.session_state["preset"] = "Crypto mining farm"
    load_preset()
st.session_state.setdefault("comparison", [])

# ---------------------------------------------------------------- header
st.markdown(
    """
    <style>
    div[data-testid="stMetric"] {background:#151a23;border:1px solid #2a3140;
        border-radius:14px;padding:14px 16px;}
    div[data-testid="stMetricValue"] {font-size:1.6rem;}
    .raecn-note {color:#9aa4b5;font-size:0.9rem;}
    </style>
    """,
    unsafe_allow_html=True,
)
st.title("⚡ RAECN Sandbox")
with st.expander("How far can you trust this?"):
    st.markdown(
        "| Experiment | Measured | RAECN |\n|---|---|---|\n"
        "| PZT-5A bimorph with tip mass (Erturk & Inman 2009) | 45.6 / 48.4 Hz; ≈23.9 mW/g² "
        "at ≈35 kΩ | 45.7 / 48.2 Hz; 23.9 mW/g² at 35.4 kΩ |\n"
        "| PZT-5H bimorph, no tip mass (Erturk & Inman 2011) | 502.5 / 524.7 Hz; 0.15 / 11.0 V "
        "per g | 502.6 / 525.7 Hz; 0.149 / 11.14 V |\n"
        "| Commercial Mide PPA-1011 / PPA-2011 (datasheet) | 100 / 190 nF; 32.1 Hz with "
        "9.3 g; 1.1–31 mW at 0.25–2 g | 98 / 196 nF; 32.9 Hz; power within 15–25 % after "
        "damping calibration |\n"
        "| Magnet-and-coil micro-generator (Beeby et al. 2007), partial | ~30 % efficiency; "
        "same power from three coils | 31–33 %; same within ±2 %; absolute power 38–51 % low at "
        "the measured loads (~34 % at RAECN's best load) |")
    st.caption("Energy books balance at every step; rectifier, SSHI, random-vibration and "
               "coil-link results match closed-form theory; tightening the solver 100× changes "
               "results by under 0.2 %. Limits: damping is the same at every amplitude, lumped "
               "beam models, first mode only in time-domain runs, the host surface is assumed "
               "unaffected, accelerations are peak values. Full details: docs/VALIDATION.md.")
st.caption("Simulated results with a checked energy balance — not measured hardware data.")

mode = st.radio("Mode", ["Simple", "Scientific"], horizontal=True,
                label_visibility="collapsed")
scientific = mode == "Scientific"

# ---------------------------------------------------------------- controls
with st.sidebar:
    st.header("Scenario")
    st.selectbox("Start from a preset", list(PRESETS), key="preset", on_change=load_preset)
    with st.expander("Real-world picks (measured places, products, chips)"):
        st.checkbox("Retune the harvester to the vibration", value=True, key="lib_tune")
        st.selectbox("Real vibration source", [""] + list(VIBRATION_SOURCES), key="lib_vib",
                     on_change=pick_vibration,
                     format_func=_vib_label)
        st.selectbox("Real harvester product", [""] + list(HARVESTER_PARTS), key="lib_part",
                     on_change=pick_part, format_func=lambda k: k or "Choose…")
        st.selectbox("Real power-management chip", [""] + list(POWER_CHIPS), key="lib_chip",
                     on_change=pick_chip, format_func=lambda k: k or "Choose…")
        for key, table in (("lib_vib", VIBRATION_SOURCES), ("lib_part", HARVESTER_PARTS),
                           ("lib_chip", POWER_CHIPS)):
            k = st.session_state.get(key)
            if k:
                _price = getattr(table[k], "price_usd_1k", None)
                st.caption(f"{k}: {table[k].source}. {table[k].note}"
                           + (f" List price ${_price:.2f} each at 1,000 (Analog Devices)."
                              if _price else ""))

    st.subheader("Energy input — vibration")
    shape_names = {"sine": "Steady hum", "shock": "Single shock", "random": "Random",
                   "recording": "Recording"}
    st.radio("Vibration type", list(shape_names), key="vibration_shape", horizontal=True,
             format_func=shape_names.get)
    shape = st.session_state["vibration_shape"]
    if shape in ("sine", "shock"):
        st.number_input("Vibration strength, peak (m/s²)", 0.0, 10000.0, step=0.1,
                        key="vibration_accel_m_s2",
                        help="PEAK acceleration of the surface the harvester sits on "
                             "(RMS × 1.414 for a sine). 1 g = 9.81 m/s².")
        _a = st.session_state["vibration_accel_m_s2"]
        st.caption(f"{_a / 9.81:.3g} g peak · {_a / 2 ** 0.5:.3g} m/s² RMS")
    if shape == "sine":
        st.number_input("Vibration frequency (Hz)", 1.0, 20000.0, step=10.0,
                        key="vibration_freq_hz")
        st.number_input("Speed drift (± %)", 0.0, 50.0, step=1.0, key="vibration_drift_pct",
                        help="Motors and engines rarely hold one speed. The frequency wanders "
                             "slowly across this band; RAECN averages the power over it.")
    elif shape == "shock":
        st.number_input("Shock length (ms)", 0.1, 200.0, step=1.0, key="shock_width_ms")
    elif shape == "random":
        st.number_input("Vibration level, PSD ((m/s²)²/Hz)", 1e-7, 100.0, format="%.4g",
                        key="random_psd", help="Flat one-sided acceleration spectral density.")
        st.number_input("Band from (Hz)", 0.1, 20000.0, step=10.0, key="random_f_lo_hz")
        st.number_input("Band to (Hz)", 1.0, 50000.0, step=10.0, key="random_f_hi_hz")
        st.number_input("Record length (s)", 0.1, 30.0, step=0.5, key="random_duration_s")
        if scientific:
            st.number_input("Random seed", 1, 99999, step=1, key="random_seed")
        _band = max(st.session_state["random_f_hi_hz"] - st.session_state["random_f_lo_hz"], 0)
        st.caption(f"≈ {np.sqrt(st.session_state['random_psd'] * _band):.3g} m/s² RMS")
    else:
        up = st.file_uploader("Accelerometer CSV (time, acceleration)", type=["csv", "txt", "tsv"])
        unit = st.selectbox("Acceleration unit", ["m/s^2", "g"])
        fs_one = st.number_input("Sample rate if one column (Hz)", 0.0, 1e7, value=0.0)
        if up is not None:
            try:
                t_rec, a_rec = sources.parse_recording_csv(
                    up.getvalue().decode("utf-8", "replace"), unit, fs_one or None)
                st.session_state["_rec"] = (t_rec, a_rec)
                st.caption(f"Loaded {len(t_rec):,} samples, {t_rec[-1]:.3g} s.")
            except ValueError as exc:
                st.session_state.pop("_rec", None)
                st.error(f"Could not read that file: {exc}")
    st.number_input("Ambient temperature (°C)", -60.0, 300.0, step=5.0, key="temperature_c",
                    help="Piezo materials follow their reported temperature data (where it "
                         "exists); also triggers material warnings.")

    st.subheader("Harvester")
    st.radio("Transducer", ["electromagnetic", "piezo"], key="transducer", horizontal=True,
             format_func=lambda x: "Magnet & coil" if x == "electromagnetic" else "Piezo")
    piezo = st.session_state["transducer"] == "piezo"
    if piezo:
        st.selectbox("Piezo material", list(PIEZO_MATERIALS), key="piezo_material")
        mat = PIEZO_MATERIALS[st.session_state["piezo_material"]]
        st.caption(f"Data: **{mat.confidence}**. {mat.source}")
        st.selectbox("Layout", ["bimorph_series", "bimorph_parallel", "unimorph"],
                     key="piezo_layout", format_func=lambda x: x.replace("_", ", "))
        if scientific:
            st.selectbox("Substrate", list(SUBSTRATES), key="substrate_material")
        st.number_input("Beam length (mm)", 0.5, 2000.0, step=1.0, key="beam_length_mm")
        st.number_input("Beam width (mm)", 0.5, 500.0, step=1.0, key="beam_width_mm")
        st.number_input("Piezo layer thickness (mm)", 0.005, 10.0, step=0.01, format="%.3f",
                        key="piezo_thickness_mm")
        if scientific:
            st.number_input("Substrate thickness (mm)", 0.0, 10.0, step=0.01, format="%.3f",
                            key="substrate_thickness_mm")
        st.number_input("Tip mass (g)", 0.0, 5000.0, step=0.5, format="%.4g", key="tip_mass_g")
        if scientific:
            st.number_input("Damping ratio ζ", 0.0005, 0.5, step=0.001, format="%.4f",
                            key="piezo_damping_ratio")
            st.number_input("Bending modes (steady sine into a resistor)", 1, 4, step=1,
                            key="piezo_modes",
                            help="1 = fundamental only. More modes matter well above the "
                                 "first resonance.")
    else:
        st.number_input("Resonant frequency — tuned to (Hz)", 1.0, 20000.0, step=10.0,
                        key="resonant_freq_hz",
                        help="Match this to the vibration frequency for the most energy.")
        if scientific:
            st.number_input("Mechanical Q", 1.0, 5000.0, step=5.0, key="quality_factor")
            st.number_input("Moving mass (g)", 0.1, 5000.0, step=1.0, key="mass_g")
        st.number_input("Magnet–coil coupling Bl (N/A)", 0.0, 500.0, step=1.0,
                        key="coupling_bl",
                        help="How strongly magnet motion turns into voltage. 0 = no conversion.")
    st.number_input("Load resistance (Ω)", 0.1, 1e9, step=10.0, key="load_resistance_ohm",
                    format="%.4g", help="The device being powered.")
    if not piezo and scientific:
        st.number_input("Coil resistance (Ω)", 0.0, 1e5, step=5.0, key="coil_resistance_ohm")
        st.number_input("Coil inductance (mH)", 0.0, 1e4, step=0.5, key="coil_inductance_mh")
    if scientific:
        st.number_input("Room to move, ± (mm; 0 = unchecked)", 0.0, 100.0, step=0.1,
                        key="max_stroke_mm", help="Warns when the mass or beam tip would hit "
                                                  "its end stops.")

    def _current():
        vals = {k: st.session_state[k] for k in FIELD_NAMES
                if k in st.session_state and k != "name"}
        return replace(Scenario(), **vals)

    def _tune():
        try:
            t = tuned(_current())
            for k in ("resonant_freq_hz", "tip_mass_g", "beam_length_mm"):
                st.session_state[k] = getattr(t, k)
        except ValueError as exc:
            st.session_state["_tune_error"] = str(exc)

    def _match():
        st.session_state["load_resistance_ohm"] = float(f"{matched_load_ohm(_current()):.4g}")

    c1, c2 = st.columns(2)
    c1.button("Tune to vibration", on_click=_tune, use_container_width=False)
    c2.button("Match the load", on_click=_match)
    if st.session_state.pop("_tune_error", None):
        st.error("Couldn't tune: the target frequency is out of reach for this beam.")

    st.subheader("Output circuit")
    oc_names = {"resistor": "Resistor", "rectifier": "Rectifier + storage", "sshi": "SSHI (piezo)"}
    if not piezo and st.session_state.get("output_circuit") == "sshi":
        st.session_state["output_circuit"] = "rectifier"
    st.radio("Output", [k for k in oc_names if piezo or k != "sshi"], key="output_circuit",
             format_func=oc_names.get, horizontal=True, label_visibility="collapsed")
    if st.session_state["output_circuit"] != "resistor":
        st.number_input("Storage capacitor (µF)", 0.001, 1e6, format="%.4g",
                        key="storage_capacitance_uf")
        st.number_input("Charge target (V)", 0.1, 100.0, step=0.1, key="charge_target_v")
        st.checkbox("Charging only (no load yet)", key="charging_only")
        st.checkbox("Power a device through a regulator", key="pm_enabled")
        if st.session_state["charging_only"] or st.session_state["pm_enabled"]:
            st.number_input("Simulated time (s)", 0.0, 60.0, step=0.5, key="sim_duration_s",
                            help="0 means 2 s when charging, 5 s with a device.")
        if st.session_state["pm_enabled"]:
            st.number_input("Device power while running (µW)", 0.0, 1e6, format="%.4g",
                            key="pm_load_power_uw")
            st.number_input("Regulator switches on at (V)", 0.1, 50.0, step=0.1, key="pm_on_v")
            st.number_input("…and off at (V)", 0.1, 50.0, step=0.1, key="pm_off_v")
            if scientific:
                st.number_input("Regulator efficiency", 0.05, 1.0, step=0.05,
                                key="pm_efficiency")
                st.number_input("Regulator standby current (µA)", 0.0, 100.0, step=0.1,
                                key="pm_quiescent_ua")
        if scientific:
            st.number_input("Diode drop, each (V)", 0.0, 2.0, step=0.05, key="diode_drop_v")
            st.number_input("Starting storage voltage (V)", 0.0, 100.0, step=0.1,
                            key="storage_initial_v")
            if st.session_state["output_circuit"] == "sshi":
                st.number_input("Inversion quality γ", 0.0, 0.99, step=0.05,
                                key="inversion_quality")
    if scientific:
        st.subheader("Nonlinearity & temperature")
        st.number_input("Air drag c₂ (N·s²/m²; 0 = off)", 0.0, 100.0, step=0.01, format="%.4f",
                        key="air_drag_ns2_m2",
                        help="Damping that grows with motion (force c₂·|v|·v), as measured on real "
                             "harvesters. Runs use the time-domain engine.")
        st.number_input("Two-well (bistable) spring: wells at ± (mm; 0 = off)", 0.0, 50.0,
                        step=0.1, key="bistable_well_mm",
                        help="Negative spring plus cubic hardening, as made by repelling or "
                             "attracting magnets. Strong shaking makes it snap between wells.")
        st.number_input("Spring nonlinearity β (per mm²)", -1.0, 1.0, step=0.01, format="%.4f",
                        key="duffing_beta_per_mm2", help="+ hardens, − softens.")
        st.checkbox("Use reported temperature data for the materials",
                    key="use_temperature_data",
                    help="Piezo: reported material curves. Magnet & coil: copper resistance "
                         "and NdFeB magnet strength versus temperature.")
        if piezo:
            st.number_input("Extra d31 temperature coeff. (%/°C)", -5.0, 5.0, step=0.01,
                            key="tc_d31_pct_per_c")
            st.number_input("Extra Young's modulus temperature coeff. (%/°C)", -5.0, 5.0, step=0.01,
                            key="tc_youngs_pct_per_c")
            st.number_input("Extra permittivity temperature coeff. (%/°C)", -5.0, 5.0, step=0.01,
                            key="tc_eps_pct_per_c")
        else:
            st.number_input("Spring stiffness temperature coeff. (%/°C)", -5.0, 5.0, step=0.01,
                            key="tc_stiffness_pct_per_c")

    if not piezo:
        st.subheader("Energy input — electromagnetic")
        st.number_input("Coil drive voltage (V peak)", 0.0, 1000.0, step=0.01,
                        key="em_drive_voltage_v",
                        help="Optional voltage pushed into the coil. It adds energy, and the "
                             "ledger counts it as input.")
        if scientific:
            st.number_input("Drive frequency (Hz)", 1.0, 20000.0, step=10.0,
                            key="em_drive_freq_hz")

values = {k: st.session_state[k] for k in FIELD_NAMES
          if k in st.session_state and k != "name"}
if not scientific:  # simple mode keeps the drive on the vibration frequency
    values["em_drive_freq_hz"] = None
if values.get("transducer") == "piezo":
    values["em_drive_voltage_v"] = 0.0
scenario = replace(Scenario(), **values,
                   name=st.session_state["preset"] + " (edited)")
piezo = scenario.is_piezo
try:
    f_res = scenario.natural_frequency_hz
    if piezo:
        _ph = scenario.piezo_harvester()
        st.sidebar.caption(f"Resonates at **{_ph.natural_frequency_hz:.4g} Hz** (short circuit) "
                           f"to **{_ph.open_circuit_frequency_hz:.4g} Hz** (open circuit).")
        if scenario.piezo_modes > 1:
            _hi = piezo_mode_frequencies(scenario, int(scenario.piezo_modes))[1:]
            st.sidebar.caption("Higher modes: " + ", ".join(f"{f:.4g}" for f in _hi) + " Hz")
except ValueError as exc:
    st.error(f"Check the harvester settings: {exc}")
    st.stop()


@st.cache_data(show_spinner="Simulating…")
def run(s: Scenario):
    res, metrics = simulate(s)
    return res, metrics


if scenario.vibration_shape == "recording" and "_rec" not in st.session_state:
    st.info("Load an accelerometer CSV (time, acceleration) in the sidebar to run a recording.")
    st.stop()
try:
    if scenario.vibration_shape == "recording":
        with st.spinner("Simulating your recording…"):
            result, m = simulate(scenario,
                                 recording=sources.from_samples(*st.session_state["_rec"]))
    else:
        result, m = run(scenario)
except Exception as exc:  # show the reason instead of a traceback
    st.error(f"Could not run this scenario: {exc}")
    st.stop()
led = result.energy

# ---------------------------------------------------------------- tabs
tab_names = (["Results", "Compare runs", "Sweep"] + (["Instruments", "Data"] if scientific else [])
             + ["Power budget", "Tolerance", "Coil link", "Array", "Design for me",
                "Lab test plan", "Recalibrate", "Design map", "Several beams",
                "Heat instead?"])
tabs = st.tabs(tab_names)

with tabs[0]:
    dc = scenario.output_circuit != "resistor"
    shock = (scenario.vibration_shape in ("shock", "recording")
             or (dc and (scenario.charging_only or scenario.pm_enabled)))  # report energy
    p_in = m["p_in_vibration_w"] + max(m["p_in_em_drive_w"], 0.0)
    elec_loss = m["p_coil_loss_w"] + m["p_diode_loss_w"] + m["p_inversion_loss_w"]
    c1, c2, c3, c4 = st.columns(4)
    if shock:
        c1.metric("Energy in", fmt_energy(m["energy_in_j"]))
        c2.metric("Energy banked + to load" if dc else "Energy out to load",
                  fmt_energy(m["energy_delivered_j"]))
    else:
        c1.metric("Power in", fmt_power(p_in))
        c2.metric("DC power out" if dc else "Power out to load", fmt_power(m["p_delivered_w"]))
    c3.metric("Efficiency", f"{100 * m['efficiency']:.1f} %")
    c4.metric("Lost as heat", fmt_power(m["p_mech_loss_w"] + elec_loss)
              if not shock else fmt_energy(float(led.dissipated_j[-1])))

    # where the energy goes
    lb = led.loss_breakdown
    if shock:
        flows = [("in", "Vibration", float(led.input_breakdown["vibration"][-1])),
                 ("in", "EM drive", float(led.input_breakdown.get("em_drive", [0.0])[-1])),
                 ("out", "Delivered to load", float(led.delivered_j[-1])),
                 ("out", "Mechanical loss", float(lb["mechanical"][-1])),
                 ("out", "Coil heating", float(lb.get("coil", [0.0])[-1])),
                 ("out", "Diode loss", float(lb.get("diodes", [0.0])[-1])),
                 ("out", "Inversion loss", float(lb.get("inversion", [0.0])[-1])),
                 ("out", "Still stored", float(led.stored_j[-1]))]
        unit_lbl = "energy (µJ)"
    else:
        flows = [("in", "Vibration", m["p_in_vibration_w"]),
                 ("in", "EM drive", max(m["p_in_em_drive_w"], 0.0)),
                 ("out", "Delivered to load", m["p_delivered_w"]),
                 ("out", "Mechanical loss", m["p_mech_loss_w"]),
                 ("out", "Coil heating", m["p_coil_loss_w"]),
                 ("out", "Diode loss", m["p_diode_loss_w"]),
                 ("out", "Inversion loss", m["p_inversion_loss_w"])]
        unit_lbl = "power (µW)"
    flows = [f for f in flows if f[2] > 0 or f[1] in ("Vibration", "Delivered to load")]
    df_flow = pd.DataFrame(flows, columns=["side", "channel", "value"])
    df_flow["value"] *= 1e6
    df_flow["side"] = df_flow["side"].map({"in": "Energy in", "out": "Where it goes"})
    palette = alt.Scale(domain=["Vibration", "EM drive", "Delivered to load", "Mechanical loss",
                                "Coil heating", "Diode loss", "Inversion loss", "Still stored"],
                        range=["#4cc9f0", "#b8b8ff", "#06d6a0", "#f72585", "#ff9f1c", "#d4a373",
                               "#ff8fc7", "#ffd166"])
    chart = (alt.Chart(df_flow).mark_bar(cornerRadius=6)
             .encode(y=alt.Y("side:N", title=None, sort=["Energy in", "Where it goes"]),
                     x=alt.X("sum(value):Q", title=unit_lbl, stack="zero"),
                     color=alt.Color("channel:N", scale=palette,
                                     legend=alt.Legend(orient="bottom", title=None,
                                                       columns=3, labelLimit=200)),
                     tooltip=["channel", alt.Tooltip("value:Q", format=".4g")])
             .properties(height=alt.Step(56), title="Where the energy goes")
             .configure_scale(bandPaddingInner=0.25)
             .configure_axisY(labelFontSize=13, labelLimit=200))
    st.altair_chart(chart, width="stretch")

    # plain-English read-out
    detune = scenario.vibration_freq_hz - f_res
    bandwidth = (2 * scenario.piezo_damping_ratio * f_res if piezo
                 else scenario.resonant_freq_hz / scenario.quality_factor)
    notes = []
    if not shock and abs(detune) > 2 * bandwidth:
        notes.append(f"The harvester resonates {abs(detune):.0f} Hz away from the vibration, "
                     "so it barely moves. Use **Tune to vibration** in the sidebar"
                     + (" to resize the tip mass (or the beam)." if piezo else "."))
    r_opt = matched_load_ohm(scenario)
    if (piezo or scenario.coupling_bl > 0) and np.isfinite(r_opt) and not (
            dc and (scenario.charging_only or scenario.pm_enabled)) and not (
            0.7 < scenario.load_resistance_ohm / r_opt < 1.4):
        notes.append(f"Try a load near {r_opt:.4g} Ω. That's where this "
                     f"{'piezo' if piezo else 'coil'} delivers the most power.")
    if not piezo and scenario.coupling_bl == 0:
        notes.append("Coupling is 0, so nothing is converted to electricity.")
    for w in warnings(scenario) + strain_check(scenario, m):
        st.warning(w)
    if np.isfinite(m.get("days_per_coin_cell", float("nan"))):
        _d = m["days_per_coin_cell"]
        _when = f"{_d * 24:.3g} hours" if _d < 1 else (f"{_d:.3g} days" if _d < 365
                                                         else f"{_d / 365:.3g} years")
        _env = (f", from about {m['envelope_cm3']:.2g} cm³ (a coin cell is 1 cm³)"
                if np.isfinite(m.get("envelope_cm3", float("nan"))) else "")
        st.caption(f"Harvests a CR2032 coin cell's worth of energy every {_when}{_env}. "
                   f"Moving mass {m['moving_mass_g']:.3g} g.")
    if scenario.is_piezo and np.isfinite(m.get("displacement_peak_m", np.nan)):
        with st.expander("Picture of the beam at full swing"):
            _lim = PIEZO_MATERIALS[scenario.piezo_material].strain_caution_ue
            _ue = m.get("piezo_strain_peak_ue", np.nan)
            _bl, _sg = 1.8751040687, None
            _sg = (np.cosh(_bl) + np.cos(_bl)) / (np.sinh(_bl) + np.sin(_bl))
            _xi = np.linspace(0, 1, 60)
            _phi = ((np.cosh(_bl * _xi) - np.cos(_bl * _xi) - _sg * (np.sinh(_bl * _xi)
                     - np.sin(_bl * _xi))) / (np.cosh(_bl) - np.cos(_bl)
                                              - _sg * (np.sinh(_bl) - np.sin(_bl))))
            _cur = ((np.cosh(_bl * _xi) + np.cos(_bl * _xi) - _sg * (np.sinh(_bl * _xi)
                     + np.sin(_bl * _xi))) / 2.0)
            _z = m["displacement_peak_m"] * 1e3
            figb, axb = plt.subplots(figsize=(6, 2.2))
            _L = scenario.beam_length_mm
            _q = (_cur * _ue / _lim) if _lim and np.isfinite(_ue) else _cur * 0
            for i in range(59):
                axb.plot(_xi[i:i + 2] * _L, _phi[i:i + 2] * _z, lw=6, solid_capstyle="round",
                         color=plt.cm.RdYlGn_r(min(max(_q[i], 0), 1)))
            axb.set_xlabel("along the beam (mm)")
            axb.set_ylabel("tip swing (mm)")
            axb.set_title("Colour: bending strain, green (low) to red (caution limit)",
                          fontsize=9)
            st.pyplot(figb)
            plt.close(figb)
            st.caption("Shape of the first bending mode at its peak; the strain is highest at "
                       "the clamp. The browser version animates this.")
    _life = lifetime_note(scenario, m)
    if _life:
        st.info(_life)
    if scenario.vibration_shape == "sine" and scenario.vibration_drift_pct > 0:
        _b = replace(scenario, output_circuit="resistor", pm_enabled=False)
        if phasor_applies(_b):
            _dr, _p0 = drift_average(_b), evaluate(_b)["p_delivered_w"]
            st.caption(f"With the speed drifting ±{scenario.vibration_drift_pct:g}% "
                       f"({_dr['f_lo_hz']:.3g}–{_dr['f_hi_hz']:.3g} Hz), the bare harvester "
                       f"averages {100 * _dr['mean_w'] / _p0:.0f}% of its power, dipping to "
                       f"{100 * _dr['worst_w'] / _p0:.0f}% at the edges.")
        else:
            st.caption("Speed drift is averaged only for the linear model; run a frequency "
                       "sweep instead.")
    if m.get("well_hops") is not None:
        st.caption(f"Snap-throughs between wells during the measured window: {m['well_hops']}")
    if not piezo and scenario.em_drive_voltage_v > 0:
        notes.append("The coil drive is on. Part of the output is simply the drive powering "
                     "the load, so it isn't harvested energy. The drive is counted as input, "
                     "so efficiency stays honest.")
    if dc and scenario.pm_enabled:
        if np.isfinite(m["device_first_on_s"]):
            notes.append(f"Your device first switches on after {m['device_first_on_s']:.3g} s, "
                         f"then runs {100 * m['device_on_fraction']:.1f}% of the time "
                         f"({m['device_turn_ons']} start-ups), averaging "
                         f"{1e6 * m['p_device_w']:.3g} µW of useful power.")
        else:
            notes.append(f"Your device never switches on: storage reached only "
                         f"{m['storage_v_final']:.3g} V of the {scenario.pm_on_v:g} V needed.")
    elif dc:
        if np.isfinite(m.get("charge_time_s", float("nan"))):
            notes.append(f"The storage capacitor reaches {scenario.charge_target_v:g} V after "
                         f"{m['charge_time_s'] * 1000:.4g} ms.")
        elif np.isfinite(m.get("charge_time_estimate_s", float("nan"))):
            notes.append(f"At the current rate it would take about "
                         f"{m['charge_time_estimate_s']:.3g} s to reach "
                         f"{scenario.charge_target_v:g} V.")
        else:
            notes.append(f"The storage settles near {m['storage_v_final']:.3g} V.")
    st.markdown(
        f"The mass moves about **{fmt_len(m['displacement_peak_m'])}** and the "
        f"{'storage' if dc else 'load'} sees **{1000 * m['load_voltage_rms_v']:.3g} mV RMS**. "
        f"Energy books balance to within **{100 * m['balance_error']:.1e} %**.")
    for n in notes:
        st.info(n)
    if dc:
        vs = result.bus["storage.voltage"]
        dfv = pd.DataFrame({"time (ms)": vs.t * 1e3, "storage voltage (V)": vs.values})
        if scenario.pm_enabled and "device.on" in result.bus:
            dfv["device on"] = np.interp(vs.t, result.bus["device.on"].t,
                                         result.bus["device.on"].values)
        st.altair_chart(alt.Chart(dfv.iloc[:: max(1, len(dfv) // 3000)])
                        .mark_line(color="#06d6a0", strokeWidth=2.5)
                        .encode(x="time (ms):Q", y="storage voltage (V):Q")
                        .properties(height=240, title="Storage capacitor voltage"), width="stretch")
        if "device on" in dfv:
            st.altair_chart(alt.Chart(dfv.iloc[:: max(1, len(dfv) // 3000)])
                            .mark_area(color="#4cc9f0", opacity=0.6, interpolate="step-after")
                            .encode(x="time (ms):Q", y=alt.Y("device on:Q", title="device on"))
                            .properties(height=90), width="stretch")
        if np.isfinite(m.get("piezo_strain_peak_ue", float("nan"))):
            st.caption(f"Peak root strain: {m['piezo_strain_peak_ue']:.0f} µε")
    if (scenario.vibration_shape == "sine" and not dc and scenario.duffing_beta_per_mm2
            and st.button("Run up/down frequency sweep (nonlinear spring)")):
        span = max(0.3 * f_res, 5.0)
        fr = np.linspace(max(1.0, f_res - span), f_res + span, 20)
        with st.spinner("Sweeping up and down…"):
            up_df = frequency_sweep(scenario, fr).assign(direction="up")
            dn_df = frequency_sweep(scenario, fr[::-1]).assign(direction="down")
        both = pd.concat([up_df, dn_df])
        both["Power out (µW)"] = both.p_delivered_w * 1e6
        st.altair_chart(alt.Chart(both).mark_line(point=True, strokeWidth=2)
                        .encode(x=alt.X("frequency_hz:Q", title="vibration frequency (Hz)"),
                                y="Power out (µW):Q",
                                color=alt.Color("direction:N", scale=alt.Scale(
                                    range=["#ff8fc7", "#4cc9f0"])))
                        .properties(height=280, title="Up vs down sweep: where they differ, "
                                    "output depends on history"), width="stretch")

    if st.button("➕ Add this run to the comparison"):
        st.session_state["comparison"].append(asdict(scenario) | m)
        st.toast("Added to Compare runs")

with tabs[1]:
    comp = st.session_state["comparison"]
    if not comp:
        st.write("Add runs from the Results tab to compare them side by side.")
    else:
        dfc = pd.DataFrame(comp)
        dfc.insert(0, "run", [f"#{i + 1}" for i in range(len(dfc))])
        dfc["power out (µW)"] = dfc["p_delivered_w"] * 1e6
        dfc["efficiency (%)"] = dfc["efficiency"] * 100
        st.altair_chart(
            alt.Chart(dfc).mark_bar(cornerRadius=6, color="#06d6a0")
            .encode(x=alt.X("run:N", sort=None), y="power out (µW):Q",
                    tooltip=["run", "name", "vibration_freq_hz", "resonant_freq_hz",
                             "load_resistance_ohm", "power out (µW)", "efficiency (%)"])
            .properties(height=260), width="stretch")
        show = ["run", "name", "vibration_accel_m_s2", "vibration_freq_hz", "resonant_freq_hz",
                "coupling_bl", "load_resistance_ohm", "em_drive_voltage_v",
                "power out (µW)", "efficiency (%)"]
        st.dataframe(dfc[show], hide_index=True, width="stretch")
        c1, c2 = st.columns(2)
        c1.download_button("Download comparison (CSV)", dfc.to_csv(index=False),
                           "raecn_comparison.csv", "text/csv")
        if c2.button("Clear comparison"):
            st.session_state["comparison"] = []
            st.rerun()

with tabs[2]:
    fast = phasor_applies(scenario)
    if scenario.vibration_shape == "recording":
        st.write("Sweeps aren't available for recordings.")
    else:
        if not fast:
            st.caption("This setup needs full simulations for every point, so the sweep is "
                       "limited to 16 points and runs when you press the button.")
        sweepable = {
            "Harvester resonant frequency (Hz)": "resonant_freq_hz",
            "Vibration frequency (Hz)": "vibration_freq_hz",
            "Load resistance (Ω)": "load_resistance_ohm",
            "Magnet–coil coupling Bl (N/A)": "coupling_bl",
            "Vibration strength (m/s²)": "vibration_accel_m_s2",
            "Coil drive voltage (V)": "em_drive_voltage_v",
        }
        if piezo:
            sweepable = {k: v for k, v in sweepable.items()
                         if v not in ("resonant_freq_hz", "coupling_bl", "em_drive_voltage_v")}
            sweepable |= {"Tip mass (g)": "tip_mass_g", "Beam length (mm)": "beam_length_mm",
                          "Beam width (mm)": "beam_width_mm",
                          "Piezo layer thickness (mm)": "piezo_thickness_mm"}
            if scientific:
                sweepable |= {"Substrate thickness (mm)": "substrate_thickness_mm",
                              "Damping ratio ζ": "piezo_damping_ratio"}
        elif scientific:
            sweepable |= {"Mechanical Q": "quality_factor", "Moving mass (g)": "mass_g",
                          "Coil resistance (Ω)": "coil_resistance_ohm"}
        label = st.selectbox("Vary", list(sweepable))
        key = sweepable[label]
        cur = float(getattr(scenario, key)) or 1.0
        c1, c2, c3 = st.columns(3)
        lo = c1.number_input("From", value=cur * 0.5 if key != "vibration_accel_m_s2" else 0.0)
        hi = c2.number_input("To", value=cur * 1.5 if cur else 1.0)
        n = c3.slider("Points", 5, 400, 120) if fast else 16
        log = key in ("load_resistance_ohm",) and lo > 0
        grid = np.geomspace(lo, hi, n) if log else np.linspace(lo, hi, n)
        if fast or st.button("Run sweep"):
            with st.spinner("Sweeping…"):
                dfs = sweep(scenario, **{key: grid})
            dfs["Power out (µW)"] = dfs.p_delivered_w * 1e6
            dfs["Efficiency (%)"] = dfs.efficiency * 100
            dfs["Mechanical loss (µW)"] = dfs.p_mech_loss_w * 1e6
            dfs["Coil heating (µW)"] = dfs.p_coil_loss_w * 1e6
            long = dfs.melt(id_vars=[key], value_vars=["Power out (µW)", "Mechanical loss (µW)",
                                                       "Coil heating (µW)"])
            st.altair_chart(
                alt.Chart(long).mark_line(strokeWidth=2.5)
                .encode(x=alt.X(f"{key}:Q", title=label,
                                scale=alt.Scale(type="log" if log else "linear")),
                        y=alt.Y("value:Q", title="µW"),
                        color=alt.Color("variable:N", legend=alt.Legend(orient="bottom",
                                                                        title=None),
                                        scale=alt.Scale(range=["#06d6a0", "#f72585", "#ff9f1c"])),
                        tooltip=[key, "variable", alt.Tooltip("value:Q", format=".4g")])
                .properties(height=320), width="stretch")
            best = dfs.loc[dfs.p_delivered_w.idxmax()]
            st.success(f"Best in this range: **{label} = {best[key]:.4g}** → "
                       f"{fmt_power(best.p_delivered_w)} out, {100 * best.efficiency:.1f} % "
                       "efficient.")
            st.download_button("Download sweep (CSV)", dfs.to_csv(index=False),
                               f"raecn_sweep_{key}.csv", "text/csv")

if scientific:
    with tabs[3]:
        t_end = led.t[-1]
        f_show = (scenario.vibration_freq_hz if scenario.vibration_shape == "sine"
                  else f_res)
        last = 6 / f_show
        with plt.rc_context(ins.INSTRUMENT_STYLE):
            fig, axs = plt.subplots(2, 2, figsize=(12, 7.5))
            fig.subplots_adjust(hspace=0.4, wspace=0.38)
            src = ("coil.drive_voltage" if (not piezo and scenario.vibration_shape == "sine"
                                            and scenario.vibration_accel_m_s2 == 0)
                   else "base.acceleration")
            term = "piezo.voltage" if piezo else ("coil.current" if dc else "load.voltage")
            ins.scope(axs[0, 0], result.bus[src], result.bus[term],
                      last_s=None if scenario.vibration_shape == "shock" else last)
            ins.energy_plot(axs[0, 1], led)
            lv = result.bus["load.voltage"]
            win = lv if scenario.vibration_shape == "shock" else lv.window(
                t_end - 50 / f_show, t_end)
            ins.spectrum_plot(axs[1, 0], amplitude_spectrum(win, window="flattop"),
                              "load voltage", f_max_hz=min(4 * f_show,
                                                           lv.sample_rate_hz / 2))
            ins.lissajous(axs[1, 1], result.bus["mass.velocity"],
                          result.bus["load.voltage" if piezo else "coil.current"],
                          last_s=None if scenario.vibration_shape == "shock" else last)
            st.pyplot(fig)
            plt.close(fig)
        st.caption("Lissajous: velocity vs " + ("load voltage. The ellipse shows the lag added "
                   "by the piezo's capacitance." if piezo else "current. A straight line means the "
                   "coil is purely resistive. An ellipse shows inductive phase lag."))

        if phasor_applies(scenario):
            fr = np.linspace(max(1.0, 0.5 * f_res), 1.5 * f_res, 400)
            dfb = sweep(scenario, vibration_freq_hz=fr)
            st.altair_chart(
                alt.Chart(dfb.assign(**{"Power out (µW)": dfb.p_delivered_w * 1e6}))
                .mark_line(color="#4cc9f0", strokeWidth=2.5)
                .encode(x=alt.X("vibration_freq_hz:Q", title="vibration frequency (Hz)"),
                        y=alt.Y("Power out (µW):Q", scale=alt.Scale(type="log")))
                .properties(height=260, title="Frequency response of delivered power"),
                width="stretch")

    with tabs[4]:
        st.json({"scenario": asdict(scenario), "results": m,
                 "phasor_check": evaluate(scenario) if scenario.vibration_shape == "sine"
                 else "n/a for shocks"}, expanded=False)
        df = result.bus.to_dataframe()
        st.dataframe(df.iloc[:: max(1, len(df) // 2000)], width="stretch",
                     height=300)
        c1, c2 = st.columns(2)
        c1.download_button("Download signals (CSV)", df.to_csv(index=False),
                           "raecn_run.csv", "text/csv")
        try:
            import tempfile

            with tempfile.NamedTemporaryFile(suffix=".h5") as tmp:
                result.bus.to_hdf5(tmp.name)
                c2.download_button("Download signals (HDF5)",
                                   io.BytesIO(open(tmp.name, "rb").read()),
                                   "raecn_run.h5")
        except ImportError:
            c2.caption("Install h5py for HDF5 export.")

T0 = 5 if scientific else 3

with tabs[T0]:
    st.subheader("Can it power my device?")
    c1, c2, c3, c4 = st.columns(4)
    need = c1.number_input("Constant draw (µW)", 0.0, 1e9, 1.0)
    ev = c2.number_input("Energy per event (µJ)", 0.0, 1e9, 50.0)
    every = c3.number_input("One event every (s)", 0.0, 1e9, 60.0)
    conv = c4.number_input("Converter efficiency (%)", 0.0, 100.0, 80.0)
    is_event = scenario.vibration_shape in ("shock", "recording") or (
        scenario.output_circuit != "resistor" and (scenario.charging_only or scenario.pm_enabled))
    avail = (m["energy_delivered_j"] / max(float(led.t[-1]), 1e-12)
             if is_event and not scenario.charging_only else m["p_delivered_w"])
    b = power_budget(avail, need * 1e-6, ev * 1e-6, every, conv / 100)
    if b["need_w"] <= 0:
        st.write("Enter what your device needs.")
    elif b["supported"]:
        st.success(f"Yes: about {b['margin']:.3g}× what it needs "
                   f"({fmt_power(b['usable_w'])} usable vs {fmt_power(b['need_w'])} needed).")
    else:
        st.error(f"Not yet: it covers {100 * b['usable_w'] / b['need_w']:.3g}% of what the "
                 f"device needs ({fmt_power(b['usable_w'])} vs {fmt_power(b['need_w'])}).")
    if np.isfinite(b["fastest_event_interval_s"]):
        st.caption(f"With the constant draw covered it could afford one event every "
                   f"{b['fastest_event_interval_s']:.3g} s.")
    st.caption("Uses DC power into storage and load." if scenario.output_circuit != "resistor"
               else "Uses AC power into a resistor (an upper bound). Switch the output to "
                    "Rectifier + storage for a realistic DC figure.")
    store = st.selectbox("Energy storage (real parts)", [""] + list(STORAGE_PARTS),
                         format_func=lambda k: k or "None chosen", key="store_pick")
    if store:
        _sp = STORAGE_PARTS[store]
        _st = storage_report(scenario, {"p_delivered_w": avail}, store, b["need_w"])

        def _dur(t):
            if not np.isfinite(t):
                return "never"
            for lim, div, unit in ((120, 1, "s"), (7200, 60, "minutes"), (172800, 3600, "hours"),
                                   (2 * 365.25 * 86400, 86400, "days")):
                if t < lim:
                    return f"{t / div:.3g} {unit}"
            return f"{t / 31557600:.3g} years"
        if not _st["can_charge"]:
            st.error(f"It can't charge this: the harvester reaches at most "
                     f"{_st['dc_max_v']:.3g} V after the rectifier"
                     + (f" and the battery needs {_sp.v_max} V." if _sp.kind == "battery" else "."))
        else:
            if _st["too_low"]:
                st.error(f"It only charges to {_st['top_v']:.2g} V, too low to run electronics "
                         "(the lowest common supply is about 1.8 V).")
            if not _st["starts"]:
                st.error(f"The regulator never starts: the store only reaches "
                         f"{_st['top_v']:.3g} V and it needs {scenario.pm_on_v} V.")
            _lines = [f"Holds {_st['energy_j']:.3g} J of usable energy.",
                      f"{'Leakage' if _sp.kind == 'supercap' else 'Self-discharge'} costs "
                      f"{fmt_power(_st['leak_w'])}"
                      + ((f" ({100 * _st['leak_share']:.2g}% of the harvest)."
                          if _st["leak_share"] < 1 else
                          f" ({_st['leak_share']:.2g} times the harvest).")
                         if np.isfinite(_st["leak_share"]) else ".")]
            if _st["net_w"] <= 0:
                _lines.append("That is more than the harvester supplies, so it never fills.")
            else:
                _lines.append(f"Fills from empty in about {_dur(_st['fill_s'])}.")
            if b["need_w"] > 0:
                _lines.append(f"With the shaking stopped, a full store runs the device for about "
                              f"{_dur(_st['backup_s'])}.")
            st.markdown("\n".join(f"- {x}" for x in _lines))
        st.caption(f"Source: {_sp.source}. {_sp.note}.")
        _tl = charge_timeline(scenario, avail, store, b["need_w"] / max(conv / 100, 1e-9)
                              if b["need_w"] > 0 else 0.0)
        _hz = _tl["horizon_s"]
        _u, _dv = ((("s", 1) if _hz < 300 else ("minutes", 60)) if _hz < 7200
                   else (("hours", 3600) if _hz < 172800 else ("days", 86400)))
        _df = pd.DataFrame({f"time ({_u})": np.array(_tl["t_s"]) / _dv,
                            f"storage ({_tl['unit']})": _tl["level"],
                            "device running": np.array(_tl["on_frac"]) > 0})
        st.altair_chart(alt.Chart(_df).mark_line(strokeWidth=2, color="#9c7a06").encode(
            x=f"time ({_u}):Q", y=f"storage ({_tl['unit']}):Q"), width="stretch")
        _bits = []
        if _tl["first_on_s"] is not None:
            _bits.append(f"device first runs after {_tl['first_on_s']:.3g} s")
        if _tl["full_s"] is not None:
            _bits.append(f"full after {_tl['full_s'] / _dv:.3g} {_u}")
        if _tl["on_share"] is not None:
            _bits.append(f"runs {100 * _tl['on_share']:.0f}% of the time")
        st.caption("Starting empty: " + (", ".join(_bits) or "never charges") + ".")

with tabs[T0 + 1]:
    st.subheader("Manufacturing tolerance")
    st.caption("Runs many slightly different copies of the design. The default 1-sigma spreads "
               "are illustrative, not measured.")
    tol_need = st.number_input("Power you need (µW, 0 = none)", 0.0, 1e7, 0.0, key="tol_need")
    if st.button("Run variations"):
        with st.spinner("Running variations…"):
            tol = tolerance(scenario, n=300 if phasor_applies(scenario) else 30,
                            need_w=tol_need * 1e-6 or None)
        st.session_state["tol_last"] = (to_json(scenario), tol)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Pessimistic (P10)", fmt_power(tol["p10_w"]))
        c2.metric("Typical (P50)", fmt_power(tol["p50_w"]))
        c3.metric("Optimistic (P90)", fmt_power(tol["p90_w"]))
        c4.metric("Nominal design", fmt_power(tol["nominal_w"]))
        if tol["yield"] is not None:
            st.metric(f"Builds giving at least {tol_need:g} µW", f"{100 * tol['yield']:.0f}%")
        smp = tol["samples"].sort_values("p_delivered_w").reset_index(drop=True)
        smp["share of builds (%)"] = 100 * (smp.index + 1) / len(smp)
        smp["power (µW)"] = smp.p_delivered_w * 1e6
        st.altair_chart(alt.Chart(smp).mark_line(color="#06d6a0", strokeWidth=2.5)
                        .encode(x="power (µW):Q", y="share of builds (%):Q")
                        .properties(height=260), width="stretch")
        st.caption(f"Resonance spread {tol['frequency_p10_hz']:.4g}–"
                   f"{tol['frequency_p90_hz']:.4g} Hz. Spreads: "
                   + ", ".join(f"{k} ±{100 * v:.0f}%" for k, v in tol["spreads"].items()))

with tabs[T0 + 2]:
    st.subheader("Resonant coil link (Tesla / LC)")
    st.caption("Two tuned coils pass energy across a gap. Resonance makes weak coupling "
               "efficient but never adds energy: input = losses + delivered.")
    c1, c2, c3 = st.columns(3)
    f0 = c1.number_input("Resonant frequency (kHz)", 0.1, 1e5, 100.0)
    ind = c2.number_input("Coil inductance, each (µH)", 0.01, 1e6, 50.0)
    k_c = c3.number_input("Coupling k", 0.0001, 0.99, 0.05, format="%.4f")
    c1, c2, c3, c4 = st.columns(4)
    q1 = c1.number_input("Transmit Q", 1.0, 1e5, 100.0)
    q2 = c2.number_input("Receive Q", 1.0, 1e5, 100.0)
    v0 = c3.number_input("Source voltage (V peak)", 0.0, 1e4, 5.0)
    base_link = ResonantLink.tuned(f0 * 1e3, ind * 1e-6, ind * 1e-6, q1, q2, k_c, 1.0)
    rl = c4.number_input("Load (Ω)", 0.001, 1e9, float(f"{base_link.optimal_load_ohm:.4g}"),
                         format="%.4g", help="Defaults to the best load.")
    lk = base_link.with_load(rl)
    r0 = lk.steady_state(f0 * 1e3, v0)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Efficiency now", f"{100 * r0['efficiency']:.1f} %")
    c2.metric("Best possible", f"{100 * lk.eta_max:.1f} %")
    c3.metric("Power to load", fmt_power(r0["p_load_w"]))
    c4.metric("Voltage gain", f"{r0['voltage_gain']:.3g}×")
    fr = np.linspace(0.6, 1.5, 400) * f0 * 1e3
    dfl = pd.DataFrame([{"frequency (kHz)": f / 1e3, **{"power (W)": x["p_load_w"],
                                                         "efficiency (%)": 100 * x["efficiency"]}}
                        for f in fr for x in [lk.steady_state(f, v0)]])
    st.altair_chart(alt.Chart(dfl).mark_line(color="#06d6a0", strokeWidth=2.5)
                    .encode(x="frequency (kHz):Q", y="power (W):Q").properties(height=240),
                    width="stretch")
    st.caption(f"Figure of merit k²Q₁Q₂ = {lk.figure_of_merit:.3g}. "
               + ("Over-coupled: the peak splits in two (frequency splitting)."
                  if k_c > lk.critical_coupling else "Under-coupled: a single peak."))

with tabs[T0 + 4]:
    st.subheader("Design it for me")
    st.caption("Searches piezo beam sizes, materials and layouts for the smallest one that "
               "delivers your target from the vibration set in the sidebar, tuned and with its "
               "best load, without passing its crack-risk strain. Ideal damping (no air drag): "
               "aim for about twice the power you need.")
    d1, d2 = st.columns(2)
    dg_p = d1.number_input("Power needed (µW)", 0.01, 1e6, 100.0, key="dg_p")
    dg_v = d2.number_input("Largest size (cm³, 0 = no limit)", 0.0, 1e4, 0.0, key="dg_v")
    st.caption(f"Vibration: {scenario.vibration_accel_m_s2:.3g} m/s² peak at "
               f"{scenario.vibration_freq_hz:.4g} Hz")
    if st.button("Find designs", key="dg_run"):
        with st.spinner("Trying beam designs…"):
            _why: dict = {}
            st.session_state["dg_out"] = reverse_design(
                dg_p * 1e-6, scenario.vibration_accel_m_s2, scenario.vibration_freq_hz,
                max_envelope_cm3=dg_v or None, base=scenario, samples=60, report=_why)
            st.session_state["dg_why"] = _why
    dg_out = st.session_state.get("dg_out")
    if dg_out is not None:
        if not dg_out:
            _why = st.session_state.get("dg_why", {})
            _txt = ", ".join(f"{n} {k}" for k, n in sorted(_why.items(), key=lambda x: -x[1]))
            st.info("No design found." + (f" Of the beams tried, {_txt}." if _txt else "")
                    + (" The shaking is strong for the damping you set; real beams have about "
                       "1-3 % damping." if _why and max(_why, key=_why.get).startswith("would")
                       else ""))
        for i, d in enumerate(dg_out):
            s_ = d.scenario
            st.markdown(f"**{i + 1}.** {s_.piezo_material} {s_.piezo_layout.replace('_', ' ')}, "
                        f"{s_.beam_length_mm:.3g} × {s_.beam_width_mm:.3g} mm, "
                        f"{s_.piezo_thickness_mm:.2g} + {s_.substrate_thickness_mm:.2g} mm, tip "
                        f"{s_.tip_mass_g:.3g} g — {d.envelope_cm3:.3g} cm³, "
                        f"{d.moving_mass_g:.3g} g, {d.strain_ue:.0f} µε")
            st.button(f"Use design {i + 1}", key=f"dg_use_{i}", on_click=_write_back,
                      args=(s_,))

with tabs[T0 + 3]:
    st.subheader("Harvester array")
    st.caption("Split one magnet-and-coil harvester's mass into several, tuned slightly "
               "differently, to catch drifting vibration. Uses the magnet-and-coil settings.")
    c1, c2, c3 = st.columns(3)
    n_ar = c1.slider("Number of harvesters", 1, 12, 5)
    spread = c2.slider("Tuning spread (%)", 0.0, 40.0, 8.0)
    coup = c3.slider("Coupling between neighbours (%)", 0.0, 20.0, 0.0)
    em_s = replace(scenario, transducer="electromagnetic")
    fc = em_s.natural_frequency_hz
    acc = scenario.vibration_accel_m_s2 if scenario.vibration_shape == "sine" else 1.0
    args = (fc, 0.0, em_s.mass_g / 1000, em_s.quality_factor, em_s.coupling_bl,
            em_s.coil_resistance_ohm, em_s.load_resistance_ohm)
    one = HarvesterArray.spread(1, *args)
    arr = HarvesterArray.spread(n_ar, fc, spread / 100, *args[2:], coupling_frac=coup / 100)
    w = max(0.25, spread / 100 + 0.12)
    fa = np.linspace(fc * (1 - w), fc * (1 + w), 500)
    p1 = [one.steady_state(f, acc)["p_delivered_w"] for f in fa]
    pa = [arr.steady_state(f, acc)["p_delivered_w"] for f in fa]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Usable band, one", f"{half_power_bandwidth_hz(fa, p1):.3g} Hz")
    c2.metric("Usable band, array", f"{half_power_bandwidth_hz(fa, pa):.3g} Hz")
    c3.metric("Peak power, one", fmt_power(max(p1)))
    c4.metric("Peak power, array", fmt_power(max(pa)))
    dfa = pd.concat([pd.DataFrame({"frequency (Hz)": fa, "power (µW)": np.array(p1) * 1e6,
                                   "device": "one harvester"}),
                     pd.DataFrame({"frequency (Hz)": fa, "power (µW)": np.array(pa) * 1e6,
                                   "device": f"array of {n_ar}"})])
    st.altair_chart(alt.Chart(dfa).mark_line(strokeWidth=2.2)
                    .encode(x="frequency (Hz):Q", y="power (µW):Q",
                            color=alt.Color("device:N", scale=alt.Scale(
                                range=["#06d6a0", "#9aa4b5"])))
                    .properties(height=260), width="stretch")

with tabs[T0 + 5]:
    st.subheader("Lab test plan")
    st.caption("A one-page plan a university or test lab can run on a shaker: what to build, "
               "what to measure, what the model expects, and a blank data sheet. The bench "
               "test uses a steady hum into plain resistors so results compare straight "
               "against the model.")
    _tl = st.session_state.get("tol_last")
    _tol = _tl[1] if _tl and _tl[0] == to_json(scenario) else None
    try:
        _plan = bench_plan(scenario, _tol)
    except (ValueError, RuntimeError) as exc:
        st.error(f"Could not make a plan for this setup: {exc}")
    else:
        st.download_button("Download test plan (.md)", _plan,
                           file_name=f"RAECN test plan - {scenario.name}.md".replace("/", "-"),
                           mime="text/markdown")
        st.markdown(_plan)

with tabs[T0 + 6]:
    st.subheader("Recalibrate from lab results")
    st.caption("Enter what a lab measured. RAECN adjusts the model to match, one setting per "
               "measurement, and lists what changed. Leave out anything you don't have.")
    _pz = scenario.is_piezo
    with st.expander("Paste raw data instead"):
        _kind = st.selectbox("What it is", ["Frequency sweep: Hz, volts",
                                            "Load sweep: ohms, volts RMS",
                                            "Ring-down: one peak height per line"], key="cal_kind")
        _raw = st.text_area("Data (one row per line)", key="cal_raw")
        _rows = [[float(x) for x in ln.replace(",", " ").replace(";", " ").split()]
                 for ln in _raw.splitlines()
                 if ln.strip() and all(_is_num(x) for x in ln.replace(",", " ")
                                       .replace(";", " ").split())]
        if _rows and st.button("Read numbers", key="cal_read"):
            try:
                if _kind.startswith("Ring"):
                    st.session_state["cal_z"] = ringdown_zeta([r[0] for r in _rows])
                elif _kind.startswith("Freq"):
                    _o = sweep_peak([r[0] for r in _rows], [r[1] for r in _rows])
                    st.session_state["cal_f"] = float(_o["f_peak_hz"])
                    if _o["zeta"]:
                        st.session_state["cal_z"] = float(_o["zeta"])
                    if _o["coarse"]:
                        st.session_state["cal_msg"] = ("The points near the peak are too far "
                                                       "apart for an accurate bandwidth; sweep "
                                                       "more finely around the peak.")
                else:
                    _o = load_sweep_best([r[0] for r in _rows], [r[1] for r in _rows])
                    st.session_state["cal_p"] = float(_o["p_best_w"] * 1e6)
                    st.session_state["cal_rl"] = float(_o["r_best_ohm"])
                    st.session_state["cal_pts"] = [(r[0], r[1] ** 2 / r[0]) for r in _rows]
                st.rerun()
            except (ValueError, IndexError) as exc:
                st.error(f"Could not read that: {exc}")
    if st.session_state.get("cal_msg"):
        st.warning(st.session_state.pop("cal_msg"))
    c1, c2, c3 = st.columns(3)
    cf = c1.number_input("Resonance (Hz, 0 = none)", 0.0, 1e6, 0.0, key="cal_f")
    cz = c2.number_input("Damping ratio ζ (0 = none)", 0.0, 1.0, 0.0, format="%.5f", key="cal_z")
    if _pz:
        cc = c3.number_input("Capacitance (nF, 0 = none)", 0.0, 1e7, 0.0, key="cal_c")
    else:
        cc = c3.number_input("Coil resistance (Ω, 0 = none)", 0.0, 1e7, 0.0, key="cal_r")
    c4, c5, c6 = st.columns(3)
    cp = c4.number_input("Best-load power (µW, 0 = none)", 0.0, 1e9, 0.0, key="cal_p")
    crl = c5.number_input("…into a resistor of (Ω)", 0.0, 1e9, 0.0, key="cal_rl")
    ca = c6.number_input("…at shaking (m/s² peak)", 0.0, 1e4,
                         float(scenario.vibration_accel_m_s2), key="cal_a")
    copen = st.checkbox("Resonance and damping measured with the output open", True,
                        key="cal_open")
    if st.button("Recalibrate", key="cal_run"):
        with st.spinner("Fitting…"):
            _c, _notes = calibrate(
                scenario, freq_hz=cf or None, freq_open=copen, zeta=cz or None,
                capacitance_f=(cc * 1e-9 if _pz and cc else None),
                coil_ohm=(cc if not _pz and cc else None), power_w=cp * 1e-6 or None,
                load_ohm=crl or None, accel_m_s2=ca or None,
                load_points=st.session_state.get("cal_pts"))
        st.session_state["cal_out"] = (_c, _notes)
    if st.session_state.get("cal_out"):
        _c, _notes = st.session_state["cal_out"]
        st.markdown("\n".join(f"- {x}" for x in _notes))
        st.button("Use the recalibrated model", key="cal_use", on_click=_write_back,
                  args=(replace(_c, name=scenario.name + " (recalibrated)"),))

with tabs[T0 + 7]:
    st.subheader("Design map")
    st.caption("Power for every combination of two settings around your design, at the "
               "current shaking. Crossed squares bend past the crack-risk strain (or stroke).")
    _keys = MAP_KEYS["piezo" if scenario.is_piezo else "electromagnetic"]
    c1, c2 = st.columns(2)
    _xk = c1.selectbox("Across", _keys, 0, key="map_x")
    _yk = c2.selectbox("Up", _keys, 2 if scenario.is_piezo else 1, key="map_y")

    def _axis(k, v, n=24):
        if not v > 0:
            return list(np.linspace(0, 20, n))
        if "freq" in k:
            return list(np.linspace(0.6 * v, 1.4 * v, n))
        return list(np.geomspace(v / 3, v * 3, n))
    if _xk != _yk and st.button("Draw map", key="map_run"):
        _xs, _ys = _axis(_xk, getattr(scenario, _xk)), _axis(_yk, getattr(scenario, _yk))
        _mp = design_map(scenario, _xk, _xs, _yk, _ys)
        _rows = [{_xk: x, _yk: y, "power (µW)": _mp["power_w"][j][i] * 1e6,
                  "safe": _mp["ok"][j][i]} for j, y in enumerate(_ys) for i, x in enumerate(_xs)]
        _dm = pd.DataFrame(_rows)
        _base = alt.Chart(_dm).encode(x=alt.X(f"{_xk}:O", axis=alt.Axis(format=".3g")),
                                      y=alt.Y(f"{_yk}:O", sort="descending",
                                              axis=alt.Axis(format=".3g")))
        _heat = _base.mark_rect().encode(
            color=alt.Color("power (µW):Q", scale=alt.Scale(type="log", scheme="blues")),
            tooltip=[_xk, _yk, "power (µW)", "safe"])
        _bad = _base.transform_filter("!datum.safe").mark_text(text="×", color="#cf4436")
        st.altair_chart(_heat + _bad, width="stretch")
        _safe = _dm[_dm.safe]
        if len(_safe):
            _b = _safe.loc[_safe["power (µW)"].idxmax()]
            st.write(f"Best safe design on this map: {_xk} = {_b[_xk]:.3g}, {_yk} = "
                     f"{_b[_yk]:.3g} → {_b['power (µW)']:.3g} µW.")

with tabs[T0 + 8]:
    st.subheader("Several beams for a drifting source")
    st.caption("Splits the design into up to six smaller ones tuned a little apart, and finds "
               "the split with the most power you can count on across the drift.")
    c1, c2 = st.columns(2)
    _d = c1.number_input("Speed drift (± %)", 0.5, 50.0,
                         float(scenario.vibration_drift_pct or 5.0), key="bb_d")
    _nmax = c2.slider("Most parts to try", 2, 6, 6, key="bb_n")
    if st.button("Find the best split", key="bb_run"):
        with st.spinner("Trying splits…"):
            _bb = broadband_split(scenario, _d, _nmax)
        _o, _bst = _bb["single"], _bb["best"]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Worst case, one", fmt_power(_o["worst_w"]))
        c2.metric(f"Worst case, {_bst['n']}", fmt_power(_bst["worst_w"]))
        c3.metric("Average, one", fmt_power(_o["mean_w"]))
        c4.metric(f"Average, {_bst['n']}", fmt_power(_bst["mean_w"]))
        _df = pd.concat([pd.DataFrame({"frequency (Hz)": _bb["f_hz"],
                                       "power (µW)": np.array(c) * 1e6, "curve": name})
                         for c, name in ((_bb["single_curve"], "one, tuned and matched"),
                                         (_bb["best_curve"], f"{_bst['n']} together"))])
        st.altair_chart(alt.Chart(_df).mark_line(strokeWidth=2).encode(
            x="frequency (Hz):Q", y="power (µW):Q", color="curve:N"),
            width="stretch")
        st.dataframe(pd.DataFrame([{"tuned to (Hz)": e.vibration_freq_hz,
                                    ("tip mass (g)" if e.is_piezo else "mass (g)"):
                                    (e.tip_mass_g if e.is_piezo else e.mass_g),
                                    "load (Ω)": e.load_resistance_ohm}
                                   for e in _bst["elems"]]))
        st.caption("The average hardly changes: the power summed over all frequencies is set "
                   "by the moving mass, so splitting spreads the same total more evenly. Each "
                   "part has its own rectifier; their DC outputs are combined.")

with tabs[T0 + 9]:
    st.subheader("Heat instead?")
    st.caption("A thermoelectric module on a warm surface, with a heat sink on its other face, "
               "compared with your vibration harvester.")
    c1, c2, c3 = st.columns(3)
    _th = c1.number_input("Hot surface (°C)", -50.0, 400.0, 60.0, key="teg_h")
    _ta = c2.number_input("Surrounding air (°C)", -50.0, 200.0, 25.0, key="teg_a")
    _sk = c3.number_input("Heat sink (K/W)", 0.0, 200.0, 10.0, key="teg_s",
                          help="From the heat sink's datasheet. Small passive sinks in still air "
                               "are often 5-20 K/W, fan-cooled ones 1-2.")
    _tp = st.selectbox("Module", list(TEG_PARTS), key="teg_p")
    _tr = teg_report(_tp, _th, _ta, _sk)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Across the module", f"{_tr['dt_k']:.3g} K")
    c2.metric("Open-circuit voltage", f"{_tr['voc_v'] * 1e3:.3g} mV")
    c3.metric("Best power", fmt_power(_tr["p_w"]))
    c4.metric("Voltage at best load", f"{_tr['v_load_v'] * 1e3:.3g} mV")
    _vib = m.get("p_delivered_w", float("nan"))
    if _tr["p_w"] > 0 and np.isfinite(_vib) and _vib > 0:
        _x = _tr["p_w"] / _vib
        st.write(f"That is {_x:.3g}× your vibration harvester's {fmt_power(_vib)}."
                 if _x >= 1 else f"That is {1 / _x:.3g}× less than your vibration harvester's "
                 f"{fmt_power(_vib)}.")
    if _tr["needs_boost"] and _tr["p_w"] > 0:
        st.info("At this low voltage it needs a low-voltage boost converter (chips such as the "
                "LTC3108 start from tens of millivolts).")
    if _tr["too_hot"]:
        st.error(f"Too hot: the module is rated to {TEG_PARTS[_tp].max_hot_c:g} °C.")
    st.caption(f"About {_tr['heat_w']:.3g} W of heat flows through. Source: "
               f"{TEG_PARTS[_tp].source}")

with st.expander("About this sandbox"):
    st.markdown(
        "- **Models:** magnet/coil harvester (tuned mass-spring-damper) or a piezo "
        "cantilever built from materials and geometry (validated against Erturk & Inman "
        "2009), feeding a resistor, a diode bridge into storage, or SSHI. Inputs: steady hum, "
        "shock, random vibration or your own recording. Optional nonlinear spring and "
        "user-entered temperature coefficients.\n"
        "- **Energy ledger:** every joule in (vibration, coil drive) is matched to stored "
        "energy, mechanical loss, coil heating, or energy delivered. If the books don't "
        "balance, the run is rejected.\n"
        "- **Also here:** power budget, manufacturing tolerance, resonant coil link "
        "(Tesla/LC) and harvester arrays.\n"
        "- Preset device values are illustrative, not measurements.")
