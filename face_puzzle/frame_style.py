"""Generates the GDG frame style programmatically (Pillow for nice anti-aliased text).

Style:
* Rounded-corner border filled with a smooth "conic" gradient through the four
  Google colours: blue at the top, red on the right, yellow at the bottom and
  green on the left; the corners blend between neighbours.
* A white rounded "pill" header centred at the top, containing the official logo
  (assets/gdg_logo.png, pasted as-is, NEVER redrawn) and two lines of text:
  "Google Developer Group" (bold) / "On Campus · Al-Aqsa University" (grey).
* Everything else fully transparent.

The same function draws the frame for the saved photo (square, output size) and
for the live game screen (camera aspect), so both match. Missing logo file ->
the logo area is simply left empty.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from config import BASE_DIR

FONTS_DIR = BASE_DIR / "assets" / "fonts"
TITLE = "Google Developer Group"
SUBTITLE = "On Campus · Al-Aqsa University"

# RGB
BLUE, RED, YELLOW, GREEN = (0x42, 0x85, 0xF4), (0xEA, 0x43, 0x35), (0xFB, 0xBC, 0x04), (0x34, 0xA8, 0x53)
TEXT_DARK, TEXT_GREY = (0x20, 0x21, 0x24), (0x5F, 0x63, 0x68)


def _font(name: str, size: int, fallbacks: tuple[str, ...]) -> ImageFont.FreeTypeFont:
    for candidate in (FONTS_DIR / name, *fallbacks):
        try:
            return ImageFont.truetype(str(candidate), size)
        except OSError:
            continue
    return ImageFont.load_default(size)          # Pillow's built-in scalable font


def _fonts(title_px: int, sub_px: int):
    bold = _font("Inter-Bold.otf", title_px, ("arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf"))
    regular = _font("Inter-Regular.otf", sub_px, ("arial.ttf", "Arial.ttf", "DejaVuSans.ttf"))
    return bold, regular


def conic_gradient(width: int, height: int) -> np.ndarray:
    """H x W x 3 uint8 RGB. Colour depends on the angle around the centre."""
    ys, xs = np.mgrid[0:height, 0:width].astype(np.float32)
    # normalize by size so a non-square frame still has blue exactly on the top edge
    ang = np.degrees(np.arctan2((ys + 0.5) / height - 0.5, (xs + 0.5) / width - 0.5))
    stops = np.array([-180, -90, 0, 90, 180], np.float32)    # left, top, right, bottom, left
    colours = np.array([GREEN, BLUE, RED, YELLOW, GREEN], np.float32)
    out = np.empty((height, width, 3), np.uint8)
    for c in range(3):
        out[..., c] = np.interp(ang, stops, colours[:, c]).astype(np.uint8)
    return out


def _rounded_mask(size: tuple[int, int], boxes_fill: list[tuple[tuple, int, int]], ss: int = 3) -> Image.Image:
    """Anti-aliased mask: draw at ss x resolution, then downsample."""
    w, h = size
    big = Image.new("L", (w * ss, h * ss), 0)
    d = ImageDraw.Draw(big)
    for (x0, y0, x1, y1), radius, fill in boxes_fill:
        d.rounded_rectangle((x0 * ss, y0 * ss, x1 * ss - 1, y1 * ss - 1), radius=radius * ss, fill=fill)
    return big.resize((w, h), Image.LANCZOS)


def header_metrics(width: int, height: int) -> dict:
    """Where the border and pill go (also used by the game to keep UI clear of them)."""
    m = min(width, height)
    border = max(6, round(m * 0.022))
    pill_h = max(36, round(m * 0.115))
    return {"border": border, "radius": max(border + 4, round(m * 0.05)),
            "pill_h": pill_h, "pill_top": round(border * 1.6),
            "pill_bottom": round(border * 1.6) + pill_h}


def build_frame(width: int, height: int, logo_path: Path | None = None) -> np.ndarray:
    """Return the frame as an H x W x 4 uint8 array in OpenCV's BGRA order."""
    hm = header_metrics(width, height)
    border, radius, pill_h, pill_top = hm["border"], hm["radius"], hm["pill_h"], hm["pill_top"]

    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    # 1) gradient border ring: outer rounded rect minus inner rounded rect
    ring = _rounded_mask((width, height), [
        ((0, 0, width, height), radius, 255),
        ((border, border, width - border, height - border), max(2, radius - border), 0)])
    grad = Image.fromarray(conic_gradient(width, height)).convert("RGBA")
    grad.putalpha(ring)
    canvas = Image.alpha_composite(canvas, grad)

    # 2) pill content: measure text + logo first, so the pill fits them
    bold, regular = _fonts(round(pill_h * 0.30), round(pill_h * 0.205))
    tb, sb = bold.getbbox(TITLE), regular.getbbox(SUBTITLE)
    text_w = max(tb[2] - tb[0], sb[2] - sb[0])
    logo_h = round(pill_h * 0.58)
    logo = None
    if logo_path is not None and Path(logo_path).is_file():
        logo = Image.open(logo_path).convert("RGBA")
        bbox = logo.getchannel("A").point(lambda a: 255 if a > 10 else 0).getbbox()
        if bbox:                                                # trim transparent margins
            logo = logo.crop(bbox)
        lw = max(1, round(logo.width * logo_h / logo.height))
        lw = min(lw, round(pill_h * 2.6))                       # very wide logos get capped
        lh = max(1, round(logo.height * lw / logo.width))
        logo = logo.resize((lw, lh), Image.LANCZOS)
        logo_w = lw
    pad, gap = round(pill_h * 0.42), round(pill_h * 0.22)
    if logo is not None:
        pill_w = min(width - 4 * border, pad + logo_w + gap + text_w + pad)
    else:                                                       # no logo: no slot, text centred
        pill_w = min(width - 4 * border, pad + text_w + pad)
    px0 = (width - pill_w) // 2
    box = (px0, pill_top, px0 + pill_w, pill_top + pill_h)

    # soft shadow under the pill
    shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    off = max(2, pill_h // 16)
    sd.rounded_rectangle((box[0], box[1] + off, box[2], box[3] + off), radius=pill_h // 2, fill=(0, 0, 0, 70))
    shadow = shadow.filter(ImageFilter.GaussianBlur(max(2, pill_h // 9)))
    canvas = Image.alpha_composite(canvas, shadow)

    pill_mask = _rounded_mask((width, height), [(box, pill_h // 2, 255)])
    white = Image.new("RGBA", (width, height), (255, 255, 255, 255))
    white.putalpha(pill_mask)
    canvas = Image.alpha_composite(canvas, white)

    # 3) logo (pasted as-is) and text
    d = ImageDraw.Draw(canvas)
    title_h, sub_h = tb[3] - tb[1], sb[3] - sb[1]
    title_w, sub_w = tb[2] - tb[0], sb[2] - sb[0]
    line_gap = round(pill_h * 0.09)
    ty = pill_top + (pill_h - (title_h + line_gap + sub_h)) // 2
    if logo is not None:                                        # logo left, text left-aligned
        lx = px0 + pad
        canvas.alpha_composite(logo, (lx, pill_top + (pill_h - logo.height) // 2))
        tx_title = tx_sub = lx + logo_w + gap
    else:                                                       # both lines centred in the pill
        cx = px0 + pill_w / 2
        tx_title, tx_sub = round(cx - title_w / 2), round(cx - sub_w / 2)
    d.text((tx_title - tb[0], ty - tb[1]), TITLE, font=bold, fill=TEXT_DARK)
    d.text((tx_sub - sb[0], ty + title_h + line_gap - sb[1]), SUBTITLE, font=regular, fill=TEXT_GREY)

    rgba = np.asarray(canvas, dtype=np.uint8)
    return np.ascontiguousarray(rgba[..., [2, 1, 0, 3]])       # RGBA -> BGRA
