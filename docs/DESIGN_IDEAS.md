# Design ideas behind RAECN

These are Justin Coup's concepts for RAECN, as recorded in the project handoff brief
(reconstructed from his earlier design conversations) and in the recovered source. They are
published here on purpose, so that anyone can build on them and so the record of when they were
first described is public.

**First published:** this file, in the public RAECN repository, December 2026. The handoff
brief that records the ideas dates from earlier in 2026.

Each idea is listed with what the sandbox does with it today. "Not built" means it is still an
open idea, not a rejected one.

## The overall concept: a harvesting chain

Environmental input (vibration, sound, mechanical force) → a **wave funnel or coupling
structure** that gathers and concentrates it → **mechanical resonators** → a **piezoelectric
conversion element** → **electrical conditioning and a Tesla / LC resonant network** →
measured output, with every joule accounted for.

| Stage | In the sandbox today |
|---|---|
| Environmental input | Built: steady hum (with drift), shocks, random vibration, your own recordings, 14 measured vibration sources |
| Wave funnel / coupling structure | **Not built.** No acoustic or mechanical funnel model yet (an acoustic Helmholtz cavity was named as an intended part of the original code) |
| Mechanical resonators | Built: spring-mass, piezo beams with higher modes, nonlinear and bistable springs, arrays, several-beam splits |
| Piezoelectric conversion | Built and validated against published experiments (PZT-5A, PZT-5H, MFC, PVDF) |
| Conditioning and Tesla / LC network | Partly built: rectifier, SSHI switching (the "SSSI" concept in the old notes), power-manager chips, and a resonant two-coil link. A Tesla-coil-style network is not built |
| Measured output and energy accounting | Built: the energy ledger is checked at every step |

## Three operating modes

| Mode | Idea | In the sandbox today |
|---|---|---|
| HARVEST | Turn environmental vibration or sound into usable electricity | Built: this is what RAECN does |
| SENSE | Use the same structure to detect and characterise changes in the signal or the system (a self-powered sensor) | **Not built** |
| COMPUTE | Explore whether coupled physical resonators can do useful information processing (physical or "reservoir" computing) | **Not built**; the brief marks it as exploratory research |

## Research questions from the brief

* How do material properties, shapes and structural arrangements respond to mechanical and
  electromagnetic inputs?
* Can vibration or acoustic energy be concentrated, redirected or coupled more effectively into
  resonant structures (wave funnels)?
* How much electricity can be recovered from strain with PZT and PVDF?
* How do coil geometry, frequency, impedance and coupling affect transfer and losses in
  resonant (Tesla / LC) circuits?
* Can metamaterials and coupled resonator arrays give useful wave control or energy transfer?

## Places to harvest

* A cryptocurrency mining farm: about 75 °C and a 950 Hz hum (preset; also a piezo version).
  The same place is warm, so the "Heat instead?" comparison applies.
* A server rack: about 800 Hz (preset).
* A warehouse pallet drop: a shock (preset).

## Ground rule (from the brief)

Crystals, resonance, coils or geometry do not create energy. The simulation must tell real
conversion apart from resonant amplitude build-up, numerical artefacts or impressive-looking
behaviour. RAECN enforces this with its energy ledger.

## Not recorded here

Justin remembers at least one further idea that was not carried into the handoff brief and
may only exist in earlier ChatGPT conversations. If it turns up, add it to this file.
