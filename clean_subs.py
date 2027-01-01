#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Rename TV subtitle files to bare episode tags, preview first.

## Goal
The module collects .srt files in the current directory (one level, or recursively with -r), derives an episode number from each name (a name containing S01E05 or 1x05 becomes E05.srt), prints a preview, and performs the renames only with -w. No candidates → "No subtitle files found".

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: the common scandir-based matcher (symlinks skipped; _RGLIB_SKIP_DIRS pruned from descent; unreadable dirs silently skipped; slashed patterns delegate to Path.rglob).
- extract_episode(name: str) -> str | None: first match of the S-dd-E-dd or d-x-dd style patterns (case-insensitive); returns the episode digits (the last matched group).
- clean_name(fname: str) -> str | None: removes a leading run of at least six digits/spaces/dots/dashes; None when no episode tag remains, otherwise "E" plus the episode zero-padded to two digits.
- collect_files(path: Path, recursive: bool) -> list[Path]: recursive uses rglob filtered to VIDEO_EXTS = {".srt"} by lowercased suffix; otherwise a one-level iterdir of regular files with that suffix.
- main() -> None. argparse: prog "Subtitle cleaner"; -r/--recursive and -w/--write, both store_true; no positionals.

## Behavior
Prints a bold cyan "Preview:" header. Per file: no tag → "SKIP:" in yellow plus the name; otherwise "OLD:" in red, the name, "-> NEW:" in green, the new name (tag plus original suffix). With -w an existing target prints "  EXISTS, skipped" in yellow, otherwise the file is renamed. Without -w the run ends with a yellow "Dry-run only. Use -w to apply." dh.colored(text, color=..., attrs=[...]) returns an ANSI-styled string for print().

## Constraints
Shebang and annotations future import; stdlib: argparse, fnmatch, os, pathlib, re. External: dh (colored).

## Known Issues
The TRASH release-tags regex is defined but never used; implementers may omit it.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re

from dh import colored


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


VIDEO_EXTS = {".srt"}
LEADING_JUNK = re.compile(r"^\s*[\d\s\.-]{6,}", re.IGNORECASE)
EPISODE_PATTERNS = [re.compile(r"S\d{2}E(\d{2})", re.IGNORECASE), re.compile(r"(\d{1,2})x(\d{2})", re.IGNORECASE)]
TRASH = re.compile(r"(HDTV|WEB[-\. ]?DL|WEBRIP|BLURAY|IMOVIE[-\. ]?DL|ELKA|PARISA|KILLERS|FUM|TURBO|FA)", re.IGNORECASE)


def extract_episode(name: str):
    for pat in EPISODE_PATTERNS:
        m = pat.search(name)
        if m:
            return m.group(m.lastindex)
    return None


def clean_name(fname: str) -> str | None:
    name = LEADING_JUNK.sub("", fname)
    ep = extract_episode(name)
    if not ep:
        return None
    return f"E{ep.zfill(2)}"


def collect_files(path: Path, recursive: bool) -> list[Path]:
    if recursive:
        return [p for p in rglob(path, "*") if p.suffix.lower() in VIDEO_EXTS]
    return [p for p in path.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS]


def main() -> None:
    ap = argparse.ArgumentParser("Subtitle cleaner")
    ap.add_argument("-r", "--recursive", action="store_true")
    ap.add_argument("-w", "--write", action="store_true")
    args = ap.parse_args()
    files = collect_files(Path(), args.recursive)
    if not files:
        print("No subtitle files found")
        return
    print(colored("\nPreview:", color="cyan", attrs=["bold"]))
    for f in files:
        new_core = clean_name(f.name)
        if not new_core:
            print(colored("SKIP:", "yellow"), f.name)
            continue
        new_name = new_core + f.suffix
        target = f.with_name(new_name)
        print(colored("OLD:", "red"), f.name, colored("-> NEW:", "green"), new_name)
        if args.write:
            if target.exists():
                print(colored("  EXISTS, skipped", "yellow"))
            else:
                f.rename(target)
    if not args.write:
        print(colored("\nDry-run only. Use -w to apply.", "yellow"))


if __name__ == "__main__":
    raise SystemExit(main())
