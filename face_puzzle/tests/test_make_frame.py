import os
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from frame_style import build_frame, header_metrics

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "make_frame.py"


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), "--size", "300", *map(str, args)],
                          capture_output=True, text=True, cwd=ROOT)


def red_logo(path: Path):
    logo = np.zeros((40, 80, 4), np.uint8)
    logo[...] = (0, 0, 255, 255)
    cv2.imwrite(str(path), logo)


def red_pixels(path: Path) -> int:
    f = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    return int(((f[..., 2] > 200) & (f[..., 1] < 60) & (f[..., 0] < 60) & (f[..., 3] > 200)).sum())


def test_text_is_centred_without_logo():
    f = build_frame(600, 600)
    hm = header_metrics(600, 600)
    band = f[hm["pill_top"]:hm["pill_bottom"]]
    dark = np.where((band[..., :3].max(axis=2) < 120) & (band[..., 3] > 200))
    assert abs((dark[1].min() + dark[1].max()) / 2 - 300) <= 3      # text block centred
    pill = np.where(band[hm["pill_h"] // 2, :, :3].min(axis=1) > 245)[0]
    assert abs((pill.min() + pill.max()) / 2 - 300) <= 3            # pill centred


def test_refuses_to_overwrite_without_force(tmp_path):
    out = tmp_path / "gdg_frame.png"
    out.write_bytes(b"official")
    r = run("--out", out, "--logo", tmp_path / "none.png")
    assert r.returncode == 1 and out.read_bytes() == b"official"


def test_auto_adds_logo_to_generated_frame(tmp_path):
    out, logo = tmp_path / "gdg_frame.png", tmp_path / "gdg_logo.png"
    assert run("--out", out, "--logo", logo, "--auto").returncode == 0   # creates (no logo)
    assert out.exists() and red_pixels(out) == 0
    old = time.time() - 100
    os.utime(out, (old, old))                                           # frame older than logo
    red_logo(logo)
    r = run("--out", out, "--logo", logo, "--auto")
    assert "regenerated" in r.stdout and red_pixels(out) > 300
    before = out.read_bytes()
    assert run("--out", out, "--logo", logo, "--auto").stdout == ""     # up to date: no-op
    assert out.read_bytes() == before


def test_auto_never_touches_an_official_frame(tmp_path):
    out, logo = tmp_path / "gdg_frame.png", tmp_path / "gdg_logo.png"
    official = np.zeros((500, 400, 4), np.uint8)
    official[..., 3] = 255
    official[50:450, 50:350, 3] = 0
    cv2.imwrite(str(out), official)                                      # no make_frame tag
    before = out.read_bytes()
    red_logo(logo)
    os.utime(logo, (time.time() + 5, time.time() + 5))
    assert run("--out", out, "--logo", logo, "--auto").returncode == 0
    assert out.read_bytes() == before
