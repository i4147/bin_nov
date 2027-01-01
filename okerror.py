#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Run black --check on every top-level .py file in the current directory and move each file into ok/ or error/ accordingly.

## Interface
Constants: ERROR_DIR = Path("error"); OK_DIR = Path("ok").
- def ensure_dirs() -> None: create both directories with exist_ok.
- def unique_destination(dest: Path) -> Path: return dest when it does not exist, else "{stem}_{counter}{suffix}" with counter rising from 1 until a free name is found.
- def black_check(path: Path) -> bool: run ["black", "--check", str(path)] with captured output; True only on returncode 0.
- def main() -> None. Entry: raise SystemExit(main()).

## Behavior
Before the loop both directories are created. Iterate Path().glob("*.py") (top level only); skip the file whose name equals the script's own __file__ name. For each file print "Checking {name}...", run the check, print "  OK MARK {dest}" on success or "  ERR MARK {dest}" on failure (check-mark / cross-mark prefixes with arrows), and shutil.move the file to the unique destination under ok/ or error/. Destinations are computed before moving, so same-named files never overwrite each other. Subdirectories and non-.py files are untouched; black missing from PATH or failing counts as ERROR for that file.

## Constraints
; from __future__ import annotations; stdlib pathlib, shutil, subprocess only. black is an external command assumed on PATH. Exit 0 when the loop completes.
"""

from __future__ import annotations
from pathlib import Path
import shutil
import subprocess


ERROR_DIR = Path("error")
OK_DIR = Path("ok")


def ensure_dirs() -> None:
    ERROR_DIR.mkdir(exist_ok=True)
    OK_DIR.mkdir(exist_ok=True)


def unique_destination(dest: Path) -> Path:
    if not dest.exists():
        return dest
    stem = dest.stem
    suffix = dest.suffix
    parent = dest.parent
    counter = 1
    while True:
        new_dest = parent / f"{stem}_{counter}{suffix}"
        if not new_dest.exists():
            return new_dest
        counter += 1


def black_check(path: Path) -> bool:
    result = subprocess.run(["black", "--check", str(path)], capture_output=True)
    return result.returncode == 0


def main() -> None:
    ensure_dirs()
    for py_file in Path().glob("*.py"):
        if py_file.name == Path(__file__).name:
            continue
        print(f"Checking {py_file}...")
        if black_check(py_file):
            dest = unique_destination(OK_DIR / py_file.name)
            print(f"  ✓ OK → {dest}")
        else:
            dest = unique_destination(ERROR_DIR / py_file.name)
            print(f"  ✗ ERROR → {dest}")
        shutil.move(str(py_file), str(dest))


if __name__ == "__main__":
    raise SystemExit(main())
