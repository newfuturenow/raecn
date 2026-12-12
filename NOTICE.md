# Notices

## Licence
RAECN is released under the MIT licence (see `LICENSE`), copyright Justin Coup (New Future
Now Studios). It covers the code, the documentation and the Android project.

## Names
"RAECN" and "New Future Now Studios" are names of Justin Coup's project and studio. The MIT
licence covers the code, not the names: forks are welcome, but please give them their own name
and don't present them as official RAECN or New Future Now Studios releases.

## Not engineering advice
RAECN gives model predictions, not measurements. Check any design by test before relying on
it, and never connect hardware through the experimental `raecn/hil` bridge without verifying
its protocol.

## Third-party software (not included here; installed separately)
| Package | Licence |
|---|---|
| NumPy, SciPy, pandas, h5py, Altair | BSD |
| Matplotlib | Matplotlib licence (PSF-based) |
| Streamlit | Apache 2.0 |
| pyserial, Numba (optional) | BSD |
| PyVISA (optional) | MIT |
| pytest, Ruff (development) | MIT |

The browser version loads the IBM Plex Sans fonts from Google Fonts (SIL Open Font Licence);
the Android version does not load them and uses the phone's fonts.

## Data and trademarks
Material properties, experimental results and part specifications are facts taken from the
published papers and manufacturers' datasheets named beside each value in the code and in
`docs/VALIDATION.md`. Product names (Mide, PPA-1011, LTC3588, LTC3108, bq25570, Abracon,
EnerChip, ML2032, TG12-4 and others) are trademarks of their owners and are used only to
identify the parts. RAECN is not affiliated with or endorsed by any of these companies, by the
authors of the papers, or by any university.
