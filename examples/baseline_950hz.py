"""Milestone-1 baseline: a 950 Hz tuned resonator on a vibrating host.

Uses the crypto-mining-farm frequency (950 Hz) from prior project notes with
0.5 m/s^2 base acceleration (the dashboard's default). The 10 g mass and Q=50
are ILLUSTRATIVE choices, not measured device data. Temperature (75 C) is not
modelled yet -- thermal effects arrive in a later milestone.

Run:   python examples/baseline_950hz.py [output.png]
"""
from __future__ import annotations

import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from raecn.analysis import amplitude_spectrum, bode_analytic, bode_simulated  # noqa: E402
from raecn.models.mechanical import MassSpringDamper  # noqa: E402
from raecn.pipeline import run_mass_spring_damper  # noqa: E402
from raecn.signals import sources  # noqa: E402
from raecn.viz import instruments as ins  # noqa: E402


def main(out_path: str = "raecn_baseline_950hz.png") -> dict:
    model = MassSpringDamper.from_frequency(mass_kg=0.010, natural_frequency_hz=950.0,
                                            quality_factor=50.0)
    f = model.natural_frequency_hz
    tau = 2.0 * model.mass_kg / model.damping_n_s_m
    a0 = 0.5  # base acceleration amplitude [m/s^2]

    res = run_mass_spring_damper(model, duration_s=12 * tau, sample_rate_hz=100 * f,
                                 base_accel_m_s2=sources.sine(a0, f))
    res.energy.check(tolerance=1e-4)

    t_end = res.energy.t[-1]
    steady_from = t_end - 60 / f
    z = res.bus["mass.displacement"].window(steady_from, t_end)
    spec = amplitude_spectrum(z, window="flattop")

    f_dense = np.linspace(600, 1300, 1400)
    bode_a = bode_analytic(model, f_dense, input="base_acceleration")
    bode_s = bode_simulated(model, np.linspace(700, 1200, 11), input="base_acceleration")

    summary = res.energy.summary(steady_state_from_s=steady_from)
    summary.update({
        "natural_frequency_Hz": f,
        "quality_factor": model.quality_factor,
        "steady_relative_amplitude_m": float(np.max(np.abs(z.values))),
        "fft_peak_Hz": spec.dominant_frequency_hz,
        "bode_max_rel_error": float(np.max(np.abs(
            bode_s.magnitude / np.abs(bode_analytic(model, bode_s.frequency_hz,
                                                    input="base_acceleration").response) - 1))),
    })

    with plt.rc_context(ins.INSTRUMENT_STYLE):
        fig = plt.figure(figsize=(12, 9))
        gs = fig.add_gridspec(3, 2, hspace=0.55, wspace=0.28)
        ins.scope(fig.add_subplot(gs[0, 0]), res.bus["base.acceleration"],
                  res.bus["mass.displacement"], last_s=5 / f)
        ins.energy_plot(fig.add_subplot(gs[0, 1]), res.energy)
        ins.spectrum_plot(fig.add_subplot(gs[1, 0]), spec, "relative displacement",
                          f_max_hz=4000)
        ins.lissajous(fig.add_subplot(gs[1, 1]), res.bus["base.acceleration"],
                      res.bus["mass.displacement"], last_s=5 / f)
        ins.bode_plot(fig.add_subplot(gs[2, 0]), fig.add_subplot(gs[2, 1]), bode_a, bode_s)
        fig.suptitle(
            f"RAECN baseline — 10 g resonator, f_n {f:.0f} Hz, Q {model.quality_factor:.0f}, "
            f"base {a0} m/s²  |  power available for conversion "
            f"{summary['avg_dissipated_power_W'] * 1e6:.1f} µW",
            color="white", fontsize=11)
        fig.savefig(out_path, dpi=130)
        plt.close(fig)

    return summary


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "raecn_baseline_950hz.png"
    for key, value in main(out).items():
        print(f"{key:>30}: {value:.6g}")
    print(f"figure written to {out}")
