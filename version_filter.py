#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement version_filter.py, a CLI cleaner that removes obsolete or unwanted wheel files from a directory.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, docstring stating the two deletion rules; stdlib os/pathlib/re.

Constants:
- `WHL_DIRECTORY` = Path(".")
- `WHL_PATTERN` — compiled regex matching wheel filenames: a name group of word characters and hyphens; a version group of digits and dots optionally followed by a hyphen and an 8-digit date; a python/platform tag group accepting exactly: py3-none-any, cp37-abi3-linux_armv8l, cp312-cp312-linux_armv8l, cp312-cp312-linux_arm, py3-none-linux_armv8l; ending with .whl.
- `PY3_NONE_ANY_BLOCKLIST` = frozenset({"pycryptodome", "matplotlib"}).

Functions:
- `_parse_wheel(filename: str) -> tuple[str, str, str] | None` — match against WHL_PATTERN, returning (name, version, python tag) or None.
- `_latest_dates(parsed) -> dict[str, str]` — given (filename, name, version, tag) tuples, map each package name to the greatest date suffix among its date-stamped versions (versions containing a hyphen; compare the segment after the last hyphen lexicographically).
- `cleanup_wheels(whl_files: list[str], directory: Path = WHL_DIRECTORY) -> int` — parse all files; delete, via unlink, every wheel that either is a py3-none-any build of a blocklisted package, or is date-stamped with a date that is not the package's latest; print `Deleted: <filename>` per deletion; return the count.
- `main() -> None` — list *.whl filenames in WHL_DIRECTORY, run cleanup, print `Number of files deleted: <n>`.

## Behavior
Files not matching the pattern are never touched. Entry: main guard `raise SystemExit(main())`.
"""

from __future__ import annotations
import os
from pathlib import Path
import re


WHL_DIRECTORY = Path(".")

WHL_PATTERN = re.compile(
    r"(?P<name>[\w\-]+)"
    r"-(?P<version>[\d\.]+(?:-\d{8})?)"
    r"-(?P<python>"
    r"py3-none-any"
    r"|cp37-abi3-linux_armv8l"
    r"|cp312-cp312-linux_armv8l"
    r"|cp312-cp312-linux_arm"
    r"|py3-none-linux_armv8l"
    r")\.whl"
)

PY3_NONE_ANY_BLOCKLIST: frozenset[str] = frozenset({"pycryptodome", "matplotlib"})


def _parse_wheel(filename: str) -> tuple[str, str, str] | None:
    match = WHL_PATTERN.match(filename)
    if match is None:
        return None
    return match.group("name"), match.group("version"), match.group("python")


def _latest_dates(parsed: list[tuple[str, str, str, str]]) -> dict[str, str]:
    latest: dict[str, str] = {}
    for _, name, version, _ in parsed:
        if "-" not in version:
            continue
        date_part = version.rsplit("-", 1)[-1]
        if date_part > latest.get(name, ""):
            latest[name] = date_part
    return latest


def cleanup_wheels(whl_files: list[str], directory: Path = WHL_DIRECTORY) -> int:

    parsed: list[tuple[str, str, str, str]] = []
    for filename in whl_files:
        info = _parse_wheel(filename)
        if info is not None:
            parsed.append((filename, *info))

    latest_versions = _latest_dates(parsed)

    deleted = 0
    for filename, name, version, python_variant in parsed:
        blocked_py3 = name in PY3_NONE_ANY_BLOCKLIST and python_variant == "py3-none-any"

        outdated = "-" in version and version.rsplit("-", 1)[-1] != latest_versions.get(name)

        if not (blocked_py3 or outdated):
            continue

        (directory / filename).unlink()
        print(f"Deleted: {filename}")
        deleted += 1

    return deleted


def main() -> None:
    whl_files = [f for f in os.listdir(WHL_DIRECTORY) if f.endswith(".whl")]
    deleted = cleanup_wheels(whl_files)
    print(f"Number of files deleted: {deleted}")


if __name__ == "__main__":
    raise SystemExit(main())
