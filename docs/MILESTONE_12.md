# Milestone 12: seeing it

## Animation
First bending mode of a clamped-free beam, φ(ξ) = cosh βξ − cos βξ − σ(sinh βξ − sin βξ)
with βL = 1.8751 and σ = (cosh β + cos β)/(sinh β + sin β), normalised to 1 at the tip. Its
curvature (strain) is normalised to 1 at the clamp and falls to 0 at the tip. Swing and
strain come from the current result; phase uses the base-excitation lag atan(2ζr/(1−r²)).
Drawing only: a tip mass changes the shape slightly.

## Design map (`raecn/visual.py: design_map`, `designMap`)
The linear model (steady sine into a resistor, no drag or nonlinear spring) on a grid. Axes:
×1/3 to ×3 of the current value on a log scale, frequencies ±40 % on a linear scale, zero
values 0 to a fifth of the slider's maximum. Colour: one blue ramp across three decades
below the map's maximum (a separate ramp for dark mode).

## Charge timeline (`charge_timeline`, `chargeTimeline`)
Explicit energy balance in 12,000 steps from empty: steady harvest in, leakage out (supercap:
datasheet maximum current × voltage; battery: proportional to charge), device out while on.
Supercap: on at the regulator's turn-on voltage, off below turn-off (1.8 V both without a
regulator). Checked against the closed-form fill time.

## Several beams (`raecn/design.py: broadband_split`, `broadbandSplit`)
For N = 2..6 and 12 spreads from 0.2 to 2.4 times the drift width, the parts are spread evenly
and each is tuned (tip mass, or length) and matched on its own. The score is the minimum power
over 21 points across the drift band (ties broken by the average). Why the average does not
improve: for a linear resonator under constant acceleration, the integral of power over
frequency is proportional to the moving mass and independent of damping, so dividing the mass
only redistributes it across frequency.
