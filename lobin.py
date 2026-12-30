#!/data/data/com.termux/files/usr/bin/env python

"""
Report Python file names that appear more than once across ~/bin and
~/.local/bin.

"""

from __future__ import annotations
from collections import defaultdict
from pathlib import Path

from loguru import logger


SKIP_DIRS: frozenset[str] = frozenset({".git"})


def main() -> None:

    hbin = [p.name for p in (Path.home() / "bin").glob("*.py")]
    lbin = [p.name for p in (Path.home() / ".local/bin").glob("*.py")]

    print(f"~/bin : {len(hbin)}  ~/.local/bin : {len(lbin)}")
    comm = [p for p in hbin if p in lbin]

    if comm:
        for k in comm:
            print(f"  - {k}")
    else:
        print("no dups")


if __name__ == "__main__":
    raise SystemExit(main())
