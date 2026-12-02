"""All drawing: text, hand skeleton, puzzle board, buttons, and the final framed photo.

Every function draws *into* a BGR NumPy image (OpenCV's format) in place, or
returns a new image. Nothing here reads the camera or opens windows.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from puzzle import Puzzle
from vision import HAND_CONNECTIONS

# Google colours, in OpenCV's BGR order.
BLUE = (244, 133, 66)      # #4285F4
RED = (53, 67, 234)        # #EA4335
YELLOW = (4, 188, 251)     # #FBBC04
GREEN = (83, 168, 52)      # #34A853
GOOGLE_COLORS = (BLUE, RED, YELLOW, GREEN)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
DARK = (36, 33, 32)        # #202124
GRAY = (160, 160, 160)

FONT = cv2.FONT_HERSHEY_DUPLEX
EN_DASH = "–"


# ----------------------------------------------------------------------------
# Text
# ----------------------------------------------------------------------------
def text_size(text: str, scale: float, thickness: int = 2) -> tuple[int, int]:
    (w, h), _ = cv2.getTextSize(text.replace(EN_DASH, "--"), FONT, scale, thickness)
    return w, h


def draw_text(img: np.ndarray, text: str, org: tuple[float, float], scale: float = 1.0,
              color=WHITE, thickness: int = 2, anchor: str = "center",
              outline: int | None = None, outline_color=BLACK) -> None:
    """putText with an outline (readable on any background) and anchoring.

    anchor: "center" (org = centre of the text), "left" (org = left-middle),
    "right" (org = right-middle).
    OpenCV's Hershey fonts are ASCII-only, so an en dash is drawn as a short line.
    """
    w, h = text_size(text, scale, thickness)
    x, y = org
    if anchor == "center":
        x -= w / 2
    elif anchor == "right":
        x -= w
    base = (int(round(x)), int(round(y + h / 2)))
    if outline is None:
        outline = thickness + max(2, int(scale * 2.5))
    passes = ([(outline_color, outline)] if outline > 0 else []) + [(color, thickness)]
    for col, th in passes:
        _put_with_dash(img, text, base, scale, col, th, h)


def _put_with_dash(img, text, base, scale, color, thickness, h):
    parts = text.split(EN_DASH)
    x, y = base
    dash_w, _ = text_size("--", scale, thickness)
    for i, part in enumerate(parts):
        if part:
            cv2.putText(img, part, (x, y), FONT, scale, color, thickness, cv2.LINE_AA)
            x += text_size(part, scale, thickness)[0]
        if i < len(parts) - 1:
            yy = int(y - h * 0.38)
            cv2.line(img, (x + int(dash_w * 0.15), yy), (x + int(dash_w * 0.85), yy),
                     color, max(1, thickness), cv2.LINE_AA)
            x += dash_w


def format_time(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


# ----------------------------------------------------------------------------
# Generic shapes
# ----------------------------------------------------------------------------
def fill_rect_alpha(img: np.ndarray, x: int, y: int, w: int, h: int, color, alpha: float) -> None:
    """Semi-transparent rectangle (alpha = opacity of the colour)."""
    H, W = img.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0:
        return
    roi = img[y0:y1, x0:x1]
    if alpha >= 1:
        roi[:] = color
        return
    solid = np.empty_like(roi)
    solid[:] = color
    cv2.addWeighted(solid, alpha, roi, 1 - alpha, 0, dst=roi)    # SIMD, much faster than NumPy floats


def dim(img: np.ndarray, amount: float = 0.5) -> None:
    cv2.convertScaleAbs(img, dst=img, alpha=1 - amount)


class SparseOverlay:
    """A BGRA overlay prepared once, then blended every frame cheaply.

    A frame is mostly transparent, so we remember only the pixels with alpha > 0
    and blend just those (integer math). ~5x faster than blending the full image.
    """

    def __init__(self, bgra: np.ndarray) -> None:
        self.shape = bgra.shape[:2]
        a = bgra[..., 3].reshape(-1)
        self.idx = np.flatnonzero(a)
        self.alpha = a[self.idx].astype(np.uint16)[:, None]
        self.src = bgra[..., :3].reshape(-1, 3)[self.idx].astype(np.uint16) * self.alpha
        self.inv = 255 - self.alpha

    def apply(self, dst_bgr: np.ndarray) -> None:
        assert dst_bgr.shape[:2] == self.shape and dst_bgr.flags.c_contiguous
        flat = dst_bgr.reshape(-1, 3)
        d = flat[self.idx].astype(np.uint16)
        flat[self.idx] = ((self.src + d * self.inv + 127) // 255).astype(np.uint8)


def alpha_blend(dst_bgr: np.ndarray, src_rgba: np.ndarray, x: int = 0, y: int = 0) -> None:
    """Paste a BGRA image onto a BGR image at (x, y), respecting transparency.

    out = src * a + dst * (1 - a), with a = alpha / 255, computed per pixel.
    """
    H, W = dst_bgr.shape[:2]
    h, w = src_rgba.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0:
        return
    src = src_rgba[y0 - y:y1 - y, x0 - x:x1 - x]
    a = src[..., 3:4].astype(np.float32) / 255.0
    roi = dst_bgr[y0:y1, x0:x1].astype(np.float32)
    dst_bgr[y0:y1, x0:x1] = (src[..., :3].astype(np.float32) * a + roi * (1 - a)).astype(np.uint8)


def cover_fit(img: np.ndarray, w: int, h: int) -> np.ndarray:
    """Scale to completely cover w x h (aspect ratio kept), then centre-crop. No stretching."""
    ih, iw = img.shape[:2]
    s = max(w / iw, h / ih)
    nw, nh = max(w, math.ceil(iw * s)), max(h, math.ceil(ih * s))
    interp = cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC
    resized = cv2.resize(img, (nw, nh), interpolation=interp)
    x0, y0 = (nw - w) // 2, (nh - h) // 2
    return resized[y0:y0 + h, x0:x0 + w]


# ----------------------------------------------------------------------------
# Hand + cursor
# ----------------------------------------------------------------------------
def draw_hand(img: np.ndarray, pts: list[tuple[float, float]]) -> None:
    """Draw the 21 landmarks and the bones connecting them (pixel coordinates)."""
    p = [(int(x), int(y)) for x, y in pts]
    for a, b in HAND_CONNECTIONS:
        cv2.line(img, p[a], p[b], BLACK, 6, cv2.LINE_AA)
        cv2.line(img, p[a], p[b], WHITE, 3, cv2.LINE_AA)
    for i, q in enumerate(p):
        color = GOOGLE_COLORS[(i - 1) // 4 % 4] if i > 0 else WHITE
        if i in (4, 8):                       # thumb tip + index tip: the pinch pair
            color = YELLOW
        cv2.circle(img, q, 7 if i in (4, 8) else 5, BLACK, -1, cv2.LINE_AA)
        cv2.circle(img, q, 5 if i in (4, 8) else 4, color, -1, cv2.LINE_AA)


def draw_cursor(img: np.ndarray, pt: tuple[float, float], pinching: bool,
                ratio_progress: float | None = None) -> None:
    c = (int(pt[0]), int(pt[1]))
    if pinching:
        cv2.circle(img, c, 15, BLACK, -1, cv2.LINE_AA)
        cv2.circle(img, c, 12, GREEN, -1, cv2.LINE_AA)
    else:
        cv2.circle(img, c, 14, BLACK, 4, cv2.LINE_AA)
        cv2.circle(img, c, 14, WHITE, 2, cv2.LINE_AA)
        cv2.circle(img, c, 4, WHITE, -1, cv2.LINE_AA)
        if ratio_progress is not None and ratio_progress > 0:   # "how close to a pinch" arc
            cv2.ellipse(img, c, (20, 20), -90, 0, 360 * min(1.0, ratio_progress), YELLOW, 3, cv2.LINE_AA)


# ----------------------------------------------------------------------------
# Puzzle board
# ----------------------------------------------------------------------------
@dataclass
class Rect:
    x: int
    y: int
    w: int
    h: int

    def contains(self, p: tuple[float, float] | None) -> bool:
        return p is not None and self.x <= p[0] < self.x + self.w and self.y <= p[1] < self.y + self.h

    @property
    def center(self) -> tuple[int, int]:
        return (self.x + self.w // 2, self.y + self.h // 2)


def _cell_rect(board: Rect, n: int, pos: int) -> Rect:
    cell = board.w / n
    r, c = divmod(pos, n)
    x0, y0 = board.x + round(c * cell), board.y + round(r * cell)
    x1, y1 = board.x + round((c + 1) * cell), board.y + round((r + 1) * cell)
    return Rect(x0, y0, x1 - x0, y1 - y0)


def draw_board(img: np.ndarray, puzzle: Puzzle, board: Rect, hover_pos: int | None = None,
               drag_from: int | None = None, drag_cursor: tuple[float, float] | None = None,
               solved_glow: float = 0.0) -> None:
    n = puzzle.n
    fill_rect_alpha(img, board.x - 8, board.y - 8, board.w + 16, board.h + 16, DARK, 0.85)
    for pos in range(n * n):
        cr = _cell_rect(board, n, pos)
        if pos == drag_from:
            fill_rect_alpha(img, cr.x, cr.y, cr.w, cr.h, (70, 70, 70), 1.0)   # empty slot
            cv2.rectangle(img, (cr.x + 4, cr.y + 4), (cr.x + cr.w - 5, cr.y + cr.h - 5),
                          GRAY, 2, cv2.LINE_AA)
            continue
        tile = cv2.resize(puzzle.tiles[puzzle.order[pos]], (cr.w, cr.h), interpolation=cv2.INTER_AREA)
        img[cr.y:cr.y + cr.h, cr.x:cr.x + cr.w] = tile
    if solved_glow <= 0:                                   # grid lines (hidden once solved)
        for i in range(1, n):
            off = round(i * board.w / n)
            cv2.line(img, (board.x + off, board.y), (board.x + off, board.y + board.h), DARK, 2)
            cv2.line(img, (board.x, board.y + off), (board.x + board.w, board.y + off), DARK, 2)
    if hover_pos is not None:
        cr = _cell_rect(board, n, hover_pos)
        color = GREEN if drag_from is not None else YELLOW
        cv2.rectangle(img, (cr.x + 2, cr.y + 2), (cr.x + cr.w - 3, cr.y + cr.h - 3), color, 4, cv2.LINE_AA)
    if drag_from is not None and drag_cursor is not None:   # the tile follows the finger
        cr = _cell_rect(board, n, drag_from)
        s = int(cr.w * 1.1)
        tile = cv2.resize(puzzle.tiles[puzzle.order[drag_from]], (s, s), interpolation=cv2.INTER_LINEAR)
        tx, ty = int(drag_cursor[0] - s / 2), int(drag_cursor[1] - s / 2)
        fill_rect_alpha(img, tx + 10, ty + 12, s, s, BLACK, 0.45)            # drop shadow
        rgba = np.dstack([tile, np.full(tile.shape[:2], 255, np.uint8)])
        alpha_blend(img, rgba, tx, ty)
        cv2.rectangle(img, (tx, ty), (tx + s - 1, ty + s - 1), WHITE, 3, cv2.LINE_AA)
    if solved_glow > 0:
        g = int(6 + 10 * solved_glow)
        cv2.rectangle(img, (board.x - g // 2, board.y - g // 2),
                      (board.x + board.w + g // 2, board.y + board.h + g // 2), GREEN, g, cv2.LINE_AA)


# ----------------------------------------------------------------------------
# Buttons, rings, confetti
# ----------------------------------------------------------------------------
def draw_button(img: np.ndarray, r: Rect, label: str, color, progress: float = 0.0,
                hovered: bool = False, scale: float = 1.4) -> None:
    fill_rect_alpha(img, r.x, r.y, r.w, r.h, color, 0.9 if hovered else 0.65)
    if progress > 0:                                         # fills left -> right while holding
        fill_rect_alpha(img, r.x, r.y, int(r.w * min(1.0, progress)), r.h, WHITE, 0.45)
    cv2.rectangle(img, (r.x, r.y), (r.x + r.w, r.y + r.h), WHITE, 4 if hovered else 2, cv2.LINE_AA)
    draw_text(img, label, r.center, scale, WHITE, 3)


def draw_choice(img: np.ndarray, r: Rect, label: str, selected: bool, progress: float = 0.0,
                hovered: bool = False) -> None:
    """Grid-size choice: the selected one is solid GDG blue with a thick white border."""
    fill_rect_alpha(img, r.x, r.y, r.w, r.h, BLUE if selected else DARK,
                    0.95 if selected else (0.85 if hovered else 0.65))
    if progress > 0:
        fill_rect_alpha(img, r.x, r.y, int(r.w * min(1.0, progress)), r.h, WHITE, 0.4)
    border = WHITE if selected else (YELLOW if hovered else GRAY)
    cv2.rectangle(img, (r.x, r.y), (r.x + r.w, r.y + r.h), border, 4 if selected else 2, cv2.LINE_AA)
    draw_text(img, label, r.center, 0.95, WHITE, 3 if selected else 2)


def draw_progress_ring(img: np.ndarray, center, radius: int, progress: float, color=GREEN) -> None:
    cv2.circle(img, center, radius, BLACK, 10, cv2.LINE_AA)
    if progress > 0:
        cv2.ellipse(img, center, (radius, radius), -90, 0, 360 * min(1.0, progress), color, 7, cv2.LINE_AA)


class Confetti:
    """Simple falling squares in Google colours (deterministic with a seed)."""

    def __init__(self, width: int, height: int, count: int = 90, seed: int | None = None) -> None:
        rng = random.Random(seed)
        self.w, self.h = width, height
        self.parts = [(rng.uniform(0, width), rng.uniform(-height, 0), rng.uniform(140, 320),
                       rng.uniform(-40, 40), rng.choice(GOOGLE_COLORS), rng.randint(6, 12),
                       rng.uniform(0, math.tau)) for _ in range(count)]

    def draw(self, img: np.ndarray, t: float) -> None:
        for x0, y0, vy, vx, color, size, phase in self.parts:
            x = int((x0 + vx * t + 15 * math.sin(phase + 4 * t)) % self.w)
            y = int(y0 + vy * t)
            if 0 <= y < self.h:
                cv2.rectangle(img, (x, y), (x + size, y + size // 2 + 2), color, -1)


# ----------------------------------------------------------------------------
# GDG frame: load any transparent PNG, find its "window", compose the result
# ----------------------------------------------------------------------------
def to_bgra(img: np.ndarray) -> np.ndarray | None:
    """Normalize whatever cv2.imread(IMREAD_UNCHANGED) gave us to 8-bit BGRA.

    Returns None if the image has no alpha channel (an opaque frame would hide the photo).
    """
    if img.dtype == np.uint16:
        img = (img / 257).astype(np.uint8)
    if img.ndim == 2:                       # grayscale, no alpha
        return None
    if img.shape[2] == 4:
        return img
    if img.shape[2] == 2:                   # grayscale + alpha
        g, a = img[..., 0], img[..., 1]
        return np.dstack([g, g, g, a])
    return None


def load_bgra(path: Path) -> np.ndarray | None:
    raw = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    return to_bgra(raw) if raw is not None else None


def generated_frame(width: int, height: int, logo_path: Path | None = None) -> np.ndarray:
    """The GDG style from frame_style.py; falls back to a plain OpenCV border without Pillow."""
    try:
        from frame_style import build_frame
        return build_frame(width, height, logo_path)
    except ImportError:
        f = make_placeholder_frame(max(width, height))
        return cv2.resize(f, (width, height), interpolation=cv2.INTER_AREA)


def fit_live_frame(bgra: np.ndarray, width: int, height: int) -> np.ndarray:
    """Resize a user-supplied live-screen frame to the window size."""
    h, w = bgra.shape[:2]
    if abs(w / h - width / height) > 0.02:
        print(f"[frame] NOTE: live frame is {w}x{h} but the window is {width}x{height}; "
              "it will be stretched. Make it the same aspect ratio as the camera.")
    return cv2.resize(bgra, (width, height), interpolation=cv2.INTER_AREA)


def find_window(bgra: np.ndarray, alpha_threshold: int = 128, min_area_frac: float = 0.02):
    """Bounding box (x, y, w, h) of the frame's transparent "photo window".

    We threshold the alpha channel, then label connected transparent regions.
    The window is the region that contains the image centre if there is one,
    otherwise the largest region. Small transparent specks elsewhere in the
    artwork are ignored. Returns None if no usable transparent area exists.
    """
    mask = (bgra[..., 3] < alpha_threshold).astype(np.uint8)
    if not mask.any():
        return None
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    h, w = mask.shape
    centre_label = labels[h // 2, w // 2]
    if centre_label != 0:
        label = centre_label
    else:
        label = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    x, y, bw, bh, area = stats[label]
    if area < min_area_frac * h * w:
        return None
    return int(x), int(y), int(bw), int(bh)


def make_placeholder_frame(size: int = 1080) -> np.ndarray:
    """A simple 4-colour border + event text. NOT the official logo/frame.

    Generated in memory only; it is never written over assets/gdg_frame.png.
    """
    f = np.zeros((size, size, 4), np.uint8)
    t = max(8, size // 40)                       # coloured border thickness
    banner = size // 8                           # bottom text banner height

    def rect(x0, y0, x1, y1, bgr):
        f[y0:y1, x0:x1, :3] = bgr
        f[y0:y1, x0:x1, 3] = 255

    rect(0, 0, size, size, WHITE)                # white mat, window cut out below
    f[2 * t:size - banner, 2 * t:size - 2 * t, 3] = 0
    rect(0, 0, size, t, BLUE)                    # four Google colours around the edge
    rect(size - t, 0, size, size, RED)
    rect(0, size - t, size, size, YELLOW)
    rect(0, 0, t, size, GREEN)
    seg = (size - 4 * t) // 4                    # 4-colour strip above the banner
    for i, c in enumerate(GOOGLE_COLORS):
        x0 = 2 * t + i * seg
        x1 = size - 2 * t if i == 3 else x0 + seg
        rect(x0, size - banner, x1, size - banner + t // 2, c)
    bgr = np.ascontiguousarray(f[..., :3])
    label = "GDG on Campus " + EN_DASH + " Al-Aqsa University"
    scale = 1.0
    while text_size(label, scale, 2)[0] < size * 0.78 and scale < 6:   # fit the width
        scale += 0.05
    thick = max(2, int(scale * 1.6))
    draw_text(bgr, label, (size / 2, size - banner / 2 + t / 4), scale, DARK, thick, outline=0)
    f[..., :3] = bgr
    return f


@dataclass
class FrameOverlay:
    """The frame scaled to the output size, plus where the photo goes."""
    bgra: np.ndarray
    window: tuple[int, int, int, int]          # x, y, w, h of the transparent area
    is_placeholder: bool = False
    background = WHITE                         # shows through transparent areas outside the window

    @property
    def size(self) -> tuple[int, int]:
        return self.bgra.shape[1], self.bgra.shape[0]

    @classmethod
    def from_bgra(cls, bgra: np.ndarray, max_side: int, is_placeholder: bool = False) -> "FrameOverlay":
        h, w = bgra.shape[:2]
        s = max_side / max(w, h)                       # uniform scale: never stretch
        if abs(s - 1) > 1e-3:
            bgra = cv2.resize(bgra, (round(w * s), round(h * s)),
                              interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
        window = find_window(bgra)
        if window is None:
            print("[frame] WARNING: no transparent window found in the frame; "
                  "the photo is placed in the centre and may be covered.")
            fh, fw = bgra.shape[:2]
            window = (fw // 10, fh // 10, fw * 8 // 10, fh * 8 // 10)
        return cls(bgra, window, is_placeholder)

    @classmethod
    def load(cls, path: Path, max_side: int, logo_path: Path | None = None) -> "FrameOverlay":
        """Load any transparent PNG. If the file is missing, generate the GDG style
        in memory (nothing is written to disk, so a real frame is never overwritten)."""
        path = Path(path)
        if path.is_file():
            bgra = load_bgra(path)
            if bgra is not None:
                ov = cls.from_bgra(bgra, max_side)
                x, y, w, h = ov.window
                print(f"[frame] loaded {path.name}: {bgra.shape[1]}x{bgra.shape[0]} -> "
                      f"{ov.size[0]}x{ov.size[1]}, photo window {w}x{h} at ({x},{y})")
                return ov
            print(f"[frame] WARNING: {path} could not be read or has no alpha channel "
                  "(it must be a transparent PNG). Using a generated frame instead.")
        else:
            print(f"[frame] {path.name} not found - using a generated frame (in memory only).")
        return cls.from_bgra(generated_frame(max_side, max_side, logo_path), max_side, is_placeholder=True)

    def compose(self, face_bgr: np.ndarray, stats_text: str | None = None) -> np.ndarray:
        """face -> fitted into the window, frame alpha-blended on top, then small stats text."""
        w, h = self.size
        out = np.full((h, w, 3), self.background, np.uint8)
        x, y, ww, wh = self.window
        out[y:y + wh, x:x + ww] = cover_fit(face_bgr, ww, wh)
        alpha_blend(out, self.bgra)
        if stats_text:
            scale = max(0.5, ww / 1000)
            tw, th = text_size(stats_text, scale, 2)
            pad = int(14 * scale + 6)
            cx, cy = self._free_spot(tw + 2 * pad, th + 2 * pad)
            fill_rect_alpha(out, cx - tw // 2 - pad, cy - th // 2 - pad, tw + 2 * pad, th + 2 * pad, DARK, 0.6)
            draw_text(out, stats_text, (cx, cy), scale, WHITE, max(1, int(2 * scale)), outline=0)
        return out

    def _free_spot(self, bw: int, bh: int) -> tuple[int, int]:
        """Centre of a bw x bh box inside the window that no frame artwork covers.

        Scans upward from the bottom of the window, so the text sits near the
        chin/shirt and never on top of a logo, header or footer of ANY frame.
        """
        x, y, ww, wh = self.window
        cx = x + ww // 2
        x0, x1 = max(0, cx - bw // 2), min(self.bgra.shape[1], cx + bw // 2)
        alpha = self.bgra[..., 3]
        margin = max(10, wh // 30)
        lowest = y + wh - margin - bh
        for top in range(lowest, y + margin - 1, -max(2, bh // 8)):
            if alpha[top:top + bh, x0:x1].max() < 16:
                return cx, top + bh // 2
        return cx, lowest + bh // 2
