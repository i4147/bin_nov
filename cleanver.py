#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Reduce a requirements file to bare package names, one per line.

## Goal
CLI: python cleanver.py FILE (argv[1], required). Strips version constraints and extras from each requirement line, keeping only the package name, and rewrites FILE as one name per line with a trailing newline, preserving file order.

## Interface
- cleanver(path: Path) -> None: read, extract names, rewrite.
Entry: the main guard takes fn = Path(sys.argv[1]) and calls cleanver(fn); a missing argument raises an unhandled IndexError.

## Behavior
- Read the file as UTF-8 and splitlines without terminators.
- Skip blank lines and lines starting with "#".
- For each kept line, extract the package name by cutting at the first of "==" then ">=" then "<=" then "~=" then " @ " (cascade of first-occurrence splits in that order), then cut at the first space, then strip. A line with no specifier yields its first whitespace token.
- Names are kept in file order; duplicates are not removed and no sorting happens.
- Write the names newline-joined with one final trailing newline, UTF-8. The final file content must be the result of a single write after all lines are processed.
- A missing file raises an unhandled traceback.

## Known Issues
The original called path.read_text(enconding="utf-8") — a misspelled keyword argument — so every run raised TypeError before anything was written. Fixed behavior: read with encoding="utf-8"; the rewrite then succeeds as specified above.

## Constraints
- stdlib only: pathlib, sys.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys


def cleanver(path: Path) -> None:
    lines = path.read_text(enconding="utf-8").splitlines(keepends=False)
    package_names = []
    for line in lines:
        if not line or line.startswith("#"):
            continue
        pkg = line.split("==")[0].split(">=")[0].split("<=")[0].split("~=")[0].split(" @ ")[0].split(" ")[0]
        package_names.append(pkg.strip())
        path.write_text("\n".join(package_names) + "\n", encoding="utf-8")


if __name__ == "__main__":
    fn = Path(sys.argv[1])
    cleanver(fn)
