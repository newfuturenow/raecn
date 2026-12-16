# Validation record

Every row is an automated test. `pytest -q` must pass before a change is merged.

## Experiment

**Erturk & Inman, "An experimentally validated bimorph cantilever model for piezoelectric energy
harvesting from base excitations", Smart Mater. Struct. 18 (2009) 025009** — `tests/test_piezo_validation.py`

PZT-5A / brass / PZT-5A series bimorph: L 50.8 mm, b 31.8 mm, 0.26 + 0.14 + 0.26 mm, tip mass 12 g,
ζ = 0.027. Per g of base acceleration; the power is the peak value |V|²/R.

| Quantity | Paper | RAECN | Tolerance |
|---|---|---|---|
| Short-circuit resonance | 45.6 Hz (measured) | 45.70 Hz | 0.5 % |
| Open-circuit resonance | 48.4 Hz (measured) | 48.22 Hz | 0.5 % |
| Voltage, 1 kΩ | 1.57 V/g (measured) | 1.55 V/g | 3 % |
| Voltage, 470 kΩ | 84 V/g (measured) | 93.6 V/g | known gap, bounded at +15 % |
| Optimal load, 45.6 / 48.4 Hz | ≈35 / ≈186 kΩ | 35.4 / 186 kΩ | 3 % |
| Peak power | ≈23.9 mW/g² | 23.9 mW/g² | 3 % |

**Erturk & Inman, *Piezoelectric Energy Harvesting* (Wiley 2011), PZT-5H bimorph without tip mass**
— `tests/test_piezo_validation.py::test_pzt5h_bimorph_without_tip_mass_matches_experiment`

PZT-5H / brass / PZT-5H series bimorph: L 24.53 mm, b 6.4 mm, 0.265 + 0.140 + 0.265 mm, no tip
mass. PZT-5H: Y 60.6 GPa, 7500 kg/m³, ē31 −16.6 C/m², ε̄33ˢ 2886 ε0; brass 105 GPa, 9000 kg/m³;
ζ = 0.00874 (from the loss factor 0.01748). Parameters and measured values as tabulated in
AIP Advances 9 (2019) 095067, Tables I-III and VI.

| Quantity | Measured | Book model | RAECN | Tolerance |
|---|---|---|---|---|
| Short-circuit resonance | 502.5 Hz | 502.6 Hz | 502.6 Hz | 0.1 % |
| Open-circuit resonance | 524.7 Hz | 525.7 Hz | 525.7 Hz | 0.3 % |
| Peak voltage, 470 Ω | 0.15 V/g | 0.149 V/g | 0.149 V/g | 2 % |
| Peak voltage, 1 MΩ | 11.0 V/g | 11.14 V/g | 11.14 V/g | 2 % |

**Beeby et al., J. Micromech. Microeng. 17 (2007) 1257: magnet-and-coil micro-generator (partial)**
— `tests/test_electromagnetic_validation.py`

Published: moving mass 0.66 g; Q_m 232, Q_e 243, Q_T 119 at 20 mg with coil A (100 Ω coil, 200 Ω
load, 52.1 Hz), as tabulated by Khan, Stoeber & Sassani (2014), Table 1. Coils A/B/C: 600/1200/2300
turns, 100/400/1500 Ω. Measured at 0.59 m/s² (60 mg): 44.7/45.8/45.7 µW into 200/500/4000 Ω.
Coupling identified from Q_e (G² = (R_L + R_C)·2πmf/Q_e = 0.267 T²m²), scaled with turns. No
coil inductance or coupling is published, so this is a consistency check, not an independent one.

| Quantity | Published | RAECN | Verdict |
|---|---|---|---|
| Q_T from Q_m and Q_e | 119 | 118.7 | consistent |
| Share of input power reaching the load | ~30 % | 31-33 % | match |
| Best-load power, coil A/B/C | 44.7 / 45.8 / 45.7 µW (±1.3 %) | 30.2 / 30.5 / 29.2 µW (±2 %) | shape matches |
| Absolute power at 0.59 m/s² (read as RMS) | 44.7-45.8 µW | 27.1 / 22.5 / 28.4 µW (coil A/B/C) at the measured loads | 38-51 % low (32-36 % low at RAECN's best loads) |

The absolute gap is expected: the Q values were measured at 20 mg, a third of the test level,
and the paper's own decay tests give Q from 274 to 520, so damping depends on amplitude. The
paper also does not say whether 0.59 m/s² is peak or RMS (read as peak, RAECN gives half the
power again). Glynne-Jones et al. (Sens. Actuators A 110 (2004) 344) and Elvin & Elvin (JSV 330
(2011) 2314) were checked: the first omits mass, coil and coupling values; the second is not open.

**Solver convergence** — `tests/test_engine_features.py::test_time_step_convergence`: a 100×
tighter tolerance and half the maximum step change storage voltage and displacement by < 0.2 %
over the whole run (rectifier, SSHI, power manager, magnet-and-coil).

**Bistable spring** — `tests/test_bistable.py`: in-well ringing at √2·f_n (rel 1e-3; measured
2e-5); resting well stable with no input; threshold behaviour (no hops at 20 m/s², > 50 at 40 m/s²
for ±1 mm wells, power ratio > 20 for 2x shaking); energy balance < 1e-5. Qualitative reference:
Erturk, Hoffmann & Inman, Appl. Phys. Lett. 94 (2009) 254102. A quantitative comparison with a
published bistable experiment is still wanted.

**Commercial harvesters: Mide/Piezo.com PPA-1011 and PPA-2011** — `tests/test_parts.py`

From the PPA datasheet: PZT-5H 0.15 mm on FR4 (24 GPa), active PZT 46 × 20.8 mm, 100 / 190 nF,
resonance 133.7 Hz bare and 32.1 Hz with 9.3 g (middle clamp), RMS power at 0.25-2 g with the
tip mass and load used. A single free length is fitted to the bare resonance (53.9 mm); the
permittivity is scaled ×0.48 so the capacitance matches (the datasheet capacitance is half what
PSI-5H4E permittivity predicts).

| Quantity | Datasheet | RAECN | How |
|---|---|---|---|
| Capacitance PPA-1011 / PPA-2011 | 100 / 190 nF | 97.9 / 195.9 nF | scaled once |
| Resonance with 9.3 g tip | 32.1 Hz | 32.9 Hz | predicted |
| Tip mass for 60 Hz / 21 Hz (PPA-1011) | 2.6 / 25.3 g | 2.4 / 23.7 g | predicted |
| Power rows, PPA-1011 light tip | 1.1-9.6 mW | within 13 % | ζ and drag fitted on these rows |
| Power rows, PPA-1011 heavy tip | 2.5-16 mW | within 15 % | " |
| Power rows, PPA-2011 heavy tip | 4.1-31 mW | within 20 % | " |
| Best constant damping, PPA-1011 light tip | — | errors > 25 % | why drag is needed |

The datasheet does not say whether "g" is peak or RMS; RAECN reads it as peak, which changes
the fitted damping but not the shape of the fit. Damping differs between tip-mass
configurations (bigger tip block, more drag), so each calibrated part is valid near its own
tuning.

**Reverse design** — `tests/test_design.py`: every design meets the target (narrowed to within
2 %), is tuned to the frequency, load-matched and below its strain caution level; no design
beats the Williams-Yates bound P ≤ M·a²/(16 ζ ω); results are reproducible with a seed.

## Closed-form physics

| Test file | Check | Tolerance |
|---|---|---|
| test_mechanical_validation | static, mass-controlled and resonant receptance; resonant amplitude; undamped energy and period | 1e-9 to 2e-3 |
| test_spectrum | FFT amplitude/frequency (Hann, flat-top); simulated vs analytic Bode | 1e-9 to 5e-3 |
| test_energy | balance closes; steady-state power = ½c(ωZ)²; free decay dissipates the initial energy | 1e-4 / 5e-3 |
| test_electromagnetic | coupled EM response vs phasor; output ≤ input; optimal load is a maximum | 5e-3 |
| test_engine_features | rectifier and SSHI DC voltage vs 2I₀R/(π + ωC_p(1−γ)R) | 5e-3 |
| test_engine_features | random vibration vs ∫2G·P₁(f)df (→ m·G/4) | 6 % (finite record) |
| test_engine_features | Duffing up/down sweeps vs harmonic-balance branches; ≥ 3 points in the hysteresis band | 2 % |
| test_engine_features | recorded CSV reproduces the equivalent sine run | 2 % |
| test_link_and_array | two-coil η_max = k²Q₁Q₂/(1+√(1+k²Q₁Q₂))² at R_opt = R₂√(1+k²Q₁Q₂); frequency splitting above critical coupling; time domain vs phasor | 1e-9 / 1 % |
| test_piezo_validation | higher modes: clamped-free roots λ = 1.875104, 4.694091, 7.854757, 10.995541; one mode equals the single-mode model; energy balance with four modes | 1e-6 / 1e-12 |
| test_temperature_data | PZT-5A ratios equal Han et al. Table 1 at 60 and 120 °C; PZT-5H ratios equal the Wang et al. fits at grid points; 25 °C unchanged; substrate coefficients; edges held and flagged | 1e-12 |
| test_link_and_array | 1-element array = single harvester; uncoupled array = sum of parts; spread array widens bandwidth | 1e-10 |
| test_power_manager_and_strain | cold start: time to first switch-on equals the plain charging time to the same voltage; regulator cycles between its thresholds; ledger closes through every toggle | 1e-3 |
| test_power_manager_and_strain | root strain per unit tip deflection vs Euler–Bernoulli limits (huge tip mass → 3cz/L²; no tip mass → λ₁²cz/L²) | 2e-3 / 1e-5 |

## Temperature data (sources)

| Material | Data | Range | Source |
|---|---|---|---|
| PZT-5A | d31, ε33ᵀ, s11ᴱ (as ratios to 25 °C) | 0 to 200 °C | Han et al., Sensors 26 (2026) 5947, Table 1 (built from Hooker, NASA/CR-1998-208708, and Sabat et al., J. Appl. Phys. 2007) |
| PZT-5H | d31 (linear fit, high field), ε33 (quartic fit, low field); modulus held | −100 to 80 °C | Wang, Fotinich & Carman, J. Appl. Phys. 83 (1998) 5342, as reproduced in CMC 10 (2009) 139, Eqs. 18-19 |
| MFC P2 | PZT-5A fibre ratios (approximate; epoxy ignored) | 0 to 85 °C | as PZT-5A; rated −35 to 85 °C by Smart Material |
| PVDF | none (sources disagree: ~0.5 %/°C vs 2-3 %/°C) | — | MSI Piezo Film Technical Manual; Faust & Lakes, Ferroelectrics 481 (2015) 1 |
| Brass | (1/E) dE/dT = −4.8e-4 /°C | linear | copper polycrystal, Ledbetter & Naimon, J. Phys. Chem. Ref. Data 3 (1974) 897; brass ≈ copper per Keulegan & Houseman, BS J. Res. 10 (1933) 289 |
| Aluminium | −5.3e-4 /°C | linear | slope at 293 K of the NIST 6061-T6 fit (data to 295 K) |
| Steel | −2.3e-4 /°C | linear | middle of −1.9 to −2.7e-4 /°C, Keulegan & Houseman (1933) |

Cross-checks: the PZT-5H permittivity fit gives −33 % from 25 to −40 °C (a 2020 measurement found
−28 %); its d31 slope (0.35 %/°C) agrees with Hooker's ~50 % drop at −150 °C (≈0.29 %/°C).
The free permittivity implied by the validated PZT-5A entry is 1769, against 1800 on the PSI-5A4E
datasheet. Outside each range the edge values are held and the app says so.

## Strain limits (sources)
* PZT: fatigue tests on PZT bimorph beams showed resonance drift, capacitance loss and tensile-layer
  micro-cracks at 620–730 µε peak strain (Pillatsch et al., Smart Mater. Struct. 2017,
  doi:10.1088/1361-665X/aa5a5d). Used as a caution level, not a guaranteed limit.
* MFC: reliable to about 600 µε, cracking above about 1000 µε (arXiv:2209.00252).
* PVDF: no sourced limit, so no warning is given.
* The validated bimorph at 1 g peaks at about 527 µε against a static estimate of 515 µε.

## Twin parity (browser vs Python) — `tests/test_web_twin.py`

* Exact steady state: 1e-9. Linear time domain: 0.3 %. Rectifier, SSHI, nonlinear and random cases: 3 %.
* Random vibration signals are bit-identical (shared mulberry32 PRNG and FFT synthesis).
* Tuning, load matching, warnings, open-circuit voltage, scenario fields and preset values all match.

## Thermoelectric module — `tests/test_thermal.py`

Marlow (Coherent) TG12-4, cold side 50 °C: the model reproduces the datasheet's open-circuit
voltage and optimum power at hot sides of 110, 170 and 230 °C exactly (3.28/6.50/9.45 V,
0.61/2.12/4.05 W), because S and the effective resistance Voc²/(4P) are interpolated between
those rows. Below them, S is held and R falls to the 27 °C AC resistance (3.09 Ω, the middle
of the datasheet's 2.76-3.41 Ω). Heat-sink sharing of the temperature difference is checked
against the series thermal-resistance formula.

## Wanted: further validation

* A magnet-and-coil experiment that publishes coupling (Bl), coil inductance and Q measured at
  the test amplitude (Beeby 2007 is only a partial check).
* Amplitude-dependent damping (air and clamp losses), to close the Beeby gap.
* A measured higher-mode FRF (second-mode frequency and voltage) for one of the validated beams.
* Temperature data for PVDF that agrees between sources, and for mechanical damping.
* Elastic modulus of PZT-5H versus temperature (currently held constant).
* A measured cold-start curve from a commercial power-management IC (e.g. a bq25570 or LTC3588 board).
* A strain-life (fatigue) curve for PZT under bending, so lifetime can be predicted rather than
  compared with test coverage.
* A field measurement of a thermoelectric module at harvesting-scale temperature differences
  (a few kelvin), where the datasheet gives no rows.
* A first build of the Android app on a real phone.
