# RAECN — energy-harvesting sandbox with an honest energy ledger

**Try it in your browser, nothing to install: https://newfuturenow.github.io/raecn/**

RAECN simulates vibration energy harvesters, from the vibration source through the transducer
and circuit to the device being powered. Every joule is accounted for: energy in = stored +
lost + delivered, checked at every time step. A run whose books don't balance is rejected.
Resonance can raise stored energy, but it can never create energy, and RAECN shows that
explicitly.

It comes in three forms, which share one set of equations and are tested against each other:

* **Python package** (`raecn/`): models, an engine, scenarios, sweeps and tolerance analysis.
* **Streamlit dashboard** (`streamlit run raecn/gui/app.py`): Simple and Scientific modes.
* **Single-file browser sandbox** (`web/RAECN_Sandbox.html`): runs offline, phones included.
* **Android app project** (`android/`): the same page bundled in a minimal app with no network
  access (see `android/README.md`; not yet compiled).

Version 1.0.0 is the complete first release: design (from parts libraries or "design for me"),
check (strain, lifetime, tolerance, drift, storage), compare (several beams, heat instead),
test (a lab test plan) and recalibrate from the lab's results.

## What it models

| Area | What's included |
|---|---|
| Inputs | steady sine (optionally drifting slowly ±x % in speed), half-sine shock, band-limited random vibration (flat PSD), your own accelerometer CSV |
| Transducers | magnet + coil (Bl, coil R and L, optional drive voltage); piezoelectric cantilever (bimorph series/parallel, unimorph) built from materials and geometry |
| Materials | PZT-5A and a PZT-5H bimorph (each validated against an experiment), PZT-5H and PVDF (datasheet), MFC P2 (approximate); every value carries its source |
| Temperature | reported temperature data for PZT-5A, PZT-5H and MFC (d31, permittivity, modulus), brass, aluminium and steel, copper coils and NdFeB magnets; flagged outside the data |
| Real-world library | 14 measured vibration sources, 4 power-management chips, 3 calibrated commercial piezo harvesters |
| Design it for me | smallest piezo beam meeting a power target, within strain limits |
| Size and battery | moving mass, envelope, power density, coin-cell equivalence, endurance coverage |
| Air drag | damping that grows with motion, calibrated on commercial harvester data |
| Bistable springs | two-well spring with snap-through counting (time domain) |
| Physical limits | piezo root strain vs sourced crack levels; magnet or beam travel vs the room you give it |
| Circuits | resistor; full-bridge rectifier with diode drops into a storage capacitor (charging and steady state); SSHI switching (piezo); power manager with on/off hysteresis, efficiency and standby current running a real device |
| Mechanics | linear or Duffing (hardening or softening) spring; up/down sweeps that show jumps and hysteresis |
| Systems | harvester arrays (independent or coupled) for broadband capture; resonant two-coil link (Tesla / LC) |
| Reliability | peak piezo root strain against sourced PZT and MFC degradation levels |
| Analysis | FFT, analytic and simulated Bode, energy ledger, figures of merit (power per g², NPD), manufacturing-tolerance bands with build yield against a power need, "can it power my device?" budget, scenario files (JSON) |
| Recalibrate from lab results | enter (or paste raw) frequency sweep, ring-down, capacitance or coil resistance and a load sweep; RAECN adjusts tip mass, damping, permittivity and coupling to match, converting open-circuit readings, and lists every change |
| Energy storage | 6 real parts (Abracon 0.1/0.47/1 F supercapacitors, Cymbet EnerChip thin-film cells, ML2032 coin cell): usable energy, leakage or self-discharge, time to fill, run time with the shaking stopped |
| Pictures | animated harvester (beam bending coloured by strain, or magnet moving in its coil, with true-scale notes); design map (power over any two settings, crack-risk areas hatched, tap to load); storage charge timeline (filling, device on/off) |
| Several beams | splits a design into up to 6 smaller ones tuned apart for a drifting source, scored on the worst-case power across the drift |
| Heat instead? | thermoelectric module (Marlow TG12-4, reproducing its datasheet) on a warm surface with a heat sink, compared with the vibration harvester |
| Design card and tour | a one-picture summary with credits to share; a guided tour for first-time users |
| Lab test plan | one-page bench plan for a university or test lab: design, predicted frequency, damping, capacitance, voltage, best load and power, safe shaking level, step-by-step procedure and a blank load-sweep data sheet (Markdown; identical in Python and the browser) |

## Validation (all enforced by the test suite)

| Check | Reference | Agreement |
|---|---|---|
| Piezo bimorph resonance, short and open circuit | Erturk & Inman, Smart Mater. Struct. 18 (2009) 025009: 45.6 / 48.4 Hz measured | 45.7 / 48.2 Hz |
| Piezo voltage at 1 kΩ | same paper: 1.57 V/g measured | 1.55 V/g |
| Piezo optimal load and peak power | same paper: ≈35 kΩ, 23.9 mW/g² | 35.4 kΩ, 23.9 mW/g² |
| PZT-5H bimorph without tip mass, resonances | Erturk & Inman, Piezoelectric Energy Harvesting (Wiley 2011): 502.5 / 524.7 Hz measured | 502.6 / 525.7 Hz |
| Same, peak voltage at 470 Ω and 1 MΩ | 0.15 / 11.0 V/g measured | 0.149 / 11.14 V/g |
| Higher bending modes | clamped-free roots 1.8751, 4.6941, 7.8548, 10.9955 | 1e-6 |
| Mide PPA-1011 / PPA-2011 (commercial) | datasheet capacitance, resonance vs tip mass, power at 0.25-2 g | capacitance and 9.3 g resonance within 2-3 %; power rows within 15-25 % after damping calibration |
| Magnet-and-coil micro-generator (partial) | Beeby et al. 2007: ~30 % efficiency; equal best-load power for three coils | 31-33 %; equal within ±2 %; absolute power ~34 % low at RAECN's best load, 38-51 % low at the measured loads (documented) |
| Temperature data | reproduces the source tables and fits exactly at their points | 1e-12 |
| Rectifier and SSHI DC voltage | Guyomar / Lefeuvre closed forms (weak coupling) | 0.05 % and 0.2 % |
| Random vibration absorbed power | band-limited white-noise theory (→ m·G/4) | within statistical scatter (6 %) |
| Duffing up/down sweeps | first-order harmonic balance branches | 2 % |
| Two-coil link best efficiency | k²Q₁Q₂ / (1 + √(1 + k²Q₁Q₂))² | 1e-9 |
| Linear models | closed-form frequency response, energy balance | 1e-6 to 1e-9 |
| Piezo root strain | Euler–Bernoulli limits: static tip load 3cz/L², bare first mode λ₁²cz/L² | 2e-3 / 1e-5 |
| Power manager | cold-start time equals plain charging time; ledger closes through on/off cycles | 1e-3 |

**Known gap:** near open circuit the linear piezo model over-predicts voltage by about 11 % (94 vs
84 V/g). This is typical of linear single-mode models and is the reason nonlinear modelling exists.
See `docs/VALIDATION.md` for the details.

## Quick start

```bash
pip install -e ".[dev]"
pytest -q                          # 160 tests; browser-twin tests need Node.js
streamlit run raecn/gui/app.py     # run from the repo root for the dark theme
python tools/build_web.py          # rebuild web/RAECN_Sandbox.html after editing web/
```

```python
from dataclasses import replace
from raecn.scenarios import PRESETS, evaluate, sweep, tolerance, tuned, matched_load_ohm

s = PRESETS["Piezo: validated bimorph (Erturk & Inman 2009)"]
print(evaluate(s)["p_delivered_w"])                       # exact steady state
r = evaluate(replace(s, output_circuit="sshi"), "time")   # full simulation, SSHI circuit
print(r["p_delivered_w"], r["charge_time_s"], r["balance_error"])
print(sweep(s, piezo_material=["PZT-5A", "PZT-5H", "PVDF film"]).p_delivered_w)
print(tolerance(s)["p50_w"])

from raecn.report import bench_plan
print(bench_plan(s))                                     # lab test plan (Markdown)
```

## Principles

1. **Conservation first.** No model ships without an energy ledger that closes.
2. **Every number has a source.** Material and preset values carry their source and a confidence
   label. Illustrative values are labelled as illustrative.
3. **Validate before trusting.** New physics needs a test against an experiment or a closed-form
   result.
4. **Say what it can't do.** Limitations are listed beside the features.

## Limitations

Lumped beam models (no finite elements). Up to four bending modes for a steady sine into a
resistor; time-domain runs (shocks, random input, rectifiers) use the first mode. The coil
inductance is neglected in rectifier mode. Temperature data covers PZT-5A (0-200 °C), PZT-5H
(-100 to 80 °C) and MFC (0-85 °C, borrowed from PZT-5A); PVDF has none. Damping is linear
(the same Q at every amplitude) and not temperature-dependent; real devices often depart from
this, which is the main reason the Beeby 2007 power comes out low. The harvester is assumed not
to load the vibrating surface (its mass is small next to the host's). Accelerations are peak values. The hardware-in-the-loop bridge (`raecn/hil/`) uses a reconstructed,
unverified serial protocol, so don't connect hardware. The thermoelectric model leaves out contact
resistances and the Peltier and Joule heat at the load, and has one module so far. The Android
project has not been compiled (the Android SDK could not be downloaded where it was written). The project was recovered from a lost backup;
see `docs/PROVENANCE.md` and `docs/RECOVERY_NOTES.md`.

## Project layout

```
raecn/        models (mechanical, electromagnetic, piezo, coil_link, array), engine, scenarios,
              materials, library (parts, chips, vibration, storage), design (reverse design,
              several beams), report (test plan), calibrate, visual (map, timeline), thermal
              (thermoelectric), signals (bus + sources), analysis (FFT, Bode, energy), viz, gui, hil
web/          browser twin: physics.js + page.html -> RAECN_Sandbox.html
android/      offline Android app around the page (tools/build_android_assets.py)
tests/        validation and twin-parity tests
docs/         VALIDATION.md, milestone notes
```

## Design ideas and history

* `docs/DESIGN_IDEAS.md`: the concepts behind RAECN (the harvesting chain, wave funnels, the
  HARVEST / SENSE / COMPUTE modes) and what is built so far.
* `docs/PROVENANCE.md`: what came from the recovered material and what was rebuilt.

## Cite and license

Created by Justin Coup (New Future Now Studios). MIT licence (see `LICENSE` and `NOTICE.md`). If
you use RAECN in research, cite it with `CITATION.cff` and cite the papers behind the models (see
`docs/VALIDATION.md`). Contributions are welcome; see `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`
and `SECURITY.md`. RAECN gives model predictions, not measurements.
