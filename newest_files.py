#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: List the newest files under the current directory, recursively or not, with formatted timestamps.

## Goal
CLI: python newest_files.py [-r] [COUNT]. Enumerates files below the cwd, sorts them oldest to newest by ctime, and prints the last COUNT (default 10) — effectively the newest N — each with a formatted timestamp and its path relative to the cwd.

## Interface
- main() -> None: the entire logic.
No argparse. Recursive mode is on when the string "-r" appears anywhere in sys.argv. COUNT is taken from sys.argv[2] (stripped, passed through int()) whenever more than one argument is present, otherwise it is 10; note the count position is fixed at argv[2] regardless of where -r appears.
Entry: the main guard runs raise SystemExit(main()); main returns None so the exit status is 0.

## Behavior
- files = dh.get_files(cwd) when recursive, otherwise dh.get_files(cwd, recursive=False).
- Sort ascending by f.stat().st_ctime (inode-change time; it is ctime, not mtime, despite the local variable name in the report loop).
- Print an empty line, then "Top {N} newest files:", then another empty line.
- For each of the first N files print "{dh.format_time(ctime)}  -  {path relative to cwd}" (exactly two spaces around the dash).
- All files are stat-ed during the sort; only the printed subset is truncated. A non-numeric COUNT raises an unhandled ValueError traceback.

## Constraints
- stdlib: pathlib, sys, datetime (imported though unused by the logic). External: dh.get_files(root, recursive=True) -> list[Path]; dh.format_time(timestamp) -> str.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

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
