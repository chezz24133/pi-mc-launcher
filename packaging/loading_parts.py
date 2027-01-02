#!/usr/bin/env python3
"""Draws what the loading screens are made of into one picture: client/resources/…/loading/parts.png. Only needed after a change here.

Needs Pillow and rsvg (through GdkPixbuf). The places are also in PARTS of loading_art.py and LoadingArt.java.
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "client/resources/shaderpack/assets/piclient/textures/loading"
sys.path.insert(0, str(ROOT / "src"))
from pi_mc_launcher.game.loading_art import HIGH, PAD, PARTS, WIDE  # noqa: E402


def logo(edge: str, top: str, left: str, right: str, left_grass: str, right_grass: str, mark: str) -> str:
    return (
        f'<path d="M64 8 112 34v60L64 120 16 94V34z" fill="{edge}"/><path d="M64 16 104 38 64 60 24 38z" fill="{top}"/>'
        f'<path d="M24 38 64 60v50L24 88z" fill="{left}"/><path d="M104 38 64 60v50l40-22z" fill="{right}"/>'
        f'<path d="M24 38 64 60v12l-10-6v6l-10-5v-6l-10-6v5l-10-5z" fill="{left_grass}"/>'
        f'<path d="M104 38 64 60v12l10-6v6l10-5v-6l10-6v5l10-5z" fill="{right_grass}"/><path d="M55 29v18l18-9z" fill="{mark}"/>'
    )


def block(top: str, left: str, right: str, line: str) -> str:
    """One of the small ones, 2 wide and 2.346 high."""
    around = f'stroke="{line}" stroke-width=".05" stroke-linejoin="round"'
    return (
        f'<path d="M1 0 2 .55 1 1.1 0 .55z" fill="{top}" {around}/><path d="M0 .55 1 1.1V2.346L0 1.796z" fill="{left}" {around}/>'
        f'<path d="M2 .55 1 1.1V2.346L2 1.796z" fill="{right}" {around}/>'
    )


def grass(depths: tuple, high: float) -> str:
    return "M0 0H1" + "".join(f"V{d / high}H{1 - (i + 1) / 4}" for i, d in enumerate(reversed(depths))) + "z"


# Each in a box from (0, 0) to the size that comes first
DRAWN = {
    "logo": (128, 128, logo("#1b1f2a", "#4cc262", "#c2185b", "#8e1246", "#37994a", "#2a7a3a", "#fff")),
    "grey": (128, 128, logo("#1f1f1f", "#444", "#303030", "#272727", "#383838", "#2f2f2f", "#616161")),
    "dim": (128, 128, logo("#1b1f2a", "#3d4250", "#383c4b", "#353945", "#383c4b", "#353945", "#4e525a")),
    "face": (1, 1, '<path d="M0 0H1V1H0z" fill="#fff"/>'),
    "disc": (1, 1, '<circle cx=".5" cy=".5" r=".5" fill="#fff"/>'),
    "side": (1, 1, f'<path d="M0 0H1V1H0z" fill="#c2185b"/><path d="{grass((17, 12, 18, 12), 50)}" fill="#37994a"/>'),
    "slab": (1, 1, f'<path d="M0 0H1V1H0z" fill="#c2185b"/><path d="{grass((17, 12, 18, 12), 18.5)}" fill="#37994a"/>'),
    "top": (1, 1, '<path d="M0 0H1V1H0z" fill="#4cc262"/><path d="M.183 .408 .592 .817 .6125 .3875z" fill="#fff"/>'),
    "mark": (1, 1, '<path d="M0 0V1L1 .5z" fill="#fff"/>'),
    "pink": (2, 2.346, block("#d93a78", "#c2185b", "#8e1246", "#4a1836")),
    "green": (2, 2.346, block("#4cc262", "#37994a", "#2a7a3a", "#23542f")),
    "front": (51.5, 51.5, '<path d="M0 0H51.5V51.5H0z" fill="#1b1f2a"/><g transform="translate(3.75 3.75) scale(44)"><path d="M0 0H1V1H0z" fill="#c2185b"/>'
              f'<path d="{grass((15, 11, 16, 11), 44)}" fill="#37994a"/><path d="M0 0H1V.12H0z" fill="#4cc262"/><path d="M.345 .39V.8L.7 .595z" fill="#fff"/></g>'),
}  # fmt: skip


def main() -> None:
    body = ""
    for name, (wide, high, drawing) in DRAWN.items():
        x, y, w, h = PARTS[name]
        body += f'<g transform="translate({x + PAD} {y + PAD}) scale({(w - 2 * PAD) / wide} {(h - 2 * PAD) / high})">{drawing}</g>'
    x, y, w, h = PARTS["white"]
    body += f'<path d="M{x} {y}h{w}v{h}h-{w}z" fill="#fff"/>'
    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.write(f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDE}" height="{HIGH}">{body}</svg>'.encode())
    loader.close()
    ok, data = loader.get_pixbuf().save_to_bufferv("png", [], [])
    assert ok
    sheet = Image.open(io.BytesIO(data)).convert("RGBA")
    title = Image.open(FOLDER / "title.png").convert("RGBA")
    x, y, w, h = PARTS["title"]
    sheet.paste(title.resize((w - 2 * PAD, h - 2 * PAD), Image.LANCZOS), (x + PAD, y + PAD))
    # What is see-through gets the color next to it, or the edges would turn dark when it is drawn smaller
    alpha, colors = sheet.getchannel("A"), sheet.convert("RGB")
    there = alpha.point(lambda a: 255 if a > 40 else 0)
    colors = Image.composite(colors, Image.new("RGB", sheet.size), there)
    for _ in range(PAD):
        colors = Image.composite(colors, colors.filter(ImageFilter.MaxFilter(3)), there)
        there = there.filter(ImageFilter.MaxFilter(3))
    sheet = Image.merge("RGBA", (*colors.split(), alpha))
    sheet.save(FOLDER / "parts.png", optimize=True)
    (FOLDER / "parts.png.mcmeta").write_text((FOLDER / "logo.png.mcmeta").read_text())
    print("parts.png", (FOLDER / "parts.png").stat().st_size)


if __name__ == "__main__":
    main()
