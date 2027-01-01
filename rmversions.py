#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Strip version specifiers from a requirements file, leaving sorted unique package names.

## Goal
CLI: python rmversions.py FILE (sys.argv[1], required). Parses pip-requirements style lines, keeps bare package names (dropping version constraints), and rewrites FILE as one sorted unique name per line, then reports the count.

## Interface
- clean_requirements(fname: str) -> None: parse, normalize, rewrite, report.
Entry: the main guard takes fn = sys.argv[1] and calls clean_requirements(fn).

## Behavior
- Read the file UTF-8. After stripping, skip blank lines and lines starting with "#".
- Package name = the line cut at the first of ">", then "<", then "=", then "~" (cascade of splits on first occurrence), then stripped. A line with no specifier yields the whole stripped line.
- Names are collected into a set, so duplicates collapse and output is sorted ascending.
- Write the sorted names newline-joined in UTF-8 with no trailing newline, overwriting the file.
- Print "Updated  {fname} with {N} unique packages." (exactly two spaces after Updated).
- If no valid package lines exist, the file is overwritten with empty content and N is 0.
- A missing file or missing argument raises an unhandled traceback.

## Constraints
- stdlib only: pathlib, sys.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys


def clean_requirements(fname: str) -> None:
    with Path(fname).open(encoding="utf-8") as f:
        lines = f.readlines()
    packages = set()
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        pkg = line.split(">")[0].split("<")[0].split("=")[0].split("~")[0].strip()
        if pkg:
            packages.add(pkg)
    Path(fname).write_text("\n".join(sorted(packages)), encoding="utf-8")
    print(f"Updated  {fname} with {len(packages)} unique packages.")


if __name__ == "__main__":
    fn = sys.argv[1]
    clean_requirements(fn)
