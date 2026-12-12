# RAECN Recovery — Milestone 2: energy in/out, scenarios, dashboards

## Run it

```bash
pip install -e ".[dev]"
pytest -q                          # 44 tests (the browser cross-check runs if Node.js is installed)
streamlit run raecn/gui/app.py     # run from the project root so the dark theme loads
python tools/build_web.py          # rebuild web/RAECN_Sandbox.html after editing web/
```

`web/RAECN_Sandbox.html` is one self-contained file. It runs offline in any browser, phones included.

## New physics: electromagnetic stage (`raecn/models/electromagnetic.py`)

    m z'' + c_m z' + k z + Bl·i = −m·a_base(t)          (mechanical, relative motion)
    L i'  + (R_coil + R_load) i  = Bl·z' + V_drive(t)    (coil circuit)

* **Bl** [N/A = V·s/m] is the magnet–coil coupling. 0 means nothing is converted.
* **V_drive** is the optional "electromagnetic input", a voltage source in series with the coil.
* **Delivered** energy = ∫R_load·i² dt. **Losses** = ∫c_m·ż² dt (mechanical) + ∫R_coil·i² dt (coil heating).
* Stored energy now includes ½·L·i².
* `steady_state()` gives the exact phasor solution. `optimal_load_ohm` = R_coil + Bl²/c_m.

The ledger keeps every channel separate (`input_breakdown`, `loss_breakdown`), and the balance
is checked to 1e-4. When the coil drive is on, part of the load power is simply the drive feeding
the load. That energy is counted as input, so efficiency can never exceed 100%.

## Scenarios and sweeps (`raecn/scenarios.py`)

`Scenario` holds every knob: vibration type, strength, frequency, shock length, resonant
frequency, Q, mass, Bl, coil R and L, load, drive voltage and drive frequency.
`PRESETS` contains the crypto mining farm, server rack, pallet drop (shock), mistuned and
EM-drive-only cases.

* `evaluate(s, "phasor")` returns the exact steady state instantly. Inputs at two different
  frequencies are superposed.
* `evaluate(s, "time")` / `simulate(s)` runs the full time domain with the ledger. Shocks need this.
  With two frequencies it averages over whole beat periods.
* `sweep(base, resonant_freq_hz=range(...), load_resistance_ohm=[...])` returns a pandas
  table of every combination.

## Dashboards

* **Streamlit** (`raecn/gui/app.py`) has a Simple/Scientific switch and presets. The Results
  tab shows power in/out, efficiency and an energy-flow bar, with plain-English tips (tuning, load
  matching, drive honesty). There are also Compare runs, Sweep with CSV export, Instruments (dual-scale
  scope, per-channel ledger, FFT, Lissajous, frequency response) and Data (CSV/HDF5 export).
  It needs Streamlit ≥ 1.50.
* **Browser twin** (`web/`) is the same equations in JavaScript (RK4 with the energy integrals carried
  as states). `tests/test_web_twin.py` keeps it within 0.1% of Python for the time-domain run and
  exact for the steady state.

## Fixes found along the way

* The time-domain efficiency for steady hums now uses the settled ratio, matching the exact solution.
  Shocks still use totals over the whole run.
* Two-frequency runs now average over whole beat periods. Before this, results were about 5% off.
* The browser solver limits its step to the coil time constant L/R, so stiff coils no longer blow up.

## Limitations

Linear, no temperature effects yet, no piezo yet. Device presets are illustrative. The pallet-drop
shock level (50 m/s², 10 ms) is a placeholder, not a measured or standard value.
