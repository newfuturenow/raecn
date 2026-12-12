# Milestone 10: ready for a lab

Goal: make it easy to hand a design to a real lab and to read real-world input more honestly.

## Built
- **Lab test plan** (`raecn/report.py`, `benchPlan` in `web/physics.js`). The bench test is
  always the bare harvester on a shaker, driven by a sine into plain resistors, whatever
  circuit the design uses, so measurements compare directly with the model. The plan lists
  the load resistors (0.1x to 10x the best load, rounded to two figures), the predicted power
  at each, a shaking level kept at or below 80 % of the strain (piezo) or stroke (magnet)
  limit, and the measurements that recalibrate the model: frequency, damping, capacitance
  or coil resistance, best-load power.
- **Slow speed drift** (`vibration_drift_pct`, `drift_average`). Power is the mean of nine
  steady states spread evenly across f(1 ± d). Valid when the drift is slow compared with
  the harvester's settling time (about Q cycles). Only for the linear model; nonlinear
  setups are pointed to the frequency sweep.
- **Build yield** in Manufacturing tolerance (`need_w`).
- **Design for me** reports rejection reasons.

## Checks
- The Python and browser test plans are compared character for character on six designs
  (piezo, magnet and coil, hot PZT-5H, PVDF, a Mide part, a stroke-limited coil).
- Drift average equals the mean of independent steady-state runs; the worst case is below the
  mean, and the mean is below the tuned peak.
- The best load in the plan beats every resistor in its sweep.

## Already present before this milestone
Random (flat-band) vibration, your own recordings and the manufacturing-tolerance spread
were built in earlier milestones; this one adds drift, yield and the lab plan on top.
