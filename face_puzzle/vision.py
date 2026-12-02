"""Thin wrappers around the MediaPipe Tasks API (FaceDetector + HandLandmarker).

Everything MediaPipe-specific lives here, so the rest of the game only sees
plain Python data:
* FaceDetector.detect(frame)  -> list[FaceBox]   (normalized 0..1 coordinates)
* HandTracker.detect(frame)   -> list of 21 (x, y) normalized points, or None

We use RunningMode.VIDEO: MediaPipe then reuses information from the previous
frame (e.g. it tracks the hand instead of re-detecting it from scratch), which
is faster and steadier than IMAGE mode. VIDEO mode requires strictly increasing
timestamps, which _Clock guarantees.

Models are loaded from local files only - nothing is downloaded at runtime.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


@dataclass
class FaceBox:
    x: float        # left, normalized 0..1
    y: float        # top
    w: float
    h: float
    score: float

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.w / 2, self.y + self.h / 2)


class _Clock:
    """Monotonic millisecond timestamps, strictly increasing (VIDEO mode needs this)."""

    def __init__(self) -> None:
        self._t0 = time.monotonic()
        self._last = -1

    def next_ms(self) -> int:
        ms = int((time.monotonic() - self._t0) * 1000)
        if ms <= self._last:
            ms = self._last + 1
        self._last = ms
        return ms


def square_crop(w: int, h: int) -> tuple[int, int, int]:
    """(x, y, side) of the square region searched for faces: centred for
    landscape frames, top-aligned for portrait ones (faces are near the top)."""
    side = min(w, h)
    return (w - side) // 2, 0, side


def _require(path: Path) -> str:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(
            f"Model file not found: {path}\n"
            f"Run:  python scripts/download_models.py   (needs internet once)")
    return str(path)


def _to_mp_image(frame_bgr: np.ndarray):
    import mediapipe as mp
    rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
    return mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))


class FaceDetector:
    def __init__(self, model_path: Path, min_confidence: float = 0.6) -> None:
        from mediapipe.tasks.python import BaseOptions, vision
        options = vision.FaceDetectorOptions(
            base_options=BaseOptions(model_asset_path=_require(model_path)),
            running_mode=vision.RunningMode.VIDEO,
            min_detection_confidence=min_confidence,
        )
        self._detector = vision.FaceDetector.create_from_options(options)
        self._clock = _Clock()

    def detect(self, frame_bgr: np.ndarray) -> list[FaceBox]:
        """BlazeFace (short range) squeezes the image into 128x128, so on a wide
        frame a person standing back becomes too small to detect. We look at a
        SQUARE crop instead (centred; top-aligned for portrait frames)."""
        h, w = frame_bgr.shape[:2]
        x0, y0, side = square_crop(w, h)
        crop = np.ascontiguousarray(frame_bgr[y0:y0 + side, x0:x0 + side])
        result = self._detector.detect_for_video(_to_mp_image(crop), self._clock.next_ms())
        faces = []
        for det in result.detections:
            bb = det.bounding_box                     # pixels in the crop
            score = det.categories[0].score if det.categories else 0.0
            faces.append(FaceBox((x0 + bb.origin_x) / w, (y0 + bb.origin_y) / h,
                                 bb.width / w, bb.height / h, score))
        return faces

    def close(self) -> None:
        self._detector.close()


class HandTracker:
    def __init__(self, model_path: Path, min_confidence: float = 0.5) -> None:
        from mediapipe.tasks.python import BaseOptions, vision
        options = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=_require(model_path)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=1,                              # track ONE hand
            min_hand_detection_confidence=min_confidence,
            min_hand_presence_confidence=min_confidence,
            min_tracking_confidence=min_confidence,
        )
        self._landmarker = vision.HandLandmarker.create_from_options(options)
        self._clock = _Clock()

    def detect(self, frame_bgr: np.ndarray) -> list[tuple[float, float]] | None:
        result = self._landmarker.detect_for_video(_to_mp_image(frame_bgr), self._clock.next_ms())
        if not result.hand_landmarks:
            return None
        return [(lm.x, lm.y) for lm in result.hand_landmarks[0]]

    def close(self) -> None:
        self._landmarker.close()


# 21-point hand skeleton (same topology MediaPipe documents). Kept here as plain
# data so render.py does not need to import MediaPipe.
HAND_CONNECTIONS: tuple[tuple[int, int], ...] = (
    (0, 1), (1, 2), (2, 3), (3, 4),            # thumb
    (0, 5), (5, 6), (6, 7), (7, 8),            # index
    (5, 9), (9, 10), (10, 11), (11, 12),       # middle
    (9, 13), (13, 14), (14, 15), (15, 16),     # ring
    (13, 17), (17, 18), (18, 19), (19, 20),    # pinky
    (0, 17),                                   # palm base
)
