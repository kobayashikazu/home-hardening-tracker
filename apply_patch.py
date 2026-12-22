#!/usr/bin/env python3
"""Apply the Live NWS API + Rothermel (1972) Fire Physics patch into home-hardening-tracker."""

import shutil
import sys
from pathlib import Path

PATCH_DIR = Path(__file__).parent
OVERLAY_DIR = PATCH_DIR / "overlay"


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python apply_patch.py <path-to-home-hardening-tracker>")
        sys.exit(1)

    target = Path(sys.argv[1]).resolve()
    if not (target / "build.py").exists() or not (target / "data" / "states.json").exists():
        print(f"Error: {target} does not look like a home-hardening-tracker repository.")
        sys.exit(1)

    count = 0
    for src_file in sorted(OVERLAY_DIR.rglob("*")):
        if src_file.is_file():
            rel = src_file.relative_to(OVERLAY_DIR)
            dst = target / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dst)
            print(f"Updated: {rel.as_posix()}")
            count += 1

    print(f"\nApplied {count} updated files to {target}.")
    print("Next steps:")
    print(f"  cd {target}")
    print("  python build.py")
    print('  git add . && git commit -m "Add Live NOAA/NWS alerts and Rothermel (1972) wildfire physics engine" && git push')


if __name__ == "__main__":
    main()
