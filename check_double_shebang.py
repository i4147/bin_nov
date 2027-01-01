#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that reports Python files containing more than one shebang line.

## Goal
Scan the working directory's .py files (or explicit files and directories) and print the names of those whose text has two or more lines starting with the shebang marker.

## Interface
- def process_file(path: Path) -> None: skip symlinks; count lines starting with "#!"; print path.name when the count exceeds 1.
- def main() -> None.
- CLI: with arguments, each is appended directly if it is a file, or expanded with dh.get_files(dir) with no extension filter if it is a directory; with none, files = dh.get_files(cwd, ext=[".py"]).

## Behavior & Invariants
- Files are read as text with the default encoding; decode errors propagate.
- Output is only the matching file names, one per line; non-matching files produce no output and no message.
- main returns None, so the exit status is 0.

## Known Issues
The source appended matches to a files list that was never initialized in the arguments branch, raising UnboundLocalError for any CLI invocation. The fixed implementation initializes files to an empty list before filling it.

## Constraints
Stdlib: pathlib, sys. Third-party dh: get_files(root, ext=...) recursive file collector.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import get_files


def process_file(path: Path) -> None:
    path = Path(path)
    if path.is_symlink():
        return
    content = path.read_text()
    lines = content.splitlines()
    c = 0
    for line in lines:
        if line.startswith("#!"):
            c += 1
    if c > 1:
        print(path.name)


def main() -> None:
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = []
    if args:
        for arg in args:
            p = Path(arg)
            if p.is_file():
                files.append(p)
            if p.is_dir():
                files.extend(get_files(p))
    else:
        files = get_files(cwd, ext=[".py"])
    for f in files:
        process_file(f)


if __name__ == "__main__":
    raise SystemExit(main())
