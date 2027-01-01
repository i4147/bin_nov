#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a book-index generator: rebuild the chapter list of SUMMARY.md from the markdown files actually present under the current directory.

## Interface
- rglob(root, pattern="*", skip_dirs=None): standard scandir recursive matcher (fnmatchcase patterns, never follows symlinks, skips _RGLIB_SKIP_DIRS, ignores unreadable dirs).
- find_md_files(): rglob(cwd, "*.md") returned as paths relative to the cwd, then sorted.
- update_summary() -> None: no argparse, no arguments; the whole run lives under the main guard.

## Behavior & Invariants
Read the existing SUMMARY.md utf-8 and split into lines (the file must already exist; reading it is a hard requirement). The header is the maximal leading run of lines that are non-empty and do not start with the list marker "- ["; stop at the first list entry or blank line. Build one entry per found markdown file, with SUMMARY.md itself included as an ordinary chapter: the title is the file stem with underscores and slashes replaced by spaces, then title-cased; the entry text is "- [<title>](./<relative path>)" terminated by a newline. Rewrite SUMMARY.md as: the header lines (each on its own line), a blank line, then all entries. Print "Updated SUMMARY.md with <n> chapters.".

## Known Issues
The original wrote the header lines without newline separators, gluing them into a single line; the correct implementation terminates every header line with a newline.

## Constraints
; from __future__ import annotations; stdlib only: fnmatch, os, pathlib.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


def find_md_files():
    cwd = Path.cwd()
    md_files = []
    for path in rglob(cwd, "*.md"):
        rel_path = path.relative_to(cwd)
        md_files.append(rel_path)
    return md_files


def update_summary() -> None:
    md_files = find_md_files()
    md_files.sort()
    summarymd = Path("SUMMARY.md")
    lines = summarymd.read_text(encoding="utf-8").splitlines()
    header = []
    for line in lines:
        if line.strip() and not line.strip().startswith("- ["):
            header.append(line)
        else:
            break
    new_entries = []
    for md_file in md_files:
        title = md_file.stem.replace("_", " ").replace("/", " ").title()
        entry = f"- [{title}](./{md_file})\n"
        new_entries.append(entry)
    with summarymd.open("w", encoding="utf-8") as f:
        f.writelines(header)
        f.write("\n")
        f.writelines(new_entries)
    print(f"Updated SUMMARY.md with {len(new_entries)} chapters.")


if __name__ == "__main__":
    update_summary()
