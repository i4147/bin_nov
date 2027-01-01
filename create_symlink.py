#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux script that exposes every script in two home directories under an extension-less name via symlinks.

## Goal
In ~/bashbin (shell scripts) and ~/bin (Python scripts), give each .sh or .py file a symlink named after its stem so the script can be invoked without typing the extension.

## Interface
- Module constants BASHBIN: Path = Path.home() / "bashbin" and BIN: Path = Path.home() / "bin".
- def process_dir(cwd: Path, ext: str) -> None: manage symlinks for cwd.glob("*.ext") matches.
- Entry: process_dir(BASHBIN, "sh") then process_dir(BIN, "py"); no CLI arguments.

## Behavior & Invariants
- Each match is resolved to its absolute path; the link path is the file's stem in the same directory.
- Link absent: create a symlink to the resolved file and print "Created: <link name> -> <file name>".
- Link present as a regular file (not a symlink): unlink it, recreate the symlink, and print the same Created line.
- Link present as a symlink: leave it untouched with no output.
- Missing directories simply match nothing; never create the directories.
- Order: bashbin .sh files first, then bin .py files.

## Spec Gaps
Handling of dangling symlinks (a link that is a symlink to a missing target) is unspecified; treat them like any other existing symlink and skip.

## Constraints
Stdlib only: pathlib.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path


BASHBIN: Path = Path.home() / "bashbin"
BIN: Path = Path.home() / "bin"


def process_dir(cwd: Path, ext: str) -> None:
    for path in cwd.glob(f"*.{ext}"):
        path = path.resolve()
        symlink_path = path.with_name(path.stem)
        if symlink_path.exists() and not symlink_path.is_symlink():
            symlink_path.unlink()
            symlink_path.symlink_to(path)
            print(f"Created: {symlink_path.name} -> {path.name}")
            continue
        if symlink_path.exists() and symlink_path.is_symlink():
            continue
        if not symlink_path.exists() or not symlink_path.is_symlink():
            symlink_path.symlink_to(path)
            print(f"Created: {symlink_path.name} -> {path.name}")


if __name__ == "__main__":
    process_dir(BASHBIN, "sh")
    process_dir(BIN, "py")
