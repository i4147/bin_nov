#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement clean_meta.py, a Termux CLI that deletes noise lines from package metadata and README files to save space.

## Goal
Replace selected junk lines with blank lines in .metadata, .md, and METADATA files: PyPI classifier lines, badge markdown, project-URL lines, and several RFC 822 metadata headers. Reports the total bytes saved.

## Interface
Constants: blank_line is a single newline string; IMAGE_RE matches, case-insensitively, lines that start (after optional whitespace) with an RST image directive (two dots, space, image::), a ":target:" field, or a ":alt:" field.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips the fixed set of VCS/cache/venv/node_modules/build dirs; slashed patterns delegate to Path.rglob.
- process_file(path: str | Path) -> None
- main() -> None; entry under the main guard via raise SystemExit(main()).

## Behavior & Invariants
- A line is replaced by a blank line when its content stripped of trailing newline characters: starts with "classifier" case-insensitively; starts with an opening bracket plus exclamation mark (shield.io badges); starts with "project-url" case-insensitively; starts with one of the header prefixes Metadata-Version, Home-page, Author, Maintainer, License, Platform, Requires-Python, Description-Content-Type, Provides-Extra; or matches IMAGE_RE.
- Read as UTF-8; unreadable files print a skip warning with the error.
- When nothing was replaced the file is untouched; otherwise it is rewritten as UTF-8 and the name prints with the replaced count colored via dh.cprint(text, color="cyan").
- main(): records the tree size before with dh.gsz(cwd); the file list comes from argv paths when given, else dh.get_files(cwd, ext=[".metadata", ".md"]); every file named METADATA found by rglob is added; processing runs through dh.mpf(process_file, files); finally prints "space saved : <human size>" computed as before minus the after size via dh.fsz.

## Constraints
Termux shebang; from __future__ import annotations; stdlib (fnmatch, os, pathlib, re, sys) plus dh helpers as used: gsz (total size in bytes of a path), get_files (files under a root filtered by extension list), mpf (parallel map over a list), fsz (human-readable size string), cprint (colored print).
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys

from dh import cprint, fsz, get_files, gsz, mpf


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


blank_line = "\n"
IMAGE_RE = re.compile(r"^\s*(\.\.\s+image::|:target:|:alt:)", re.IGNORECASE)


def process_file(path: str | Path) -> None:
    path = Path(path)
    print(f"Processing {path.name}")
    try:
        content = path.read_text(encoding="utf-8")
    except Exception as e:
        print(f"⚠️  Skipping {path}: {e}")
        return
    lines = content.splitlines(keepends=True)
    replaced_count = 0
    nl = []
    for line in lines:
        stripped = line.rstrip("\r\n")
        if stripped.lower().startswith("classifier"):
            nl.append("\n")
            replaced_count += 1
            continue
        if stripped.startswith("[![") or stripped.lower().startswith("project-url"):
            nl.append("\n")
            replaced_count += 1
            continue
        if stripped.startswith((
            "Metadata-Version",
            "Home-page",
            "Author",
            "Maintainer",
            "License",
            "Platform",
            "Requires-Python",
            "Description-Content-Type",
            "Provides-Extra",
        )):
            nl.append("\n")
            replaced_count += 1
            continue
        if IMAGE_RE.match(stripped):
            nl.append("\n")
            replaced_count += 1
            continue
        nl.append(line)
    if not replaced_count:
        return
    new_content = "".join(nl)
    if replaced_count:
        path.write_text(new_content, encoding="utf-8")
        print(f"✅ {path.name}", end="")
        cprint(f"{replaced_count}", color="cyan")
        return
    print(f"❌ {path.name}: (no change)")


def main() -> None:
    cwd = Path.cwd()
    before = gsz(cwd)
    args = sys.argv[1:]
    files = [Path(f) for f in args] if args else get_files(cwd, ext=[".metadata", ".md"])
    metafiles = list(rglob(cwd, "METADATA"))
    if metafiles:
        files.extend(metafiles)
    print(f"{len(files)} files found.")
    _ = mpf(process_file, files)
    diff_size = before - gsz(cwd)
    print(f"space saved : {fsz(diff_size)}")


if __name__ == "__main__":
    raise SystemExit(main())
