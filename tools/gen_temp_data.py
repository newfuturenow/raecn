"""Regenerate web/physics.js TEMP_DATA from raecn/materials.py (keeps the twin in sync)."""
import json
import re
from dataclasses import asdict
from pathlib import Path

from raecn.library import HARVESTER_PARTS, POWER_CHIPS, STORAGE_PARTS, VIBRATION_SOURCES
from raecn.materials import PIEZO_MATERIALS
from raecn.thermal import TEG_PARTS

JS = Path(__file__).resolve().parent.parent / "web" / "physics.js"


def table(t):
    return {"T": list(t.temps_c), "d": [round(x, 12) for x in t.d31],
            "e": [round(x, 12) for x in t.eps_t], "y": [round(x, 12) for x in t.youngs],
            "conf": t.confidence}


if __name__ == "__main__":
    data = {k: table(m.temperature) for k, m in PIEZO_MATERIALS.items() if m.temperature}
    line = "  const TEMP_DATA = " + json.dumps(data, separators=(",", ":")) + ";\n"
    src, n = re.subn(r"  const TEMP_DATA = .*?;\n", lambda _: line, JS.read_text(), count=1)
    assert n == 1, "TEMP_DATA line not found"
    lib = {"vibration": {k: {"a": v.accel_m_s2, "f": v.freq_hz, "src": v.source, "note": v.note}
                         for k, v in VIBRATION_SOURCES.items()},
           "chips": {k: {"on": c.on_v, "off": c.off_v, "iq": c.quiescent_ua, "eta": c.efficiency,
                         "vd": c.diode_drop_v, "src": c.source, "note": c.note,
                         "price": c.price_usd_1k}
                     for k, c in POWER_CHIPS.items()},
           "parts": {k: {"layout": h.layout, "L": h.length_mm, "b": h.width_mm, "hp": h.piezo_mm,
                         "hs": h.substrate_mm, "tip": h.tip_mass_g, "zeta": h.damping_ratio,
                         "drag": h.air_drag, "f": h.tuned_hz, "R": h.load_ohm,
                         "src": h.source, "note": h.note}
                     for k, h in HARVESTER_PARTS.items()},
           "storage": {k: {f: (None if v != v else v) for f, v in asdict(p).items()}
                       for k, p in STORAGE_PARTS.items()},
           "teg": {k: asdict(p) for k, p in TEG_PARTS.items()}}
    line = "  const LIBRARY = " + json.dumps(lib, ensure_ascii=False, separators=(",", ":")) + ";\n"
    if "  const LIBRARY = " in src:
        src = re.sub(r"  const LIBRARY = .*?;\n", lambda _: line, src, count=1)
    else:
        src = src.replace("  const TEMP_DATA = ", line + "  const TEMP_DATA = ", 1)
    JS.write_text(src)
    print("updated", JS)
