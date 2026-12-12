"""Rebuilt RAECN instrument views (matplotlib).

Replaces the oscilloscope / FFT / Lissajous / Bode instrumentation that was
lost with the original backup. Each function draws onto a given Axes so the
same views can be reused in scripts, notebooks and (later) the dashboard.
"""
from __future__ import annotations

import numpy as np

from raecn.analysis.energy import EnergyLedger
from raecn.analysis.spectrum import BodeResult, Spectrum
from raecn.signals.bus import Signal

INSTRUMENT_STYLE = {
    "figure.facecolor": "#0e1117",
    "axes.facecolor": "#151a23",
    "axes.edgecolor": "#3a4252",
    "axes.labelcolor": "#d7dde8",
    "axes.titlecolor": "#ffffff",
    "xtick.color": "#9aa4b5",
    "ytick.color": "#9aa4b5",
    "grid.color": "#2a3140",
    "text.color": "#d7dde8",
    "legend.facecolor": "#151a23",
    "legend.edgecolor": "#3a4252",
    "axes.grid": True,
    "font.size": 9,
}
TRACE = ["#4cc9f0", "#f72585", "#ffd166", "#06d6a0", "#b8b8ff", "#ff9f1c"]


def _si(unit: str, values) -> tuple[str, float]:
    """Pick an engineering prefix so axis numbers stay readable."""
    peak = float(np.max(np.abs(values))) if np.size(values) else 0.0
    for prefix, scale in (("", 1.0), ("m", 1e-3), ("µ", 1e-6), ("n", 1e-9), ("p", 1e-12)):
        if peak >= scale or prefix == "p":
            return prefix + unit, scale
    return unit, 1.0


def scope(ax, *signals: Signal, last_s: float | None = None):
    """Oscilloscope view. Like a real scope, each channel gets its own vertical
    scale: channel 1 on the left axis, channel 2+ on a right-hand axis."""
    lines = []
    target = ax
    for i, s in enumerate(signals):
        if i == 1:
            target = ax.twinx()
        sig = s.window(s.t[-1] - last_s, s.t[-1]) if last_s else s
        unit, scale = _si(s.unit, sig.values)
        color = TRACE[i % len(TRACE)]
        lines += target.plot(sig.t * 1e3, sig.values / scale, color=color, lw=1.0,
                             label=f"{s.name} [{unit}]")
        if i <= 1:
            target.set_ylabel(f"{s.name} [{unit}]", color=color)
            target.tick_params(axis="y", colors=color)
        if i == 1:
            target.grid(False)
    ax.set_xlabel("time [ms]")
    ax.set_title("Oscilloscope")
    ax.legend(lines, [ln.get_label() for ln in lines], loc="upper right", fontsize=7)


def spectrum_plot(ax, spec: Spectrum, label: str = "", f_max_hz: float | None = None):
    unit, scale = _si(spec.unit, spec.amplitude)
    ax.semilogy(spec.frequency_hz, np.maximum(spec.amplitude / scale, 1e-12),
                color=TRACE[0], lw=1.0)
    ax.axvline(spec.dominant_frequency_hz, color=TRACE[2], lw=0.8, ls="--")
    ax.set_xlim(0, f_max_hz or spec.frequency_hz[-1])
    ax.set_xlabel("frequency [Hz]")
    ax.set_ylabel(f"amplitude [{unit}]")
    ax.set_title(f"FFT {label} — peak {spec.dominant_frequency_hz:.1f} Hz "
                 f"(Δf {spec.resolution_hz:.2f} Hz, {spec.window})")


def bode_plot(ax_mag, ax_phase, analytic: BodeResult, simulated: BodeResult | None = None):
    ax_mag.semilogx(analytic.frequency_hz, analytic.magnitude_db, color=TRACE[0],
                    lw=1.4, label="analytic")
    ax_phase.semilogx(analytic.frequency_hz, analytic.phase_deg, color=TRACE[0], lw=1.4)
    if simulated is not None:
        ax_mag.semilogx(simulated.frequency_hz, simulated.magnitude_db, "o",
                        color=TRACE[1], ms=4, label="simulated (stepped sine)")
        ph = np.degrees(np.angle(simulated.response))
        # align wrapped simulated phase with the analytic branch
        ref = np.interp(simulated.frequency_hz, analytic.frequency_hz, analytic.phase_deg)
        ph = ph + 360.0 * np.round((ref - ph) / 360.0)
        ax_phase.semilogx(simulated.frequency_hz, ph, "o", color=TRACE[1], ms=4)
    ax_mag.set_ylabel(f"|H| [dB re 1 {analytic.unit}]")
    ax_mag.set_title("Bode")
    ax_mag.legend(fontsize=7)
    ax_phase.set_ylabel("phase [deg]")
    ax_phase.set_xlabel("frequency [Hz]")


def lissajous(ax, x: Signal, y: Signal, last_s: float | None = None):
    xs = x.window(x.t[-1] - last_s, x.t[-1]) if last_s else x
    ys = y.window(y.t[-1] - last_s, y.t[-1]) if last_s else y
    ux, sx = _si(x.unit, xs.values)
    uy, sy = _si(y.unit, ys.values)
    ax.plot(xs.values / sx, ys.values / sy, color=TRACE[3], lw=0.9)
    ax.set_xlabel(f"{x.name} [{ux}]")
    ax.set_ylabel(f"{y.name} [{uy}]")
    ax.set_title("Lissajous")


def energy_plot(ax, ledger: EnergyLedger):
    t = ledger.t * 1e3
    series = [("input work", ledger.input_work_j), ("stored", ledger.stored_j),
              ("dissipated", ledger.dissipated_j), ("delivered", ledger.delivered_j)]
    if ledger.input_breakdown or ledger.loss_breakdown:
        series = ([(f"in: {k}", v) for k, v in ledger.input_breakdown.items()
                   if np.any(v != 0)]
                  + [("stored", ledger.stored_j), ("delivered (out)", ledger.delivered_j)]
                  + [(f"loss: {k}", v) for k, v in ledger.loss_breakdown.items()])
    unit, scale = _si("J", np.concatenate([s for _, s in series]))
    for i, (name, s) in enumerate(series):
        ax.plot(t, s / scale, color=TRACE[i % len(TRACE)], lw=1.2, label=name)
    ax.set_xlabel("time [ms]")
    ax.set_ylabel(f"energy [{unit}]")
    ax.set_title(f"Energy ledger — balance error {ledger.relative_residual:.1e}")
    ax.legend(fontsize=7, loc="upper left")
