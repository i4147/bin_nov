#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a project-renaming CLI that replaces the current directory's name across text file contents, file and folder names, and finally renames the project directory itself.

## Goal
Run inside the project to rename. Given one argument NEW_NAME, replace every occurrence of the current directory name (case-insensitive) in all text files and in every file/folder name, then rename the root folder. Casing style is preserved: UPPER stays UPPER, lower stays lower, Title stays Title, other casings pass through unchanged.

## Interface
- build_replacer(old: str, new: str) -> tuple[re.Pattern, replacement function]: the pattern is re.escape(old) compiled with IGNORECASE; the replacement maps each matched token to new.upper(), new.lower(), new.title() or new according to the token's casing (isupper / islower / istitle checks in that order).
- iter_paths(root: Path) -> Iterator[Path]: os.walk order with SKIP_DIRS pruned from dirnames; per directory each subdirectory then each file is yielded.
- replace_in_file(path: Path, pattern, repl) -> bool: True only when the file's UTF-8 text changed and was rewritten.
- validate_new_name(new: str, old: str, target: Path) -> str | None: an error message or None; rejects empty names, "." and "..", names containing "/" or the other path separator, new equal to old, and targets that already exist.
- main(argv: list[str]) -> int: 0 on success, 1 on any failure. Entry: sys.exit(main(sys.argv)).

## Behavior & Invariants
- Exactly one argument is required; otherwise "Usage: {argv[0]} NEW_NAME" on stderr, return 1.
- root is the resolved cwd; old is root.name; new is the stripped argument; target is root.with_name(new). Validation failures print "error: {message}" to stderr and return 1. Old names shorter than 3 characters warn about likely unrelated matches.
- Content pass: every regular file that is not a symlink and reads as UTF-8 (UnicodeDecodeError and OSError skip it silently) is substituted and, when changed, written atomically; write failures print "warning: could not update '{path}': {exc}" to stderr.
- Rename pass: paths sorted deepest-first (part count, descending) so children move before parents; only names matching the pattern are renamed; a conflicting destination prints "skipped: '{dst}' already exists, rename it manually" and counts as failed; OSError prints "warning: could not rename '{src}': {exc}" and counts as failed.
- Finally root is renamed to target; failure prints "error: could not rename project directory: {exc}" and returns 1.
- Success output: "Renamed project '{old}' -> '{new}'", the new path, counts of files updated and files/folders renamed, a skipped/failed count when nonzero, and one "  {before}  ->  {after}" line per rename.

## Constraints
 stdlib: os, pathlib, re, sys, typing (Callable, Iterator).
- dh helpers as used: SKIP_DIRS (collection of directory names to prune: VCS, caches, venvs, node_modules); atomic_write(path, content, encoding="utf-8") writes text atomically. No argparse.
"""

from __future__ import annotations
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Callable, Iterator

from dh import SKIP_DIRS, atomic_write


def build_replacer(old: str, new: str) -> tuple[re.Pattern, Callable[[re.Match], str]]:

    pattern = re.compile(re.escape(old), re.IGNORECASE)

    def _repl(match: re.Match) -> str:
        token = match.group(0)
        if token.isupper():
            return new.upper()
        if token.islower():
            return new.lower()
        if token.istitle():
            return new.title()
        return new

    return pattern, _repl


def iter_paths(root: Path) -> Iterator[Path]:
    """Yield every file and folder under root, pruning SKIP_DIRS."""

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        base = Path(dirpath)
        for name in dirnames:
            yield base / name
        for name in filenames:
            yield base / name


def replace_in_file(path: Path, pattern: re.Pattern, repl: Callable[[re.Match], str]) -> bool:

    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return False
    new_text = pattern.sub(repl, text)
    if new_text == text:
        return False
    try:
        atomic_write(path, new_text, encoding="utf-8")
    except OSError as exc:
        print(f"warning: could not update '{path}': {exc}", file=sys.stderr)
        return False
    return True


def validate_new_name(new: str, old: str, target: Path) -> str | None:
    if not new or new in {".", ".."}:
        return "new name is empty or reserved"
    if "/" in new or "\\" in new:
        return "new name must not contain path separators"
    if new == old:
        return "old and new names are identical"
    if target.exists():
        return f"{target} already exists"
    return None


def main(argv: list[str]) -> int:

    if len(argv) != 2:
        print(f"Usage: {argv[0]} NEW_NAME", file=sys.stderr)
        return 1

    root = Path.cwd().resolve()
    old = root.name
    new = argv[1].strip()
    target = root.with_name(new)

    error = validate_new_name(new, old, target)
    if error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if len(old) < 3:
        print(f"warning: old name '{old}' is very short; many unrelated matches are likely", file=sys.stderr)

    pattern, repl = build_replacer(old, new)
    paths = list(iter_paths(root))

    files_updated = 0
    for path in paths:
        if path.is_file() and not path.is_symlink() and replace_in_file(path, pattern, repl):
            files_updated += 1

    renamed: list[tuple[str, str]] = []
    failed = 0
    # Deepest first, so parents are still at their original path when children are renamed.
    for src in sorted(paths, key=lambda p: len(p.parts), reverse=True):
        if not pattern.search(src.name):
            continue
        new_name = pattern.sub(repl, src.name)
        dst = src.with_name(new_name)
        if dst.exists():
            print(f"skipped: '{dst}' already exists, rename it manually", file=sys.stderr)
            failed += 1
            continue
        try:
            src.rename(dst)
            renamed.append((src.name, new_name))
        except OSError as exc:
            print(f"warning: could not rename '{src}': {exc}", file=sys.stderr)
            failed += 1

    try:
        root.rename(target)
    except OSError as exc:
        print(f"error: could not rename project directory: {exc}", file=sys.stderr)
        return 1

    print(f"Renamed project '{old}' -> '{new}'")
    print(f"  new path:              {target}")
    print(f"  files updated:         {files_updated}")
    print(f"  files/folders renamed: {len(renamed)}")
    if failed:
        print(f"  skipped/failed:        {failed}")
    for before, after in renamed:
        print(f"    {before}  ->  {after}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
