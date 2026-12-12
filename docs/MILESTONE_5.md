# Milestone 5: powering a real device, and will it crack?

See `CHANGELOG.md` for the list and `docs/VALIDATION.md` for every check.

## Power manager (`raecn/engine.py`, `Circuit.pm_*`)
* Rectifier or SSHI charges the storage capacitor. A regulator switches the device on when the
  storage reaches `pm_on_v` and off when it sags to `pm_off_v` (UVLO hysteresis); each switch is
  located as a solver event.
* While on, the device draws a constant power P, so the storage supplies P/η. A standby current
  Iq flows at all times. Device energy, converter loss and standby loss are separate ledger lines.
* Scenario fields: `pm_enabled`, `pm_on_v`, `pm_off_v`, `pm_load_power_uw`, `pm_efficiency`,
  `pm_quiescent_ua`. Metrics: `device_first_on_s`, `device_on_fraction`, `device_turn_ons`,
  `p_device_w`, `p_converter_loss_w`, `device_energy_j`.

## Strain check (`PiezoCantilever.root_strain_per_tip`, `scenarios.strain_check`)
* Strain at the clamped root per metre of tip deflection, from the mode shape's curvature at the
  root: 2(λ/L)²·c_outer/|φ(L)|. Multiplied by the peak tip deflection from the run.
* Compared with each material's sourced caution level; warns at 75 % and above.

## Modelling notes and limits
* The device is a constant-power sink; real regulators also have input-voltage limits, start-up
  currents and efficiency that varies with load. The storage can rise above what a real
  regulator tolerates (add your own clamp when picking parts).
* The strain check is single-mode and ignores stress concentration at the clamp, so treat it as a
  lower bound.
