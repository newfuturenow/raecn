# Milestone 7: a magnet-and-coil experiment, and a lab-analyst audit

## Experiment
Beeby et al. 2007 is reproduced as far as its published parameters allow (see VALIDATION.md):
efficiency and coil-invariance match; absolute power is 38-51 % low at
the measured loads (~34 % at RAECN's best load) for a documented reason.

## Audit findings and what was done
| Finding | Risk | Action |
|---|---|---|
| "Vibration strength" did not say peak or RMS | 2x power errors | labelled peak; RMS shown beside it (both dashboards) |
| No travel limit for the moving mass | output overstated when a real device hits its stops | `max_stroke_mm` and `stroke_check` |
| Temperature did nothing for magnet-and-coil devices | hot sites overstated | copper and NdFeB coefficients, 80 °C warning |
| Saved files carried no version | results not traceable to code | `raecn_version` in scenario JSON and comparison CSV |
| No solver convergence check | numerical error mistaken for physics | `test_time_step_convergence` |
| Linear damping at every amplitude | main cause of the Beeby gap | documented in README and VALIDATION |
| Host structure assumed unloaded | wrong for heavy harvesters on light structures | documented |
