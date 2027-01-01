#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Rename a compiled extension module to the Android CPython 3.14 file name.

## Goal
CLI: python raster.py FILE NEW_STEM. Renames the given compiled shared object, in its current directory, to NEW_STEM.cpython-314-arm-linux-androideabi.so — the extension-module naming Android CPython 3.14 expects. No functions; script only.

## Interface
argv[1] is the current file path, argv[2] is the new stem; both required (missing arguments raise IndexError). No flags, no output on success, exit status 0.

## Behavior
- fn = Path(sys.argv[1]); new_name = new_stem + ".cpython-314-arm-linux-androideabi.so"; new_path = fn.with_name(new_name) — the same directory, with the entire original file name replaced.
- Perform the move with fn.rename(new_path).
- If the destination already exists, rename overwrites it (POSIX behavior); renaming onto a different filesystem follows pathlib.rename semantics. A missing source raises an unhandled FileNotFoundError traceback.
- NEW_STEM is used verbatim: do not strip existing suffixes, add leading underscores, or validate characters.
- The suffix is fixed regardless of the input file's actual suffix; the tool is meant for .so files produced for Termux builds.

## Constraints
- stdlib only: pathlib, sys.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys


if __name__ == "__main__":
    fn = Path(sys.argv[1])
    new_stem = sys.argv[2]
    new_name = new_stem + ".cpython-314-arm-linux-androideabi.so"
    new_path = fn.with_name(new_name)
    fn.rename(new_path)
