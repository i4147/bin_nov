#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement termux_strip_installed.py, a Termux CLI utility that prunes already-installed dpkg packages from a package list file in place.

## Goal
Given a text file of one package name per line, remove every line naming a package that dpkg reports as installed, rewrite the file with the remainder, and report counts. Run on Termux/Android where dpkg-query and dpkg live in the Termux prefix.

## Interface
- get_installed_packages() -> set[str]: returns the set of package names whose dpkg status equals install ok installed.
- main(argv: list[str]) -> int: full CLI; returns the process exit code.
Script entry: run main(sys.argv) and exit with its integer return.

## Behavior and Invariants
- Wrong argument count: print usage line naming the script basename and PKGS_FILE to stderr, return 2.
- Missing or non-regular input path (after expanduser): print error to stderr, return 1.
- dpkg-query absent: print an explanatory error to stderr and exit 2; nonzero dpkg-query exit: print its stderr to stderr and exit 2.
- Query dpkg-query -W with a format emitting Package, a tab, Status per line; keep only names whose status field is exactly install ok installed.
- Read the input as UTF-8; skip empty lines; a line whose stripped text names an installed package is removed, all others kept in original order.
- Rewrite the file via dh.atomic_write (atomic in-place replace) as newline-joined kept lines plus one trailing newline only when non-empty.
- Print a summary: removed N installed package(s), kept M / total line(s); if any removed, also print them comma-separated on a removed: line. Return 0.

## Constraints
Shebang must be the Termux env python line; from __future__ import annotations first. Stdlib: pathlib, subprocess, sys. External: dh.atomic_write as described.

## Known Issues
The original entry wrapped the exit value in a second SystemExit, forcing exit status 1 always; exit with main's return code directly.
"""

from __future__ import annotations
from pathlib import Path
import subprocess
import sys

from dh import atomic_write


def get_installed_packages() -> set[str]:
    """Return the set of packages whose dpkg status is 'install ok installed'."""

    try:
        proc = subprocess.run(
            ["dpkg-query", "-W", "-f=${Package}\t${Status}\n"], capture_output=True, text=True, check=False
        )
    except FileNotFoundError:
        print("error: dpkg-query not found (is this a Termux/dpkg system?)", file=sys.stderr)
        raise SystemExit(2)

    if proc.returncode != 0:
        print(f"error: dpkg-query failed: {proc.stderr.strip()}", file=sys.stderr)
        raise SystemExit(2)

    installed: set[str] = set()
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        name, _, status = line.partition("\t")
        if status.strip() == "install ok installed":
            installed.add(name.strip())
    return installed


def main(argv: list[str]) -> int:

    if len(argv) != 2:
        print(f"usage: {Path(argv[0]).name} PKGS_FILE", file=sys.stderr)
        return 2

    path = Path(argv[1]).expanduser()
    if not path.is_file():
        print(f"error: not a regular file: {path}", file=sys.stderr)
        return 1

    installed = get_installed_packages()

    original = path.read_text(encoding="utf-8").splitlines()

    # Keep only non-empty lines whose package is NOT installed.
    remaining: list[str] = []
    removed: list[str] = []
    for line in original:
        name = line.strip()
        if not name:
            continue
        if name in installed:
            removed.append(name)
        else:
            remaining.append(name)

    atomic_write(path, "\n".join(remaining) + ("\n" if remaining else ""), encoding="utf-8")

    print(f"removed {len(removed)} installed package(s), kept {len(remaining)} / {len(original)} line(s)")
    if removed:
        print("removed:", ", ".join(removed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
