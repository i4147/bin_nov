#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations
from datetime import datetime
from pathlib import Path
import sys

from dh import format_time, get_files


def main() -> None:
    cwd = Path.cwd()
    recursive = "-r" in sys.argv
    N = int(sys.argv[2].strip()) if len(sys.argv) > 2 else 10
    if recursive:
        files = get_files(cwd)
    else:
        files = get_files(cwd, recursive=False)
    files.sort(key=lambda f: f.stat().st_ctime, reverse=False)
    print(f"\nTop {N} newest files:\n")

    for f in files[:N]:
        mtime = f.stat().st_ctime
        print(f"{format_time(mtime)}  -  {f.relative_to(cwd)}")


if __name__ == "__main__":
    raise SystemExit(main())
