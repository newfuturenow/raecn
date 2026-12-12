# Milestone 11: closing the loop with a lab

## Recalibration (`raecn/calibrate.py`, `calibrate` in `web/physics.js`)
Order, one parameter per measurement:
1. Capacitance → `piezo_eps_scale` (C is proportional to permittivity). Coil resistance → set.
2. Resonance → tip mass via `tuned` (or beam length if no tip mass can reach it); magnet and
   coil: `resonant_freq_hz`. With the output open, a piezo resonates at
   f_oc = sqrt(ω² + θ²/Cp)/2π; the reading is converted with the model's f_sc/f_oc.
3. Damping → `piezo_damping_ratio` (open circuit: ζ_mech = ζ_measured · f_oc/f_sc, because the
   same damping force acts at a higher frequency) or Q = 1/(2ζ).
4. Power → `piezo_d31_scale` or `coupling_bl`, so the peak power over frequency at the tested
   load and level equals the measurement. Power rises then falls with coupling, so two
   values can fit; the nearer is used unless other load points decide.
Steps 2-4 repeat until the coupling changes by less than 0.01 % (the f_sc/f_oc ratio depends
on it). Air drag and nonlinear springs are switched off: the measured damping includes them
at the tested level.

Checks: synthetic measurements generated from a known "true" design are recovered
(PZT-5A bimorph: permittivity exact, tip mass and damping within 0.1 %, coupling within
0.2 %; Beeby coil: coupling exact for both the weaker and the stronger solution). The
browser gives the same result to 0.2 % (the tip-mass solver rounds to 5 figures).

## Storage (`STORAGE_PARTS`, `storage_report`)
| Part | Value used | Source |
|---|---|---|
| Abracon ADCV-S05R5SA104X | 0.1 F, 5.5 V, ≤3 µA | ADCV-S05R5S datasheet, 72 h at 5.5 V |
| Abracon ADCV-S05R5SA474Q | 0.47 F, 5.5 V, ≤6 µA | same |
| Abracon ADCV-S05R5SA105R | 1 F, 5.5 V, ≤8 µA | same |
| Cymbet CBC012 | 12 µAh, 3.8 V, charge 4.1 V, 4 %/yr | DS-72-02 (2.5 + 1.5 %/yr, 5-yr avg) |
| Cymbet CBC050 | 50 µAh, 3.8 V, charge 4.1 V, 4 %/yr | DS-72-01 (discontinued) |
| ML2032 | 65 mAh, 3 V, ≤2 %/yr | Maxell / Panasonic ML datasheets |

Simplifications, stated in the app: supercap leakage is the datasheet maximum at the voltage
it sits at (real parts settle lower); battery self-discharge is spread evenly; a plain-resistor
setup assumes a lossless rectifier. Eaton's KR datasheet gives no leakage figure, so Eaton
parts are not included.
