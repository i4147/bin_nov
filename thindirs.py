#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path
from typing import Iterator

MAX_FILES = 1  # a dir with < MAX_FILES files is "short"
MAX_SUBDIRS = 0  # a dir with exactly this many subdirs is "single"


def scan_level(root: Path) -> Iterator[tuple[Path, int, int]]:
    """Yield (dir, file_count, subdir_count) for direct children of root.

    Single pass: stat + classify together. Skips symlinks so `--move`
    never relocates a link whose target lives elsewhere.
    """
    try:
        entries = list(root.iterdir())
    except (PermissionError, OSError) as e:
        print(f"warning: cannot read {root}: {e}", file=sys.stderr)
        return

    for entry in entries:
        try:
            if not entry.is_dir() or entry.is_symlink():
                continue
            files = subdirs = 0
            for sub in entry.iterdir():
                if sub.is_dir():
                    subdirs += 1
                else:
                    files += 1
            yield entry, files, subdirs
        except (PermissionError, OSError):
            continue


def move_matches(matches: list[tuple[Path, int]], dest: Path, label: str) -> None:
    if not matches:
        return
    dest.mkdir(exist_ok=True)
    for d, _ in matches:
        target = dest / d.name
        if target.exists():
            print(f"skip (exists): {target}")
            continue
        try:
            shutil.move(str(d), str(target))
        except OSError as e:
            print(f"error: {d} -> {target}: {e}", file=sys.stderr)
            continue
        print(f"moved [{label}]: {d} -> {target}")


def main() -> int:
    ap = argparse.ArgumentParser(
        description=(
            f"Find (and optionally move) shallow directories: <{MAX_FILES} files, or exactly {MAX_SUBDIRS} subdir."
        )
    )
    ap.add_argument("path", nargs="?", default=".", help="root to scan (default: .)")
    ap.add_argument(
        "-m",
        "--move",
        action="store_true",
        help="move matches into ./short and ./single",
    )
    args = ap.parse_args()

    root = Path(args.path).resolve()
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2

    dest_short = (Path.cwd() / "short").resolve()
    dest_single = (Path.cwd() / "single").resolve()
    excludes = {dest_short, dest_single}

    matches_short: list[tuple[Path, int]] = []
    matches_single: list[tuple[Path, int]] = []

    for d, files, subdirs in scan_level(root):
        if d in excludes:
            continue
        if files < MAX_FILES:
            matches_short.append((d, files))
        elif subdirs == MAX_SUBDIRS:  # elif: never double-match
            matches_single.append((d, subdirs))

    if not matches_short and not matches_single:
        print("No matching directories.")
        return 0

    for d, files in matches_short:
        print(f"short   {d}  (files={files})")
    for d, subdirs in matches_single:
        print(f"single  {d}  (subdirs={subdirs})")

    if args.move:
        move_matches(matches_short, dest_short, "short")
        move_matches(matches_single, dest_single, "single")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
