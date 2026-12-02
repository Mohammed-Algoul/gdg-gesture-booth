"""Download the MediaPipe model files into models/ (needs internet ONCE).

    python scripts/download_models.py           # skips files that already exist
    python scripts/download_models.py --force   # re-download

After this the game runs fully offline.
"""
from __future__ import annotations

import argparse
import shutil
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = {
    "blaze_face_short_range.tflite":
        "https://storage.googleapis.com/mediapipe-models/face_detector/"
        "blaze_face_short_range/float16/latest/blaze_face_short_range.tflite",
    "hand_landmarker.task":
        "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
        "hand_landmarker/float16/latest/hand_landmarker.task",
}
MIN_BYTES = 100_000     # anything smaller is an error page, not a model


def download(url: str, dest: Path) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "gdg-face-puzzle-model-downloader"})
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    if tmp.stat().st_size < MIN_BYTES:
        tmp.unlink()
        raise RuntimeError(f"downloaded file is suspiciously small: {url}")
    tmp.replace(dest)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    out = ROOT / "models"
    out.mkdir(exist_ok=True)
    failed = False
    for name, url in MODELS.items():
        dest = out / name
        if dest.exists() and dest.stat().st_size >= MIN_BYTES and not args.force:
            print(f"[ok]   {name} already present ({dest.stat().st_size / 1e6:.1f} MB)")
            continue
        print(f"[get]  {name} ...", flush=True)
        try:
            download(url, dest)
            print(f"[ok]   {name} ({dest.stat().st_size / 1e6:.1f} MB)")
        except Exception as e:
            failed = True
            print(f"[FAIL] {name}: {e}\n       Download it manually from:\n       {url}\n       and save it as {dest}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
