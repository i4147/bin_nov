#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that compiles .pyx files with cythonize, distributing the work over worker processes.

## Goal
Run the cythonize command for every Cython source in the current tree (or the files and directories named on the command line), each execution happening inside the file's own directory.

## Interface
- Module constants START_DIR = Path.cwd() and NUM_PROCESSES = 4 (informational; the worker count is controlled by dh.mpf).
- def process_file(path) -> None: chdir to the file's parent directory and run os.system("cythonize <file name>") using the bare name.
- def main() -> None.
- CLI: each argument is added directly if it is a file, or expanded with dh.get_files(dir, ext=[".pyx"]) if it is a directory; with none, files = dh.get_files(cwd, ext=[".pyx"]).
- Distribution: dh.mpf(process_file, files).

## Behavior & Invariants
- The per-file chdir means cythonize always sees the bare file name; workers run in separate processes so the chdir is process-local.
- Command output goes straight to the terminal via os.system; compilation failures do not abort the batch.
- main returns None, exit status 0.

## Constraints
Stdlib: os (including chdir), pathlib, sys. Third-party dh: get_files(root, ext=...) and mpf(func, files) parallel mapper.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
import os
from os import chdir as os_chdir
from pathlib import Path
import sys

from dh import get_files, mpf


START_DIR = Path.cwd()
NUM_PROCESSES = 4


def process_file(path) -> None:
    path = Path(path)
    pardir = path.parent
    os_chdir(pardir)
    os.system(f"cythonize {path.name}")


def main() -> None:
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = []
    if args:
        for arg in args:
            p = Path(arg)
            if p.is_file():
                files.append(p)
            elif p.is_dir():
                files.extend(get_files(p, ext=[".pyx"]))
    else:
        files = get_files(cwd, ext=[".pyx"])
    _ = mpf(process_file, files)


if __name__ == "__main__":
    raise SystemExit(main())
