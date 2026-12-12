# Milestone 6: real temperature data, a second experiment, higher modes

See `CHANGELOG.md` for the list and `docs/VALIDATION.md` for every source and check.

## Temperature
* `raecn/materials.py`: `TemperatureData` holds reported ratios to the 25 °C value for d31, free
  permittivity and Young's modulus. `PiezoMaterial.at_temperature(T)` scales d31 and Y, scales the
  free permittivity, then re-derives the plane-stress permittivity the beam model uses.
  `StructuralMaterial.at_temperature(T)` applies a linear modulus coefficient.
* `Scenario.use_temperature_data` (default on) applies the data; the existing user coefficients
  now act as extra adjustments on top. `temperature_notes(s)` reports what changed or where the
  data runs out.
* `tools/gen_temp_data.py` regenerates the browser twin's tables from Python; a test keeps them
  identical.

## Second experiment
* Material `PZT-5H (E&I bimorph)` and preset "Piezo: validated 5H bimorph, no tip mass (502 Hz)".

## Higher modes
* `PiezoCantilever.modes(n)` and `.multimode(R, n)` -> `MultiModePiezo` (phasor). Scenario field
  `piezo_modes` (1-4). Used for steady sine into a resistor; other runs use mode 1 and warn.

## Limits
* Damping is taken as the same for every mode and independent of temperature.
* PZT-5H modulus versus temperature is held constant (no data found).
