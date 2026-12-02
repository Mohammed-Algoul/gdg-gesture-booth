"""Run the REAL game code without a camera and save key frames as PNGs.

    python scripts/headless_demo.py                 # synthetic face + simulated hand
    python scripts/headless_demo.py --image me.jpg  # your photo as the "camera" (real FaceDetector)

The camera is replaced by a still image, MediaPipe by fakes (unless --image is
given, then the real face detector runs on it), and time by a simulated clock
at 30 FPS. A scripted hand pinches, drags and drops tiles until the puzzle is
solved, then pinch-holds YES. Output goes to demo_output/.
"""
from __future__ import annotations

import argparse
import random
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

import render as R  # noqa: E402
from config import Config  # noqa: E402
from game import Game, State  # noqa: E402
from synthetic import (FakeFaceDetector, FakeHandTracker, SimClock,  # noqa: E402
                       synthetic_camera_frame, synthetic_hand)

FPS = 30
DT = 1.0 / FPS


class Demo:
    def __init__(self, out: Path, image: Path | None, grid: int) -> None:
        self.out = out
        out.mkdir(parents=True, exist_ok=True)
        self.cfg = Config(grid_size=grid, output_dir=out)
        if image:
            frame = cv2.imread(str(image))
            if frame is None:
                raise SystemExit(f"cannot read {image}")
            s = 640 / frame.shape[1]
            self.frame = cv2.resize(frame, (640, round(frame.shape[0] * s)))
            self.cfg.frame_height = self.frame.shape[0]
            from vision import FaceDetector
            face = FaceDetector(self.cfg.face_model_path, self.cfg.face_min_confidence)
        else:
            self.frame, box = synthetic_camera_frame(self.cfg.frame_width, self.cfg.frame_height)
            face = FakeFaceDetector(box)
        W, H = self.cfg.canvas_size
        self.hand = FakeHandTracker(W, H)
        self.clock = SimClock()
        self.game = Game(self.cfg, face, self.hand, clock=self.clock, rng=random.Random(7),
                         now_datetime=lambda: datetime(2026, 12, 2, 18, 30, 0))
        self.canvas = None
        self.cursor = (W * 0.5, H * 0.5)

    def tick(self, n: int = 1) -> None:
        for _ in range(n):
            self.canvas = self.game.step(self.frame)
            self.clock.advance(DT)

    def snap(self, name: str) -> None:
        cv2.imwrite(str(self.out / name), self.canvas)
        print(f"  wrote {name}  (state={self.game.state.value})")

    def hand_at(self, p, ratio: float) -> None:
        self.cursor = p
        self.hand.pts_px = synthetic_hand(p[0], p[1], size=110, ratio=ratio)

    def move(self, to, frames: int, ratio: float, snap_at: int | None = None, name: str = "") -> None:
        x0, y0 = self.cursor
        for i in range(1, frames + 1):
            t = i / frames
            t = t * t * (3 - 2 * t)                                    # ease in/out
            self.hand_at((x0 + (to[0] - x0) * t, y0 + (to[1] - y0) * t), ratio)
            self.tick()
            if snap_at == i:
                self.snap(name)

    def cell_center(self, pos: int):
        b, n = self.game.board, self.game.puzzle.n
        cell = b.w / n
        r, c = divmod(pos, n)
        return (b.x + (c + 0.5) * cell, b.y + (r + 0.5) * cell)

    def drag(self, src: int, dst: int, snap_mid: str | None = None) -> None:
        self.move(self.cell_center(src), 14, 0.85)                    # hover, hand open
        self.tick(6)
        self.move(self.cell_center(src), 6, 0.08)                     # pinch -> GRAB
        self.move(self.cell_center(dst), 20, 0.10,                    # drag while pinched
                  snap_at=12 if snap_mid else None, name=snap_mid or "")
        self.tick(4)
        self.move(self.cell_center(dst), 5, 0.85)                     # open -> RELEASE (swap)

    def run(self) -> None:
        g = self.game
        print("START SCREEN (waits for START)")
        self.tick(int(FPS * 2))
        assert g.state is State.ATTRACT, "must not start automatically"
        b = g.start_buttons()
        self.hand_at(b["g4"].center, 0.85)
        self.move(b["g4"].center, 10, 0.85)
        self.move(b["g4"].center, int(FPS * 0.7), 0.08)      # pinch-hold on 4x4 (in progress)
        self.snap("01_start_screen.png")
        self.move(b["g4"].center, int(FPS * 0.5), 0.08)
        assert g.grid_size == 4
        self.move(b["g3"].center, 12, 0.85)                  # back to 3x3
        self.move(b["g3"].center, int(FPS * 1.2), 0.08)
        assert g.grid_size == 3
        self.move(b["start"].center, 15, 0.85)
        self.move(b["start"].center, int(FPS * 1.2), 0.08)    # pinch-hold START
        self.hand.pts_px = None
        print("COUNTDOWN")
        assert g.state is State.COUNTDOWN
        self.tick(int(FPS * 0.4))
        self.snap("02_countdown.png")
        while g.state is State.COUNTDOWN:
            self.tick()
        print(f"PLAY  (initial order {g.puzzle.order})")
        self.hand_at(self.cell_center(0), 0.85)
        self.tick(int(FPS * 0.5))
        self.snap("03_shuffled.png")

        first = True
        while not g.puzzle.is_solved():
            order = g.puzzle.order
            target = next(i for i, t in enumerate(order) if t != i)  # first wrong slot
            src = order.index(target)                                # where its tile is
            before = g.puzzle.moves
            self.drag(src, target, "04_mid_drag.png" if first else None)
            assert g.puzzle.moves == before + 1, "drag did not produce a swap"
            first = False
            if g.state is not State.PLAY:
                break
        print(f"WIN   (moves={g.puzzle.moves})")
        self.solved_face = g.puzzle.solved_image()
        self.hand.pts_px = None
        self.tick(int(FPS * 0.7))
        self.snap("05_completed.png")
        while g.state is State.WIN:
            self.tick()
        print("CONSENT")
        yes = g.consent_buttons()["yes"].center
        self.move(yes, 15, 0.85)
        self.tick(5)
        self.move(yes, 4, 0.08)                                      # start pinch-hold
        self.tick(int(FPS * 0.5))
        self.snap("06_consent_hold_yes.png")
        while g.state is State.CONSENT:
            self.tick()
        assert g.last_saved is not None and g.last_saved.exists(), "YES did not save"
        shutil.move(g.last_saved, self.out / "07_final_result.png")   # keep one copy only
        print(f"  saved (after YES): {g.last_saved.name}")
        self.hand.pts_px = None
        self.tick(3)
        self.snap("08_back_to_start.png")
        self.tick(int(FPS * 5))
        assert g.state is State.ATTRACT, "a new round must wait for START"


def checkerboard_preview(bgra: np.ndarray) -> np.ndarray:
    h, w = bgra.shape[:2]
    y, x = np.mgrid[0:h, 0:w]
    cb = np.where(((x // 32 + y // 32) % 2)[..., None] == 0, 210, 150).astype(np.uint8).repeat(3, 2)
    a = bgra[..., 3:4] / 255.0
    return (bgra[..., :3] * a + cb * (1 - a)).astype(np.uint8)


def nonsquare_frame_test(out: Path, face: np.ndarray) -> None:
    """A portrait (1080x1350) frame with an off-centre window: the face must be
    fitted into the window without stretching."""
    from frame_style import build_frame
    f = build_frame(1080, 1350)
    f[1050:1350, :, :3] = (255, 255, 255)        # pretend the official art has a solid footer
    f[1050:1350, :, 3] = 255
    bgr = np.ascontiguousarray(f[..., :3])
    R.draw_text(bgr, "(test: solid footer art)", (540, 1200), 1.5, R.DARK, 2, outline=0)
    f[..., :3] = bgr
    ov = R.FrameOverlay.from_bgra(f, 1080)
    x, y, w, h = ov.window
    img = ov.compose(face, "Solved in 0:42  |  12 moves")
    cv2.imwrite(str(out / "09_nonsquare_frame_test.png"), img)
    print(f"  wrote 09_nonsquare_frame_test.png  (frame {ov.size[0]}x{ov.size[1]}, window {w}x{h} at {x},{y})")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", type=Path, help="use a real photo instead of the synthetic face")
    ap.add_argument("--grid", type=int, default=3)
    ap.add_argument("--out", type=Path, default=ROOT / "demo_output")
    a = ap.parse_args()
    for old in a.out.glob("*.png"):
        old.unlink()
    demo = Demo(a.out, a.image, a.grid)
    demo.run()
    cv2.imwrite(str(a.out / "frame_photo_preview.png"), checkerboard_preview(demo.game.overlay.bgra))
    cv2.imwrite(str(a.out / "frame_live_preview.png"), checkerboard_preview(demo.game.live_frame))
    nonsquare_frame_test(a.out, demo.solved_face)
    if hasattr(demo.game.face_detector, "close"):
        demo.game.face_detector.close()
    print(f"done -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
