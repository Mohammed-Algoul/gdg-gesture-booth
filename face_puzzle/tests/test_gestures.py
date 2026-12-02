import pytest

from gestures import EMA, EventType, PinchState, PinchTracker, hand_size, pinch_point, pinch_ratio
from synthetic import synthetic_hand

OPEN, CLOSED = 0.85, 0.08


def tracker(**kw):
    defaults = dict(grab_threshold=0.28, release_threshold=0.42, grab_frames=2,
                    release_frames=2, lost_grace_frames=3, smoothing_alpha=1.0)
    defaults.update(kw)
    return PinchTracker(**defaults)


def feed(t, ratios, x=300, y=200):
    """Feed one frame per ratio (None = no hand). Returns the list of event types."""
    out = []
    for r in ratios:
        lm = None if r is None else synthetic_hand(x, y, size=120, ratio=r)
        out.append(t.update(lm).type)
    return out


def test_synthetic_hand_geometry():
    lm = synthetic_hand(300, 200, size=120, ratio=0.3)
    assert len(lm) == 21
    assert pinch_point(lm) == pytest.approx((300, 200))
    assert hand_size(lm) == pytest.approx(120)
    assert pinch_ratio(lm) == pytest.approx(0.3)


def test_ratio_is_scale_invariant():
    near = pinch_ratio(synthetic_hand(300, 200, size=200, ratio=0.5))
    far = pinch_ratio(synthetic_hand(300, 200, size=50, ratio=0.5))
    assert near == pytest.approx(far)


def test_grab_drag_release_sequence():
    t = tracker()
    ev = feed(t, [OPEN, OPEN, CLOSED, CLOSED, CLOSED, CLOSED, OPEN, OPEN, OPEN])
    assert ev == [EventType.NONE, EventType.NONE,
                  EventType.NONE, EventType.GRAB,               # grab needs 2 frames
                  EventType.DRAG, EventType.DRAG,
                  EventType.DRAG, EventType.RELEASE,            # release needs 2 frames
                  EventType.NONE]
    assert t.state is PinchState.IDLE


def test_released_state_lasts_one_frame():
    t = tracker(grab_frames=1, release_frames=1)
    feed(t, [CLOSED])
    assert t.state is PinchState.GRABBING
    feed(t, [OPEN])
    assert t.state is PinchState.RELEASED
    feed(t, [OPEN])
    assert t.state is PinchState.IDLE


def test_jitter_around_grab_threshold_does_not_grab():
    # alternates just below / just above the grab threshold: never 2 frames in a row
    t = tracker()
    ev = feed(t, [0.27, 0.29] * 20)
    assert EventType.GRAB not in ev
    assert t.state is PinchState.IDLE


def test_jitter_between_thresholds_keeps_holding():
    # once grabbed, noise anywhere between 0.28 and 0.42 must NOT drop the tile (hysteresis)
    t = tracker()
    feed(t, [CLOSED, CLOSED])
    assert t.is_grabbing
    ev = feed(t, [0.30, 0.41, 0.33, 0.40, 0.29, 0.415, 0.35] * 5)
    assert set(ev) == {EventType.DRAG}


def test_single_spike_above_release_does_not_drop():
    t = tracker()
    feed(t, [CLOSED, CLOSED])
    ev = feed(t, [0.5, 0.3, 0.6, 0.35, 0.5, 0.2])   # isolated spikes over 0.42
    assert EventType.RELEASE not in ev
    assert t.is_grabbing
    assert feed(t, [0.5, 0.5]) == [EventType.DRAG, EventType.RELEASE]


def test_without_hysteresis_the_same_noise_would_flicker():
    """Documents WHY hysteresis matters: a single threshold toggles on this noise."""
    noise = [0.30, 0.36, 0.31, 0.37, 0.30, 0.38]
    single = sum(1 for a, b in zip(noise, noise[1:]) if (a < 0.335) != (b < 0.335))
    assert single >= 4
    t = tracker(grab_frames=1, release_frames=1)
    feed(t, [CLOSED])
    assert EventType.RELEASE not in feed(t, noise)


def test_drag_reports_moving_cursor():
    t = tracker()
    feed(t, [CLOSED, CLOSED], x=100, y=100)
    ev = t.update(synthetic_hand(250, 180, size=120, ratio=CLOSED))
    assert ev.type is EventType.DRAG
    assert ev.cursor == pytest.approx((250, 180))


def test_hand_lost_briefly_keeps_tile_then_releases():
    t = tracker(lost_grace_frames=3)
    feed(t, [CLOSED, CLOSED], x=120, y=80)
    ev = feed(t, [None, None, None])
    assert ev == [EventType.DRAG] * 3 and t.is_grabbing
    e = t.update(None)                                 # 4th missing frame -> drop
    assert e.type is EventType.RELEASE
    assert e.cursor == pytest.approx((120, 80))        # dropped where it was last seen


def test_hand_returns_within_grace_period():
    t = tracker(lost_grace_frames=3)
    feed(t, [CLOSED, CLOSED, None, None])
    assert feed(t, [CLOSED]) == [EventType.DRAG]


def test_no_hand_while_idle_gives_no_cursor():
    t = tracker()
    feed(t, [OPEN])
    e = t.update(None)
    assert e.type is EventType.NONE and e.cursor is None and not e.hand_visible


def test_ema_smoothing():
    ema = EMA(0.5)
    assert ema.update((0, 0)) == (0, 0)               # first sample has no lag
    assert ema.update((100, 0)) == (50, 0)
    assert ema.update((100, 0)) == (75, 0)
    ema.reset()
    assert ema.update((10, 10)) == (10, 10)


def test_ema_reduces_jitter():
    t = tracker(smoothing_alpha=0.3)
    xs = []
    for i in range(40):
        jitter = 6 if i % 2 else -6
        xs.append(t.update(synthetic_hand(300 + jitter, 200, ratio=OPEN)).cursor[0])
    late = xs[20:]
    assert max(late) - min(late) < 6                  # raw swing is 12 px


def test_invalid_thresholds():
    with pytest.raises(ValueError):
        PinchTracker(grab_threshold=0.5, release_threshold=0.4)
    with pytest.raises(ValueError):
        EMA(0)
