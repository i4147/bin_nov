#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Recursively remove .gitignore files and .github directories outside git repositories.

## Goal
Scan the resolved current directory and delete every .github directory and .gitignore file whose containing folder is not a git repository (no .git entry beside it; a .git file counts too, for worktrees/submodules). Never descend into .git directories or into .github dirs chosen for removal; the home-level .gitignore is exempt. Per-item lines plus totals are printed; returns 0.

## Interface
- is_git_repo(folder: Path) -> bool: (folder / ".git").exists().
- iter_targets(folder: Path, home: Path) -> Iterator[Path]: snapshot listdir (OSError → stop silently); skips entries named ".git"; directories named ".github" are yielded and pruned when the parent is not a repo, otherwise recursed into; files named ".gitignore" are yielded unless the parent resolves to home (resolve failures ignored) or the parent is a repo.
- main() -> int.
argparse: description wired from the module docstring's first content line; -d/--dry-run store_true, help "show what would be removed without deleting anything"; no positionals.

## Behavior and output
Prints "Scanning: {root}" and "Home (exempt from .gitignore removal): {home}" (home is resolved Path.home, falling back to unresolved on OSError/RuntimeError). Per target (vanished entries skipped): size = dh.gsz(target), the recursive byte size of the path; dry-run prints "[would remove] {target}  ({dh.fsz(size)})"; otherwise rmtree for dirs / unlink for files — OSError prints "[skip] {target}: {exc}" to stderr and continues — success prints "[removed] {target}  ({fsz})". Ends with "{Would remove|Removed} {n} item(s)." and "Space freed: {fsz(total)}" after a blank line.

## Constraints
Shebang and annotations future import; stdlib: argparse, pathlib, shutil, sys, typing; external dh (fsz: bytes to human-readable; gsz: path to total bytes).
"""

from __future__ import annotations
import argparse
from pathlib import Path
import shutil
import sys
from typing import TYPE_CHECKING, Iterator

from dh import fsz, gsz


def is_git_repo(folder: Path) -> bool:
    """A folder is a git repo if it holds a .git entry (dir, or file for worktrees/submodules)."""
    return (folder / ".git").exists()


def iter_targets(folder: Path, home: Path) -> Iterator[Path]:
    """
    Generator-style walker yielding removal candidates one at a time.

    - Skips .git directories entirely (fast, and never touches git metadata).
    - Does not descend into a .github directory once it's marked for removal.
    - Skips ~/.gitignore (the user's home-level .gitignore).
    """
    try:
        entries = list(folder.iterdir())
    except OSError:
        return

    for entry in entries:
        # Never walk into git metadata
        if entry.name == ".git":
            continue

        if entry.is_dir():
            if entry.name == ".github" and not is_git_repo(entry.parent):
                yield entry
                continue  # pruned — don't look inside what we'll delete
            yield from iter_targets(entry, home)

        elif entry.is_file() and entry.name == ".gitignore":
            # Preserve ~/.gitignore
            try:
                if entry.parent.resolve() == home:
                    continue
            except OSError:
                pass
            if not is_git_repo(entry.parent):
                yield entry


def main() -> int:

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument(
        "-d", "--dry-run", action="store_true", help="show what would be removed without deleting anything"
    )
    args = parser.parse_args()

    root = Path.cwd().resolve()
    try:
        home = Path.home().resolve()
    except (OSError, RuntimeError):
        home = Path.home()

    print(f"Scanning: {root}")
    print(f"Home (exempt from .gitignore removal): {home}\n")

    total_freed = 0
    removed_count = 0

    for target in iter_targets(root, home):
        if not target.exists():
            continue

        size = gsz(target)

        if args.dry_run:
            print(f"[would remove] {target}  ({fsz(size)})")
        else:
            try:
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()
            except OSError as exc:
                print(f"[skip] {target}: {exc}", file=sys.stderr)
                continue
            print(f"[removed] {target}  ({fsz(size)})")

        total_freed += size
        removed_count += 1

    verb = "Would remove" if args.dry_run else "Removed"
    print(f"\n{verb} {removed_count} item(s).")
    print(f"Space freed: {fsz(total_freed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
