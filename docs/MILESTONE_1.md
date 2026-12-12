# RAECN Recovery — Milestone 1

Restores a working, tested simulation pipeline:

    mass-spring-damper  ->  signal bus  ->  FFT / Bode  ->  energy ledger  ->  instrument views

## Run it

```bash
pip install -e ".[dev]"
pytest -q                                   # 29 validation tests
ruff check .
python examples/baseline_950hz.py out.png   # prints a summary, writes the instrument panel
streamlit run raecn/gui/app.py              # dashboard (still the recovery scaffold)
```

## What changed vs. the recovered bundle

| File | Change | Why |
|---|---|---|
| `raecn/__init__.py` | literal `\n` replaced by a real newline | package could not be imported (SyntaxError) |
| `pyproject.toml` | Streamlit `>=1.36`; `[tool.ruff]` config | `line_chart(x_label=…)` needs 1.36; consistent lint |
| `.github/workflows/ci.yml` | adds `ruff check .` | ruff was installed but never run |
| `raecn/gui/app.py` | preview sample rate `max(5000, 20·f)` | input >2.5 kHz was aliased |
| `raecn/models/mechanical.py` | **added** `natural_frequency_hz`, `damping_ratio`, `quality_factor`, `from_frequency`, `receptance`, `stored_energy_j`, optional `max_step_s` | existing `simulate` behaviour unchanged; original tests still pass |
| `raecn/hil/bridge.py` | annotation style only (`HILConfig \| None`) | lint; protocol untouched and still unverified |
| `raecn/signals/` | **new** `Signal`, `SignalBus`, `sources` (sine, chirp, half-sine shock) | step 2 |
| `raecn/analysis/` | **new** FFT, analytic + simulated Bode, energy ledger | steps 3–4 |
| `raecn/pipeline.py` | **new** `run_mass_spring_damper` | single entry point for every run |
| `raecn/viz/instruments.py` | **new** scope, FFT, Bode, Lissajous, energy views | rebuilds the lost instrumentation |
| `examples/baseline_950hz.py`, `tests/test_*.py` | **new** | example + validation |

`examples/crypto_mining_thermal.py` and `tests/test_mechanical.py` are untouched.

## Equations and units (SI throughout)

**Forced:** `m x'' + c x' + k x = F(t)` — x [m], F [N], m [kg], c [N·s/m], k [N/m].

**Base excitation** (host structure shakes with acceleration a_b [m/s²]): solved for the
relative motion z = x_mass − x_base, `m z'' + c z' + k z = −m a_b(t)`. Energy terms refer to
relative motion; `c·ż²` is the power available for conversion (Williams & Yates, 1996).

f_n = √(k/m)/2π · ζ = c / 2√(km) · Q = 1/2ζ · X/F = 1/(k − mω² + jcω)

**Energy balance**, checked at every sample:

    E_stored(0) + W_in(t) = E_stored(t) + E_dissipated(t) + E_delivered(t) + residual(t)

`E_delivered` is zero until a transducer is attached (Milestone 2, piezo). The residual must
stay below 1e-4 of the largest energy in the run, or `EnergyLedger.check()` raises.
Resonance raises *stored* energy only; it can never make output exceed input work.

## What the tests prove

* Closed-form limits: static (1/k), mass-controlled (1/mω²), resonance (Q/k, −90°).
* Simulated resonant amplitude within 0.2 % of analytic.
* Undamped run: energy drift < 1e-5 over 100 periods; period exact.
* Simulated (stepped-sine) Bode within 0.5 % / 0.5° of analytic, force and base inputs.
* FFT amplitude/frequency exact on-bin (Hann), < 0.5 % off-bin (flat-top).
* Energy balance < 1e-4; steady-state dissipated power matches ½c(ωZ)² within 0.5 %;
  input power = dissipated power in steady state; free decay dissipates exactly the initial energy.
* A broken ledger is caught; aliasing-prone sample rates are refused.
* A short shock pulse late in the run is not stepped over by the integrator.

## Baseline result (illustrative parameters, not a device)

10 g mass, f_n = 950 Hz, Q = 50, base 0.5 m/s² at 950 Hz:
relative amplitude ≈ 0.70 µm, **≈ 10.5 µW** total available for conversion (the ceiling for
any transducer at this setting), balance error ≈ 2e-6.

## Limitations / still assumed

* Linear model only; no temperature dependence yet (75 °C is not modelled).
* Mass, Q and excitation levels in the example are illustrative, not sourced.
* Solver tolerance `atol = 1e-10 m`: fine for µm motion; revisit for sub-nm amplitudes.
* Energy integrals use the trapezoid rule; keep ≥ 50 samples per cycle.
* Dashboard is still the recovery scaffold; it does not call the pipeline yet.
* HIL framing remains unverified — do not connect hardware.

## Next (Milestone 2)

Piezoelectric coupling (lumped electromechanical model with PZT/PVDF/MFC parameters from cited
sources) feeding `E_delivered`, then a resistive load sweep — followed by the Simple/Scientific
dashboard built on this pipeline.
