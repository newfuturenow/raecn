"""The Android app bundles the current page and cannot reach the network."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSET = ROOT / "android" / "app" / "src" / "main" / "assets" / "index.html"


def test_manifest_has_no_internet_permission():
    manifest = (ROOT / "android" / "app" / "src" / "main" / "AndroidManifest.xml").read_text()
    assert "android.permission.INTERNET" not in re.sub(r"<!--.*?-->", "", manifest, flags=re.S)
    java = next((ROOT / "android").rglob("MainActivity.java")).read_text()
    assert "setBlockNetworkLoads(true)" in java


def test_bundled_page_is_current_and_offline():
    page = ASSET.read_text(encoding="utf-8")
    assert "fonts.googleapis" not in page and "fonts.gstatic" not in page
    assert "fetch(" not in page and "XMLHttpRequest" not in page
    web = (ROOT / "web" / "RAECN_Sandbox.html").read_text(encoding="utf-8")
    stripped = re.sub(r'<link[^>]*fonts\.(googleapis|gstatic)\.com[^>]*>', "", web)
    assert page == stripped, "run tools/build_android_assets.py"
