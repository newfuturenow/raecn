"""Material library with sources and a confidence label for every entry.

confidence:
  "validated"   - reproduces a published experiment inside RAECN's tests
  "datasheet"   - manufacturer datasheet values, not independently validated here
  "approximate" - homogenised / literature values that disagree between sources;
                  check against your supplier's datasheet before relying on results
  "handbook"    - typical engineering handbook value

Permittivity is stored as the plane-stress value used by beam models,
eps33_bar = eps33_T - d31^2 / s11_E  (= eps33_T - d31^2 * Y), relative to eps0.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

EPS0 = 8.8541878128e-12  # F/m


@dataclass(frozen=True)
class TemperatureData:
    """Reported temperature dependence, as ratios to the 25 C value.

    Linear interpolation inside [temps_c[0], temps_c[-1]]; outside, the edge value is
    held and `in_range` reports False so callers can warn. eps_t is the free (constant
    stress) permittivity; the plane-stress value is re-derived from d31 and Y."""
    temps_c: tuple[float, ...]
    d31: tuple[float, ...]
    eps_t: tuple[float, ...]
    youngs: tuple[float, ...]
    source: str
    confidence: str

    @property
    def range_c(self) -> tuple[float, float]:
        return self.temps_c[0], self.temps_c[-1]

    def in_range(self, t_c: float) -> bool:
        lo, hi = self.range_c
        return lo <= t_c <= hi

    def factors(self, t_c: float) -> tuple[float, float, float]:
        f = [float(np.interp(t_c, self.temps_c, col)) for col in (self.d31, self.eps_t,
                                                                   self.youngs)]
        return f[0], f[1], f[2]


def _normalise(temps, cols, at=25.0):
    return tuple(tuple(float(v) / float(np.interp(at, temps, c)) for v in c) for c in cols)


# PZT-5A: Han et al., Sensors 26 (2026) 5947, doi:10.3390/s26185947, Table 1 (built from
# Hooker, NASA/CR-1998-208708 and Sabat et al., J. Appl. Phys. 101 (2007) 064111).
_5A_T = (0, 20, 40, 60, 80, 100, 120, 140, 160, 180, 200)
_5A_EPS = (1624.3, 1723.7, 1832.6, 1951.2, 2079.3, 2217.0, 2364.3, 2521.2, 2687.7,
           2863.8, 3049.5)
_5A_D31 = (-147.9, -169.9, -189.5, -206.7, -221.6, -234.0, -244.1, -251.8, -257.1,
           -260.1, -260.7)
_5A_S11 = (15.4023, 15.4833, 15.5414, 15.5766, 15.5887, 15.5780, 15.5442, 15.4875,
           15.4079, 15.3053, 15.1798)
_5A_D, _5A_E, _5A_S = _normalise(_5A_T, (_5A_D31, _5A_EPS, _5A_S11))
PZT5A_TEMPERATURE = TemperatureData(
    tuple(float(t) for t in _5A_T), _5A_D, _5A_E, tuple(1.0 / v for v in _5A_S),
    "Han et al., Sensors 26 (2026) 5947, Table 1: PZT-5A d31, eps33_T, s11_E at 0-200 C, "
    "built from Hooker (NASA/CR-1998-208708) and Sabat et al. (J. Appl. Phys. 2007). "
    "Applied as ratios to the 25 C value.", "reported")

# PZT-5H: fits by Wang, Fotinich & Carman, J. Appl. Phys. 83 (1998) 5342, as given in
# Kumar & Ray / CMC 10 (2009) 139, Eqs. 18-19. d31 fit valid -120..80 C (high field),
# eps33 fit valid -100..150 C (low field). No modulus data -> held constant.
def _wang_d31(t):
    return -366.1869 - 1.3979 * t


def _wang_eps(t):
    return (3227.49 + 18.11 * t - 0.1086035 * t**2 - 0.78142667e-3 * t**3
            + 0.1241328e-4 * t**4)


_5H_T = tuple(sorted({float(t) for t in range(-100, 81, 10)} | {25.0}))
_5H_D, _5H_E = _normalise(_5H_T, ([_wang_d31(t) for t in _5H_T],
                                  [_wang_eps(t) for t in _5H_T]))
PZT5H_TEMPERATURE = TemperatureData(
    _5H_T, _5H_D, _5H_E, tuple(1.0 for _ in _5H_T),
    "Wang, Fotinich & Carman, J. Appl. Phys. 83 (1998) 5342 (fits reproduced in CMC 10 "
    "(2009) 139, Eqs. 18-19): d31 measured at high field, eps33 at low field. Applied as "
    "ratios to the 25 C value; modulus held constant (no data). Cross-checks: Hooker's "
    "~50% drop in d31 at -150 C; a measured -28% permittivity from 25 to -40 C "
    "(fit: -33%).", "reported")

# MFC P2: the standard MFC uses PZT-5A-type fibres (NASA/TM single-crystal MFC study uses
# a PZT-5A baseline). Fibre data borrowed; epoxy matrix not included. Datasheet range
# -35..85 C (standard version), so only 0..85 C is covered by data.
_M_IDX = [i for i, t in enumerate(_5A_T) if t <= 80]
MFC_TEMPERATURE = TemperatureData(
    tuple(float(_5A_T[i]) for i in _M_IDX) + (85.0,),
    tuple(_5A_D[i] for i in _M_IDX) + (float(np.interp(85, _5A_T, _5A_D)),),
    tuple(_5A_E[i] for i in _M_IDX) + (float(np.interp(85, _5A_T, _5A_E)),),
    tuple(1.0 / _5A_S[i] for i in _M_IDX) + (1.0 / float(np.interp(85, _5A_T, _5A_S)),),
    "PZT-5A fibre data (Han et al. 2026, Table 1) applied to the MFC; the epoxy matrix "
    "is not modelled, so treat as approximate.", "approximate")

PVDF_TEMPERATURE_NOTE = (
    "PVDF's sensitivity rises with temperature, but reports disagree: ~0.5 %/°C for "
    "typical sensors versus ~2-3 %/°C measured on an aluminium substrate at 0-45 °C "
    "(Faust & Lakes, Ferroelectrics 481 (2015) 1). Its stiffness also falls. RAECN has no "
    "trustworthy curve, so PVDF is simulated at room-temperature values. Enter your own "
    "coefficients if you have film data.")


@dataclass(frozen=True)
class PiezoMaterial:
    name: str
    youngs_modulus_pa: float
    density_kg_m3: float
    d31_c_per_n: float
    eps33_bar_rel: float
    confidence: str
    source: str
    max_temp_c: float | None = None     # datasheet max operating temp, or Curie temp
    max_temp_kind: str = ""             # "operating" or "Curie"
    strain_caution_ue: float | None = None   # peak tensile strain where trouble is reported
    strain_note: str = ""                    # what that number means and where it comes from
    min_temp_c: float | None = None          # lowest rated operating temperature
    temperature: TemperatureData | None = None

    @property
    def eps33_t_rel(self) -> float:
        """Free (constant-stress) relative permittivity implied by eps33_bar."""
        return self.eps33_bar_rel + self.d31_c_per_n**2 * self.youngs_modulus_pa / EPS0

    def at_temperature(self, t_c: float) -> PiezoMaterial:
        """Properties at t_c from the reported data (edge values held outside it)."""
        if self.temperature is None or t_c == 25.0:
            return self
        fd, fe, fy = self.temperature.factors(t_c)
        d31, youngs = self.d31_c_per_n * fd, self.youngs_modulus_pa * fy
        return replace(self, d31_c_per_n=d31, youngs_modulus_pa=youngs,
                       eps33_bar_rel=_plane_stress_rel(self.eps33_t_rel * fe, d31, youngs))

    @property
    def e31_c_per_m2(self) -> float:
        """Piezoelectric stress constant e31 = d31 * Y  [C/m^2]."""
        return self.d31_c_per_n * self.youngs_modulus_pa

    @property
    def permittivity_f_m(self) -> float:
        return self.eps33_bar_rel * EPS0


def _plane_stress_rel(eps_t_rel: float, d31: float, youngs: float) -> float:
    return (eps_t_rel * EPS0 - d31**2 * youngs) / EPS0


@dataclass(frozen=True)
class StructuralMaterial:
    name: str
    youngs_modulus_pa: float
    density_kg_m3: float
    source: str
    tc_youngs_per_c: float = 0.0            # (1/E) dE/dT, 1/°C, linear about 25 °C
    tc_source: str = ""

    def at_temperature(self, t_c: float) -> StructuralMaterial:
        if not self.tc_youngs_per_c or t_c == 25.0:
            return self
        return replace(self, youngs_modulus_pa=self.youngs_modulus_pa
                       * (1.0 + self.tc_youngs_per_c * (t_c - 25.0)))


PZT_STRAIN_NOTE = (
    'Fatigue tests on PZT bimorph beams saw resonance drift, capacitance loss and micro-'
    'cracks in the tensile layer at 620-730 microstrain peak tensile strain (Pillatsch et'
    ' al., Smart Mater. Struct. 2017, doi:10.1088/1361-665X/aa5a5d; other PZT grades). '
    'Observed degradation, not a guaranteed limit.'
)
MFC_STRAIN_NOTE = (
    'Reliability tests on MFC harvesters propose ~600 microstrain as the reliable upper '
    'limit; cracks initiate above ~1000 microstrain (as summarised in arXiv:2209.00252).'
)

PIEZO_MATERIALS: dict[str, PiezoMaterial] = {
    "PZT-5A": PiezoMaterial(
        "PZT-5A", 66e9, 7800.0, -190e-12, 1500.0, "validated",
        "Erturk & Inman, Smart Mater. Struct. 18 (2009) 025009, Table 1 "
        "(Piezo Systems T226-A4-503X). Cross-check: implied free permittivity 1769 vs "
        "PSI-5A4E datasheet KT3 1800; Curie 350 C (PSI-5A4E)",
        max_temp_c=350.0, max_temp_kind="Curie",
        strain_caution_ue=620.0, strain_note=PZT_STRAIN_NOTE, temperature=PZT5A_TEMPERATURE),
    "PZT-5H": PiezoMaterial(
        "PZT-5H", 62e9, 7800.0, -320e-12, _plane_stress_rel(3800.0, -320e-12, 62e9),
        "datasheet",
        "Piezo Systems PSI-5H4E datasheet (KT3 3800, d31 -320 pm/V, YE1 62 GPa, "
        "Curie 250 C); density as PZT-5A; eps33_bar derived from KT3",
        max_temp_c=250.0, max_temp_kind="Curie",
        strain_caution_ue=620.0, strain_note=PZT_STRAIN_NOTE, temperature=PZT5H_TEMPERATURE),
    "PZT-5H (E&I bimorph)": PiezoMaterial(
        "PZT-5H (E&I bimorph)", 60.6e9, 7500.0, -16.6 / 60.6e9, 2886.0, "validated",
        "Erturk & Inman, Piezoelectric Energy Harvesting (Wiley 2011), PZT-5H bimorph "
        "without tip mass: Y 60.6 GPa, density 7500, e31_bar -16.6 C/m^2, eps33_bar_S "
        "25.55 nF/m (2886 eps0); parameters as tabulated in AIP Advances 9 (2019) 095067",
        max_temp_c=250.0, max_temp_kind="Curie",
        strain_caution_ue=620.0, strain_note=PZT_STRAIN_NOTE, temperature=PZT5H_TEMPERATURE),
    "PZT-5H (Mide PPA)": PiezoMaterial(
        "PZT-5H (Mide PPA)", 62e9, 7800.0, -320e-12,
        0.48 * _plane_stress_rel(3800.0, -320e-12, 62e9), "approximate",
        "PZT-5H as in Mide/Piezo.com PPA harvesters: datasheet PZT-5H values, with permittivity "
        "scaled x0.48 so the capacitance matches the PPA-1011 (100 nF) and PPA-2011 (190 nF) "
        "datasheets", max_temp_c=250.0, max_temp_kind="Curie",
        strain_caution_ue=620.0, strain_note=PZT_STRAIN_NOTE, temperature=PZT5H_TEMPERATURE),
    "PVDF film": PiezoMaterial(
        "PVDF film", 3e9, 1780.0, 23e-12, _plane_stress_rel(12.0, 23e-12, 3e9), "datasheet",
        "Measurement Specialties / TE DT-series datasheet (d31 23 pC/N, Y 2-4 GPa -> 3 GPa, "
        "380 pF/cm^2 at 28 um -> eps_r ~12); density and 100 C max from Micromachines "
        "15 (2024) 274, Table 2. Rated -40 to 80...100 C (MSI Piezo Film Technical Manual)",
        max_temp_c=80.0, max_temp_kind="operating", min_temp_c=-40.0),
    "MFC P2 (approx.)": PiezoMaterial(
        "MFC P2 (approx.)", 30.3e9, 5440.0, -210e-12, 1700.0, "approximate",
        "Homogenised MFC P2 values: E1 30.3 GPa, d31 -210 pC/N, density 5440 from "
        "Heliyon 10 (2024) e34776 Table 3; eps_r 1700 from Sensors 25 (2025) 3071. "
        "Sources disagree - verify with the Smart Material datasheet. Rated -35 to 85 C "
        "(standard version; HT version to 130 C), Smart Material MFC P2 product page.",
        max_temp_c=85.0, max_temp_kind="operating", min_temp_c=-35.0,
        strain_caution_ue=600.0, strain_note=MFC_STRAIN_NOTE, temperature=MFC_TEMPERATURE),
}

SUBSTRATES: dict[str, StructuralMaterial] = {
    "Brass": StructuralMaterial(
        "Brass", 105e9, 9000.0, "Erturk & Inman 2009, Table 1", -4.8e-4,
        "Polycrystalline copper, Ledbetter & Naimon, J. Phys. Chem. Ref. Data 3 (1974) 897, "
        "Table 12; brass differs little from copper (Keulegan & Houseman, BS J. Res. 10 "
        "(1933) 289)"),
    "Aluminium": StructuralMaterial(
        "Aluminium", 70e9, 2700.0, "typical handbook value (NIST 6061-T6: 70.4 GPa at 20 C)",
        -5.3e-4, "Slope at 293 K of the NIST cryogenic fit for 6061-T6 (data to 295 K; "
        "extrapolated above)"),
    "FR4": StructuralMaterial(
        "FR4", 24e9, 1850.0, "Glass-epoxy circuit board, lengthwise: 24 GPa, 1.85 g/cm3 (FR-4 "
        "typical values; Isola FR402 datasheet 3500 ksi = 24.1 GPa)"),
    "Steel": StructuralMaterial(
        "Steel", 200e9, 7850.0, "typical handbook value", -2.3e-4,
        "Middle of -1.9 to -2.7e-4 /C for steels, Keulegan & Houseman, BS J. Res. 10 (1933) "
        "289"),
}


# Magnet-and-coil temperature data.
COPPER_ALPHA_20C = 0.00393     # 1/C at 20 C; IACS annealed copper, valid -100..200 C (NBS)
NDFEB_ALPHA_BR = -0.0012       # 1/C reversible, 20..100 C; standard N grades (Arnold, Goudsmit)
NDFEB_N_MAX_C = 80.0           # maximum operating temperature of standard N grades
EM_TEMPERATURE_SOURCE = (
    "Coil: copper resistance rises 0.393 %/°C from 20 °C (International Annealed Copper "
    "Standard; NBS Handbook 100). Magnet: standard N-grade NdFeB loses 0.12 %/°C of its "
    "remanence (reversible, 20-100 °C; Arnold Magnetics and Goudsmit datasheets), so Bl "
    "falls by the same fraction. Rated to 80 °C.")


def em_temperature_factors(t_c: float) -> tuple[float, float]:
    """(Bl factor, coil resistance factor) relative to 25 C."""
    f_bl = 1.0 + NDFEB_ALPHA_BR * (t_c - 25.0)
    f_r = (1.0 + COPPER_ALPHA_20C * (t_c - 20.0)) / (1.0 + COPPER_ALPHA_20C * 5.0)
    return f_bl, f_r
