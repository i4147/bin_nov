#!/data/data/com.termux/files/usr/bin/env python
"""topfiles — list the oldest or newest files of a directory tree.

Consolidates oldest_files.py and newest_files.py, whose headers claimed
the opposite of what they sorted.  Timestamps come from mtime.

    topfiles.py -n 20            # 20 oldest entries of the cwd
    topfiles.py -r --newest 15    # 15 newest files, recursive
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from novutil import rglob


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="topfiles", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("root", nargs="?", default=".", help="directory (default: cwd)")
    ap.add_argument("-n", "--top", type=int, default=10, help="how many (default 10)")
    ap.add_argument("-r", "--recursive", action="store_true", help="walk the whole tree (files only)")
    ap.add_argument("--newest", action="store_true", help="sort newest-first instead of oldest-first")
    args = ap.parse_args(argv)

    root = Path(args.root)
    if args.recursive:
        entries = [p for p in rglob(root) if p.is_file()]
    else:
        entries = [p for p in root.glob("*") if not p.is_symlink()]

    def mtime(p: Path) -> float:
        try:
            return p.stat().st_mtime
        except OSError:
            return 0.0

    entries.sort(key=mtime, reverse=args.newest)
    label = "newest" if args.newest else "oldest"
    print(f"\nTop {args.top} {label} files:")
    for p in entries[: max(0, args.top)]:
        stamp = datetime.fromtimestamp(mtime(p)).strftime("%Y-%m-%d %H:%M:%S")
        rel = p.relative_to(root) if p.is_relative_to(root) else p
        print(f"{stamp}  -  {rel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
