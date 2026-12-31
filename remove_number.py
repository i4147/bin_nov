#!/data/data/com.termux/files/usr/bin/env python
"""Remove _<number> groups from file names, recursively, in place."""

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
