#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement sorted_pkgs.py, a Termux CLI tool that lists installed dpkg packages by installed size in a terminal-width-adaptive table and caches the data as JSON.

## Goal
Query dpkg-query for installed packages and their sizes, sort largest first, write the result as a JSON file (installed.json by default), and print a name-plus-human-size table fitted to the terminal width.

## Interface
- DEFAULT_JSON: Path = Path("installed.json").
- human_size(kib: int) -> str: input is kibibytes; 1024*1024 or more renders as "gb", 1024 or more as "mb", otherwise "kb"; whole values print as an integer with the unit suffix, otherwise one decimal (for example "12mb", "3.5kb").
- get_installed() -> list[tuple[str, int]]: runs dpkg-query -W with a format of Status-Status, Package, and Installed-Size separated by tabs, one package per line, capture text, check enabled. Parse: lines without exactly three tab-separated fields are skipped; only status "installed" is kept; non-integer sizes are skipped; only positive sizes are kept. Returns (name, kib) pairs sorted by size descending. dpkg failures propagate (CalledProcessError).
- term_width() -> int: shutil.get_terminal_size with fallback (80, 24), the columns value.
- render(packages: list[tuple[str, int]], width: int) -> str: empty list renders as the empty string. Name column width is the longest name plus 2; when name width plus longest size string exceeds width the name width shrinks to max(6, width minus size width). Names longer than the column are truncated with two dots appended (or hard-truncated when the column is narrower than 3). Each line is the name left-padded to the name width followed by the size string, joined by newlines.
- main(argv: list[str]) -> int. Entry: sys.exit(main(sys.argv)) under the main guard.

## Behavior and Invariants
With no argument the JSON goes to installed.json; with one argument argv[1] is used as the JSON output path. The JSON payload is a list of objects with keys package, installed_kib, and installed_human, dumped with indent 2 and written via dh.atomic_write (which accepts an encoding keyword). The rendered table is printed to stdout. The function always returns 0.

## Constraints
; from __future__ import annotations. Stdlib: json, pathlib, shutil, subprocess, sys. External dh: atomic_write(path, text, encoding=...).

## Spec Gaps
The module docstring advertises a "-r refresh" flag and an N-filter for the biggest packages, but neither is implemented; the only accepted argument is the JSON output path. Implement the behavior above, not the stale docstring.
"""

from __future__ import annotations
import json
from pathlib import Path
import shutil
import subprocess
import sys

from dh import atomic_write


DEFAULT_JSON: Path = Path("installed.json")


def human_size(kib: int) -> str:
    if kib >= 1024 * 1024:
        value, unit = kib / (1024 * 1024), "gb"
    elif kib >= 1024:
        value, unit = kib / 1024, "mb"
    else:
        value, unit = float(kib), "kb"
    return f"{int(value)}{unit}" if value == int(value) else f"{value:.1f}{unit}"


def get_installed() -> list[tuple[str, int]]:

    proc = subprocess.run(
        ["dpkg-query", "-W", "-f=${db:Status-Status}\t${Package}\t${Installed-Size}\n"],
        capture_output=True,
        text=True,
        check=True,
    )
    packages: list[tuple[str, int]] = []
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        status, name, size_raw = parts
        if status != "installed":
            continue
        try:
            kib = int(size_raw)
        except ValueError:
            continue
        if kib > 0:
            packages.append((name, kib))
    packages.sort(key=lambda item: item[1], reverse=True)
    return packages


def term_width() -> int:

    return shutil.get_terminal_size(fallback=(80, 24)).columns


def render(packages: list[tuple[str, int]], width: int) -> str:
    if not packages:
        return ""
    entries: list[tuple[str, str]] = [(n, human_size(kb)) for n, kb in packages]
    name_max = max(len(n) for n, _ in entries)
    size_max = max(len(s) for _, s in entries)
    name_width = name_max + 2
    if name_width + size_max > width:
        name_width = max(6, width - size_max)
    lines: list[str] = []
    for name, size in entries:
        if len(name) > name_width:
            name = name[: name_width - 2] + ".." if name_width >= 3 else name[:name_width]
        lines.append(f"{name:<{name_width}}{size}")
    return "\n".join(lines)


def main(argv: list[str]) -> int:

    output_path: Path = Path(argv[1]) if len(argv) > 1 else DEFAULT_JSON
    packages = get_installed()
    payload = [{"package": name, "installed_kib": kib, "installed_human": human_size(kib)} for name, kib in packages]
    atomic_write(output_path, json.dumps(payload, indent=2), encoding="utf-8")
    print(render(packages, term_width()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
