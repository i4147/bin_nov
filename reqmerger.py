#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement reqmerger.py, a CLI that merges the requirements.txt files of all top-level subdirectories of the current directory into the root requirements.txt.

## Goal
Collect each immediate subdirectory's requirements.txt, concatenate them under per-subdirectory header comments, deduplicate requirement lines, write the root requirements.txt, optionally delete the originals.

## Interface
- merge_requirements(root: Path, remove_originals: bool = False) -> Path: performs the merge and returns the output path (root / requirements.txt).
- main() -> None: argparse CLI.
Script entry: call main() and exit normally (main returns None).
argparse: prog name as invoked, description Merge requirements.txt from top-level subdirs.; single flag -r / --remove, action store_true, help Remove original requirements.txt files after merging.

## Behavior and Invariants
- Sources: immediate subdirectories of root that contain a requirements.txt, sorted by name.
- No sources: print No requirements.txt found in top-level subdirectories. and return the output path without writing.
- Output structure per source, in sorted order: a comment line of the form # --- <subdir name>/requirements.txt ---, then the file's lines, then an empty separator line.
- Dedup rule applies to non-empty, non-comment lines after stripping: first occurrence kept verbatim, later occurrences replaced by a comment line of the form # (duplicate) <original line>; blank and comment lines are always kept verbatim and never deduplicated.
- Final text: the joined lines with trailing whitespace stripped, plus one trailing newline, written via dh.atomic_write.
- Print Wrote <output path>. With -r, unlink each source requirements.txt and print Removed <path> for each.
- Read source files with default encoding via Path.read_text.

## Constraints
Shebang: Termux env python line; from __future__ import annotations first. Stdlib: argparse, pathlib, typing (TYPE_CHECKING only). External: dh.atomic_write. Keep the merge_requirements/main split.

## Known Issues
The original entry wrapped the exit value in a second SystemExit, forcing exit status 1; exit plainly after main().
"""

from __future__ import annotations
import argparse
from pathlib import Path
from typing import TYPE_CHECKING

from dh import atomic_write


def merge_requirements(root: Path, remove_originals: bool = False) -> Path:

    output = root / "requirements.txt"
    sources = sorted(p for p in root.iterdir() if p.is_dir() and (p / "requirements.txt").is_file())
    if not sources:
        print("No requirements.txt found in top-level subdirectories.")
        return output
    lines: list[str] = []
    seen: set[str] = set()
    for subdir in sources:
        req_file = subdir / "requirements.txt"
        lines.append(f"# --- {subdir.name}/requirements.txt ---")
        for raw in req_file.read_text().splitlines():
            stripped = raw.strip()
            if not stripped or stripped.startswith("#"):
                lines.append(raw)
                continue
            if stripped in seen:
                lines.append(f"# (duplicate) {raw}")
            else:
                seen.add(stripped)
                lines.append(raw)
        lines.append("")
    atomic_write(output, "\n".join(lines).rstrip() + "\n")
    print(f"Wrote {output}")
    if remove_originals:
        for subdir in sources:
            (subdir / "requirements.txt").unlink()
            print(f"Removed {subdir / 'requirements.txt'}")
    return output


def main() -> None:

    parser = argparse.ArgumentParser(description="Merge requirements.txt from top-level subdirs.")
    parser.add_argument(
        "-r", "--remove", action="store_true", help="Remove original requirements.txt files after merging."
    )
    args = parser.parse_args()
    merge_requirements(Path.cwd(), remove_originals=args.remove)


if __name__ == "__main__":
    raise SystemExit(main())
