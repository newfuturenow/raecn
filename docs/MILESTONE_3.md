# RAECN Recovery — Milestone 3: piezoelectric harvesters, validated against experiment

## What's new

* `raecn/materials.py` is a sourced material library. Every entry carries a source and a confidence label
  (validated / datasheet / approximate / handbook).
  - PZT-5A: **validated** (Erturk & Inman 2009, Table 1)
  - PZT-5H: datasheet (Piezo Systems PSI-5H4E)
  - PVDF film: datasheet (Measurement Specialties / TE)
  - MFC P2: **approximate**, because published homogenised values disagree. Check the Smart Material datasheet.
  - Substrates: brass (Erturk & Inman), aluminium and steel (typical handbook values)
* `raecn/models/piezo.py` builds a cantilever bimorph (series or parallel) or unimorph from its
  materials and geometry. It uses the Erturk & Inman single-mode distributed-parameter solution,
  with a tip mass, the transformed-section bending stiffness and the plane-stress permittivity. It includes
  `tip_mass_for(f)` and `length_for(f)` design helpers and `optimal_load_ohm(f)`.
* `run_piezo` in the pipeline tracks the energy ledger, with ½·Cp·v² stored in the piezo.
* Scenarios: `transducer="piezo"` plus geometry fields, three piezo presets, `tuned()` (tip mass first,
  then beam length), `matched_load_ohm()`, and `warnings()` for material confidence and temperature.
* Both dashboards have a Magnet & coil / Piezo switch, material and layout pickers, geometry controls,
  "Tune to vibration" and "Match the load", the resonance range from geometry, and the warnings.

## Validation: Erturk & Inman, Smart Mater. Struct. 18 (2009) 025009

PZT-5A / brass / PZT-5A series bimorph, L 50.8 mm, b 31.8 mm, 0.26 + 0.14 + 0.26 mm, tip mass 12 g,
ζ = 0.027. Results are per g of base acceleration. Power is the peak value |V|²/R, as in the paper.

| Quantity | Paper (measured) | Paper (model) | RAECN | Test tolerance |
|---|---|---|---|---|
| Short-circuit resonance | 45.6 Hz | 45.7 Hz | 45.70 Hz | 0.5 % |
| Open-circuit resonance | 48.4 Hz | 48.2 Hz | 48.22 Hz | 0.5 % |
| Voltage, 1 kΩ @ 45.6 Hz | 1.57 V/g | — | 1.55 V/g | 3 % |
| Voltage, 470 kΩ @ 48.4 Hz | 84 V/g | — | 93.6 V/g | **known gap**, capped at +15 % |
| Optimal load @ 45.6 Hz | — | ≈ 35 kΩ | 35.4 kΩ | 3 % |
| Optimal load @ 48.4 Hz | — | ≈ 186 kΩ | 186 kΩ | 3 % |
| Max power | — | ≈ 23.9 mW/g² | 23.9 mW/g² | 3 % |

The over-prediction near open circuit is typical of linear single-mode models. Later work by the
same group attributes such gaps to material softening and damping nonlinearities (Leadenham & Erturk,
Nonlinear Dyn. 79 (2015) 1727). That is the motivation for the nonlinear milestone.

## Assumptions and limits

Linear, single bending mode, uniform beam fully covered by piezo, point tip mass (no rotary inertia),
modal damping ratio, purely resistive load. Temperature only triggers warnings: a ceramic at half its
Curie temperature (a rule of thumb), or PVDF near its 100 °C datasheet limit.

## Run

```bash
pip install -e ".[dev]"
pytest -q                        # 59 tests (browser twin checks need Node.js)
streamlit run raecn/gui/app.py
python tools/build_web.py        # rebuild web/RAECN_Sandbox.html
```

## What's left before a public release (proposed order)

1. **Power conditioning (milestone 4):** a rectifier and storage capacitor (real devices charge
   a capacitor or battery through diodes, and diode losses dominate at µW levels), SSHI/SSSI
   switching from the handoff, and resonant LC matching networks and coupled coils.
2. **Real-world input:** load a measured accelerometer CSV, random vibration (PSD), and
   frequency-drifting sources. Run any recording through any harvester.
3. **Nonlinear and thermal:** temperature-dependent material data (sourced), Duffing hardening and
   piezo softening, and up/down sweep hysteresis to address the open-circuit gap above.
4. **Coupled systems:** multi-degree-of-freedom resonator arrays and wave funnels (the handoff's
   metamaterial track).
5. **Validation pack and release:** add a published electromagnetic harvester experiment, plus
   README, license choice, CITATION.cff and a contributor guide.
