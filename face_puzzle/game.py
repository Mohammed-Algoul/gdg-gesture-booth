"""The game state machine: ATTRACT -> COUNTDOWN -> PLAY -> WIN -> CONSENT -> ATTRACT.

The Game never touches the camera or the window directly. main.py feeds it one
camera frame at a time (`step`) plus keyboard/mouse events, and shows the
returned canvas. Because detectors and the clock are injected, the very same
class runs in the headless demo and in the tests with fake inputs.
"""
from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

import render as R
from config import Config
from gestures import EventType, PinchTracker
from puzzle import Puzzle, tile_index_from_point


class State(Enum):
    ATTRACT = "ATTRACT"
    COUNTDOWN = "COUNTDOWN"
    PLAY = "PLAY"
    WIN = "WIN"
    CONSENT = "CONSENT"


# ----------------------------------------------------------------------------
# Helpers (pure, unit-testable)
# ----------------------------------------------------------------------------
def crop_square(frame: np.ndarray, box_px: tuple[float, float, float, float],
                margin: float) -> np.ndarray:
    """Square crop around a face box (x, y, w, h in pixels) with `margin` on every side.

    margin=0.4 adds 40% of the face size on each side (side = 1.8x face size),
    which brings hair and chin into the picture. The crop is shifted (not
    squashed) to stay inside the frame.
    """
    H, W = frame.shape[:2]
    x, y, w, h = box_px
    side = int(round(max(w, h) * (1 + 2 * margin)))
    side = max(16, min(side, W, H))
    cx, cy = x + w / 2, y + h / 2 - 0.08 * h          # slightly up: more hair, less neck
    x0 = int(round(min(max(cx - side / 2, 0), W - side)))
    y0 = int(round(min(max(cy - side / 2, 0), H - side)))
    return frame[y0:y0 + side, x0:x0 + side].copy()


class DragController:
    """Shared grab/drag/drop logic for BOTH hand and mouse input.

    GRAB over a tile picks it up, RELEASE over another tile swaps the two.
    Releasing outside the board, or on the same tile, cancels (no move counted).
    """

    def __init__(self) -> None:
        self.drag_from: int | None = None

    def reset(self) -> None:
        self.drag_from = None

    def update(self, puzzle: Puzzle, board: R.Rect, event: EventType,
               pos: tuple[float, float] | None) -> bool:
        """Returns True if this event produced a swap."""
        idx = None if pos is None else tile_index_from_point(
            pos[0], pos[1], board.x, board.y, board.w, puzzle.n)
        if event is EventType.GRAB:
            self.drag_from = idx
        elif event is EventType.RELEASE:
            src, self.drag_from = self.drag_from, None
            if src is not None and idx is not None:
                return puzzle.swap_positions(src, idx)
        return False


@dataclass
class _Toast:
    text: str
    until: float
    color: tuple = R.WHITE


# ----------------------------------------------------------------------------
# The game
# ----------------------------------------------------------------------------
class Game:
    def __init__(self, cfg: Config, face_detector=None, hand_tracker=None,
                 frame_overlay: R.FrameOverlay | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 rng: random.Random | None = None,
                 now_datetime: Callable[[], datetime] = datetime.now) -> None:
        self.cfg = cfg
        self.face_detector = face_detector
        self.hand_tracker = hand_tracker
        self.overlay = frame_overlay or R.FrameOverlay.load(cfg.frame_path, cfg.output_size, cfg.logo_path)
        self.clock = clock
        self.rng = rng or random.Random()
        self.now_datetime = now_datetime
        self.W, self.H = cfg.canvas_size
        self.mouse_mode = cfg.mouse_mode or hand_tracker is None
        self.grid_size = cfg.grid_size
        self.tracker = PinchTracker(cfg.pinch_grab_threshold, cfg.pinch_release_threshold,
                                    cfg.pinch_grab_frames, cfg.pinch_release_frames,
                                    cfg.hand_lost_grace_frames, cfg.smoothing_alpha)
        self.drag = DragController()
        self.live_frame = self._load_live_frame() if cfg.show_live_frame else None
        self._live_overlay = R.SparseOverlay(self.live_frame) if self.live_frame is not None else None
        # keep the UI clear of the frame's border and header pill
        from frame_style import header_metrics
        hm = header_metrics(self.W, self.H)
        self.inset = hm["border"] + 14                      # distance from the window edge
        self.top = hm["pill_bottom"] + 12                   # first free y below the header pill
        side = int(min(self.H - self.top - self.inset - 10, self.W - 2 * self.inset))
        self.board = R.Rect((self.W - side) // 2, self.top + 6, side, side)
        # mouse state (filled by on_mouse)
        self._mouse_pos: tuple[float, float] | None = None
        self._mouse_down = False
        self._mouse_events: list[EventType] = []
        # misc
        self.toast: _Toast | None = None
        self.last_saved: Path | None = None
        self._last_t: float | None = None
        self.fps = 0.0
        self._cooldown_until = 0.0
        self._reset_round()
        self.state = State.ATTRACT

    def _load_live_frame(self) -> np.ndarray:
        path = Path(self.cfg.live_frame_path)
        if path.is_file():
            bgra = R.load_bgra(path)
            if bgra is not None:
                return R.fit_live_frame(bgra, self.W, self.H)
            print(f"[frame] WARNING: {path} is not a transparent PNG - using the generated style.")
        return R.generated_frame(self.W, self.H, self.cfg.logo_path)

    # ------------------------------------------------------------------ lifecycle
    def _reset_round(self) -> None:
        self.puzzle: Puzzle | None = None
        self.final_image: np.ndarray | None = None
        self.face_box = None            # last face box (pixels in the clean frame)
        self._prev_face = None
        self._steady_since: float | None = None
        self._last_face_seen = 0.0
        self._manual_start = False
        self.play_start = self.win_start = self.consent_start = 0.0
        self.elapsed_final = 0.0
        self._flash_until = 0.0
        self._hold_button: str | None = None
        self._hold_start = 0.0
        self._armed = False
        self.drag.reset()
        self.tracker.reset()
        self._confetti = None

    def restart(self) -> None:
        """Back to the attract screen, discarding the current round (nothing is saved)."""
        self._reset_round()
        self.state = State.ATTRACT

    def _toast(self, text: str, seconds: float, color=R.WHITE) -> None:
        self.toast = _Toast(text, self.clock() + seconds, color)

    # ------------------------------------------------------------------ input
    def handle_key(self, key: int) -> str | None:
        """Returns "quit" or "fullscreen" for main.py to act on, else None."""
        if key < 0:
            return None
        k = chr(key & 0xFF).lower() if (key & 0xFF) < 128 else ""
        if key in (27,) or k == "q":
            return "quit"
        if k == "f":
            return "fullscreen"
        if k == "r":
            self.restart()
            self._toast("Restarted", 1.2)
        elif k == "m":
            if self.hand_tracker is None:
                self.mouse_mode = True
                self._toast("Hand model not available - mouse mode only", 2.5, R.YELLOW)
            else:
                self.mouse_mode = not self.mouse_mode
                self._toast("Mouse mode ON" if self.mouse_mode else "Hand mode ON", 1.5)
            self.drag.reset()
            self.tracker.reset()
            self._mouse_events.clear()
        elif k == " " and self.state is State.ATTRACT:
            self._start_countdown(manual=True)
        elif k in "23456" and k:
            self.grid_size = int(k)
            self._toast(f"Grid {k}x{k} (next round)", 1.5)
        elif self.state is State.CONSENT and k in ("y", "n"):
            self._answer_consent(k == "y")
        return None

    def on_mouse(self, event: int, x: int, y: int, flags: int = 0, param=None) -> None:
        """cv2.setMouseCallback-compatible handler (coordinates = canvas pixels)."""
        self._mouse_pos = (float(x), float(y))
        if event == cv2.EVENT_LBUTTONDOWN:
            self._mouse_down = True
            self._mouse_events.append(EventType.GRAB)
        elif event == cv2.EVENT_LBUTTONUP:
            self._mouse_down = False
            self._mouse_events.append(EventType.RELEASE)

    def _pointer_events(self, hand_px) -> tuple[list[EventType], tuple[float, float] | None, bool]:
        """Unify mouse and hand into: (events this frame, cursor, is-pressed)."""
        if self.mouse_mode:
            events = self._mouse_events or [EventType.DRAG if self._mouse_down else EventType.NONE]
            self._mouse_events = []
            return events, self._mouse_pos, self._mouse_down
        ev = self.tracker.update(hand_px)
        self._last_ratio = ev.ratio
        return [ev.type], ev.cursor, self.tracker.is_grabbing

    # ------------------------------------------------------------------ main step
    def step(self, frame_bgr: np.ndarray) -> np.ndarray:
        now = self.clock()
        if self._last_t is not None and now > self._last_t:
            self.fps = 0.9 * self.fps + 0.1 * (1.0 / (now - self._last_t)) if self.fps else 1.0 / (now - self._last_t)
        self._last_t = now

        frame = cv2.flip(frame_bgr, 1) if self.cfg.mirror else frame_bgr
        canvas = cv2.resize(frame, (self.W, self.H), interpolation=cv2.INTER_LINEAR)
        self._last_ratio = None

        hand_px = None
        if self.state in (State.PLAY, State.WIN, State.CONSENT) and not self.mouse_mode \
                and self.hand_tracker is not None:
            pts = self.hand_tracker.detect(frame)
            if pts is not None:
                hand_px = [(x * self.W, y * self.H) for x, y in pts]

        handler = {State.ATTRACT: self._attract, State.COUNTDOWN: self._countdown,
                   State.PLAY: self._play, State.WIN: self._win, State.CONSENT: self._consent}
        handler[self.state](canvas, frame, hand_px, now)
        self._draw_overlay(canvas, now)
        return canvas

    # ------------------------------------------------------------------ states
    def _detect_one_face(self, frame):
        """Returns (faces_considered, the single face box in pixels or None)."""
        if self.face_detector is None:
            return [], None
        H, W = frame.shape[:2]
        faces = [f for f in self.face_detector.detect(frame)
                 if f.h >= self.cfg.face_min_size and f.score >= self.cfg.face_min_confidence]
        if len(faces) != 1:
            return faces, None
        f = faces[0]
        return faces, (f.x * W, f.y * H, f.w * W, f.h * H)

    def _draw_face_box(self, canvas, box, frame_shape, color, progress=None, min_ring_y=0):
        sx, sy = self.W / frame_shape[1], self.H / frame_shape[0]
        x, y, w, h = box
        p0, p1 = (int(x * sx), int(y * sy)), (int((x + w) * sx), int((y + h) * sy))
        cv2.rectangle(canvas, p0, p1, color, 3, cv2.LINE_AA)
        if progress is not None:
            c = ((p0[0] + p1[0]) // 2, max(min_ring_y, p0[1] - 30))
            R.draw_progress_ring(canvas, c, 18, progress)

    def _attract(self, canvas, frame, hand_px, now):
        faces, box = self._detect_one_face(frame)
        cooling = now < self._cooldown_until
        progress = 0.0
        if box is not None and not cooling:
            x, y, w, h = box
            c = (x + w / 2, y + h / 2)
            if self._prev_face is not None:
                pc = self._prev_face
                jump = math.hypot(c[0] - pc[0], c[1] - pc[1]) / max(w, h)
                if jump > self.cfg.face_steady_tolerance:
                    self._steady_since = now
            if self._steady_since is None:
                self._steady_since = now
            self._prev_face = c
            self.face_box = box
            progress = (now - self._steady_since) / self.cfg.face_steady_seconds
        else:
            self._prev_face = None
            self._steady_since = None

        band_bottom = self.top + int(self.H * 0.13)
        R.fill_rect_alpha(canvas, 0, 0, self.W, band_bottom, R.DARK, 0.55)
        if box is not None:
            self._draw_face_box(canvas, box, frame.shape, R.GRAY if cooling else R.GREEN,
                                None if cooling else min(1.0, progress), min_ring_y=band_bottom + 26)
        R.draw_text(canvas, "GDG Face Puzzle", (self.W / 2, self.top + self.H * 0.05), 1.8, R.WHITE, 3)
        for i, c in enumerate(R.GOOGLE_COLORS):                 # small colour bar
            bw = int(self.W * 0.06)
            x0 = self.W // 2 - 2 * bw + i * bw
            y0 = self.top + int(self.H * 0.095)
            cv2.rectangle(canvas, (x0, y0), (x0 + bw, y0 + 7), c, -1)
        if cooling:
            msg = f"Next player in {math.ceil(self._cooldown_until - now)}..."
        elif self.face_detector is None:
            msg = "Press SPACE to start"
        elif len(faces) > 1:
            msg = "One face at a time, please"
        elif box is not None:
            msg = "Hold still..."
        else:
            msg = "Show your face to start"
        R.draw_text(canvas, msg, (self.W / 2, self.H * 0.74), 1.3, R.YELLOW, 2)
        R.draw_text(canvas, f"{self.grid_size}x{self.grid_size} puzzle", (self.W / 2, self.H * 0.80),
                    0.7, R.WHITE, 1)
        if box is not None and progress >= 1.0:
            self._start_countdown(manual=False)

    def _start_countdown(self, manual: bool) -> None:
        self.state = State.COUNTDOWN
        self._manual_start = manual or self.face_detector is None
        self.countdown_start = self.clock()
        self._last_face_seen = self.countdown_start

    def _countdown(self, canvas, frame, hand_px, now):
        if not self._manual_start:
            _, box = self._detect_one_face(frame)
            if box is not None:
                self.face_box = box
                self._last_face_seen = now
                self._draw_face_box(canvas, box, frame.shape, R.YELLOW)
            elif now - self._last_face_seen > 1.0:              # walked away: start over
                self.restart()
                self._toast("Face lost - try again", 1.5, R.YELLOW)
                return
        remaining = self.cfg.countdown_seconds - (now - self.countdown_start)
        if remaining <= 0:
            self._capture(frame, now)
            self._play(canvas, frame, None, now)
            return
        n = math.ceil(remaining)
        frac = remaining - math.floor(remaining) if remaining % 1 else 1.0
        scale = 4.0 + 2.5 * frac                                # each number shrinks in
        R.draw_text(canvas, str(n), (self.W / 2, self.H / 2), scale, R.WHITE, 10)
        R.draw_text(canvas, "Get ready!", (self.W / 2, self.H * 0.85), 1.4, R.YELLOW, 2)

    def _capture(self, frame, now) -> None:
        H, W = frame.shape[:2]
        if self.face_box is not None:
            crop = crop_square(frame, self.face_box, self.cfg.face_margin)
        else:                                                   # manual start without a face
            side = int(min(W, H) * 0.85)
            crop = frame[(H - side) // 2:(H - side) // 2 + side, (W - side) // 2:(W - side) // 2 + side].copy()
        n = self.grid_size
        size = (self.cfg.puzzle_size // n) * n                  # divisible by n -> equal tiles
        image = cv2.resize(crop, (size, size), interpolation=cv2.INTER_CUBIC)
        self.puzzle = Puzzle(image, n, self.rng)
        self.state = State.PLAY
        self.play_start = now
        self._flash_until = now + 0.3
        self.drag.reset()
        self.tracker.reset()

    def _play(self, canvas, frame, hand_px, now):
        events, cursor, pressed = self._pointer_events(hand_px)
        swapped = False
        for ev in events:
            swapped |= self.drag.update(self.puzzle, self.board, ev, cursor)
        hover = None if cursor is None else tile_index_from_point(
            cursor[0], cursor[1], self.board.x, self.board.y, self.board.w, self.puzzle.n)

        R.dim(canvas, 0.35)
        R.draw_board(canvas, self.puzzle, self.board, hover, self.drag.drag_from,
                     cursor if self.drag.drag_from is not None else None)
        self._draw_play_hud(canvas, now - self.play_start)
        self._draw_hand_and_cursor(canvas, hand_px, cursor, pressed)

        if now < self._flash_until:                             # camera "flash"
            R.fill_rect_alpha(canvas, 0, 0, self.W, self.H, R.WHITE, (self._flash_until - now) / 0.3)
        if swapped and self.puzzle.is_solved():
            self.state = State.WIN
            self.win_start = now
            self.elapsed_final = now - self.play_start
            self.drag.reset()
            self._confetti = R.Confetti(self.W, self.H, seed=self.rng.randint(0, 10**6))

    def _draw_play_hud(self, canvas, elapsed):
        x0, y0 = self.inset, self.board.y + 30
        side_w = self.board.x - x0
        thumb = max(60, min(side_w - 18, int(self.H * 0.24)))
        if side_w > 80:
            ref = cv2.resize(self.puzzle.solved_image(), (thumb, thumb), interpolation=cv2.INTER_AREA)
            R.fill_rect_alpha(canvas, x0 - 6, y0 - 30, thumb + 12, thumb + 36, R.DARK, 0.8)
            R.draw_text(canvas, "Target", (x0 + thumb / 2, y0 - 15), 0.6, R.WHITE, 1, outline=0)
            canvas[y0:y0 + thumb, x0:x0 + thumb] = ref
            y = y0 + thumb + 40
            for label, value in (("Moves", str(self.puzzle.moves)), ("Time", R.format_time(elapsed)),
                                 ("In place", f"{self.puzzle.correct_count()}/{self.puzzle.n ** 2}")):
                R.draw_text(canvas, label, (x0, y), 0.6, R.GRAY, 1, anchor="left")
                R.draw_text(canvas, value, (x0, y + 30), 1.1, R.WHITE, 2, anchor="left")
                y += 72
        rx = self.board.x + self.board.w + 18
        if self.W - rx > 100:
            tips = (["Click + drag", "a tile to", "swap it"] if self.mouse_mode else
                    ["Pinch to grab", "Move to drag", "Open to drop"])
            for i, t in enumerate(tips + ["", "R  restart", "M  mouse mode"]):
                R.draw_text(canvas, t, (rx, self.board.y + 30 + i * 30), 0.55, R.WHITE, 1, anchor="left")

    def _draw_hand_and_cursor(self, canvas, hand_px, cursor, pressed):
        if hand_px is not None:
            R.draw_hand(canvas, hand_px)
        if cursor is not None and (hand_px is not None or self.mouse_mode or pressed):
            prog = None
            if self._last_ratio is not None and not pressed:   # how close we are to a pinch
                g, rl = self.cfg.pinch_grab_threshold, self.cfg.pinch_release_threshold * 2
                prog = max(0.0, min(1.0, (rl - self._last_ratio) / (rl - g)))
            R.draw_cursor(canvas, cursor, pressed, prog)

    def _win(self, canvas, frame, hand_px, now):
        t = now - self.win_start
        events, cursor, pressed = self._pointer_events(hand_px)   # keep the tracker in sync
        R.dim(canvas, 0.55)
        R.draw_board(canvas, self.puzzle, self.board, solved_glow=0.5 + 0.5 * math.sin(t * 6))
        self._confetti.draw(canvas, t)
        pop = min(1.0, t / 0.35)
        scale = 1.0 + 1.6 * (1 - (1 - pop) ** 3) + 0.08 * math.sin(t * 8)
        R.draw_text(canvas, "Completed!", (self.W / 2, self.H / 2), scale, R.YELLOW, 6)
        R.draw_text(canvas, f"{R.format_time(self.elapsed_final)}  |  {self.puzzle.moves} moves",
                    (self.W / 2, self.H / 2 + 80), 1.1, R.WHITE, 2)
        if hand_px is not None:
            R.draw_hand(canvas, hand_px)
        if t >= self.cfg.win_animation_seconds:
            stats = f"Solved in {R.format_time(self.elapsed_final)}  |  {self.puzzle.moves} moves"
            self.final_image = self.overlay.compose(self.puzzle.solved_image(), stats)
            self.state = State.CONSENT
            self.consent_start = now
            self._armed = False
            self._hold_button = None
            self._mouse_events.clear()

    def consent_buttons(self) -> dict[str, R.Rect]:
        bw, bh = int(self.W * 0.2), int(self.H * 0.14)
        x = int(self.W * 0.74) - bw // 2
        return {"yes": R.Rect(x, int(self.H * 0.42), bw, bh),
                "no": R.Rect(x, int(self.H * 0.61), bw, bh)}

    def _consent(self, canvas, frame, hand_px, now):
        events, cursor, pressed = self._pointer_events(hand_px)
        buttons = self.consent_buttons()
        hovered = next((k for k, r in buttons.items() if r.contains(cursor)), None)

        if self.mouse_mode:
            if EventType.GRAB in events and hovered:            # a click answers immediately
                self._answer_consent(hovered == "yes")
                return
        else:
            if not pressed:
                self._armed = True                              # must OPEN the hand first
            if self._armed and pressed and hovered:
                if self._hold_button != hovered:
                    self._hold_button, self._hold_start = hovered, now
                elif now - self._hold_start >= self.cfg.consent_hold_seconds:
                    self._answer_consent(hovered == "yes")
                    return
            else:
                self._hold_button = None

        R.dim(canvas, 0.65)
        fh, fw = self.final_image.shape[:2]
        box_h, box_w = self.H - self.top - self.inset, int(self.W * 0.52)
        s = min(box_w / fw, box_h / fh)
        pw, ph = int(fw * s), int(fh * s)
        px, py = self.inset + (box_w - pw) // 2, self.top + (box_h - ph) // 2
        canvas[py:py + ph, px:px + pw] = cv2.resize(self.final_image, (pw, ph), interpolation=cv2.INTER_AREA)
        cv2.rectangle(canvas, (px - 2, py - 2), (px + pw + 1, py + ph + 1), R.WHITE, 2)

        rx = int(self.W * 0.74)
        R.draw_text(canvas, "Save photo?", (rx, self.top + self.H * 0.05), 1.5, R.WHITE, 3)
        hint = "Click YES / NO" if self.mouse_mode else "Pinch-hold on YES / NO"
        R.draw_text(canvas, hint, (rx, self.top + self.H * 0.12), 0.65, R.YELLOW, 1)
        R.draw_text(canvas, "(or press Y / N)", (rx, self.top + self.H * 0.17), 0.6, R.WHITE, 1)
        for key, rect in buttons.items():
            prog = (now - self._hold_start) / self.cfg.consent_hold_seconds if self._hold_button == key else 0
            R.draw_button(canvas, rect, key.upper(), R.GREEN if key == "yes" else R.RED, prog, hovered == key)
        left = self.cfg.consent_timeout_seconds - (now - self.consent_start)
        R.draw_text(canvas, "Nothing is saved unless you choose YES", (rx, self.H * 0.83), 0.5, R.WHITE, 1)
        R.draw_text(canvas, f"Skipping in {max(0, math.ceil(left))}s", (rx, self.H * 0.88), 0.5, R.GRAY, 1)
        self._draw_hand_and_cursor(canvas, hand_px, cursor, pressed)
        if left <= 0:
            self._answer_consent(False, timed_out=True)

    def _answer_consent(self, yes: bool, timed_out: bool = False) -> None:
        if self.state is not State.CONSENT:
            return
        if yes and self.final_image is not None:
            path = self.save_final()
            self._toast(f"Saved: {path.name}", self.cfg.saved_message_seconds, R.GREEN)
        else:
            self._toast("No answer - photo discarded" if timed_out else "Not saved - photo discarded",
                        self.cfg.saved_message_seconds, R.WHITE)
        self.restart()
        self._cooldown_until = self.clock() + self.cfg.next_player_cooldown

    def save_final(self) -> Path:
        """Write the framed photo. ONLY called after an explicit YES."""
        out_dir = Path(self.cfg.output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = "GDG_FacePuzzle_" + self.now_datetime().strftime("%Y%m%d_%H%M%S")
        path, i = out_dir / f"{stem}.png", 1
        while path.exists():                       # two saves in the same second
            path, i = out_dir / f"{stem}_{i}.png", i + 1
        if not cv2.imwrite(str(path), self.final_image):
            raise OSError(f"could not write {path}")
        self.last_saved = path
        return path

    # ------------------------------------------------------------------ overlay
    def _draw_overlay(self, canvas, now):
        if self.toast and now < self.toast.until:
            y = self.H - self.inset - 60
            R.fill_rect_alpha(canvas, self.inset, y, self.W - 2 * self.inset, 50, R.DARK, 0.85)
            R.draw_text(canvas, self.toast.text, (self.W / 2, y + 25), 0.8, self.toast.color, 2)
        if self._live_overlay is not None:
            self._live_overlay.apply(canvas)
        mode = "MOUSE" if self.mouse_mode else "HAND"
        R.draw_text(canvas, mode, (self.W - self.inset, self.inset + 10), 0.5,
                    R.YELLOW if self.mouse_mode else R.WHITE, 1, anchor="right")
        if self.cfg.show_fps and self.fps:
            R.draw_text(canvas, f"{self.fps:4.1f} FPS", (self.inset, self.inset + 10), 0.5, R.WHITE, 1,
                        anchor="left")
