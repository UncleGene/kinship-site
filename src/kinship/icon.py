"""The site icon (ADR-061) is a tree with its roots on the
site's blue. The SVG and the PNG and ICO sizes older browsers and phone home screens need
are all made here from one set of shapes, without embedded metadata (R-05); the repository
holds no image files."""

from __future__ import annotations

import io
from functools import cache
from pathlib import Path

from PIL import Image, ImageDraw

BLUE = (42, 79, 122)  # --link
PAPER = (251, 250, 247)  # --bg
# the SVG's shapes on its 64-unit grid
CROWN = ((32, 22, 13), (20, 28, 9), (44, 28, 9))  # circles: x, y, radius
TRUNK = (((32, 30), (32, 46)), ((32, 46), (24, 54)), ((32, 46), (40, 54)), ((32, 46), (32, 54)))
STROKE = 4
NAMES = ("favicon.svg", "apple-touch-icon.png", "favicon.ico")  # served at the site root
SCALE = 16  # drawn large, then reduced, for smooth edges


def svg() -> bytes:
    """The icon as SVG on its 64-unit grid."""
    hexes = {c: "#{:02x}{:02x}{:02x}".format(*c) for c in (BLUE, PAPER)}
    crown = "".join(f'<circle cx="{x}" cy="{y}" r="{r}"/>' for x, y, r in CROWN)
    trunk = "".join(f"M{x1} {y1}L{x2} {y2}" for (x1, y1), (x2, y2) in TRUNK)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        f'<rect width="64" height="64" rx="14" fill="{hexes[BLUE]}"/>'
        f'<g fill="{hexes[PAPER]}">{crown}</g>'
        f'<path d="{trunk}" stroke="{hexes[PAPER]}" stroke-width="{STROKE}" '
        'stroke-linecap="round" fill="none"/></svg>\n'
    ).encode()


def draw(size: int) -> Image.Image:
    """The icon as a square RGBA image of `size` pixels."""
    k = size * SCALE / 64
    big = Image.new("RGBA", (round(64 * k),) * 2, (0, 0, 0, 0))
    pen = ImageDraw.Draw(big)
    pen.rounded_rectangle((0, 0, 64 * k - 1, 64 * k - 1), radius=14 * k, fill=BLUE)
    for x, y, r in CROWN:
        pen.ellipse(((x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k), fill=PAPER)
    half = STROKE / 2
    for (x1, y1), (x2, y2) in TRUNK:
        pen.line((x1 * k, y1 * k, x2 * k, y2 * k), fill=PAPER, width=round(STROKE * k))
        for x, y in ((x1, y1), (x2, y2)):  # round caps, as in the SVG
            pen.ellipse(((x - half) * k, (y - half) * k, (x + half) * k, (y + half) * k), PAPER)
    return big.resize((size, size), Image.LANCZOS)


@cache
def files() -> dict[str, bytes]:
    """The icon files served at the site root, by name."""
    touch, ico = io.BytesIO(), io.BytesIO()
    draw(180).save(touch, "PNG", optimize=True)
    draw(48).save(ico, "ICO", sizes=[(16, 16), (32, 32), (48, 48)])
    return dict(zip(NAMES, (svg(), touch.getvalue(), ico.getvalue()), strict=True))


def write(root: Path) -> None:
    for name, content in files().items():
        (root / name).write_bytes(content)
