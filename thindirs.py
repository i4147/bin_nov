#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Find (and optionally move) shallow directories directly under a root.

## Goal
Scan one level of the given root (default ".") and classify direct child directories: "short" when they hold fewer than MAX_FILES = 1 files (that is, zero files); "single" when they hold exactly MAX_SUBDIRS = 0 subdirectories and did not already match short (an elif, so never double-matched). Print matches; with -m move them into ./short and ./single inside the current working directory.

## Interface
- scan_level(root: Path) -> Iterator[tuple[Path, int, int]]: snapshot listdir (PermissionError/OSError → stderr "warning: cannot read {root}: {e}" and stop); per child skip non-directories and symlinks; count direct subdirectories versus everything else; yield (dir, files, subdirs); per-entry errors skip silently.
- move_matches(matches: list[tuple[Path, int]], dest: Path, label: str) -> None: no-op when empty; dest.mkdir(exist_ok=True); per entry an existing target prints "skip (exists): {target}"; shutil.move failures print "error: {d} -> {target}: {e}" to stderr; success prints "moved [{label}]: {d} -> {target}".
- main() -> int.

## CLI contract
description (f-string): "Find (and optionally move) shallow directories: <1 files, or exactly 0 subdir." positional path nargs="?" default "." ("root to scan (default: .)"); -m/--move store_true ("move matches into ./short and ./single"). The resolved root must be a directory else stderr "error: not a directory: {root}" and return 2. Destinations are resolved cwd/short and cwd/single and are excluded from matching. No matches → "No matching directories." and return 0. Report lines: "short   {dir}  (files={n})" and "single  {dir}  (subdirs={n})". Return 0.

## Constraints
 with the annotations future import; stdlib only: argparse, pathlib, shutil, sys, typing.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import shutil
import sys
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
    ap.add_argument("-m", "--move", action="store_true", help="move matches into ./short and ./single")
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
