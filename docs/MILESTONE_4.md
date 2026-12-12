# Milestone 4: power conditioning, real-world inputs, nonlinearity, coil links, arrays

See `CHANGELOG.md` for the list and `docs/VALIDATION.md` for every check.

## New modules
* `raecn/engine.py`: one time-domain engine for both transducers. A generalised coordinate with an
  optional Duffing term; output circuits for a resistor, a full-bridge rectifier into storage, and
  SSHI. All energy flows are ODE states, SSHI inversions are located as events, and the inversion
  loss is booked at the jump.
* `raecn/signals/sources.py`: `random_vibration` (FFT synthesis with a shared mulberry32 PRNG, so the
  browser and Python produce identical signals), `from_samples`, `parse_recording_csv`.
* `raecn/models/coil_link.py`: two coupled series-RLC coils (phasor and time domain, with ledger).
* `raecn/models/array.py`: N-element EM harvester arrays with optional chain coupling.
* `raecn/scenarios.py`: new scenario fields (inputs, output circuit, nonlinearity, scale factors,
  temperature coefficients), `evaluate(method="auto")`, `frequency_sweep`, `tolerance`,
  `power_budget`, `figures_of_merit`, `to_json`/`from_json`, `open_circuit_voltage`, and new warnings.

## Modelling notes and limits
* Rectifier: ideal diodes with a fixed forward drop. The piezo uses a clamp model; for the EM
  transducer the coil inductance is neglected in rectifier mode.
* SSHI: instantaneous inversion at each displacement extremum, with ratio γ (`inversion_quality`).
* The matched load for piezo rectifier/SSHI is the weak-coupling optimum π/(ωCp(1−γ)): an estimate
  when coupling is strong.
* Random input: flat PSD within a band. The mean power is checked against theory; a single finite
  record scatters by a few percent.
* Temperature: linear coefficients that you supply. The built-in materials have no temperature
  data yet.
* Tolerance: the default 1-sigma spreads are illustrative.
