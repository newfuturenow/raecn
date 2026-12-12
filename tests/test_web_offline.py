"""The browser sandbox loads nothing from other servers (fonts are embedded)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_web_pages_make_no_external_requests():
    for name in ("page.html", "RAECN_Sandbox.html"):
        page = (ROOT / "web" / name).read_text(encoding="utf-8")
        assert "fonts.googleapis" not in page and "fonts.gstatic" not in page, name
        # no <link>/<script>/<img> pulling anything from the network
        assert not re.search(r'<(link|script|img)[^>]+(href|src)="https?://', page), name
        assert '@font-face{font-family:"IBM Plex Sans"' in page, name
