#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Uninstall pip packages by exact name or by substring, matching against installed distribution names.

## Goal
Given one or more patterns, match them against the names of installed distributions and uninstall the matches via pip with -y (no confirmation). Default mode is exact-name matching (case-insensitive); the -w first argument switches to substring matching against lowercased names.

## Interface
- get_installed_packages() -> list[str]: via importlib.metadata.distributions(), returns every distribution's metadata Name, skipping distributions whose Name is None.
- uninstall(packages: list[str]) -> int: invokes pip's internal CLI main with ["uninstall", "-y", *packages] and returns pip's exit code.
- main() -> None. Entry: raise SystemExit(main()).

## Behavior & Invariants
- CLI (plain sys.argv, no argparse): usage "python piu.py [-w] <package> [<package> ...]". No arguments at all, or -w with no patterns after it: print usage and exit 1.
- Exact mode: a pattern matches when its lowercase form equals the lowercase Name of an installed distribution; the original-cased Name is what gets uninstalled. Substring (-w) mode: a pattern matches when its lowercase form appears anywhere in a lowercase installed name. Matches accumulate in a set (duplicates collapse).
- No matches: print "No matching packages found" and return without invoking pip.
- Matches: call uninstall(sorted(matched)); pip's own output goes to the terminal.

## Constraints
Third-party: pip (only pip._internal.cli.main.main), importlib.metadata is stdlib; both imported inside the functions that use them. Stdlib: __future__ annotations, sys. Module is importable without side effects. Termux shebang.

## Known Issues
Entry line double-wrapped main in SystemExit, so a successful run printed "None" to stderr and exited 1; fixed entry exits 0 on success and preserves exit 1 for usage errors.
"""

from __future__ import annotations
import sys


def get_installed_packages() -> list[str]:

    from importlib.metadata import distributions

    return [dist.metadata["Name"] for dist in distributions() if dist.metadata["Name"] is not None]


def uninstall(packages: list[str]) -> int:

    from pip._internal.cli.main import main as pip_main

    args = ["uninstall", "-y", *packages]
    return pip_main(args)


def main() -> None:

    argv: list[str] = sys.argv[1:]
    if not argv:
        print("Usage: python piu.py [-w] <package> [<package> ...]")
        sys.exit(1)
    wildcard: bool = argv[0] == "-w"
    patterns: list[str] = argv[1:] if wildcard else argv
    if not patterns:
        print("Usage: python piu.py [-w] <package> [<package> ...]")
        sys.exit(1)
    installed: list[str] = get_installed_packages()
    installed_map: dict[str, str] = {name.lower(): name for name in installed}
    matched: set[str] = set()
    if wildcard:
        for pattern in patterns:
            p: str = pattern.lower()
            for name in installed:
                if p in name.lower():
                    matched.add(name)
    else:
        for pattern in patterns:
            p = pattern.lower()
            if p in installed_map:
                matched.add(installed_map[p])
    if not matched:
        print("No matching packages found")
        return
    uninstall(sorted(matched))


if __name__ == "__main__":
    raise SystemExit(main())
