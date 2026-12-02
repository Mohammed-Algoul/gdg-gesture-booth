"""Synthetic inputs for tests and the headless demo (no camera needed).

* synthetic_camera_frame(): a cartoon "person" so the puzzle tiles look distinct.
* synthetic_hand(): 21 plausible hand landmarks whose pinch point (midway
  between thumb tip and index tip) is exactly at (cx, cy), with a chosen
  pinch ratio. That lets tests drive the real gesture code precisely.
* FakeFaceDetector / FakeHandTracker / SimClock: drop-in replacements for the
  MediaPipe wrappers and time.monotonic.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from vision import FaceBox


def synthetic_camera_frame(width: int = 640, height: int = 480) -> tuple[np.ndarray, FaceBox]:
    """Returns (BGR frame, normalized face box). Left-right symmetric, so the box
    is the same before and after the game mirrors the frame."""
    y, x = np.mgrid[0:height, 0:width].astype(np.float32)
    img = np.zeros((height, width, 3), np.uint8)
    img[..., 0] = (120 + 80 * (y / height)).astype(np.uint8)               # blue-ish wall gradient
    img[..., 1] = (90 + 60 * np.abs(np.sin(x / width * math.pi * 3))).astype(np.uint8)
    img[..., 2] = (60 + 40 * (x / width)).astype(np.uint8)
    for i in range(0, width, 64):                                           # vertical stripes
        cv2.rectangle(img, (i, 0), (i + 20, height), (200, 170, 120), -1)
    cx, cy = width // 2, int(height * 0.45)
    fw, fh = int(width * 0.16), int(height * 0.26)                          # face half-sizes
    cv2.ellipse(img, (cx, height + 40), (int(fw * 2.2), int(fh * 1.6)), 0, 180, 360, (52, 168, 83), -1)  # shirt
    cv2.rectangle(img, (cx - fw // 3, cy + fh - 10), (cx + fw // 3, cy + fh + 40), (150, 185, 225), -1)   # neck
    cv2.ellipse(img, (cx, cy - fh // 3), (int(fw * 1.15), int(fh * 1.0)), 0, 0, 360, (40, 40, 70), -1)   # hair
    cv2.ellipse(img, (cx, cy), (fw, fh), 0, 0, 360, (150, 190, 235), -1)                                   # skin
    cv2.ellipse(img, (cx, cy - fh + 18), (fw, fh // 3), 0, 180, 360, (40, 40, 70), -1)                    # fringe
    for s in (-1, 1):
        ex = cx + s * fw // 2
        cv2.ellipse(img, (ex, cy - fh // 6), (fw // 5, fh // 9), 0, 0, 360, (255, 255, 255), -1)
        cv2.circle(img, (ex, cy - fh // 6), fh // 12, (60, 40, 20), -1)
        cv2.line(img, (ex - fw // 5, cy - fh // 3), (ex + fw // 5, cy - fh // 3 - 4), (40, 40, 70), 4)   # brows
        cv2.circle(img, (cx + s * int(fw * 0.62), cy + fh // 4), fh // 9, (140, 150, 240), -1)         # cheeks
        cv2.ellipse(img, (cx + s * fw, cy), (fw // 8, fh // 6), 0, 0, 360, (140, 180, 225), -1)         # ears
    cv2.line(img, (cx, cy - fh // 10), (cx - 6, cy + fh // 6), (110, 140, 200), 3)                       # nose
    cv2.ellipse(img, (cx, cy + fh // 3), (fw // 2, fh // 5), 0, 10, 170, (50, 50, 180), 5)               # smile
    box = FaceBox((cx - fw) / width, (cy - fh * 0.75) / height, 2 * fw / width, fh * 1.75 / height, 0.95)
    return img, box


# hand template in "palm units" (wrist -> middle knuckle = 1.0), pinch point at the origin
_BASE = {0: (0.40, 1.60), 1: (0.05, 1.35), 2: (-0.20, 1.05), 5: (0.05, 0.62),
         9: (0.40, 0.60), 13: (0.62, 0.66), 17: (0.80, 0.78)}
_UP = {9: (0.42, -0.25), 13: (0.66, -0.12), 17: (0.88, 0.10)}       # straight fingertips


def synthetic_hand(cx: float, cy: float, size: float = 120.0, ratio: float = 0.8) -> list[tuple[float, float]]:
    """21 (x, y) pixel landmarks. size = palm length in px; ratio = pinch ratio."""
    gap = ratio                                         # hand_size == 1 palm unit by construction
    thumb_tip, index_tip = (0.0, gap / 2), (0.0, -gap / 2)
    pts: dict[int, tuple[float, float]] = dict(_BASE)

    def chain(first: int, base, tip, bend: float = 0.06):
        for k, t in enumerate((1 / 3, 2 / 3, 1.0)):
            px = base[0] + (tip[0] - base[0]) * t - bend * math.sin(math.pi * t)
            py = base[1] + (tip[1] - base[1]) * t
            pts[first + k] = (px, py) if t < 1 else tip

    chain(2, pts[1], thumb_tip, bend=-0.10)             # 2,3,4  thumb (2 is overwritten = fine)
    pts[2] = _BASE[2]
    chain(6, pts[5], index_tip)                         # 6,7,8  index
    for base_id, tip in _UP.items():                    # middle, ring, pinky
        chain(base_id + 1, pts[base_id], tip, bend=0.0)
    return [(cx + pts[i][0] * size, cy + pts[i][1] * size) for i in range(21)]


class FakeFaceDetector:
    def __init__(self, box: FaceBox | None) -> None:
        self.box = box

    def detect(self, frame):
        return [] if self.box is None else [self.box]

    def close(self):
        pass


class FakeHandTracker:
    """Returns whatever landmarks the script set (canvas pixels -> normalized)."""

    def __init__(self, canvas_w: int, canvas_h: int) -> None:
        self.w, self.h = canvas_w, canvas_h
        self.pts_px: list[tuple[float, float]] | None = None

    def detect(self, frame):
        if self.pts_px is None:
            return None
        return [(x / self.w, y / self.h) for x, y in self.pts_px]

    def close(self):
        pass


class SimClock:
    def __init__(self, t: float = 1000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt
