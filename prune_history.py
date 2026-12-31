#!/data/data/com.termux/files/usr/bin/env python
"""Prune unwanted lines from a shell history file, drop duplicates, and rewrite it atomically."""

from __future__ import annotations

import argparse
import contextlib
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

DEFAULT_PATTERN = 'cd "`printf'
ENCODING = "utf-8"
ERRORS = "surrogateescape"  # non-UTF-8 bytes survive a read/write round trip

EPILOG = """\
examples:
  %(prog)s                               prune default pattern, de-dupe, rewrite
  %(prog)s -n                            dry run: show what would change
  %(prog)s -b                            keep a .bak copy before rewriting
  %(prog)s -p 'rm -rf' -p 'sudo '        remove several patterns at once
  %(prog)s --no-dedupe                   filter only, keep duplicate lines
  %(prog)s -f hist.txt -o pruned.txt     write result elsewhere, source untouched
"""


def read_lines(path: Path) -> list[str]:
    """Read all lines, guaranteeing each one ends with a newline."""
    with path.open("r", encoding=ENCODING, errors=ERRORS) as fh:
        return [ln if ln.endswith("\n") else ln + "\n" for ln in fh]


def build_matcher(patterns: list[str]):
    """Return a predicate that is True when a line contains any pattern."""
    if len(patterns) == 1:
        needle = patterns[0]
        return lambda line: needle in line
    rx = re.compile("|".join(map(re.escape, patterns))).search
    return lambda line: rx(line) is not None


def atomic_write(dest: Path, lines: list[str], mode_src: Path) -> None:
    """Write to a temp file beside dest, then atomically swap it into place."""
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding=ENCODING, errors=ERRORS) as fo:
            fo.writelines(lines)
            fo.flush()
            os.fsync(fo.fileno())
        shutil.copymode(mode_src, tmp)  # preserve original permissions
        os.replace(tmp, dest)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Remove history lines matching pattern(s), drop duplicates, and rewrite the file atomically.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "-f",
        "--file",
        type=Path,
        default=Path.home() / ".bash_history",
        help="history file to process (default: %(default)s)",
    )
    ap.add_argument(
        "-p",
        "--pattern",
        action="append",
        dest="patterns",
        metavar="TEXT",
        help=f"substring to remove; repeatable (default: {DEFAULT_PATTERN!r})",
    )
    ap.add_argument("-o", "--output", type=Path, help="write the result here instead of rewriting --file")
    ap.add_argument("--no-dedupe", action="store_true", help="keep duplicate lines (only filter)")
    ap.add_argument("-n", "--dry-run", action="store_true", help="report what would change without writing anything")
    ap.add_argument(
        "-b", "--backup", action="store_true", help="save the existing destination as FILE.bak before overwriting"
    )
    ap.add_argument("-q", "--quiet", action="store_true", help="suppress the statistics line")
    args = ap.parse_args(argv)
    args.patterns = args.patterns or [DEFAULT_PATTERN]
    if any(not p for p in args.patterns):
        ap.error("--pattern must not be empty (it would match every line)")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    src: Path = args.file
    dest: Path = args.output or src

    try:
        lines = read_lines(src)
    except FileNotFoundError:
        print(f"error: {src} not found", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: cannot read {src}: {exc}", file=sys.stderr)
        return 1

    matches = build_matcher(args.patterns)
    kept = [ln for ln in lines if not matches(ln)]
    pattern_hits = len(lines) - len(kept)

    result = kept
    dup_count = 0
    if not args.no_dedupe:
        result = list(dict.fromkeys(kept))  # O(n), keeps first-seen order
        dup_count = len(kept) - len(result)

    if not args.quiet:
        print(f"read: {len(lines)}  pattern hits: {pattern_hits}  duplicates: {dup_count}  kept: {len(result)}")

    if args.dry_run:
        print("dry run: nothing written.")
    elif dest == src and result == lines:
        print("no changes; file left untouched.")
    else:
        try:
            if args.backup and dest.exists():
                shutil.copy2(dest, dest.with_name(dest.name + ".bak"))
            atomic_write(dest, result, mode_src=src)
        except OSError as exc:
            print(f"error: write failed: {exc}", file=sys.stderr)
            return 1

    print("done.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
