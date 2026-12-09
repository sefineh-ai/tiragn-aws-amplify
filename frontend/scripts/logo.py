"""Generate the Tiragn logo files (FR-WEB-08) from one definition.

The mark is a 24-hour dial in Ethiopian time: the teal arc is the day shift (08:00-20:00, Ethiopia),
the orange arc the night shift (20:00-08:00, United States), and the hands show 2 a.m., the hour
Tiragn is built for. Wordmarks are converted to outlines, so the SVGs need no fonts.

Run from frontend/:  python3 scripts/logo.py   (needs fontTools and brotli; npm install first)
Writes public/favicon.svg, public/logo-mark(-dark).svg, public/icon-*.png, public/apple-touch-icon.png
(PNGs via ImageMagick) and ../logo/*.svg and *.png (the logo folder at the repo root).
"""

import math
import pathlib
import subprocess

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"
BRAND = ROOT.parent / "logo"
FONTS = ROOT / "node_modules"

TEAL = "#025672"  # brand (FR-WEB-05)
ORANGE = "#f47230"  # night shift, same as the charts' United States series
INK = "#0d2630"
LIGHT_TEAL = "#7cc7dd"  # day arc on dark backgrounds
WHITE = "#ffffff"


def _pt(r: float, hour: float, c: float = 32) -> tuple[float, float]:
    a = math.radians(hour / 24 * 360)  # 24-hour dial, 00:00 at the top, clockwise
    return c + r * math.sin(a), c - r * math.cos(a)


def _arc(r: float, h0: float, h1: float) -> str:
    (x0, y0), (x1, y1) = _pt(r, h0), _pt(r, h1)
    large = 1 if (h1 - h0) % 24 > 12 else 0
    return f"M{x0:.2f} {y0:.2f}A{r} {r} 0 {large} 1 {x1:.2f} {y1:.2f}"


def mark(day: str, night: str, hands: str, tile: str | None = None) -> str:
    """The dial on a 64x64 grid. With `tile`, it sits on a rounded square (app icon, favicon)."""
    r, w, gap = (20, 6, 0.3) if tile else (26, 7, 0.2)
    hour_len, min_len, tick = (10, 14, (13.5, 15.5)) if tile else (13, 18, (17.5, 20))
    parts = []
    if tile:
        parts.append(f'<rect width="64" height="64" rx="15" fill="{tile}"/>')
    parts.append(f'<path d="{_arc(r, 8 + gap, 20 - gap)}" stroke="{day}" stroke-width="{w}" fill="none"/>')
    parts.append(f'<path d="{_arc(r, 20 + gap, 32 - gap)}" stroke="{night}" stroke-width="{w}" fill="none"/>')
    if not tile:
        for h in (0, 6, 12, 18):
            (x0, y0), (x1, y1) = _pt(tick[0], h), _pt(tick[1], h)
            parts.append(f'<line x1="{x0:.2f}" y1="{y0:.2f}" x2="{x1:.2f}" y2="{y1:.2f}" stroke="{hands}" stroke-width="2.2" stroke-linecap="round" opacity=".55"/>')
    hx, hy = _pt(hour_len, 2)
    mx, my = _pt(min_len, 0)
    parts.append(f'<line x1="32" y1="32" x2="{mx:.2f}" y2="{my:.2f}" stroke="{hands}" stroke-width="3.2" stroke-linecap="round"/>')
    parts.append(f'<line x1="32" y1="32" x2="{hx:.2f}" y2="{hy:.2f}" stroke="{hands}" stroke-width="4.6" stroke-linecap="round"/>')
    parts.append(f'<circle cx="32" cy="32" r="3.6" fill="{hands}"/>')
    return "".join(parts)


def svg(body: str, w: float, h: float, title: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:g} {h:g}" role="img" aria-label="{title}">'
        f"<title>{title}</title>{body}</svg>\n"
    )


def text_path(font: TTFont, text: str, size: float, x: float, baseline: float, tracking: float = 0) -> tuple[str, float]:
    """Outline `text` (no shaping: fine for Latin and precomposed Ethiopic syllables)."""
    gs, cmap, upm = font.getGlyphSet(), font.getBestCmap(), font["head"].unitsPerEm
    hmtx = font["hmtx"]
    scale = size / upm
    pen = SVGPathPen(gs)
    cx = 0.0
    for ch in text:
        g = cmap[ord(ch)]
        gs[g].draw(TransformPen(pen, (scale, 0, 0, -scale, x + cx, baseline)))
        cx += hmtx[g][0] * scale + tracking * size
    return pen.getCommands(), cx - tracking * size


def load_fonts() -> tuple[TTFont, TTFont]:
    jak = TTFont(FONTS / "@fontsource-variable/plus-jakarta-sans/files/plus-jakarta-sans-latin-wght-normal.woff2")
    jak = instantiateVariableFont(jak, {"wght": 750})
    eth = TTFont(FONTS / "@fontsource/noto-sans-ethiopic/files/noto-sans-ethiopic-ethiopic-700-normal.woff")
    return jak, eth


def lockup(jak: TTFont, eth: TTFont, dark: bool) -> str:
    """Horizontal logo: dial + 'Tiragn' + 'ጥራኝ'."""
    day, word, sub = (LIGHT_TEAL, WHITE, "#a9dcec") if dark else (TEAL, INK, TEAL)
    hands = WHITE if dark else TEAL
    latin, lw = text_path(jak, "Tiragn", 38, 76, 35, tracking=-0.02)
    amh, aw = text_path(eth, "ጥራኝ", 14, 77, 61, tracking=0.06)
    width = 76 + max(lw, aw) + 4
    body = mark(day, ORANGE, hands) + f'<path d="{latin}" fill="{word}"/><path d="{amh}" fill="{sub}"/>'
    return svg(body, round(width, 1), 64, "Tiragn ጥራኝ")


def main() -> None:
    BRAND.mkdir(parents=True, exist_ok=True)
    jak, eth = load_fonts()
    files = {
        PUBLIC / "logo-mark.svg": svg(mark(TEAL, ORANGE, TEAL), 64, 64, "Tiragn"),
        PUBLIC / "logo-mark-dark.svg": svg(mark(LIGHT_TEAL, ORANGE, WHITE), 64, 64, "Tiragn"),
        PUBLIC / "favicon.svg": svg(mark(WHITE, ORANGE, WHITE, tile=TEAL), 64, 64, "Tiragn"),
        BRAND / "tiragn-mark.svg": svg(mark(TEAL, ORANGE, TEAL), 64, 64, "Tiragn"),
        BRAND / "tiragn-mark-dark.svg": svg(mark(LIGHT_TEAL, ORANGE, WHITE), 64, 64, "Tiragn"),
        BRAND / "tiragn-app-icon.svg": svg(mark(WHITE, ORANGE, WHITE, tile=TEAL), 64, 64, "Tiragn"),
        BRAND / "tiragn-logo.svg": lockup(jak, eth, dark=False),
        BRAND / "tiragn-logo-dark.svg": lockup(jak, eth, dark=True),
    }
    for path, content in files.items():
        path.write_text(content, encoding="utf-8")
    icon = BRAND / "tiragn-app-icon.svg"
    for name, px in (("apple-touch-icon.png", 180), ("icon-192.png", 192), ("icon-512.png", 512)):
        subprocess.run(["convert", "-background", "none", "-density", str(px * 1.6), str(icon), "-resize", f"{px}x{px}", str(PUBLIC / name)], check=True)
    # PNG copies of every brand file, transparent background: a large one for print and slides, a
    # small one for documents and the README.
    pngs = []
    for path in sorted(BRAND.glob("tiragn-*.svg")):
        vb_w = float(path.read_text(encoding="utf-8").split('viewBox="0 0 ')[1].split()[0])
        for px in (2400, 600) if "logo" in path.name else (1024, 256):
            out = path.with_name(f"{path.stem}-{px}.png")
            density = 72 * px / vb_w * 1.5  # render above target size, then downsample for clean edges
            subprocess.run(["convert", "-background", "none", "-density", f"{density:.0f}", str(path), "-resize", f"{px}x", str(out)], check=True)
            pngs.append(out)
    for path in [*files, *pngs, *(PUBLIC / n for n in ("apple-touch-icon.png", "icon-192.png", "icon-512.png"))]:
        print(path.relative_to(ROOT.parent))


if __name__ == "__main__":
    main()
