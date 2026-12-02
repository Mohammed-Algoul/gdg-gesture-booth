"""GDG Face Puzzle - entry point.

    python main.py                  # defaults from config.py
    python main.py --camera 1       # use the second camera
    python main.py --grid 4 --fullscreen
    python main.py --mouse          # start in mouse mode
"""
from __future__ import annotations

import argparse
import platform
import sys
import time

import cv2
import numpy as np

from config import CONFIG, Config


def parse_args(cfg: Config) -> Config:
    ap = argparse.ArgumentParser(description="GDG Face Puzzle")
    ap.add_argument("--camera", type=int, help=f"camera index (default {cfg.camera_index})")
    ap.add_argument("--grid", type=int, choices=range(2, 6), metavar="2-5", help="initial grid size N (NxN)")
    ap.add_argument("--width", type=int, help="camera width, e.g. 640")
    ap.add_argument("--height", type=int, help="camera height, e.g. 480")
    ap.add_argument("--backend", choices=["auto", "dshow", "msmf", "avfoundation", "any"])
    ap.add_argument("--mouse", action="store_true", help="start in mouse mode")
    ap.add_argument("--no-mirror", action="store_true", help="do not mirror the camera image")
    ap.add_argument("--fullscreen", action="store_true")
    a = ap.parse_args()
    if a.camera is not None: cfg.camera_index = a.camera
    if a.grid is not None: cfg.grid_size = a.grid
    if a.width: cfg.frame_width = a.width
    if a.height: cfg.frame_height = a.height
    if a.backend: cfg.camera_backend = a.backend
    if a.mouse: cfg.mouse_mode = True
    if a.no_mirror: cfg.mirror = False
    if a.fullscreen: cfg.start_fullscreen = True
    return cfg


def open_camera(cfg: Config) -> cv2.VideoCapture | None:
    """Try the platform's best backend first. DirectShow opens much faster than
    MSMF on many Windows laptops; AVFoundation is the native macOS backend."""
    names = {"dshow": cv2.CAP_DSHOW, "msmf": cv2.CAP_MSMF,
             "avfoundation": cv2.CAP_AVFOUNDATION, "any": cv2.CAP_ANY}
    if cfg.camera_backend != "auto":
        order = [names[cfg.camera_backend]]
    elif platform.system() == "Windows":
        order = [cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY]
    elif platform.system() == "Darwin":
        order = [cv2.CAP_AVFOUNDATION, cv2.CAP_ANY]
    else:
        order = [cv2.CAP_ANY]
    for backend in order:
        cap = cv2.VideoCapture(cfg.camera_index, backend)
        if not cap.isOpened():
            cap.release()
            continue
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg.frame_width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg.frame_height)
        ok, frame = cap.read()
        if ok and frame is not None:
            h, w = frame.shape[:2]
            print(f"[camera] index {cfg.camera_index} opened ({cap.getBackendName()}), {w}x{h}")
            if (w, h) != (cfg.frame_width, cfg.frame_height):
                print(f"[camera] NOTE: asked for {cfg.frame_width}x{cfg.frame_height}, got {w}x{h}")
                cfg.frame_width, cfg.frame_height = w, h     # layout follows the real size
            return cap
        cap.release()
    return None


def load_detectors(cfg: Config):
    """Load MediaPipe models. A missing model disables that feature instead of crashing."""
    face = hand = None
    try:
        from vision import FaceDetector, HandTracker
    except Exception as e:                      # mediapipe not installed / broken
        print(f"[vision] ERROR: cannot import MediaPipe ({e}). Running in mouse + SPACE mode.")
        return None, None
    try:
        face = FaceDetector(cfg.face_model_path, cfg.face_min_confidence)
    except Exception as e:
        print(f"[vision] Face detector disabled: {e}\n         Press SPACE to start a round instead.")
    try:
        hand = HandTracker(cfg.hand_model_path, cfg.hand_min_confidence)
    except Exception as e:
        print(f"[vision] Hand tracker disabled: {e}\n         Mouse mode only.")
    return face, hand


def error_screen(cfg: Config, lines: list[str]) -> np.ndarray:
    import render as R
    w, h = cfg.canvas_size
    img = np.full((h, w, 3), R.DARK, np.uint8)
    for i, line in enumerate(lines):
        R.draw_text(img, line, (w / 2, h * 0.35 + i * 44), 0.8 if i else 1.1, R.YELLOW if i == 0 else R.WHITE, 2)
    return img


def main() -> int:
    cfg = parse_args(CONFIG)
    cap = open_camera(cfg)
    cv2.namedWindow(cfg.window_name, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO)
    if cap is None:
        msg = [f"Camera {cfg.camera_index} could not be opened",
               "Close Zoom/Teams/OBS, check camera permissions,",
               "or try:  python main.py --camera 1", "Press any key to quit"]
        print("[camera] ERROR: " + msg[0])
        cv2.imshow(cfg.window_name, error_screen(cfg, msg))
        cv2.waitKey(0)
        return 1

    from game import Game
    face, hand = load_detectors(cfg)
    game = Game(cfg, face, hand)
    cv2.resizeWindow(cfg.window_name, *cfg.canvas_size)
    cv2.setMouseCallback(cfg.window_name, game.on_mouse)
    fullscreen = False

    def set_fullscreen(on: bool) -> None:
        cv2.setWindowProperty(cfg.window_name, cv2.WND_PROP_FULLSCREEN,
                              cv2.WINDOW_FULLSCREEN if on else cv2.WINDOW_NORMAL)

    if cfg.start_fullscreen:
        fullscreen = True
        set_fullscreen(True)

    failures = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                failures += 1
                if failures > 60:
                    print("[camera] ERROR: camera stopped sending frames.")
                    break
                time.sleep(0.01)
                continue
            failures = 0
            canvas = game.step(frame)
            cv2.imshow(cfg.window_name, canvas)
            action = game.handle_key(cv2.waitKey(1))
            if action == "quit":
                break
            if action == "fullscreen":
                fullscreen = not fullscreen
                set_fullscreen(fullscreen)
            # closing the window with the X button
            if cv2.getWindowProperty(cfg.window_name, cv2.WND_PROP_VISIBLE) < 1:
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()
        for d in (face, hand):
            if d is not None:
                d.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
