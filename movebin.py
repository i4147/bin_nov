#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that moves binary files in the working directory into a binary subdirectory.

## Goal
Sort the current directory: every binary file at the top level is relocated into ./binary, keeping its name, with a summary at the end.

## Interface
- def main() -> None; no CLI arguments; exit status 0.

## Behavior & Invariants
- Ensure the directory ./binary exists with mkdir(exist_ok=True).
- Iterate the direct children of the working directory; a regular file classified binary by is_binary is moved with shutil.move(str(file), binary_dir / file.name).
- Each successful move prints "Moved: <name> -> binary/<name>" and increments the counter.
- A failed move prints "Failed to move <name>: <error>" and continues with the next file.
- Summary: zero moves prints "No binary files found to move."; otherwise "Total binary files moved: <n>".
- The binary directory itself and subdirectories are never moved (only regular files are considered).

## Known Issues
The source called is_binary without importing it, which raises NameError on the first candidate file. The fixed implementation imports is_binary from dh.

## Constraints
Stdlib: pathlib, shutil. Third-party dh: is_binary(path) -> bool.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path
import shutil

from dh import is_binary


def main() -> None:
    cwd = Path.cwd()
    binary_dir = cwd / "binary"
    binary_dir.mkdir(exist_ok=True)
    files_moved = 0
    for f in cwd.iterdir():
        if f.is_file() and is_binary(Path(f)):
            try:
                shutil.move(str(f), binary_dir / f.name)
                print(f"Moved: {f.name} -> binary/{f.name}")
                files_moved += 1
            except Exception as e:
                print(f"Failed to move {f.name}: {e}")
    if files_moved == 0:
        print("No binary files found to move.")
    else:
        print(f"Total binary files moved: {files_moved}")


if __name__ == "__main__":
    raise SystemExit(main())
