# Contributing to RAECN

Thank you for helping. RAECN's value is that its numbers can be trusted, so every change keeps
these rules:

1. **The ledger must close.** New physics feeds the energy ledger (inputs, stored, losses,
   delivered), and `EnergyLedger.check()` must pass.
2. **Validate new physics.** Add a test against a published experiment or a closed-form result.
   Cite the source in the test's docstring and add a row to `docs/VALIDATION.md`.
3. **Source every parameter.** New materials or presets carry a source and a confidence label
   (validated / datasheet / approximate / handbook / illustrative).
4. **Keep the browser twin in step.** If you change `raecn/engine.py`, `scenarios.py` or a model,
   mirror it in `web/physics.js`, run `python tools/build_web.py`, and make sure
   `tests/test_web_twin.py` passes (needs Node.js). Then run `python tools/build_android_assets.py`
   so the Android app carries the same page.
5. **No over-unity claims.** Resonance, geometry and materials redistribute energy; they don't
   create it. Pull requests implying otherwise will be closed.

Before opening a pull request, run:

```bash
pip install -e ".[dev]"
ruff check .
pytest -q
```

By contributing you agree that your contribution is released under the project's MIT licence.
New ideas for harvesters are welcome too; add them to `docs/DESIGN_IDEAS.md`, remembering that
anything in this public repository is public.

Bug reports are most useful with a scenario JSON (Copy scenario in the sandbox, or
`raecn.scenarios.to_json`) and the result you expected.
