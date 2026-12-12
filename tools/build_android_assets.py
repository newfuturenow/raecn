"""Copy the built sandbox page into the Android app, without the web-font links, so the app
makes no network requests (it falls back to the phone's own fonts)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
src = (ROOT / "web" / "RAECN_Sandbox.html").read_text(encoding="utf-8")
out = re.sub(r'<link[^>]*fonts\.(googleapis|gstatic)\.com[^>]*>', "", src)
assert "fonts.googleapis" not in out and "fonts.gstatic" not in out
dst = ROOT / "android" / "app" / "src" / "main" / "assets" / "index.html"
dst.write_text(out, encoding="utf-8")
print(f"wrote {dst} ({len(out):,} bytes)")
