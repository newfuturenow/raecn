"""Inline web/physics.js into web/page.html -> web/RAECN_Sandbox.html (one self-contained file).

Run: python tools/build_web.py
"""
from pathlib import Path

root = Path(__file__).resolve().parent.parent / "web"
page = (root / "page.html").read_text(encoding="utf-8")
js = (root / "physics.js").read_text(encoding="utf-8")
if "/*__PHYSICS__*/" not in page:
    raise SystemExit("placeholder /*__PHYSICS__*/ missing from page.html")
(root / "RAECN_Sandbox.html").write_text(page.replace("/*__PHYSICS__*/", js), encoding="utf-8")
print("wrote", root / "RAECN_Sandbox.html")
