"""End-to-end state machine tests with fake camera/detectors and a simulated clock."""
import random
from datetime import datetime

import cv2
import numpy as np
import pytest

import render as R
from config import Config
from game import DragController, Game, State, crop_square
from gestures import EventType
from puzzle import Puzzle
from synthetic import FakeFaceDetector, FakeHandTracker, SimClock, synthetic_camera_frame, synthetic_hand

DT = 1 / 30


@pytest.fixture
def setup(tmp_path):
    cfg = Config(output_dir=tmp_path / "captures")
    frame, box = synthetic_camera_frame(cfg.frame_width, cfg.frame_height)
    clock = SimClock()
    W, H = cfg.canvas_size
    hand = FakeHandTracker(W, H)
    overlay = R.FrameOverlay.from_bgra(R.generated_frame(400, 400), 400)
    game = Game(cfg, FakeFaceDetector(box), hand, overlay, clock=clock, rng=random.Random(3),
                now_datetime=lambda: datetime(2026, 1, 2, 3, 4, 5))
    return cfg, game, frame, clock, hand


def run(game, frame, clock, seconds):
    for _ in range(max(1, int(seconds / DT))):
        canvas = game.step(frame)
        clock.advance(DT)
    return canvas


def to_play(game, frame, clock):
    run(game, frame, clock, 2.0)
    assert game.state is State.ATTRACT                   # never starts on its own
    game.handle_key(ord(" "))                            # START
    assert game.state is State.COUNTDOWN
    run(game, frame, clock, game.cfg.countdown_seconds + 0.1)
    assert game.state is State.PLAY


def cell(game, pos):
    b, n = game.board, game.puzzle.n
    c = b.w / n
    r, k = divmod(pos, n)
    return (b.x + (k + 0.5) * c, b.y + (r + 0.5) * c)


def mouse_drag(game, frame, clock, src, dst):
    x, y = cell(game, src)
    game.on_mouse(cv2.EVENT_LBUTTONDOWN, int(x), int(y))
    run(game, frame, clock, DT)
    x, y = cell(game, dst)
    game.on_mouse(cv2.EVENT_MOUSEMOVE, int(x), int(y))
    run(game, frame, clock, DT)
    game.on_mouse(cv2.EVENT_LBUTTONUP, int(x), int(y))
    run(game, frame, clock, DT)


def solve_with_mouse(game, frame, clock):
    while game.state is State.PLAY:
        order = game.puzzle.order
        target = next(i for i, t in enumerate(order) if t != i)
        mouse_drag(game, frame, clock, order.index(target), target)


def test_canvas_size(setup):
    cfg, game, frame, clock, _ = setup
    assert run(game, frame, clock, DT).shape == (cfg.canvas_size[1], cfg.canvas_size[0], 3)


def test_no_face_stays_in_attract(setup):
    cfg, game, frame, clock, _ = setup
    game.face_detector = FakeFaceDetector(None)
    run(game, frame, clock, 3)
    assert game.state is State.ATTRACT


def test_two_faces_do_not_start(setup):
    cfg, game, frame, clock, _ = setup
    box = game.face_detector.box
    game.face_detector.detect = lambda f: [box, box]
    run(game, frame, clock, 3)
    assert game.state is State.ATTRACT


def test_full_flow_with_mouse_and_yes_saves(setup):
    cfg, game, frame, clock, _ = setup
    game.mouse_mode = True
    to_play(game, frame, clock)
    assert game.puzzle.image.shape == (480, 480, 3)
    assert not game.puzzle.is_solved()
    solve_with_mouse(game, frame, clock)
    assert game.state is State.WIN
    assert not list(cfg.output_dir.glob("*")) if cfg.output_dir.exists() else True
    run(game, frame, clock, cfg.win_animation_seconds + 0.1)
    assert game.state is State.CONSENT
    assert not cfg.output_dir.exists()                   # nothing saved before consent
    game.handle_key(ord("y"))
    files = list(cfg.output_dir.glob("*.png"))
    assert [f.name for f in files] == ["GDG_FacePuzzle_20260102_030405.png"]
    saved = cv2.imread(str(files[0]))
    assert saved.shape == (400, 400, 3)                  # frame overlay size
    assert game.state is State.ATTRACT


def test_no_saves_nothing(setup):
    cfg, game, frame, clock, _ = setup
    game.mouse_mode = True
    to_play(game, frame, clock)
    solve_with_mouse(game, frame, clock)
    run(game, frame, clock, cfg.win_animation_seconds + 0.1)
    game.handle_key(ord("n"))
    assert game.state is State.ATTRACT
    assert not cfg.output_dir.exists()


def test_consent_timeout_saves_nothing(setup):
    cfg, game, frame, clock, _ = setup
    game.mouse_mode = True
    to_play(game, frame, clock)
    solve_with_mouse(game, frame, clock)
    run(game, frame, clock, cfg.win_animation_seconds + 0.1)
    run(game, frame, clock, cfg.consent_timeout_seconds + 0.5)
    assert game.state is State.ATTRACT
    assert not cfg.output_dir.exists()


def test_hand_pinch_drag_swaps_and_pinch_hold_yes(setup):
    cfg, game, frame, clock, hand = setup
    to_play(game, frame, clock)

    def hand_at(p, ratio, frames):
        for _ in range(frames):
            hand.pts_px = synthetic_hand(p[0], p[1], 110, ratio)
            run(game, frame, clock, DT)

    while game.state is State.PLAY:
        order = game.puzzle.order
        target = next(i for i, t in enumerate(order) if t != i)
        src, before = order.index(target), game.puzzle.moves
        hand_at(cell(game, src), 0.85, 10)
        hand_at(cell(game, src), 0.08, 4)
        assert game.drag.drag_from == src
        a, b = cell(game, src), cell(game, target)
        for i in range(1, 11):
            hand_at((a[0] + (b[0] - a[0]) * i / 10, a[1] + (b[1] - a[1]) * i / 10), 0.08, 1)
        hand_at(b, 0.85, 4)
        assert game.puzzle.moves == before + 1
    assert game.state is State.WIN
    hand.pts_px = None
    run(game, frame, clock, cfg.win_animation_seconds + 0.1)
    assert game.state is State.CONSENT
    yes = game.consent_buttons()["yes"].center
    hand_at(yes, 0.85, 10)
    hand_at(yes, 0.08, int(cfg.button_hold_seconds * 0.5 * 30))
    assert game.state is State.CONSENT                   # half the hold time: not yet
    hand_at(yes, 0.08, int(cfg.button_hold_seconds * 0.6 * 30) + 2)
    assert game.state is State.ATTRACT
    assert len(list(cfg.output_dir.glob("*.png"))) == 1


def test_pinch_already_held_when_consent_opens_does_not_count(setup):
    """A pinch that started before the consent screen must not answer it (needs a fresh pinch)."""
    cfg, game, frame, clock, hand = setup
    game.mouse_mode = True
    to_play(game, frame, clock)
    solve_with_mouse(game, frame, clock)
    game.mouse_mode = False
    yes = game.consent_buttons()["yes"].center
    hand.pts_px = synthetic_hand(yes[0], yes[1], 110, 0.08)   # pinching through WIN -> CONSENT
    run(game, frame, clock, cfg.win_animation_seconds + 0.1 + cfg.button_hold_seconds * 2)
    assert game.state is State.CONSENT
    assert not cfg.output_dir.exists()


def test_restart_key_discards_round(setup):
    cfg, game, frame, clock, _ = setup
    to_play(game, frame, clock)
    game.handle_key(ord("r"))
    assert game.state is State.ATTRACT and game.puzzle is None


def test_keys_quit_and_fullscreen(setup):
    _, game, *_ = setup
    assert game.handle_key(ord("q")) == "quit"
    assert game.handle_key(27) == "quit"
    assert game.handle_key(ord("f")) == "fullscreen"
    assert game.handle_key(-1) is None


def test_grid_size_key_sets_the_next_round(setup):
    cfg, game, frame, clock, _ = setup
    game.handle_key(ord("4"))
    to_play(game, frame, clock)
    assert game.puzzle.n == 4 and len(game.puzzle.tiles) == 16


def test_mouse_mode_toggle(setup):
    _, game, *_ = setup
    assert not game.mouse_mode
    game.handle_key(ord("m"))
    assert game.mouse_mode
    game.handle_key(ord("m"))
    assert not game.mouse_mode


def test_no_hand_model_forces_mouse_mode(tmp_path):
    cfg = Config(output_dir=tmp_path)
    frame, box = synthetic_camera_frame()
    g = Game(cfg, FakeFaceDetector(box), None, R.FrameOverlay.from_bgra(R.generated_frame(200, 200), 200),
             clock=SimClock())
    assert g.mouse_mode
    g.handle_key(ord("m"))
    assert g.mouse_mode


def test_start_without_face_model_captures_centre(tmp_path):
    cfg = Config(output_dir=tmp_path)
    frame, _ = synthetic_camera_frame()
    clock = SimClock()
    g = Game(cfg, None, None, R.FrameOverlay.from_bgra(R.generated_frame(200, 200), 200), clock=clock)
    run(g, frame, clock, 2)
    assert g.state is State.ATTRACT
    g.handle_key(ord(" "))
    run(g, frame, clock, cfg.countdown_seconds + 0.2)
    assert g.state is State.PLAY


def test_drag_controller_cancel_cases():
    p = Puzzle(np.zeros((90, 90, 3), np.uint8), 3, random.Random(0))
    board = R.Rect(0, 0, 90, 90)
    d = DragController()
    order = list(p.order)
    d.update(p, board, EventType.GRAB, (5, 5))
    assert d.update(p, board, EventType.RELEASE, (200, 200)) is False   # dropped outside
    d.update(p, board, EventType.GRAB, (5, 5))
    assert d.update(p, board, EventType.RELEASE, (6, 6)) is False       # same tile
    d.update(p, board, EventType.GRAB, (200, 5))                        # grabbed outside
    assert d.update(p, board, EventType.RELEASE, (5, 5)) is False
    assert p.order == order and p.moves == 0
    d.update(p, board, EventType.GRAB, (5, 5))
    assert d.update(p, board, EventType.RELEASE, (85, 85)) is True
    assert p.order[0] == order[8] and p.order[8] == order[0] and p.moves == 1


def test_crop_square_with_margin_and_clamping():
    frame = np.arange(480 * 640, dtype=np.uint32).reshape(480, 640)
    c = crop_square(frame, (270, 190, 100, 100), 0.4)
    assert c.shape == (180, 180)                         # 100 * (1 + 2*0.4)
    c = crop_square(frame, (0, 0, 100, 100), 0.4)        # face in the corner: shifted inside
    assert c.shape == (180, 180) and c[0, 0] == 0
    c = crop_square(frame, (100, 0, 400, 400), 0.4)      # too big: clamped to frame height
    assert c.shape == (480, 480)


def test_face_search_square_crop():
    from vision import square_crop
    assert square_crop(1280, 720) == (280, 0, 720)      # landscape: centred
    assert square_crop(640, 800) == (0, 0, 640)         # portrait: top-aligned
    assert square_crop(640, 480) == (80, 0, 480)


# ---------------------------------------------------------------- start screen
def hand_at(game, frame, clock, hand, p, ratio, seconds):
    for _ in range(max(1, int(seconds / DT))):
        hand.pts_px = synthetic_hand(p[0], p[1], 110, ratio) if p else None
        run(game, frame, clock, DT)


def test_never_starts_automatically_with_a_steady_face(setup):
    cfg, game, frame, clock, _ = setup
    run(game, frame, clock, 10)
    assert game.state is State.ATTRACT


def test_mouse_click_on_start_works_in_hand_mode(setup):
    cfg, game, frame, clock, _ = setup
    assert not game.mouse_mode
    x, y = game.start_buttons()["start"].center
    game.on_mouse(cv2.EVENT_LBUTTONDOWN, x, y)
    run(game, frame, clock, DT)
    assert game.state is State.COUNTDOWN


def test_pinch_hold_on_start_needs_open_hand_then_about_a_second(setup):
    cfg, game, frame, clock, hand = setup
    start = game.start_buttons()["start"].center
    hand_at(game, frame, clock, hand, start, 0.08, 2)        # appears already pinched: not armed
    assert game.state is State.ATTRACT
    hand_at(game, frame, clock, hand, start, 0.85, 0.3)      # open: armed
    hand_at(game, frame, clock, hand, start, 0.08, cfg.button_hold_seconds * 0.6)
    assert game.state is State.ATTRACT
    assert game.hold_progress("start", clock()) > 0.3
    hand_at(game, frame, clock, hand, start, 0.08, cfg.button_hold_seconds * 0.6)
    assert game.state is State.COUNTDOWN


def test_grid_picker_keys_click_and_pinch_hold(setup):
    cfg, game, frame, clock, hand = setup
    run(game, frame, clock, DT)
    game.handle_key(ord("4"))
    assert game.grid_size == 4
    game.handle_key(ord("6"))                                # not offered
    assert game.grid_size == 4
    x, y = game.start_buttons()["g2"].center
    game.on_mouse(cv2.EVENT_LBUTTONDOWN, x, y)
    run(game, frame, clock, DT)
    game.on_mouse(cv2.EVENT_LBUTTONUP, x, y)
    assert game.grid_size == 2
    g5 = game.start_buttons()["g5"].center
    hand_at(game, frame, clock, hand, g5, 0.85, 0.3)
    hand_at(game, frame, clock, hand, g5, 0.08, cfg.button_hold_seconds + 0.2)
    assert game.grid_size == 5
    assert game.state is State.ATTRACT                       # choosing a size never starts a round
    game.handle_key(ord(" "))
    run(game, frame, clock, cfg.countdown_seconds + 0.2)
    assert game.puzzle.n == 5


def test_grid_choice_is_remembered_for_the_next_player(setup):
    cfg, game, frame, clock, _ = setup
    game.mouse_mode = True
    game.handle_key(ord("4"))
    to_play(game, frame, clock)
    solve_with_mouse(game, frame, clock)
    run(game, frame, clock, cfg.win_animation_seconds + 0.1)
    game.handle_key(ord("n"))
    assert game.state is State.ATTRACT and game.grid_size == 4


def test_no_face_at_capture_goes_back_without_capturing(setup):
    cfg, game, frame, clock, _ = setup
    game.face_detector.box = None
    game.handle_key(ord(" "))
    run(game, frame, clock, cfg.countdown_seconds + 0.3)
    assert game.state is State.ATTRACT
    assert game.puzzle is None
    assert game.toast.text == "No face detected - please try again"
    run(game, frame, clock, 5)
    assert game.state is State.ATTRACT                      # and waits there


def test_face_gone_at_the_end_of_the_countdown_is_rejected(setup):
    cfg, game, frame, clock, _ = setup
    box = game.face_detector.box
    game.handle_key(ord(" "))
    run(game, frame, clock, 1.0)
    game.face_detector.box = None
    run(game, frame, clock, cfg.countdown_seconds)
    assert game.state is State.ATTRACT
    game.face_detector.box = box


def test_face_appearing_late_in_the_countdown_is_fine(setup):
    cfg, game, frame, clock, _ = setup
    box = game.face_detector.box
    game.face_detector.box = None
    game.handle_key(ord(" "))
    run(game, frame, clock, cfg.countdown_seconds - 0.4)
    game.face_detector.box = box
    run(game, frame, clock, 0.6)
    assert game.state is State.PLAY


def test_after_yes_start_screen_waits_and_held_pinch_does_not_press_start(setup):
    cfg, game, frame, clock, hand = setup
    game.mouse_mode = True
    to_play(game, frame, clock)
    solve_with_mouse(game, frame, clock)
    game.mouse_mode = False
    run(game, frame, clock, cfg.win_animation_seconds + 0.1)
    yes = game.consent_buttons()["yes"].center
    hand_at(game, frame, clock, hand, yes, 0.85, 0.3)
    hand_at(game, frame, clock, hand, yes, 0.08, cfg.button_hold_seconds + 0.2)
    assert len(list(cfg.output_dir.glob("*.png"))) == 1
    assert game.state is State.ATTRACT
    hand_at(game, frame, clock, hand, game.start_buttons()["start"].center, 0.08, 3)   # same pinch
    assert game.state is State.ATTRACT
    hand.pts_px = None
    run(game, frame, clock, 10)
    assert game.state is State.ATTRACT


def test_start_buttons_layout(setup):
    _, game, *_ = setup
    b = game.start_buttons()
    assert b["g2"].x < b["g3"].x < b["g4"].x < b["g5"].x       # left to right (English UI)
    assert b["start"].y > b["g2"].y + b["g2"].h
