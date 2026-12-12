# RAECN Multiphysics — Source Recovery Bundle

This is a recovery aid assembled from the source details and implementation notes available in prior ChatGPT conversations. It is **not guaranteed to be an exact copy of the original repository**.

## What is included

- `pyproject.toml`: reconstructed project metadata and dependency declarations.
- `.github/workflows/ci.yml`: reconstructed Python CI matrix.
- `raecn/hil/bridge.py`: a minimal, reconstructed serial HIL bridge matching the previously described COM3 / 115200 / `RA` + `CN` framing direction. Verify framing/checksum details against the original hardware protocol before use.
- `raecn/gui/app.py`: a minimal Streamlit dashboard scaffold, not the original full dashboard.
- `examples/crypto_mining_thermal.py`: a small illustrative scenario based on the previously described 75°C / 950 Hz environment.
- `raecn/models/mechanical.py`: a new, basic mass-spring-damper model to give Claude a runnable starting point.
- `tests/test_mechanical.py`: basic tests for the reconstructed model.

## Previously recovered facts from the old project

The earlier `raecn-multiphysics` v0.1.0 project used Python >=3.10 and was described as including NumPy, SciPy, Matplotlib, pandas, h5py, and Streamlit, with optional Numba, pyserial, and pyvisa. The old CI matrix covered Python 3.10–3.12.

Prior source review found that much of the original project was scaffolding/placeholders:
- the dashboard hard-coded efficiency, power, and MTBF values;
- it used a simple temperature penalty and analytic displacement;
- `MultiPhysicsSolver`, `MaterialLibrary`, `HelmholtzCavity`, and `SSSICircuit` appeared as commented intended APIs rather than working implementations.

A previous implementation directive prioritized this sequence:
1. tested mass-spring-damper model;
2. signal bus;
3. real FFT and Bode analysis;
4. conservation-aware energy accounting;
5. then Duffing, piezoelectric, RLC, acoustic, resonator, thermal, fatigue, and broader tests.

Earlier oscilloscope / FFT / Lissajous / Bode instrumentation and the HIL and Streamlit scaffolding were to be preserved.

## Important

Do not represent this recovery bundle as the exact original source. Use it as a starting point, and ask Claude to compare it against any remaining local copies, editor history, Git remotes, or deployment artifacts. No physical hardware should be connected until the serial framing and electrical interface are verified.

## Recovery progress

- **Milestone 1 (Dec 2026):** import bug fixed; signal bus, FFT, analytic + simulated Bode,
  energy ledger, pipeline and rebuilt instrument views added with 29 validation tests.
  See `docs/MILESTONE_1.md` for changes, equations, run instructions and limitations.
- **Milestone 2 (Dec 2026):** electromagnetic (magnet + coil) stage with load and coil-drive input,
  per-channel energy ledger, scenario presets and sweeps, Simple/Scientific Streamlit dashboard,
  and a browser twin (`web/RAECN_Sandbox.html`) cross-checked against Python. See `docs/MILESTONE_2.md`.
- **Milestone 3 (Dec 2026):** piezoelectric cantilever harvesters from materials + geometry, with a
  sourced material library, validated against Erturk & Inman (2009) to within 1% on resonance,
  optimal load and power; in both dashboards. See `docs/MILESTONE_3.md`.
- **Milestone 4 (Dec 2026):** unified engine; rectifier/SSHI power conditioning; random and recorded
  inputs; Duffing nonlinearity with hysteresis sweeps; resonant coil link; arrays; tolerance,
  power budget, temperature coefficients, scenario files; release files. See `docs/MILESTONE_4.md`.
