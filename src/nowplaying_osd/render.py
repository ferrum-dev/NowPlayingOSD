# -*- coding: utf-8 -*-
"""Renders text to an RGBA image (Pillow): outline, shadow, translucent background.

Used by the safe window (full Unicode).
"""
import math
import os
from dataclasses import dataclass
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FALLBACK_FONTS = ("segoeui.ttf", "arial.ttf", "tahoma.ttf", "DejaVuSans.ttf")


@dataclass(frozen=True)
class Style:
    font: str = "Segoe UI"
    font_size: int = 18
    bold: bool = True
    color: str = "FFFFFF"
    outline_color: str = "000000"
    outline_width: int = 2
    shadow: bool = True
    background: str = "000000"
    background_opacity: int = 35
    padding: int = 8
    align: str = "right"

    @classmethod
    def from_config(cls, window_cfg, align="right"):
        keys = cls.__dataclass_fields__
        return cls(**{k: v for k, v in window_cfg.items() if k in keys}, align=align)


def _rgb(hexcolor):
    hexcolor = (hexcolor or "FFFFFF").lstrip("#")
    return tuple(int(hexcolor[i:i + 2], 16) for i in (0, 2, 4))


def _fonts_dir():
    return os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")


def _registry_fonts():
    """{'segoe ui bold': 'C:\\Windows\\Fonts\\segoeuib.ttf', ...} from the Windows registry."""
    result = {}
    try:
        import winreg
    except ImportError:
        return result
    user_fonts = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows",
                              "Fonts")
    roots = ((winreg.HKEY_LOCAL_MACHINE, _fonts_dir()),
             (winreg.HKEY_CURRENT_USER, user_fonts))
    for root, base in roots:
        try:
            key = winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts")
        except OSError:
            continue
        with key:
            i = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(key, i)
                except OSError:
                    break
                i += 1
                clean = name.split(" (")[0].strip().lower()
                path = value if os.path.isabs(value) else os.path.join(base, value)
                for part in clean.split(" & "):
                    result.setdefault(part.strip(), path)
    return result


@lru_cache(maxsize=1)
def font_table():
    return _registry_fonts()


@lru_cache(maxsize=32)
def load_font(name, size, bold):
    """Font by family name ('Segoe UI') or file path."""
    candidates = []
    if name.lower().endswith((".ttf", ".otf", ".ttc")):
        candidates.append(name if os.path.isabs(name) else os.path.join(_fonts_dir(), name))
    table = font_table()
    key = name.strip().lower()
    if bold and key + " bold" in table:
        candidates.append(table[key + " bold"])
    if key in table:
        candidates.append(table[key])
    candidates += [os.path.join(_fonts_dir(), f) for f in FALLBACK_FONTS] + list(FALLBACK_FONTS)
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def render(text, style, scale=1.0):
    """Text → RGBA Image. scale is DPI/96."""
    s = lambda v: max(0, round(v * scale))  # noqa: E731
    font = load_font(style.font, max(6, s(style.font_size)), style.bold)
    stroke = s(style.outline_width) if style.outline_width else 0
    pad = s(style.padding)
    shadow_off = max(1, s(2)) if style.shadow else 0
    spacing = max(1, s(style.font_size * 0.2))

    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    left, top, right, bottom = probe.multiline_textbbox(
        (0, 0), text, font=font, spacing=spacing, align=style.align, stroke_width=stroke)
    left, top = math.floor(left), math.floor(top)
    tw, th = math.ceil(right) - left, math.ceil(bottom) - top
    w = tw + 2 * pad + shadow_off
    h = th + 2 * pad + shadow_off
    img = Image.new("RGBA", (max(1, w), max(1, h)), (0, 0, 0, 0))

    if style.background_opacity:
        bg = Image.new("RGBA", img.size, (0, 0, 0, 0))
        alpha = round(255 * style.background_opacity / 100)
        ImageDraw.Draw(bg).rounded_rectangle(
            (0, 0, w - 1, h - 1), radius=s(6), fill=_rgb(style.background) + (alpha,))
        img = Image.alpha_composite(img, bg)

    origin = (pad - left, pad - top)
    if style.shadow:
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).multiline_text(
            (origin[0] + shadow_off, origin[1] + shadow_off), text, font=font,
            fill=(0, 0, 0, 170), spacing=spacing, align=style.align, stroke_width=stroke,
            stroke_fill=(0, 0, 0, 170))
        img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(max(1, s(1.5)))))

    fg = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(fg).multiline_text(
        origin, text, font=font, fill=_rgb(style.color) + (255,), spacing=spacing,
        align=style.align, stroke_width=stroke, stroke_fill=_rgb(style.outline_color) + (255,))
    return Image.alpha_composite(img, fg)


def to_premultiplied_bgra(img):
    """32-bit DIB bytes (premultiplied BGRA) for UpdateLayeredWindow."""
    return img.convert("RGBa").tobytes("raw", "BGRa")
