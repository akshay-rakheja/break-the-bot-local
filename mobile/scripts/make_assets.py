"""Generate the app's icon and splash sources from static/icons/icon.svg.

    uv run --with pillow python mobile/scripts/make_assets.py

Writes
  mobile/assets/icon-only.png, icon-foreground.png, icon-background.png   (1024x1024)
  mobile/assets/splash.png, splash-dark.png                               (2732x2732)
      -> the inputs `npx @capacitor/assets generate` turns into every iOS/Android size
  static/icons/shortcut-feed-96.png, shortcut-trap-96.png                 (PWA shortcuts)
  static/icons/splash/apple-splash-<w>x<h>.png                            (iOS PWA launch screens)
Rasterises the SVG with headless Chrome (no extra dependency); Pillow composes the rest.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
SVG = (ROOT / "static/icons/icon.svg").read_text()
ASSETS = ROOT / "mobile/assets"
ICONS = ROOT / "static/icons"
BG = (13, 11, 26)          # #0d0b1a, the theme/background colour
CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
# iPhone portrait launch screens worth shipping (device px): 15/16 Pro Max, 15/16 Pro, 14 Plus, 13/14, 11, SE.
APPLE_SPLASH = [(1320, 2868), (1290, 2796), (1206, 2622), (1179, 2556), (1284, 2778), (1170, 2532), (828, 1792), (750, 1334)]


def render(svg: str, size: int, out: Path, transparent: bool = False) -> Image.Image:
    chrome = CHROME if Path(CHROME).exists() else shutil.which("google-chrome") or shutil.which("chromium")
    if not chrome:
        sys.exit("Needs Google Chrome (set CHROME=/path/to/chrome)")
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "icon.html"
        page.write_text(f"<!doctype html><style>html,body{{margin:0;background:transparent}}svg{{display:block;width:{size}px;height:{size}px}}</style>{svg}")
        shot = Path(tmp) / "shot.png"
        subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
                        f"--window-size={size},{size}", "--default-background-color=00000000",
                        f"--screenshot={shot}", page.as_uri()], check=True, capture_output=True)
        img = Image.open(shot).convert("RGBA").crop((0, 0, size, size))
    if not transparent:
        flat = Image.new("RGBA", img.size, BG + (255,))
        img = Image.alpha_composite(flat, img)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return img


def no_background(svg: str) -> str:
    return re.sub(r'<rect width="512" height="512" fill="url\(#bg\)"/>', "", svg)


def centered(fg: Image.Image, size: tuple[int, int], scale: float, bg=BG) -> Image.Image:
    canvas = Image.new("RGBA", size, bg + (255,))
    side = int(min(size) * scale)
    icon = fg.resize((side, side), Image.LANCZOS)
    canvas.alpha_composite(icon, ((size[0] - side) // 2, (size[1] - side) // 2))
    return canvas


def badge(base: Image.Image, color: tuple, out: Path, size: int = 96) -> None:
    """Shortcut icon: the app icon with a coloured corner dot, so Feed and Trap read apart."""
    img = base.resize((size, size), Image.LANCZOS).copy()
    d = ImageDraw.Draw(img)
    r = size // 7
    d.ellipse((size - r * 2 + 4, size - r * 2 + 4, size - 4, size - 4), fill=color + (255,), outline=(26, 20, 48, 255), width=4)
    img.save(out)


def main() -> None:
    full = render(SVG, 1024, ASSETS / "icon-only.png")
    fg = render(no_background(SVG), 1024, ASSETS / "icon-foreground.png", transparent=True)
    render('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">' + re.search(r"<defs>.*?</defs>", SVG, re.S).group(0)
                + '<rect width="512" height="512" fill="url(#bg)"/></svg>', 1024, ASSETS / "icon-background.png")
    # Android adaptive icons crop the outer third: shrink the foreground into the safe zone.
    safe = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
    safe.alpha_composite(fg.resize((700, 700), Image.LANCZOS), (162, 162))
    safe.save(ASSETS / "icon-foreground.png")
    for name in ("splash.png", "splash-dark.png"):
        centered(full, (2732, 2732), 0.22).convert("RGB").save(ASSETS / name)
    badge(full, (255, 212, 59), ICONS / "shortcut-feed-96.png")
    badge(full, (255, 59, 92), ICONS / "shortcut-trap-96.png")
    (ICONS / "splash").mkdir(exist_ok=True)
    for w, h in APPLE_SPLASH:
        centered(full, (w, h), 0.3).convert("RGB").save(ICONS / "splash" / f"apple-splash-{w}x{h}.png", optimize=True)
    print("wrote", ASSETS, "and", ICONS)


if __name__ == "__main__":
    main()
