# Changelog

## Unreleased
- Documentation correction: against Beeby et al. 2007, absolute power is 38-51 % low at the
  measured loads. The ~34 % quoted before applies only at RAECN's own best load. No model change.
- The browser sandbox now embeds its IBM Plex fonts instead of loading them from Google Fonts,
  so it makes no requests to other servers. The Android app now uses the same fonts.

## 1.0.0 — complete first release (Dec 2026)
- Heat instead?: a thermoelectric module on a warm surface with a heat sink, compared with the
  vibration harvester. The Marlow TG12-4 model reproduces its datasheet rows exactly; the
  page shows the temperature across the module, voltage, best power and load, the heat the
  sink must shed, and when a low-voltage boost converter is needed.
- Design card: one picture of the design (drawing and key numbers) with credits and date, to
  save or share.
- Guided tour: eight steps through the sandbox for first-time users, offered once.
- Android app project (`android/`): the page bundled in a minimal app with no INTERNET
  permission, network loads blocked and web fonts stripped; `tools/build_android_assets.py`
  keeps it current, and a test checks it is. Not yet compiled.
- Streamlit: Heat instead? tab, still picture of the beam, storage timeline, design map and
  several-beam tabs.

## 0.12.0 — Milestone 12: seeing it (Dec 2026)
- See it move: an animated drawing in Results. A piezo beam bends in its first mode shape
  (clamped-free, βL = 1.8751), each segment coloured by bending strain against the caution
  limit (highest at the clamp); a magnet-and-coil shows the magnet in its coil with the
  current. The note gives the real swing, the base motion, the exaggeration and the slow-
  down. Pauses on request and starts paused for people who prefer reduced motion.
- Design map: power over a 28 × 28 grid of any two settings around the design, on a
  single-hue scale, with crack-risk (or over-stroke) squares hatched, your design ringed and
  the best safe design marked. Tap a square to read it and load it.
- Storage over time: with a storage part chosen, a chart of the supercap voltage or battery
  charge filling from empty, the regulator's on/off levels, and a strip showing when the
  device runs; reports first start, time to full and the share of time running.
- Several beams for a drifting source: splits the design into up to six smaller ones (piezo:
  1/N width; magnet and coil: 1/N mass with the same coupling strength), each tuned and
  matched, and picks the split with the highest worst-case power across the drift. Finding:
  the average barely moves (the power summed over frequency is set by the moving mass), but
  the worst case rises: about 3× for a PZT-5A bimorph at ±15 % drift, 10× for the Beeby coil
  at ±5 %.

## 0.11.0 — Milestone 11: closing the loop with a lab (Dec 2026)
- Recalibrate from lab results: enter resonance, damping (ratio, half-power bandwidth or a
  pasted ring-down), capacitance or coil resistance, and the best load-sweep power. RAECN
  changes one setting per measurement (permittivity, tip mass, damping, coupling) and lists
  each change. Open-circuit readings are converted to the short-circuit values the model
  uses (the open beam rings faster, so its measured damping ratio reads low by f_sc/f_oc).
  Frequency and coupling interact, so they are iterated until they settle. Power can be met
  by a weaker or a stronger coupling; RAECN says so, and uses the rest of a pasted load sweep
  to pick the right one. Checked by recovering known designs from synthetic measurements
  (piezo within 0.2 %, magnet and coil exactly) in Python and the browser.
- Raw-data readers: frequency sweep (peak and half-power bandwidth, with a warning when the
  points are too far apart), ring-down (log decrement fit), load sweep (best resistor and
  power, with a warning when the best point sits at the end of the sweep).
- Energy storage: Abracon 0.1, 0.47 and 1 F 5.5 V supercapacitors (maximum leakage after 72 h
  at 5.5 V), Cymbet EnerChip CBC012 and CBC050 thin-film cells (4 %/year self-discharge) and
  the ML2032 rechargeable coin cell (2 %/year). Shows usable energy, the leakage cost against
  the harvest, time to fill, run time with the shaking stopped, and warns when the harvester
  cannot reach the charge voltage, when a supercap would charge too low to run electronics,
  or when the regulator would never start.

## 0.10.0 — Milestone 10: ready for a lab (Dec 2026)
- Lab test plan: one click turns the current design into a bench plan a university or test
  lab can run: the design, test conditions, every model prediction (natural frequency,
  half-power bandwidth, capacitance or coil resistance, open-circuit voltage, best load,
  power, voltage, motion, strain), equipment, an 8-10 step procedure, the safe shaking level,
  and a blank load-sweep data sheet with predicted powers. Python (`raecn.report.bench_plan`,
  Streamlit download) and the browser produce identical text, checked by the tests.
- Speed drift: a steady hum can now wander slowly ±x % in frequency, as motors and engines
  do. RAECN averages the steady-state power over the band (exact for slow drift in the
  linear model) and reports the average and worst case.
- Build yield: Manufacturing tolerance takes an optional power need and reports the share of
  builds that meet it.
- Design for me now says why it found nothing (for example, every beam passed its
  crack-risk strain at that damping) and suggests a fix.

## 0.9.0 — Milestone 9: from idea to real parts (Dec 2026)
- Real vibration sources: 13 places from Roundy, Wright & Rabaey (2003, Table 2) plus a
  measured car hood; one tap applies the vibration and (optionally) retunes the harvester.
- Real power-management chips: LTC3588-1 (1.8 V and 3.3 V outputs), LTC3588-2 and bq25570,
  with datasheet start/stop voltages, quiescent current and bridge loss; list prices where
  published. RAECN now warns before running when a chip can never start.
- Real harvester products: Mide/Piezo.com PPA-1011 (two tunings) and PPA-2011, modelled from
  the datasheet (PZT-5H on FR4). Capacitance and the 9.3 g resonance are predicted (2-3 %);
  damping is calibrated per configuration and every datasheet power row is reproduced
  within 15-25 %.
- Air drag (damping that grows with motion, force c2|v|v): the datasheet power grows slower
  than g², which constant damping cannot fit (errors up to 61 %) and drag does (2-17 %).
  Exact in the time domain; the equivalent-linear form agrees to 0.03 %.
- Design it for me: searches beam size, material and layout for the smallest piezo beam that
  meets a power target, tuned, load-matched and within its crack-risk strain. Checked against
  the Williams-Yates power bound. Python and browser versions agree.
- Size, weight and battery: moving mass, envelope including swing, power density, and how
  often the harvester gathers a CR2032 coin cell's energy (Energizer: 235 mAh at 3.0 V).
- Lifetime: no trustworthy strain-life curve for PZT harvesters exists in the sources found,
  so RAECN states how much running time the longest published clean test covers (20 M cycles
  at 620 µε, Pillatsch et al. 2017) and when a design is beyond it.
- New materials: FR4 board (24 GPa), PZT-5H as used in Mide PPA parts.
- Browser tuning is 7x faster (frequency-only eigenvalue path).

## 0.8.0 — Milestone 8 (Dec 2026)
- Bistable (two-well) harvesters: negative linear spring plus cubic hardening, wells at ±d.
  Works with every transducer, input and output circuit in the time domain; never uses the
  steady-state shortcut. Reports snap-throughs between wells. New preset.
- Checks: small motion in a well rings at √2·f_n (to 2e-5); the resting well is stable; below a
  threshold it stays in its well, above it snaps every half cycle and power jumps far more than
  the 4x a linear device gives for twice the shaking; energy balance < 1e-5 throughout.
- Numerics: the two-well potential is written as k·β/4·(x² − d²)², which removes a
  floating-point cancellation (balance error in a free-ringing test 2.6e-4 → 3.3e-6).
- "How far can you trust this?" panel in both dashboards: the experiments matched, the
  exact-physics checks, and the known limits. Phone layout checked in both modes.

## 0.7.0 — Milestone 7 (Dec 2026)
- Magnet-and-coil experiment (partial validation): Beeby et al. 2007 micro-generator. Coupling
  identified from the published Q_e. Matches the stated ~30 % efficiency (31-33 %) and the
  measured result that best-load power is the same for all three coils (±2 % vs ±1.3 %
  measured). Absolute power is ~34 % low at the best load; the cause is documented and the gap is pinned by a
  test. New preset.
- Magnet-and-coil temperature: copper resistance +0.393 %/°C from 20 °C (IACS), N-grade NdFeB
  remanence -0.12 %/°C (so Bl falls equally); warning above the magnets' 80 °C rating.
- End-stop check: optional "room to move" (±mm) warns when the mass or beam tip would hit stops.
- Units and provenance: vibration strength labelled as peak, with the RMS value shown; saved
  scenarios and comparison CSVs carry the RAECN version.
- Solver convergence test: 100x tighter tolerance and half the step change results < 0.2 %
  (rectifier, SSHI, power manager, magnet-and-coil).

## 0.6.0 — Milestone 6 (Dec 2026)
- Reported temperature data. PZT-5A (Han et al. 2026 table, built on Hooker 1998 and Sabat 2007):
  d31, permittivity and modulus, 0-200 °C. PZT-5H (Wang, Fotinich & Carman 1998 fits): d31 and
  permittivity, -100 to 80 °C. MFC P2 borrows PZT-5A fibre data (approximate). Substrate modulus
  coefficients: brass -4.8e-4/°C, aluminium -5.3e-4/°C, steel -2.3e-4/°C. Outside the data the
  edge values are held and flagged. PVDF has no trustworthy curve; RAECN says so and cites why.
- Second validated experiment: PZT-5H bimorph without tip mass (Erturk & Inman 2011). 502.6 /
  525.7 Hz vs 502.5 / 524.7 Hz measured; 0.149 / 11.14 V vs 0.15 / 11.0 V measured. New preset.
- Higher bending modes (up to 4) for steady sine into a resistor, with signed modal sums, summed
  root strain and an exact energy balance. Mode frequencies shown in both dashboards.
- Fact-check of the material library: PZT-5A Curie 350 °C added; implied PZT-5A free
  permittivity 1769 vs datasheet 1800; PVDF rated -40 to 80 °C; MFC rated -35 to 85 °C.
- Fixed: the PZT-5H temperature curve did not pass exactly through 1.0 at 25 °C.
- Temperature now sweepable in the browser; a switch turns the reported data off.
- Sandbox usability: Scientific mode now changes the first screen (mode badge, a readout strip of
  resonances, coupling, Q, best load, strain and balance error); Simple mode hides the tolerance,
  coil-link, array and instrument sections; jump links at the top; "Save this run" always
  responds and links to the comparison; copy buttons fall back to a selectable box when the
  viewer blocks the clipboard.

## 0.5.0 — Milestone 5 (Dec 2026)
- Power manager: a regulator with switch-on/switch-off hysteresis (UVLO), efficiency and standby
  current drives a constant-power device from the storage capacitor. Reports first power-up time,
  on-fraction, start-ups and average useful power, with regulator losses in the energy ledger.
- "Will it crack?" strain check: peak root strain of the piezo beam from the mode shape, compared
  against sourced degradation levels (PZT ≈620 µε, MFC 600 µε). Warns, never blocks.
- Browser twin accuracy: fixed a rounding flip in the diode clamp during steady conduction
  (balance error 3e-4 → 1e-8), mirrored in Python.
- Fixed a variable-shadowing bug in the engine introduced while adding the power manager.
- Both dashboards gain power-manager controls, device on/off chart and the strain readout.
- Author credit: Justin Coup (CITATION.cff); copyright New Future Now Studios (LICENSE).

## 0.4.0 — Milestone 4 (Dec 2026)
- Unified time-domain engine with exact, integrated energy accounting.
- Power conditioning: full-bridge rectifier into storage (charging and steady state), SSHI, charge time.
- Inputs: band-limited random vibration (identical in Python and browser) and CSV recordings.
- Nonlinear (Duffing) springs with up/down hysteresis sweeps.
- Resonant two-coil link (Tesla / LC) and harvester arrays.
- Manufacturing-tolerance bands, power budget, temperature coefficients, scenario JSON, figures of merit.
- Warning when the harvester voltage can't pass the rectifier diodes.
- Release files: README, LICENSE, CITATION.cff, CONTRIBUTING, VALIDATION.

## 0.3.0 — Milestone 3
- Piezoelectric cantilever harvesters from materials and geometry, validated against Erturk & Inman (2009).

## 0.2.0 — Milestone 2
- Electromagnetic transducer, per-channel ledger, scenarios and sweeps, Simple/Scientific dashboard, browser twin.

## 0.1.0 — Milestone 1 (recovery)
- Import fix; signal bus; FFT and Bode; energy ledger; rebuilt instruments.
