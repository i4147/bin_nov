#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Build a wheel from the current project directory into /sdcard/whl.

## Goal
From inside a Python project directory, runs the external wheel tool to pack the current directory, with the built wheel delivered to /sdcard/whl (shared storage). The script first moves to the parent directory so the project path can be passed cleanly. Importing the module does nothing.

## Interface
No functions; script contract only. No arguments or flags: the current directory is the input. Output: whatever the wheel tool prints; the script itself adds nothing. Exit status is 0 regardless of the tool's result (check=False).

## Behavior
- target_dir = Path.cwd().resolve() — the absolute, symlink-resolved project directory.
- os.chdir(target_dir.parent) — the process moves up one directory before invoking the tool.
- subprocess.run(["wheel", "pack", str(target_dir), "-d", "/sdcard/whl"], check=False) — the target is passed as the resolved absolute path; a nonzero tool exit does not raise.
- The wheel executable must exist on PATH; if it does not, subprocess raises an unhandled FileNotFoundError.
- The process cwd remains at the parent directory afterwards (the script then exits).

## Constraints
- stdlib only: os, pathlib, subprocess.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
import os
from pathlib import Path
import subprocess


if __name__ == "__main__":
    target_dir = Path.cwd().resolve()
    os.chdir(target_dir.parent)
    subprocess.run(["wheel", "pack", str(target_dir), "-d", "/sdcard/whl"], check=False)
