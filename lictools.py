#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a license manager CLI with three subcommands: collect (concatenate license files into one output), clear (truncate discovered license files), and strip (remove license text patterns from non-binary files).

## Goal
All subcommands target a directory (-d, default current). collect gathers files whose name contains "license" case-insensitively into -o (default /sdcard/all2.txt), separated by three newlines; clear empties every file named with a license prefix and a whitelisted suffix or no suffix; strip deletes pattern blocks (read from -p, separated by -g blank lines) from every non-binary file, logging per-file byte savings.

## Interface
- _RGLIB_SKIP_DIRS standard skip set; rglob(root, pattern="*", skip_dirs=None) scandir-based recursive matcher (no symlink following, prune skip_dirs, swallow OSError, delegate slashed patterns).
- dh contracts as used: atomic_write(path, data, encoding=...) crash-safe write; fsz(n) human-readable byte-size string; get_nobinary(directory) -> list[Path] of recursively collected text (non-binary) files.
- cmd_collect(directory: Path, output_file: Path, exclude_dirs: set[str]) -> None: recursive generator with PermissionError swallowed, skipping excluded directories and the output file itself; prints "Found {n} files", per file "Added: {p}" or "Skipping unreadable file: {p}", writes contents with a three-newline separator between (never after the last) files, ends with "Finished: {out} created."; creates the output parent directory first.
- cmd_clear(directory: Path, valid_exts: list[str]) -> None: rglob("*"), skip symlinks and non-files, keep names starting with "license" case-insensitively whose suffix is in valid_exts or absent; print each "name suffix" pair, then "Found {n} license files", then truncate each file to empty text via atomic_write.
- cmd_strip(directory: Path, patterns_file: Path, gap: int) -> None: missing patterns file -> "Error: License file not found: {p}" and stop; patterns are the file text split on gap-or-more blank lines, stripped, empties dropped; none -> "No patterns found. Exiting."; print a blank line, then files from get_nobinary; none -> "No files to process."; per file read UTF-8 with errors ignored, regex-escape each pattern with embedded newlines replaced by flexible whitespace so block shapes still match, substitute case-insensitively across lines; when the text length changed rewrite atomically and print "{name} updated | {fsz(diff)}" with diff = old minus new size.
- main() -> None.

Parser: description "Unified License Manager CLI"; required subparsers: collect (-d/--dir Path default Path(), -o/--output Path default Path("/sdcard/all2.txt"), -e/--exclude nargs + default [".git"], passed as a set), clear (-d, -E/--exts nargs + default [".md", ".txt", ".rst"]), strip (-d, -p/--patterns Path default Path("/sdcard/lic"), -g/--gap int default 3).

## Behavior & Invariants
- collect writes with a plain open handle, not atomically; unreadable files are skipped without aborting the run.
- strip detects change by comparing text length, not content identity.

## Constraints
Stdlib argparse, fnmatch, os, pathlib, re, typing. External dh (atomic_write, fsz, get_nobinary).  and from __future__ import annotations required. Entrypoint raises SystemExit(main()).
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
from typing import TYPE_CHECKING, Generator

from dh import atomic_write, fsz, get_nobinary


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


def cmd_collect(directory: Path, output_file: Path, exclude_dirs: set[str]) -> None:

    output_file.parent.mkdir(parents=True, exist_ok=True)

    def find_licenses(d: Path) -> Generator[Path, None, None]:
        try:
            for p in d.iterdir():
                if p.is_dir() and p.name not in exclude_dirs:
                    yield from find_licenses(p)
                elif p.is_file() and p.resolve() != output_file.resolve():
                    if "license" in p.name.lower():
                        yield p
        except PermissionError:
            pass

    license_files = list(find_licenses(directory))
    print(f"Found {len(license_files)} files")
    with output_file.open("w", encoding="utf-8") as out:
        for i, file_path in enumerate(license_files, 1):
            try:
                content = file_path.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                print(f"Skipping unreadable file: {file_path}")
                continue
            out.write(content)
            if i != len(license_files):
                out.write("\n\n\n")
            print(f"Added: {file_path}")
    print(f"\nFinished: {output_file} created.")


def cmd_clear(directory: Path, valid_exts: list[str]) -> None:

    found = []
    for p in rglob(directory, "*"):
        if p.is_symlink() or not p.is_file():
            continue
        if p.name.lower().startswith("license") and (p.suffix.lower() in valid_exts or not p.suffix):
            print(p.name, p.suffix)
            found.append(p)
    print(f"Found {len(found)} license files")
    for p in found:
        atomic_write(p, "", encoding="utf-8")


def cmd_strip(directory: Path, patterns_file: Path, gap: int) -> None:

    if not patterns_file.exists():
        print(f"Error: License file not found: {patterns_file}")
        return
    try:
        content = patterns_file.read_text(encoding="utf-8", errors="ignore")
        split_regex = r"\n(?:\s*\n){" + str(gap) + r",}"
        raw_patterns = re.split(split_regex, content)
        patterns = [p.strip() for p in raw_patterns if p.strip()]
    except Exception as e:
        print(f"Error loading patterns from {patterns_file}: {e}")
        return
    if not patterns:
        print("No patterns found. Exiting.")
        return
    print()
    files = get_nobinary(directory)
    if not files:
        print("No files to process.")
        return
    for file_path in files:
        old_size = file_path.stat().st_size
        text = file_path.read_text(encoding="utf-8", errors="ignore")
        new_text = text
        for pat in patterns:
            escaped_pat = re.escape(pat).replace("\n", r"\s*\n\s*")
            new_text = re.sub(escaped_pat, "", new_text, flags=re.IGNORECASE | re.MULTILINE)
        if len(new_text) != len(text):
            atomic_write(file_path, new_text, encoding="utf-8")
            diff = old_size - file_path.stat().st_size
            print(f"{file_path.name} updated | {fsz(diff)}")


def main() -> None:

    parser = argparse.ArgumentParser(description="Unified License Manager CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)
    p_collect = subparsers.add_parser("collect", help="Concatenate license files into one file")
    p_collect.add_argument("-d", "--dir", type=Path, default=Path(), help="Target directory (default: current)")
    p_collect.add_argument("-o", "--output", type=Path, default=Path("/sdcard/all2.txt"), help="Output file path")
    p_collect.add_argument("-e", "--exclude", nargs="+", default=[".git"], help="Directories to exclude")
    p_clear = subparsers.add_parser("clear", help="Empty the contents of discovered license files")
    p_clear.add_argument("-d", "--dir", type=Path, default=Path(), help="Target directory (default: current)")
    p_clear.add_argument("-E", "--exts", nargs="+", default=[".md", ".txt", ".rst"], help="Extensions to target")
    p_strip = subparsers.add_parser("strip", help="Strip text patterns from non-binary files")
    p_strip.add_argument("-d", "--dir", type=Path, default=Path(), help="Target directory (default: current)")
    p_strip.add_argument(
        "-p", "--patterns", type=Path, default=Path("/sdcard/lic"), help="File containing license patterns"
    )
    p_strip.add_argument("-g", "--gap", type=int, default=3, help="Number of newlines separating patterns")
    args = parser.parse_args()
    if args.command == "collect":
        cmd_collect(args.dir, args.output, set(args.exclude))
    elif args.command == "clear":
        cmd_clear(args.dir, args.exts)
    elif args.command == "strip":
        cmd_strip(args.dir, args.patterns, args.gap)


if __name__ == "__main__":
    raise SystemExit(main())
