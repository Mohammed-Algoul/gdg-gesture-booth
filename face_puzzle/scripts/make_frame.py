"""Generate assets/gdg_frame.png (the frame for the saved photo) in the GDG style.

    python scripts/make_frame.py            # refuses to overwrite an existing frame
    python scripts/make_frame.py --force    # regenerate (e.g. after adding gdg_logo.png)
    python scripts/make_frame.py --auto     # used by run_windows.bat / run_mac.sh (see below)

Logo: put the official file at assets/gdg_logo.png. It is pasted as-is (never
redrawn). Without it, the pill shows only the centred text.

Files written by this script carry a small PNG text tag ("gdg-face-puzzle
make_frame"). --auto regenerates ONLY such a generated frame, and only when the
logo is newer than it, so dropping in gdg_logo.png is enough. A frame without
the tag (your official artwork) is never touched by --auto.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402
from PIL.PngImagePlugin import PngInfo  # noqa: E402

from config import CONFIG  # noqa: E402
from frame_style import build_frame  # noqa: E402

TAG_KEY, TAG_VALUE = "Software", "gdg-face-puzzle make_frame"


def is_generated(path: Path) -> bool:
    try:
        with Image.open(path) as im:
            return im.info.get(TAG_KEY) == TAG_VALUE
    except OSError:
        return False


def write_frame(out: Path, size: int, logo: Path) -> None:
    bgra = build_frame(size, size, logo)
    meta = PngInfo()
    meta.add_text(TAG_KEY, TAG_VALUE)
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(bgra[..., [2, 1, 0, 3]]).save(out, pnginfo=meta)   # BGRA -> RGBA


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--size", type=int, default=CONFIG.output_size, help="square size in px (default: output_size)")
    ap.add_argument("--out", type=Path, default=CONFIG.frame_path)
    ap.add_argument("--logo", type=Path, default=CONFIG.logo_path)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--force", action="store_true", help="overwrite an existing frame file")
    g.add_argument("--auto", action="store_true",
                   help="regenerate only a generated frame, and only if the logo is newer (quiet)")
    args = ap.parse_args()
    has_logo = args.logo.is_file()

    if args.auto:
        if not args.out.exists():
            write_frame(args.out, args.size, args.logo)
            print(f"[frame] created {args.out.name}" + (" with logo" if has_logo else ""))
        elif has_logo and is_generated(args.out) and args.logo.stat().st_mtime > args.out.stat().st_mtime:
            write_frame(args.out, args.size, args.logo)
            print(f"[frame] {args.logo.name} found - regenerated {args.out.name} with the logo")
        return 0

    if args.out.exists() and not args.force:
        print(f"{args.out} already exists - not touching it (your official frame is safe).\n"
              f"Use --force to regenerate it.")
        return 1
    if not has_logo:
        print(f"NOTE: {args.logo} not found - the header shows the text only (centred).")
    write_frame(args.out, args.size, args.logo)
    print(f"Wrote {args.out} ({args.size}x{args.size}, transparent centre"
          + (", with logo)" if has_logo else ")"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
