#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Reduce a pip freeze output file to a deduplicated list of bare package names, overwriting the file in place.

## Interface
argparse with description "Clean pip freeze output and keep only package names (overwrite file)." and one positional: file (help "pip freeze output file").
- Module constant PKG_NAME_RE: anchored verbose regex matching optional leading whitespace, an optional leading -e flag followed by whitespace, then capturing the package name (group "name") as a run of letters, digits, underscores, dots and hyphens.
- def extract_package_name(line: str) -> str | None.
- def main() -> None. Exit 0 on success (main returns None).

## Behavior
extract_package_name: strip the line; empty or starting with # gives None; lines starting with git+, http:// or https:// give None; if the line contains @, the trimmed text before the first @ is the name (None when empty); otherwise return the regex name group, or None when there is no match.
main: read the file as UTF-8 ignoring decode errors, split into lines, extract names, deduplicate preserving first-occurrence order, and overwrite the file with one name per line plus a trailing newline. If the path is not an existing regular file, print an error and exit non-zero.

## Constraints
; from __future__ import annotations; stdlib argparse, pathlib, re only.

## Known Issues
The source raises SystemExit(msg) with msg undefined when the file is missing (NameError). Correct behavior: a clear missing-file error message and non-zero exit.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import re


PKG_NAME_RE = re.compile(
    r"""
    ^\s*
    (?:
        -e\s+
    )?
    (?P<name>[A-Za-z0-9_.\-]+)
    """,
    re.VERBOSE,
)


def extract_package_name(line: str) -> str | None:
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    if line.startswith(("git+", "http://", "https://")):
        return None
    if "@" in line:
        name = line.split("@", 1)[0].strip()
        return name or None
    match = PKG_NAME_RE.match(line)
    if match:
        return match.group("name")
    return None


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Clean pip freeze output and keep only package names (overwrite file)."
    )
    parser.add_argument("file", help="pip freeze output file")
    args = parser.parse_args()
    path = Path(args.file)
    if not path.is_file():
        raise SystemExit(f"file not found: {path}")
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    packages = []
    for line in lines:
        name = extract_package_name(line)
        if name:
            packages.append(name)
    seen = set()
    cleaned = [p for p in packages if not (p in seen or seen.add(p))]
    path.write_text("\n".join(cleaned) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
