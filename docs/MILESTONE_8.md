# Milestone 8: bistable harvesters

* `Scenario.bistable_well_mm` (> 0 turns it on): restoring force k·x·(−1 + x²/d²) on the tip
  displacement, so wells sit at ±d and the barrier height is k·d²/4. The run starts at rest in
  the + well. `duffing_beta_per_mm2` is ignored while bistable (and the app says so).
* Engine: `Plant.linear_sign = −1`; potential energy written without cancellation.
* Metric: `well_hops` (sign changes of the tip position in the measured window).
* Browser twin mirrors all of it; a twin test covers motion inside a well.
* Limits: magnets are modelled only through this ideal polynomial spring (no magnetic force
  law or field-dependent coupling); chaotic runs depend on start and run length.
