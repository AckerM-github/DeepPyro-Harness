"""Render the brand mark to PNG and a multi-size Windows .ico.

Uses headless Edge to rasterise the SVG (no cairo/libsvg dependency), then PIL
for the icon ladder.  Run with the repo venv:

    .venv\\Scripts\\python.exe packaging\\render_icon.py
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
SVG = REPO_ROOT / "src" / "deeppyro" / "web" / "ui" / "assets" / "cyborg-mark.svg"
ICO_DIR = REPO_ROOT / "src" / "deeppyro" / "desktop" / "assets"
ICO = ICO_DIR / "dpyro.ico"
PNG = ICO_DIR / "dpyro.png"
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)

EDGE_CANDIDATES = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)


def _edge() -> str:
    for candidate in EDGE_CANDIDATES:
        if Path(candidate).is_file():
            return candidate
    raise SystemExit("Microsoft Edge not found; cannot rasterise the SVG")


def render_png(size: int = 512) -> Image.Image:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "mark.png"
        profile = Path(tmp) / "profile"
        html = Path(tmp) / "mark.html"
        html.write_text(
            "<!doctype html><html><head><meta charset='utf-8'><style>"
            "html,body{margin:0;background:transparent;}"
            f"svg{{display:block;width:{size}px;height:{size}px;}}"
            "</style></head><body>"
            + SVG.read_text(encoding="utf-8").replace("<svg ", f"<svg width='{size}' height='{size}' ", 1)
            + "</body></html>",
            encoding="utf-8",
        )
        subprocess.run(
            [
                _edge(),
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                "--force-device-scale-factor=1",
                "--default-background-color=00000000",
                f"--user-data-dir={profile}",
                f"--window-size={size},{size}",
                f"--screenshot={out}",
                html.as_uri(),
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )
        return Image.open(out).convert("RGBA")


def main() -> int:
    ICO_DIR.mkdir(parents=True, exist_ok=True)
    master = render_png(512)
    master.save(PNG)
    frames = [master.resize((s, s), Image.LANCZOS) for s in ICO_SIZES]
    frames[-1].save(
        ICO,
        format="ICO",
        sizes=[(s, s) for s in ICO_SIZES],
        append_images=frames[:-1],
    )
    static_brand = REPO_ROOT / "src" / "deeppyro" / "web" / "ui" / "static" / "brand" / "cyborg-mark.svg"
    if static_brand.parent.is_dir():
        shutil.copyfile(SVG, static_brand)
    print(f"png  {PNG} ({PNG.stat().st_size} bytes)")
    print(f"ico  {ICO} ({ICO.stat().st_size} bytes)")
    print(f"svg  {SVG} -> {static_brand}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
