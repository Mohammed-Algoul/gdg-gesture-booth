"""All tunable settings in one place.

Edit the defaults below, or override the most common ones from the command line
(see `python main.py --help`). Paths are relative to this folder, so the game
works no matter which directory you launch it from.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


@dataclass
class Config:
    # --- Puzzle -------------------------------------------------------------
    grid_size: int = 3                 # default N x N; picked on the start screen (2x2 .. 5x5)
    grid_choices: tuple[int, ...] = (2, 3, 4, 5)   # picker buttons + keys 2-5; last choice is kept
    puzzle_size: int = 480             # captured face crop is resized to this (px, square)
    face_margin: float = 0.40          # extra space around the detected face box (0.40 = 40%)

    # --- Camera -------------------------------------------------------------
    camera_index: int = 0              # 0 = built-in webcam, 1/2... = external cameras
    camera_backend: str = "auto"       # "auto", "dshow", "msmf", "avfoundation", "any"
    frame_width: int = 640             # requested camera resolution
    frame_height: int = 480
    mirror: bool = True                # selfie view (moving your hand right moves it right on screen)
    display_height: int = 720          # drawing canvas height; width follows the camera's aspect
                                       # (640x480 -> 960x720, 1280x720 -> 1280x720)

    # --- Start + capture (nothing starts automatically: the player presses START)
    face_min_confidence: float = 0.6
    face_min_size: float = 0.18        # ignore faces smaller than this fraction of frame height
    countdown_seconds: int = 3
    capture_face_max_age: float = 0.5  # at capture time a face must have been seen this recently
    button_hold_seconds: float = 1.0   # pinch-hold on any on-screen button (START, grid size, YES/NO)

    # --- Hand / pinch ---------------------------------------------------------
    # Pinch ratio = distance(thumb tip, index tip) / hand size.
    # Pinched fingers ~0.05-0.2, relaxed open hand ~0.6-1.0.
    pinch_grab_threshold: float = 0.28     # ratio BELOW this -> grab
    pinch_release_threshold: float = 0.42  # ratio ABOVE this -> release (gap = hysteresis)
    pinch_grab_frames: int = 2             # consecutive frames needed to confirm a grab
    pinch_release_frames: int = 2          # consecutive frames needed to confirm a release
    hand_lost_grace_frames: int = 6        # keep holding a tile this many frames if the hand vanishes
    smoothing_alpha: float = 0.45          # EMA weight of the newest cursor sample (1.0 = no smoothing)
    hand_min_confidence: float = 0.5

    # --- Win / consent --------------------------------------------------------
    win_animation_seconds: float = 2.2
    consent_timeout_seconds: float = 30.0  # nobody answers -> treated as NO (nothing saved)
    saved_message_seconds: float = 2.5

    # --- Output ---------------------------------------------------------------
    # The final photo takes the frame's own aspect ratio; its LONGEST side is
    # scaled to output_size (never stretched). The placeholder frame is square.
    output_size: int = 1080
    output_dir: Path = field(default_factory=lambda: BASE_DIR / "captures")
    frame_path: Path = field(default_factory=lambda: BASE_DIR / "assets" / "gdg_frame.png")
    logo_path: Path = field(default_factory=lambda: BASE_DIR / "assets" / "gdg_logo.png")
    # Frame drawn around the live game screen. If this file exists it is used
    # (any transparent PNG, resized to the window); otherwise the GDG style is
    # generated in memory at window size, so it always matches the camera aspect.
    show_live_frame: bool = True
    live_frame_path: Path = field(default_factory=lambda: BASE_DIR / "assets" / "gdg_frame_live.png")

    # --- Models -----------------------------------------------------------------
    face_model_path: Path = field(
        default_factory=lambda: BASE_DIR / "models" / "blaze_face_short_range.tflite")
    hand_model_path: Path = field(
        default_factory=lambda: BASE_DIR / "models" / "hand_landmarker.task")

    # --- UI -------------------------------------------------------------------
    window_name: str = "GDG Face Puzzle"
    start_fullscreen: bool = False
    show_fps: bool = True
    mouse_mode: bool = False               # start in mouse mode (toggle with M)

    @property
    def canvas_size(self) -> tuple[int, int]:
        """(width, height) of everything we draw."""
        return (round(self.display_height * self.frame_width / self.frame_height), self.display_height)


CONFIG = Config()
