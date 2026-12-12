"""Heat harvesting with a thermoelectric module (TEG), for comparison with vibration.

Thermal circuit: hot surface -> module (thermal resistance theta_teg) -> heat sink
(theta_sink) -> air. The temperature difference across the module is
    dT = (T_hot - T_air) * theta_teg / (theta_teg + theta_sink)
(no contact resistance; the Peltier and Joule heat a matched load adds is neglected, which
is small at the few-kelvin differences typical of harvesting). Open-circuit voltage
Voc = S * dT; best (matched) power Voc^2 / (4 R).

Module data are interpolated in mean module temperature between datasheet points, so the
model reproduces the datasheet rows. Below the lowest power row, S is held and R follows
the room-temperature resistance. Mirrored by web/physics.js (tegReport).
"""
from __future__ import annotations

from dataclasses import dataclass

TG12_4 = ("Marlow (Coherent) TG12-4 datasheet: cold side 50 °C, hot side 110/170/230 °C "
          "give Voc 3.28/6.50/9.45 V, optimum power 0.61/2.12/4.05 W, thermal resistance "
          "2.37/2.31/2.21 °C/W; AC resistance 2.76-3.41 Ω at 27 °C. R here is the effective "
          "resistance Voc²/(4·P), so the optimum powers are reproduced exactly.")


@dataclass(frozen=True)
class TegPart:
    t_mean_c: tuple          # mean module temperature points (°C)
    seebeck_v_k: tuple       # module Seebeck coefficient at those points (V/K)
    r_ohm: tuple             # effective internal resistance (ohm)
    theta_k_w: tuple         # module thermal resistance (K/W)
    max_hot_c: float
    size: str
    source: str


def _tg12_4() -> TegPart:
    voc, p, th = (3.28, 6.50, 9.45), (0.61, 2.12, 4.05), (2.37, 2.31, 2.21)
    dts, tm = (60.0, 120.0, 180.0), (80.0, 110.0, 140.0)
    s = tuple(v / d for v, d in zip(voc, dts, strict=True))
    r = tuple(v * v / (4 * w) for v, w in zip(voc, p, strict=True))
    return TegPart((27.0,) + tm, (s[0],) + s, (3.085,) + r, (th[0],) + th, 200.0,
                   "30 × 34 × 3.3 mm", TG12_4)


TEG_PARTS: dict[str, TegPart] = {"Marlow TG12-4 (30 × 34 mm)": _tg12_4()}


def _interp(x: float, xs: tuple, ys: tuple) -> float:
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    for i in range(len(xs) - 1):
        if x <= xs[i + 1]:
            u = (x - xs[i]) / (xs[i + 1] - xs[i])
            return ys[i] + u * (ys[i + 1] - ys[i])
    return ys[-1]


def teg_report(name: str, t_hot_c: float, t_air_c: float, theta_sink_k_w: float) -> dict:
    """Temperature difference, voltage and best power of a module on a hot surface."""
    p = TEG_PARTS[name]
    span = max(t_hot_c - t_air_c, 0.0)
    th = p.theta_k_w[0]
    for _ in range(20):                    # theta depends (weakly) on mean temperature
        dt = span * th / (th + max(theta_sink_k_w, 0.0))
        tm = t_hot_c - dt / 2
        th_new = _interp(tm, p.t_mean_c, p.theta_k_w)
        if abs(th_new - th) < 1e-12:
            break
        th = th_new
    s = _interp(tm, p.t_mean_c, p.seebeck_v_k)
    r = _interp(tm, p.t_mean_c, p.r_ohm)
    voc = s * dt
    pw = voc * voc / (4 * r)
    q = dt / th if th > 0 else 0.0
    return {"dt_k": dt, "t_mean_c": tm, "voc_v": voc, "r_ohm": r, "p_w": pw,
            "v_load_v": voc / 2, "heat_w": q, "efficiency": pw / q if q > 0 else 0.0,
            "theta_k_w": th, "too_hot": t_hot_c > p.max_hot_c,
            "needs_boost": voc / 2 < 1.0}
