#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement excolors.py, a CLI that scans the current directory tree for hex color codes and writes the normalized set into a file named colors.

## Goal
Walk the cwd (pruning junk and duplicate directories), read every non-binary text file, extract CSS-style hex colors, expand three-digit forms to six digits, and save the sorted unique six-digit colors to ./colors, reporting how many raw colors were found.

## Interface
- get_filez(root_dir: str | Path): generator of file paths under the root; a non-directory root yields the root path itself.
- COLOR_RE: compiled pattern matching a hash character followed by exactly three or six hexadecimal letters or digits, ending at a word boundary.
- pf(path: Path): extracts colors from one file.
- main() -> None: driver.
Script entry: run main() and exit with its return.

## Behavior and Invariants
- get_filez: os.walk top-down; for each subdirectory prune it (remove from dirnames) when dh.should_skip rejects it or its resolved path was already visited (symlink and cycle protection via a resolved-path set); yield each file path not rejected by should_skip.
- pf: read as UTF-8 ignoring decode errors; collect matches of COLOR_RE; deduplicate while preserving nothing about order (a set); when any found, print the file name, a colon and space, then the count via dh.cprint in cyan, and return the list; otherwise return an empty list.
- main: accumulate all results for files where dh.is_binary is false into one set; normalize each three-digit color by concatenating it with itself; drop the three-digit entries; write the final sorted unique six-digit colors joined by newlines (no trailing newline) to cwd / colors; print <count> colors found in green, where the count is the number of raw unique colors before normalization.

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib: os (walk), pathlib, re. External dh names exactly: cprint, is_binary, should_skip (should_skip rejects common junk and vendor directories). Keep the constant name and three-function split.

## Known Issues
The original entry wrapped the exit value in a second SystemExit, forcing exit status 1; exit with main's return directly.
"""

from __future__ import annotations
from os import walk as os_walk
from pathlib import Path
import re

from dh import cprint, is_binary, should_skip


def get_filez(root_dir: str | Path):

    visited_dirs: set[Path] = set()
    root_dir = Path(root_dir)
    if root_dir.is_dir():
        for dirpath, dirnames, filenames in os_walk(root_dir, topdown=True):
            base_path = Path(dirpath)
            for dirname in list(dirnames):
                full_path = base_path / dirname
                resolved_path = full_path.resolve()
                if should_skip(full_path) or resolved_path in visited_dirs:
                    dirnames.remove(dirname)
                visited_dirs.add(resolved_path)
            for filename in filenames:
                path = Path(dirpath) / filename
                if not should_skip(path):
                    yield path
    else:
        yield root_dir


COLOR_RE = re.compile(r"#([a-fA-F0-9]{6}|[a-fA-F0-9]{3})\b")


def pf(path: Path):
    content = path.read_text(encoding="utf-8", errors="ignore")
    found = []
    found = COLOR_RE.findall(content)
    found = list(set(found))
    if found:
        print(f"{path.name}", end=" : ")
        cprint(f"{len(found)}", color="cyan")
        return found
    return []


def main() -> None:
    cwd = Path.cwd()
    outfile = cwd / "colors"
    colorz = set()
    for path in get_filez(cwd):
        if not is_binary(path):
            result = pf(path)
            if result:
                colorz.update(result)
    colors = sorted(colorz)
    fc = len(colors)
    for c in colors:
        if len(c) == 3:
            normed = c * 2
            colors.append(normed)
    finals = []
    for k in sorted(set(colors)):
        if len(k) == 3:
            continue
        finals.append(k)
    finals = sorted(set(finals))
    outfile.write_text("\n".join(finals), encoding="utf-8")
    cprint(f"{fc} colors found", color="green")


if __name__ == "__main__":
    raise SystemExit(main())
