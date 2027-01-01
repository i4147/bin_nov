#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that lints Python files with pylint and streams parseable output.

## Goal
Run pylint once per Python file so results appear live on the terminal, targeting either the current directory tree or the files and directories named on the command line.

## Interface
- CHUNK_SIZE = 1024 * 1024 (module constant, retained).
- def process_file(path) -> None: build and run the pylint command for one file.
- def main() -> None.
- CLI: each argument is added directly if it is a file, or expanded with dh.get_pyfiles(dir) if it is a directory; no arguments means dh.get_pyfiles(Path.cwd()).

## Behavior & Invariants
- The per-file command is: pylint <path> --persistent=n --reports=n --output-format=parseable --msg-template={C}:{line}:{column}:{obj}:{msg}:{msg_id}, with the path passed exactly once.
- Run through dh.runcmd(cmd, show_output=True) so pylint's output is displayed; files are processed sequentially in the order collected.
- Nonexistent or non-file arguments are ignored rather than fatal.

## Known Issues
The source passed the file path twice in the command and embedded literal quote characters around the msg-template value; the fixed command above passes the path once and the bare template.

## Constraints
Stdlib: pathlib, sys. Third-party dh: get_pyfiles(directory) returning .py file paths, and runcmd(cmd, show_output=False).  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import get_pyfiles, runcmd


CHUNK_SIZE = 1024 * 1024


def process_file(path) -> None:
    path = Path(path)
    cmd = [
        "pylint",
        f"{path!s}",
        "--persistent=n",
        "--reports=n",
        "--output-format=parseable",
        "--msg-template='{C}:{line}:{column}:{obj}:{msg}:{msg_id}'",
        str(path),
    ]
    return runcmd(cmd, show_output=True)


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
                files.extend(get_pyfiles(p))
    else:
        files = get_pyfiles(cwd)
    for f in files:
        process_file(f)


if __name__ == "__main__":
    raise SystemExit(main())
