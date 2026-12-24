"""What the generated app icons share: the gradient squircle and the .icns.

Each app's own drawing stays in its own generator (`calendar_ui/assets/
make_hud_icon.py`, `make_server_icon.py`, `jude/assets/make_icon.py`).
"""
from __future__ import annotations

import os
import subprocess
import tempfile

from PIL import Image, ImageDraw


def hex_rgb(value: str) -> tuple:
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def gradient(size: int, top: tuple, bottom: tuple) -> Image.Image:
    grad = Image.new("RGB", (1, size))
    for y in range(size):
        t = y / (size - 1)
        grad.putpixel((0, y), tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    return grad.resize((size, size))


def squircle_mask(size: int, radius: float = 0.2246) -> Image.Image:
    """macOS rounds app icons itself, but only for the ones it draws — a
    generated icns keeps whatever corners it was given."""
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=int(radius * size), fill=255)
    return mask


def build_icns(png_path: str, out_path: str) -> str:
    """PNG -> .icns via iconutil, which wants a populated .iconset directory."""
    src = Image.open(png_path)
    with tempfile.TemporaryDirectory() as tmp:
        iconset = os.path.join(tmp, "app.iconset")
        os.makedirs(iconset)
        for base in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                px = base * scale
                name = f"icon_{base}x{base}{'@2x' if scale == 2 else ''}.png"
                src.resize((px, px), Image.LANCZOS).save(os.path.join(iconset, name))
        subprocess.run(["iconutil", "-c", "icns", iconset, "-o", out_path], check=True)
    return out_path
