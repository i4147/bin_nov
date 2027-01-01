#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement strip_installed_pkgs.py, a Termux script that removes already-installed and stdlib entries from a requirements file.

## Goal
Given a requirements file (default requirements.txt), delete lines naming packages that are installed in the environment or belong to the Python stdlib, de-duplicate and sort the rest, and rewrite the file.

## Interface
- read_requirements(filename) -> list[str]: open UTF-8; keep non-blank lines not starting with the comment character; each kept line is stripped, has hyphens replaced with underscores, and is lowercased.
- strip_installed_from_requirements(fname: str) -> None: installed = dh.get_installed_pkgs() normalized the same way (lowercase, hyphens to underscores, empties dropped); drop lines present in installed; drop lines present in dh.STDLIB; sort the remaining unique lines; overwrite the file as UTF-8 with one requirement per line plus a trailing newline; print "Removed {n} packages" where n is the number of dropped lines.
- "__main__": file name is argv[1] when given, else "requirements.txt".
- ; from __future__ import annotations; stdlib pathlib and sys plus dh.

## Constraints
dh is a device-side helper lib: get_installed_pkgs() returns the list of installed distribution names; STDLIB is a collection of stdlib module names used as a membership filter.

## Behavior
Comparison is by exact normalized name only; version specifiers are never parsed, so "pkg>=1" does not match an installed "pkg". An empty result leaves a file containing just a newline.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import STDLIB, get_installed_pkgs


def read_requirements(filename) -> list[str]:
    req_file = Path(filename)
    with req_file.open(encoding="utf-8") as f:
        return [line.strip().replace("-", "_").lower() for line in f if line.strip() and not line.startswith("#")]


def strip_installed_from_requirements(fname: str) -> None:
    installed = get_installed_pkgs()
    installed = [p.lower().replace("-", "_") for p in installed if p]
    lines = read_requirements(fname)
    new_lines = [line for line in lines if line not in installed]
    new_lines = [line for line in new_lines if line not in STDLIB]
    new_lines = sorted(set(new_lines))
    Path(fname).write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    removed = len(lines) - len(new_lines)
    print(f"Removed {removed} packages")


if __name__ == "__main__":
    fn = "requirements.txt"
    if len(sys.argv) > 1:
        fn = sys.argv[1]
    strip_installed_from_requirements(fn)
