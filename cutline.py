#!/data/data/com.termux/files/usr/bin/env python
"""cutline — truncate every line of a file at (or around) a separator.

Consolidates three former one-slice scripts whose names contradicted
their behaviour:

    delbefor.py  ->  --mode before   keep the head up to the separator
    delafter.py  ->  --mode from    keep the tail including the separator
    delbefore.py ->  --mode after   keep the tail after the separator

Blank lines are dropped; each line is stripped; the file is rewritten
(without a trailing newline) only when at least one line survives.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from novutil import read_lines

MODES = ("before", "from", "after")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="cutline", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("file", help="file to rewrite in place")
    ap.add_argument("sep", help="separator to cut at (first occurrence per line)")
    ap.add_argument(
        "-m",
        "--mode",
        choices=MODES,
        default="after",
        help="before: keep head | from: keep tail incl. sep | after: keep tail excl. sep (default)",
    )
    args = ap.parse_args(argv)

    kept: list[str] = []
    for line in read_lines(args.file, ke=False):
        stripped = line.strip()
        if not stripped:
            continue
        indx = stripped.find(args.sep)
        if indx >= 0:
            if args.mode == "before":
                stripped = stripped[:indx]
            elif args.mode == "from":
                stripped = stripped[indx:]
            else:
                stripped = stripped[indx + len(args.sep) :]
        kept.append(stripped)
    if kept:
        Path(args.file).write_text("\n".join(kept), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
