#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: List files and folders by change time relative to a recent-time cutoff window.

## Goal
From the current directory, list entries whose ctime is at or before a cutoff (now minus minutes times 60); with -m additionally include entries whose mtime is at or after the cutoff (modified inside the window). Results sort ascending by ctime; no matches print nothing; the exit code is always 0.

## Interface
- parse_args(argv: list[str] | None = None) -> argparse.Namespace: description "List files and folders by their change time relative to a cutoff.", RawDescriptionHelpFormatter, an epilog of usage examples. Positional minutes nargs="?" type=float default 60.0 (help "window size in minutes (default: 60)"); -r/--recursive store_true; -m/--include-modified store_true. Negative minutes → parser.error("minutes must be zero or positive").
- iter_paths(root: Path, recursive: bool) -> Iterator[Path]: non-recursive yields the os.scandir entries of root; recursive walks with os.walk pruning the ".git" directory name in place, yielding every directory and file.
- collect(root: Path, cutoff: float, recursive: bool, include_modified: bool) -> list[tuple[float, Path]]: skips entries named ".git" and symlinks; stat failures (OSError) are skipped silently; keeps st_ctime <= cutoff, or with -m also st_mtime >= cutoff; sorted ascending by ctime.
- main(argv: list[str] | None = None) -> int: root is the cwd.

## Output shape
Each row: relative path left-justified to max(MIN_NAME_WIDTH=20, longest name), one space, then the ctime formatted with TIME_FMT "%Y/%m/%d-%H:%M:%S". Bright-cyan name and bright-yellow stamp only when sys.stdout.isatty(); constants CYAN, YELLOW, RESET, SKIP_NAME = ".git".

## Constraints
 with the annotations future import; stdlib: argparse, datetime, operator, os, pathlib, sys, time, typing.
"""

from __future__ import annotations
import argparse
from datetime import datetime
from operator import itemgetter
import os
from pathlib import Path
import sys
import time
from typing import Iterator


CYAN = "\x1b[96m"
YELLOW = "\x1b[93m"
RESET = "\x1b[0m"
TIME_FMT = "%Y/%m/%d-%H:%M:%S"
MIN_NAME_WIDTH = 20
SKIP_NAME = ".git"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="List files and folders by their change time relative to a cutoff.",
        epilog=(
            "examples:\n"
            "  %(prog)s                  top-level entries, 60-minute window\n"
            "  %(prog)s 120              use a 120-minute window\n"
            "  %(prog)s 30 -r            also walk subdirectories (skips .git)\n"
            "  %(prog)s 30 -r -m         also include entries modified in the window\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("minutes", nargs="?", type=float, default=60.0, help="window size in minutes (default: 60)")
    parser.add_argument(
        "-r", "--recursive", action="store_true", help="walk subdirectories as well as the current directory"
    )
    parser.add_argument(
        "-m",
        "--include-modified",
        action="store_true",
        help="also include entries whose content was modified inside the window",
    )
    args = parser.parse_args(argv)
    if args.minutes < 0:
        parser.error("minutes must be zero or positive")
    return args


def iter_paths(root: Path, recursive: bool) -> Iterator[Path]:
    if not recursive:
        with os.scandir(root) as entries:
            for entry in entries:
                yield Path(entry.path)
        return
    for dirpath, dirnames, filenames in os.walk(root):
        # Prune .git in place so os.walk never descends into it.
        dirnames[:] = [d for d in dirnames if d != SKIP_NAME]
        base = Path(dirpath)
        for name in dirnames + filenames:
            yield base / name


def collect(root: Path, cutoff: float, recursive: bool, include_modified: bool) -> list[tuple[float, Path]]:
    matches: list[tuple[float, Path]] = []
    for path in iter_paths(root, recursive):
        if path.name == SKIP_NAME or path.is_symlink():
            continue
        try:
            st = path.stat()
        except OSError:
            continue  # file vanished or is unreadable; skip it
        created_before = st.st_ctime <= cutoff
        modified_inside = include_modified and st.st_mtime >= cutoff
        if created_before or modified_inside:
            matches.append((st.st_ctime, path))
    matches.sort(key=itemgetter(0))
    return matches


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = Path.cwd()
    cutoff = time.time() - args.minutes * 60
    matches = collect(root, cutoff, args.recursive, args.include_modified)
    if not matches:
        return 0

    use_color = sys.stdout.isatty()
    rows = [(str(path.relative_to(root)), datetime.fromtimestamp(ts).strftime(TIME_FMT)) for ts, path in matches]
    width = max(MIN_NAME_WIDTH, max(len(name) for name, _ in rows))
    for name, stamp in rows:
        if use_color:
            print(f"{CYAN}{name:<{width}}{RESET} {YELLOW}{stamp}{RESET}")
        else:
            print(f"{name:<{width}} {stamp}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
