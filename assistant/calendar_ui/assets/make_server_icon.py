"""Draw the API server's app icon.

    python assistant/calendar_ui/assets/make_server_icon.py

Generated rather than committed as a binary nobody can edit — the same reason
and the same shape as `make_hud_icon.py`, which this is modelled on.

## The glyph

The server is the BRAIN'S FRONT DOOR: `assistant.api` receives every command,
from the Mac and from the phone over Tailscale, and hands it to the engine. So
the glyph is two stacked bars — the machine — with a signal arc rising off it:
something other devices connect TO.

Not a calendar (MACalendar's), not a card of stage rows (the HUD's), not a book
(Jude's). Readable at 32 px, which the arc guarantees: it is the one shape that
breaks the rectangle's outline, and the eye finds it before it resolves the
bars.

## The hue

MACalendar is blue, the HUD amber, Jude indigo→violet. Green is the one family
left that is not adjacent to any of them, and it is also the colour every
status light in the world uses for "up" — which is the single fact you want
from this icon at a glance.
"""
from __future__ import annotations

import os

from PIL import Image, ImageDraw

from assistant.common.app_icon import build_icns, gradient, hex_rgb, squircle_mask

SIZE = 1024
TOP = "#1f8f5f"          # a deep green
BOTTOM = "#0d5c3c"
BAR = "#eaf7f0"          # near-white, so the machine reads at any size
ARC = "#7ef0b0"          # the signal, the one bright element

HERE = os.path.dirname(os.path.abspath(__file__))
PNG = os.path.join(HERE, "server_icon.png")
ICNS = os.path.join(HERE, "server_icon.icns")


def _draw(d: ImageDraw.ImageDraw) -> None:
    def px(v: float) -> int:
        return int(SIZE * v)

    # Two stacked bars: the machine.
    left, right = px(0.24), px(0.76)
    height = px(0.115)
    radius = px(0.03)
    for top in (px(0.50), px(0.665)):
        d.rounded_rectangle([(left, top), (right, top + height)],
                            radius=radius, fill=BAR)
        # One lit indicator per bar, at the left, where a real one sits.
        cy = top + height // 2
        r = px(0.018)
        d.ellipse([(left + px(0.05) - r, cy - r), (left + px(0.05) + r, cy + r)],
                  fill=ARC)

    # The signal arc rising off the machine — three bands, widening upward.
    cx = px(0.50)
    base = px(0.47)
    for i, (rad, width) in enumerate(((px(0.10), px(0.028)),
                                      (px(0.175), px(0.026)),
                                      (px(0.25), px(0.024)))):
        box = [(cx - rad, base - rad), (cx + rad, base + rad)]
        # Fading outward: the nearest band is the brightest, so the shape still
        # reads when the outer ones disappear at 32 px.
        alpha = 255 - i * 55
        d.arc(box, start=210, end=330, fill=ARC + f"{alpha:02x}", width=width)


def build_png(out_path: str = PNG) -> str:
    img = gradient(SIZE, hex_rgb(TOP), hex_rgb(BOTTOM)).convert("RGBA")
    img.putalpha(squircle_mask(SIZE, 0.225))
    layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    _draw(ImageDraw.Draw(layer))
    img = Image.alpha_composite(img, layer)
    img.save(out_path)
    return out_path


if __name__ == "__main__":
    print("wrote", build_png())
    print("wrote", build_icns(PNG, ICNS))
