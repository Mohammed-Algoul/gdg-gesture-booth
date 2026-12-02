"""Generate assets/gdg_frame.png (the frame for the saved photo) in the GDG style.

    python scripts/make_frame.py            # refuses to overwrite an existing frame
    python scripts/make_frame.py --force    # regenerate (e.g. after adding gdg_logo.png)

The logo is taken from assets/gdg_logo.png if present (never redrawn); if it is
missing the logo area is left empty. The live game screen uses the same style,
generated in memory at window size, so it needs no file.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402

from config import CONFIG  # noqa: E402
from frame_style import build_frame  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--size", type=int, default=CONFIG.output_size, help="square size in px (default: output_size)")
    ap.add_argument("--out", type=Path, default=CONFIG.frame_path)
    ap.add_argument("--force", action="store_true", help="overwrite an existing frame file")
    args = ap.parse_args()

    if args.out.exists() and not args.force:
        print(f"{args.out} already exists - not touching it (your official frame is safe).\n"
              f"Use --force to regenerate it.")
        return 1
    if not CONFIG.logo_path.is_file():
        print(f"NOTE: {CONFIG.logo_path} not found - the logo area will be left empty.")
    frame = build_frame(args.size, args.size, CONFIG.logo_path)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(args.out), frame)
    print(f"Wrote {args.out} ({args.size}x{args.size}, transparent centre)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
