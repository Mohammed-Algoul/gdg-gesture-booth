import cv2
import numpy as np

import render as R
from frame_style import build_frame, header_metrics


def test_alpha_blend():
    dst = np.full((10, 10, 3), 100, np.uint8)
    src = np.zeros((10, 10, 4), np.uint8)
    src[..., :3] = 200
    src[:5, :, 3] = 255          # top half opaque
    src[5:, :, 3] = 0            # bottom half transparent
    R.alpha_blend(dst, src)
    assert (dst[:5] == 200).all() and (dst[5:] == 100).all()


def test_alpha_blend_half_and_offscreen():
    dst = np.zeros((4, 4, 3), np.uint8)
    src = np.full((4, 4, 4), 200, np.uint8)
    src[..., 3] = 128
    R.alpha_blend(dst, src, 2, 2)                 # partly outside: must not crash
    assert dst[0, 0, 0] == 0 and 95 <= dst[3, 3, 0] <= 105


def test_cover_fit_keeps_aspect_and_size():
    img = np.zeros((100, 100, 3), np.uint8)
    img[:, 45:55] = 255                           # vertical bar in the centre
    out = R.cover_fit(img, 300, 150)              # wide target
    assert out.shape == (150, 300, 3)
    # scaled 3x and cropped top/bottom: bar must stay a 30px-wide bar, centred (not stretched)
    cols = np.where(out[75, :, 0] > 128)[0]
    assert 26 <= len(cols) <= 34 and abs(cols.mean() - 150) < 3


def test_generated_frame_has_transparent_centre_and_opaque_border():
    f = build_frame(600, 600)
    assert f.shape == (600, 600, 4)
    assert f[300, 300, 3] == 0                    # transparent centre
    hm = header_metrics(600, 600)
    assert f[300, hm["border"] // 2, 3] == 255    # left border
    assert f[hm["pill_top"] + hm["pill_h"] // 2, 300, 3] == 255   # header pill
    assert f[0, 0, 3] == 0                        # rounded corner is cut out


def test_border_colours_follow_google_layout():
    f = build_frame(400, 400)
    b = header_metrics(400, 400)["border"] // 2
    def rgb(y, x):
        bgr = f[y, x, :3].astype(int)
        return bgr[2], bgr[1], bgr[0]
    r, g, bl = rgb(b, 200);  assert bl > r and bl > g        # top: blue
    r, g, bl = rgb(200, b);  assert g > r and g > bl         # left: green
    r, g, bl = rgb(200, 399 - b);  assert r > g and r > bl   # right: red
    r, g, bl = rgb(399 - b, 200);  assert r > 200 and g > 150 and bl < 80   # bottom: yellow


def test_find_window_on_generated_frame():
    f = build_frame(500, 500)
    x, y, w, h = R.find_window(f)
    b = header_metrics(500, 500)["border"]
    assert x <= b + 2 and y <= b + 2 and w >= 500 - 2 * b - 4 and h >= 500 - 2 * b - 4


def test_nonsquare_frame_is_not_stretched_and_face_fills_window():
    # portrait 600x900 frame, window = transparent rectangle in the top part
    f = np.zeros((900, 600, 4), np.uint8)
    f[..., :3] = 255
    f[..., 3] = 255
    f[100:600, 50:550, 3] = 0                     # 500x500 window
    ov = R.FrameOverlay.from_bgra(f, max_side=450)
    assert ov.size == (300, 450)                  # uniform scale: aspect kept (2:3)
    assert ov.window == (25, 50, 250, 250)
    face = np.full((480, 480, 3), (0, 0, 255), np.uint8)
    out = ov.compose(face, "Solved in 0:10 | 3 moves")
    assert out.shape == (450, 300, 3)
    assert (out[60, 30] == (0, 0, 255)).all()     # inside window: face (red)
    assert (out[400, 150] == 255).all()           # footer stays white


def test_stats_text_avoids_frame_artwork():
    f = build_frame(600, 600)
    ov = R.FrameOverlay.from_bgra(f, 600)
    cx, cy = ov._free_spot(200, 40)
    assert f[cy - 20:cy + 20, cx - 100:cx + 100, 3].max() < 16
    assert cy > 300                               # placed near the bottom, not on the header


def test_load_missing_frame_generates_in_memory(tmp_path):
    missing = tmp_path / "gdg_frame.png"
    ov = R.FrameOverlay.load(missing, 400)
    assert ov.is_placeholder and ov.size == (400, 400)
    assert not missing.exists()                   # never written to disk


def test_load_existing_frame_is_used_not_replaced(tmp_path):
    p = tmp_path / "gdg_frame.png"
    f = np.zeros((300, 200, 4), np.uint8)
    f[..., 3] = 255
    f[50:250, 20:180, 3] = 0
    cv2.imwrite(str(p), f)
    before = p.read_bytes()
    ov = R.FrameOverlay.load(p, 600)
    assert not ov.is_placeholder and ov.size == (400, 600)
    assert p.read_bytes() == before


def test_frame_without_alpha_is_rejected(tmp_path):
    p = tmp_path / "opaque.png"
    cv2.imwrite(str(p), np.full((100, 100, 3), 255, np.uint8))
    assert R.FrameOverlay.load(p, 200).is_placeholder


def test_logo_is_pasted_when_present(tmp_path):
    logo = np.zeros((50, 100, 4), np.uint8)
    logo[...] = (0, 0, 255, 255)                  # pure red BGRA test logo
    lp = tmp_path / "logo.png"
    cv2.imwrite(str(lp), logo)
    with_logo = build_frame(600, 600, lp)
    without = build_frame(600, 600, tmp_path / "missing.png")
    hm = header_metrics(600, 600)
    band = slice(hm["pill_top"], hm["pill_bottom"])
    red = lambda f: ((f[band, :, 2] > 200) & (f[band, :, 1] < 60) & (f[band, :, 0] < 60)).sum()
    assert red(with_logo) > 500 and red(without) == 0


def test_sparse_overlay_matches_reference_blend():
    rng = np.random.default_rng(0)
    f = build_frame(320, 240)
    a = rng.integers(0, 256, (240, 320, 3), dtype=np.uint8)
    b = a.copy()
    R.alpha_blend(a, f)
    R.SparseOverlay(f).apply(b)
    assert np.abs(a.astype(int) - b).max() <= 1


def test_fill_rect_alpha_and_dim():
    img = np.full((10, 10, 3), 100, np.uint8)
    R.fill_rect_alpha(img, 0, 0, 5, 10, (200, 200, 200), 0.5)
    assert img[0, 0, 0] == 150 and img[0, 9, 0] == 100
    R.dim(img, 0.5)
    assert img[0, 9, 0] == 50
