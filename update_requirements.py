#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI tool "upgradable" that reads a pip freeze file, queries PyPI concurrently for newer releases, prints a color-coded report, and writes the upgradable pins to a file.

## Goal

Given a pip freeze output file (default requirements.txt in the current directory), determine which installed packages have a newer version on PyPI, print a per-package report to stdout, and write each upgradable package as a `name==newversion` pin file (default upgradable.txt). Runs as a Termux/Android CLI script; may also be imported.

## Interface

Constants: _TIMEOUT = 10.0 (HTTP timeout, seconds); _DEFAULT_INPUT = "requirements.txt"; _DEFAULT_OUTPUT = "upgradable.txt"; _DIM = ANSI dim sequence (CSI 2 m); _GREEN = ANSI green (CSI 32 m); _RESET = ANSI reset (CSI 0 m); _EDITABLE_RE = compiled regex matching lines beginning (after optional whitespace) with -e or --editable followed by a word boundary.

- parse_freeze(path: Path) -> dict[str, str]: parse freeze lines into name -> installed version. Skips blank lines, lines starting with # after stripping, editable installs (per _EDITABLE_RE), any line containing @ (direct references), and lines without a == separator or with empty name/version on either side. Name and version are stripped. Later duplicates overwrite earlier ones.
- fetch_latest(session: requests.Session, name: str) -> tuple[str, str | None]: GET https://pypi.org/pypi/{name}/json with the 10 second timeout. HTTP 404 yields (name, None). On success return (name, str(info.version)). Any requests.RequestException, KeyError, or ValueError yields (name, None); never raises.
- find_upgradable(installed: dict[str, str], *, max_workers: int = MAX_WORKERS) -> dict[str, tuple[str, str]]: empty input returns {}. Fetch latest versions concurrently using a requests.Session with User-Agent header "requirements-updater/1.0" and a ThreadPoolExecutor of max_workers. A package is upgradable when packaging.version.Version(new) > Version(current); if either version is invalid (InvalidVersion), fall back to plain inequality. Returns name -> (current, latest) for upgradable packages only.
- render(installed: dict[str, str], upgradable: dict[str, tuple[str, str]]) -> str: one output line per installed package in input order. Upgradable: "{name} {current} {GREEN}{new}{RESET}". Not upgradable: "{name} {DIM}{current} {current}{RESET}". Lines joined with newline.
- write_upgradable(path: Path, upgradable: dict[str, tuple[str, str]]) -> None: atomically write one "name==new" line per upgradable package via dh.atomic_write, UTF-8.
- main(argv: list[str] | None = None) -> int: full pipeline; returns 0 or 1.

CLI (argparse, prog "upgradable", description "Show packages with newer versions available on PyPI."): positional src, nargs "?", type Path, default "requirements.txt", help "pip freeze output (default: requirements.txt)"; flag -o/--output, type Path, default "upgradable.txt", help "file to write upgradable pins to (default: upgradable.txt)". Exit codes: 0 on success, 1 when the input file does not exist (message "error: file not found: {src}" on stderr). On success print the report (only if non-empty), then a blank line followed by "{count} upgradable package(s) written to {output}". Entry point under the main guard: raise SystemExit(main()).

## Behavior & Invariants

- Network lookups run in parallel; each lookup is independent and failure-isolated: a package whose metadata cannot be fetched is simply not reported as upgradable.
- The report always covers every installed package (superset of the pins file contents), preserving parse order.
- The pins file is written even when zero packages are upgradable (empty content).
- Version comparison must use PEP 440 semantics (packaging) with the string-inequality fallback.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: argparse, pathlib, re, sys, typing, concurrent.futures, packaging.version. Third-party: requests (Session with .get returning .status_code/.json()), packaging (Version, InvalidVersion), dh (MAX_WORKERS: default worker count for thread pools; atomic_write(path, text, encoding=...) writes the file atomically via temp file plus rename).
- Report goes to stdout, errors to stderr; module usable as importable API.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Final

from dh import MAX_WORKERS, atomic_write
import requests


_TIMEOUT: Final[float] = 10.0
_DEFAULT_INPUT: Final[str] = "requirements.txt"
_DEFAULT_OUTPUT: Final[str] = "upgradable.txt"
_DIM: Final[str] = "\033[2m"
_GREEN: Final[str] = "\033[32m"
_RESET: Final[str] = "\033[0m"
_EDITABLE_RE = re.compile(r"^\s*(?:-e|--editable)\b")


def parse_freeze(path: Path) -> dict[str, str]:
    installed: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if _EDITABLE_RE.match(line):
            continue
        if "@" in line:
            continue
        name, sep, version = line.partition("==")
        if not sep:
            continue
        name = name.strip()
        version = version.strip()
        if not name or not version:
            continue
        installed[name] = version
    return installed


def fetch_latest(session: requests.Session, name: str) -> tuple[str, str | None]:

    try:
        r = session.get(f"https://pypi.org/pypi/{name}/json", timeout=_TIMEOUT)
        if r.status_code == 404:
            return name, None
        r.raise_for_status()
        return name, str(r.json()["info"]["version"])
    except (requests.RequestException, KeyError, ValueError):
        return name, None


def find_upgradable(installed: dict[str, str], *, max_workers: int = MAX_WORKERS) -> dict[str, tuple[str, str]]:

    from concurrent.futures import ThreadPoolExecutor, as_completed
    from packaging.version import InvalidVersion, Version

    if not installed:
        return {}
    latest: dict[str, str | None] = {}
    with requests.Session() as session:
        session.headers["User-Agent"] = "requirements-updater/1.0"
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {pool.submit(fetch_latest, session, name): name for name in installed}
            for fut in as_completed(futures):
                name, ver = fut.result()
                latest[name] = ver
    upgradable: dict[str, tuple[str, str]] = {}
    for name, current in installed.items():
        new = latest.get(name)
        if new is None:
            continue
        try:
            is_newer = Version(new) > Version(current)
        except InvalidVersion:
            is_newer = new != current
        if is_newer:
            upgradable[name] = (current, new)
    return upgradable


def render(installed: dict[str, str], upgradable: dict[str, tuple[str, str]]) -> str:
    lines: list[str] = []
    for name, current in installed.items():
        if name in upgradable:
            _, new = upgradable[name]
            lines.append(f"{name} {current} {_GREEN}{new}{_RESET}")
        else:
            lines.append(f"{name} {_DIM}{current} {current}{_RESET}")
    return "\n".join(lines)


def write_upgradable(path: Path, upgradable: dict[str, tuple[str, str]]) -> None:

    atomic_write(path, "\n".join(f"{name}=={new}" for name, (_, new) in upgradable.items()), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:

    parser = argparse.ArgumentParser(
        prog="upgradable", description="Show packages with newer versions available on PyPI."
    )
    parser.add_argument(
        "src", nargs="?", default=_DEFAULT_INPUT, type=Path, help=f"pip freeze output (default: {_DEFAULT_INPUT})"
    )
    parser.add_argument(
        "-o",
        "--output",
        default=Path(_DEFAULT_OUTPUT),
        type=Path,
        help=f"file to write upgradable pins to (default: {_DEFAULT_OUTPUT})",
    )
    args = parser.parse_args(argv)
    if not args.src.is_file():
        print(f"error: file not found: {args.src}", file=sys.stderr)
        return 1
    installed = parse_freeze(args.src)
    upgradable = find_upgradable(installed, max_workers=MAX_WORKERS)
    write_upgradable(args.output, upgradable)
    report = render(installed, upgradable)
    if report:
        print(report)
    print(f"\n{len(upgradable)} upgradable package(s) written to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
