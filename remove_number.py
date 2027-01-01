#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Strip underscore-number groups from file names recursively, in place.

## Goal
Below a root directory (default "."), every regular non-symlink file whose name contains an underscore followed by digits loses all such groups: track_3_1.mp3 becomes track.mp3, report_2024.pdf becomes report.pdf, a_9_1_b.txt becomes ab.txt; other names untouched. Name collisions get "stem (n).suffix" names. Final line "done: {renamed|would rename} {n} file(s), skipped {k}".

## Interface
- unique_target(dst: Path) -> Path: dst when free, otherwise the first free "{stem} ({n}){suffix}" sibling counting from 1.
- collect_targets(root: Path) -> list[Path]: a snapshot taken before any rename via root.rglob("*") of regular non-symlink files whose name matches NUM_GROUP (an underscore followed by one or more digits).
- process(root: Path, dry_run: bool, verbose: bool) -> tuple[int, int]: per target the new name drops every matching group; empty or unchanged names are skipped; a result starting with "." when the source did not → stderr "skip (would produce hidden/empty name): {src}" and skipped; an existing destination gets unique_target; dry-run or verbose prints "{src} -> {dst}"; unless dry-run the rename runs, with OSError → stderr "error: {src}: {exc}" and skipped. Returns (renamed, skipped).
- build_parser() -> argparse.ArgumentParser: description "Remove _<number> groups from file names recursively.", epilog EPILOG (usage examples, transformation samples, collision rules) with RawDescriptionHelpFormatter; positional root nargs="?" default "."; -n/--dry-run and -v/--verbose store_true.
- main() -> int: root = Path(args.root).expanduser().resolve(); not a directory → stderr "error: not a directory: {root}" and exit 2, else 0.
Constant: NUM_GROUP, the compiled pattern above. Entry sys.exit(main()).

## Constraints
 required; NO annotations future import; stdlib only: argparse, re, sys, pathlib.
"""

import argparse
import re
import sys
from pathlib import Path

NUM_GROUP = re.compile(r"_\d+")

EPILOG = """\
examples:
  %(prog)s                     process '.' recursively, apply changes
  %(prog)s --dry-run           show planned renames without changing anything
  %(prog)s -v ~/Music          verbose output for another directory
  %(prog)s --dry-run -v .      preview every rename

transformations:
  track_3_1.mp3   -> track.mp3
  report_2024.pdf -> report.pdf
  a_9_1_b.txt     -> ab.txt
  notes.txt       -> (unchanged, no _<number> group)

collisions:
  If 'file.txt' already exists, 'file_1.txt' becomes 'file (1).txt',
  then 'file (2).txt', and so on.
"""


def unique_target(dst: Path) -> Path:
    """Return dst if free, otherwise the first free 'stem (n).suffix' sibling."""
    n = 1
    while True:
        candidate = dst.with_name(f"{dst.stem} ({n}){dst.suffix}")
        if not candidate.exists():
            return candidate
        n += 1


def collect_targets(root: Path) -> list[Path]:
    """Snapshot matching files first so renames cannot disturb the traversal."""
    return [
        p for p in root.rglob("*")
        if NUM_GROUP.search(p.name) and p.is_file() and not p.is_symlink()
    ]


def process(root: Path, dry_run: bool, verbose: bool) -> tuple[int, int]:
    renamed = skipped = 0
    for src in collect_targets(root):
        new_name = NUM_GROUP.sub("", src.name)

        if not new_name or new_name == src.name:
            skipped += 1
            continue
        if new_name.startswith(".") and not src.name.startswith("."):
            print(f"skip (would produce hidden/empty name): {src}", file=sys.stderr)
            skipped += 1
            continue

        dst = src.with_name(new_name)
        if dst.exists():
            dst = unique_target(dst)

        if dry_run or verbose:
            print(f"{src} -> {dst}")

        if not dry_run:
            try:
                src.rename(dst)
            except OSError as exc:
                print(f"error: {src}: {exc}", file=sys.stderr)
                skipped += 1
                continue
        renamed += 1
    return renamed, skipped


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Remove _<number> groups from file names recursively.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("root", nargs="?", default=".",
                        help="directory to process (default: '.')")
    parser.add_argument("-n", "--dry-run", action="store_true",
                        help="print planned renames without modifying files")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="print every rename")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    root = Path(args.root).expanduser().resolve()
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2

    renamed, skipped = process(root, args.dry_run, args.verbose)
    action = "would rename" if args.dry_run else "renamed"
    print(f"done: {action} {renamed} file(s), skipped {skipped}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
