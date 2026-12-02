"""Turn raw hand landmarks into clean GRAB / DRAG / RELEASE events.

No OpenCV and no MediaPipe in here - just geometry and a tiny state machine,
so it can be tested with synthetic landmark sequences.

Landmarks are a sequence of 21 (x, y) points in *pixels* (MediaPipe hand
topology: 0 = wrist, 4 = thumb tip, 8 = index tip, 9 = middle-finger MCP...).
Pixels, not normalized coordinates, because normalized x and y are scaled
differently on a 4:3 image, which would distort distances.

Why so much machinery for a pinch?
* Landmarks jitter by a few pixels every frame. A single threshold makes the
  pinch flicker on/off when your fingers are near it -> tiles drop randomly.
  -> HYSTERESIS: grab below one threshold, release only above a higher one.
* A single noisy frame can still cross a threshold.
  -> DEBOUNCE: require k consecutive frames to confirm a change.
* MediaPipe sometimes loses the hand for a frame or two (motion blur).
  -> GRACE PERIOD: keep holding the tile for a few frames before dropping it.
* The cursor shakes. -> EMA smoothing: s = a*new + (1-a)*s.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Sequence

Point = tuple[float, float]

WRIST, THUMB_TIP, INDEX_MCP, INDEX_TIP, MIDDLE_MCP, PINKY_MCP = 0, 4, 5, 8, 9, 17


def _dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def hand_size(lm: Sequence[Point]) -> float:
    """A scale reference that does not change when you pinch.

    Wrist -> middle-finger knuckle (palm length). When the palm is tilted away
    from the camera that length shrinks in 2D, so we also look at palm width
    (index knuckle -> pinky knuckle, ~0.75x palm length) and take the max.
    """
    return max(_dist(lm[WRIST], lm[MIDDLE_MCP]), 1.2 * _dist(lm[INDEX_MCP], lm[PINKY_MCP]), 1e-6)


def pinch_ratio(lm: Sequence[Point]) -> float:
    """Thumb-tip to index-tip distance divided by hand size.

    Dividing by hand size makes the value the same whether you stand close to
    the camera (big hand in pixels) or far away (small hand).
    """
    return _dist(lm[THUMB_TIP], lm[INDEX_TIP]) / hand_size(lm)


def pinch_point(lm: Sequence[Point]) -> Point:
    """The cursor: midway between thumb tip and index tip."""
    (x1, y1), (x2, y2) = lm[THUMB_TIP], lm[INDEX_TIP]
    return ((x1 + x2) / 2.0, (y1 + y2) / 2.0)


class EMA:
    """Exponential moving average for 2D points."""

    def __init__(self, alpha: float) -> None:
        if not 0.0 < alpha <= 1.0:
            raise ValueError("alpha must be in (0, 1]")
        self.alpha = alpha
        self.value: Point | None = None

    def update(self, p: Point) -> Point:
        if self.value is None:
            self.value = p                      # first sample: no lag
        else:
            a = self.alpha
            self.value = (a * p[0] + (1 - a) * self.value[0],
                          a * p[1] + (1 - a) * self.value[1])
        return self.value

    def reset(self) -> None:
        self.value = None


class PinchState(Enum):
    IDLE = "IDLE"            # hand open (or no hand)
    GRABBING = "GRABBING"    # pinch confirmed, holding
    RELEASED = "RELEASED"    # pinch just ended (lasts exactly one update, then IDLE)


class EventType(Enum):
    NONE = "NONE"            # nothing happening (hovering or no hand)
    GRAB = "GRAB"            # pinch started this frame
    DRAG = "DRAG"            # still pinching
    RELEASE = "RELEASE"      # pinch ended this frame


@dataclass
class GestureEvent:
    type: EventType
    state: PinchState
    cursor: Point | None     # smoothed cursor (None if we have never seen a hand)
    ratio: float | None      # raw pinch ratio this frame (None if no hand)
    hand_visible: bool


class PinchTracker:
    """IDLE -> GRABBING -> RELEASED -> IDLE, with hysteresis + debounce + grace."""

    def __init__(self, grab_threshold: float = 0.28, release_threshold: float = 0.42,
                 grab_frames: int = 2, release_frames: int = 2,
                 lost_grace_frames: int = 6, smoothing_alpha: float = 0.45) -> None:
        if grab_threshold >= release_threshold:
            raise ValueError("grab_threshold must be smaller than release_threshold (hysteresis)")
        self.grab_threshold = grab_threshold
        self.release_threshold = release_threshold
        self.grab_frames = max(1, grab_frames)
        self.release_frames = max(1, release_frames)
        self.lost_grace_frames = max(0, lost_grace_frames)
        self.ema = EMA(smoothing_alpha)
        self.reset()

    def reset(self) -> None:
        self.state = PinchState.IDLE
        self._below = 0        # consecutive frames under grab threshold
        self._above = 0        # consecutive frames over release threshold
        self._lost = 0         # consecutive frames with no hand
        self.ema.reset()

    @property
    def is_grabbing(self) -> bool:
        return self.state is PinchState.GRABBING

    def update(self, landmarks: Sequence[Point] | None) -> GestureEvent:
        if self.state is PinchState.RELEASED:
            self.state = PinchState.IDLE

        # ---- no hand this frame ------------------------------------------------
        if landmarks is None:
            self._lost += 1
            self._below = self._above = 0
            if self.state is PinchState.GRABBING:
                if self._lost > self.lost_grace_frames:
                    self.state = PinchState.RELEASED
                    ev = GestureEvent(EventType.RELEASE, self.state, self.ema.value, None, False)
                    self.ema.reset()
                    return ev
                # keep holding at the last known position
                return GestureEvent(EventType.DRAG, self.state, self.ema.value, None, False)
            self.ema.reset()   # so the cursor does not "fly in" from the old spot later
            return GestureEvent(EventType.NONE, self.state, None, None, False)

        # ---- hand visible --------------------------------------------------------
        self._lost = 0
        ratio = pinch_ratio(landmarks)
        cursor = self.ema.update(pinch_point(landmarks))

        if self.state is PinchState.IDLE:
            self._below = self._below + 1 if ratio < self.grab_threshold else 0
            if self._below >= self.grab_frames:
                self.state = PinchState.GRABBING
                self._below = self._above = 0
                return GestureEvent(EventType.GRAB, self.state, cursor, ratio, True)
            return GestureEvent(EventType.NONE, self.state, cursor, ratio, True)

        # GRABBING
        self._above = self._above + 1 if ratio > self.release_threshold else 0
        if self._above >= self.release_frames:
            self.state = PinchState.RELEASED
            self._below = self._above = 0
            return GestureEvent(EventType.RELEASE, self.state, cursor, ratio, True)
        return GestureEvent(EventType.DRAG, self.state, cursor, ratio, True)
