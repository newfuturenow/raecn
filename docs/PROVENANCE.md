# Where everything in RAECN came from

RAECN's original backup was lost. This file records what came from where, so readers can
tell recovered material from what was rebuilt.

## 1. The project handoff brief (from Justin Coup's earlier design work)

A two-page brief reconstructing the project's direction from earlier conversations with
ChatGPT. It supplied:

* the purpose, research questions, harvesting chain and the HARVEST / SENSE / COMPUTE modes
  (see `DESIGN_IDEAS.md`);
* the ground rule that nothing may create energy, which became the energy ledger;
* remembered details: Python 3.10+, the NumPy/SciPy/Matplotlib/pandas/h5py/Streamlit stack,
  a Streamlit dashboard, a serial hardware bridge (COM3, 115200 baud, "RA" ... "CN" frames),
  MFC/PVDF/PZT materials, the mining-farm (75 °C, 950 Hz), server-rack (800 Hz) and
  pallet-drop scenarios, Duffing nonlinearity, "SSSI" switching, thermal drift, and
  efficiency/MTBF/power metrics;
* the build order: spring-mass model, signal bus, FFT and Bode, energy accounting, tests,
  then the rest.

## 2. The recovered source bundle (208 lines in total)

Assembled from code fragments in those earlier conversations. Not the original code.

| File | What became of it |
|---|---|
| `pyproject.toml`, `.github/workflows/ci.yml` | Kept and extended |
| `raecn/models/mechanical.py`, `tests/test_mechanical.py` | Kept; the basic spring-mass model is still the first model |
| `raecn/hil/bridge.py` | Kept as an unverified, guarded experiment (it will not open a port unless told the protocol has been checked) |
| `raecn/gui/app.py` | A placeholder dashboard; replaced by the full Streamlit app |
| `examples/crypto_mining_thermal.py` | Kept |
| `README_RECOVERY.md` | Now `docs/RECOVERY_NOTES.md` |

The earlier review recorded in those notes found the original dashboard mostly hard-coded
(fixed efficiency, power and MTBF numbers), and several named parts (a multiphysics solver,
a material library, a Helmholtz cavity, an SSSI circuit) existed only as commented-out
intentions.

## 3. Built in December 2026 (Justin Coup with Claude, an AI assistant by Anthropic)

Everything else: about 6,000 lines of Python, 2,500 of browser code, 2,100 of tests and the
documentation. Milestone by milestone (see `CHANGELOG.md` and the `MILESTONE_*.md` files):
energy ledger, signal bus, FFT and Bode; magnet-and-coil and piezo models validated against
published experiments; time-domain engine, rectifiers, SSHI and power managers; temperature
data; nonlinear, bistable and air-drag effects; parts, vibration, chip and storage libraries;
design for me; strain, stroke and lifetime checks; speed drift and tolerance; the lab test
plan and recalibration; the animation, design map, charge timeline and several-beam splits;
heat harvesting; the design card, tour and Android project.

Justin directed the work, set the goals and checked the results; the code was written with
the assistant.

## 4. Outside data (facts, cited where used)

Published papers (Erturk & Inman, Beeby et al., Roundy et al., Han et al., Wang et al.,
Williams & Yates and others) and manufacturers' datasheets (Mide, Analog Devices/Linear
Technology, Texas Instruments, Abracon, Cymbet, Maxell/Panasonic, Marlow/Coherent). Only
numbers and short descriptions are used, each with its source; see `VALIDATION.md` and
`../NOTICE.md`.
