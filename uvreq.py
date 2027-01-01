#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Extract package names from a uv.lock file into requirements.txt.

## Goal
Read uv.lock (TOML) in the current directory, pull every package name out of its name = "..." entries, print each name, and append it to requirements.txt in the current directory.

## Interface
- process_file(path: str) -> None — converts the argument to a Path, reads it as UTF-8, and scans every line; for each line containing the marker name = " (double-quote delimited), the package name is the text between that marker and the next double-quote.
- main() -> None — calls process_file("uv.lock").
Entry: raise SystemExit(main()) under a main guard; main returns None so the exit code is 0.

## Behavior & Invariants
- Every matching line yields one package name: it is printed and immediately appended to requirements.txt (opened in append mode, UTF-8, one name per line with a trailing newline).
- requirements.txt is created if absent and appended to, never truncated.
- Lines without the marker are ignored; names are emitted in file order.
- A missing uv.lock raises an unhandled FileNotFoundError.

## Constraints

- Stdlib only: pathlib. No argparse, no third-party dependencies.
"""

from __future__ import annotations
from pathlib import Path


def process_file(path: str) -> None:
    path = Path(path)
    content = path.read_text(encoding="utf-8")
    lines = content.splitlines()
    for line in lines:
        if 'name = "' in line:
            pkg_name = line.split('name = "')[1].split('"')[0]
            print(pkg_name)
            with Path("requirements.txt").open("a", encoding="utf-8") as f:
                f.write(pkg_name + "\n")


def main() -> None:
    process_file("uv.lock")


if __name__ == "__main__":
    raise SystemExit(main())
