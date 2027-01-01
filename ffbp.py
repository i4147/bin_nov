#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a small file-utility CLI with five subcommands (clean-bak, extinfo, find-scripts, prefix, search) operating on the current working directory.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list of Path: scandir walk matching fnmatchcase; never follows symlinks; skips _RGLIB_SKIP_DIRS (default skip set: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); slash patterns delegate to Path.rglob; matching directories included.
- is_extensionless_python(file_path: Path) -> bool: False when the path has a suffix, is not a file, or any path component starts with a dot or equals "__pycache__"; reads up to 1024 bytes: a NUL byte -> False; a header starting with "#!" and containing "python" case-insensitively -> True; otherwise False (read errors swallowed).
- clean_bak_files(cwd: Path) -> None: for every rglob "*.bak" regular file, print its path relative to cwd, then unlink it.
- get_extension_info(cwd: Path, extension: str) -> None: extension left-stripped of dots; rglob "*.{ext}"; none -> "No .{ext} files found in current directory"; otherwise "Total number of .{ext} files: {n}" and "Total size of .{ext} files: {dh.fsz(total bytes)}" (size summed over the matched entries' stat sizes).
- find_extensionless_scripts(cwd: Path) -> None: rglob "*" filtered by is_extensionless_python; found -> "Found Python scripts without extension (relative paths):" then each relative path; else "No Python scripts without extension found in the current directory or its subdirectories.".
- list_by_prefix(cwd: Path, prefix: str) -> None: direct children of cwd whose name starts with prefix and are not symlinks -> print the name.
- search_by_substring(cwd: Path, substring: str, show_symlinks: bool) -> None: direct children via cwd.glob("*") where substring is contained in the name; symlinks skipped unless show_symlinks; sorted; symlinks print "- {name} -> {resolved}" others "- {name}".
- main() -> None.

## CLI contract
parser description "Unified File Utilities CLI"; subparsers dest command REQUIRED: clean-bak ("Recursively delete .bak files"); extinfo with positional extension ("File extension to scan for (e.g., 'py' or '.py')"); find-scripts ("Find extensionless Python scripts recursively"); prefix with positional prefix ("Prefix string to match"); search with substring nargs "?" default "" ("Substring to match in filenames") and -s/--show-symlinks store_true ("Include symlinks in the output"). cwd = Path.cwd(); dispatch to the matching function.

## Behavior & Invariants
- clean-bak, extinfo and find-scripts act recursively below the cwd; prefix and search act only on direct children.
- clean-bak deletions are unconditional; the relative path is printed before each unlink.
- dh contract: fsz(number_of_bytes) -> human-readable size string.

## Constraints
Stdlib: argparse, fnmatch.fnmatchcase, os, pathlib. Third-party: dh (fsz only). Shebang + from __future__ import annotations.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
from typing import TYPE_CHECKING

from dh import fsz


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


def is_extensionless_python(file_path: Path) -> bool:
    if file_path.suffix or not file_path.is_file():
        return False
    if any(part.startswith(".") or part == "__pycache__" for part in file_path.parts):
        return False
    try:
        with file_path.open("rb") as f:
            header = f.read(1024)
            if b"\0" in header:
                return False
            if header.startswith(b"#!") and b"python" in header.lower():
                return True
    except Exception:
        pass
    return False


def clean_bak_files(cwd: Path) -> None:
    for p in rglob(cwd, "*.bak"):
        if p.is_file():
            print(p.relative_to(cwd))
            p.unlink()


def get_extension_info(cwd: Path, extension: str) -> None:

    ext = extension.lstrip(".")
    files = list(rglob(cwd, f"*.{ext}"))
    if not files:
        print(f"No .{ext} files found in current directory")
        return
    total_size = sum(f.stat().st_size for f in files)
    print(f"Total number of .{ext} files: {len(files)}")
    print(f"Total size of .{ext} files: {fsz(total_size)}")


def find_extensionless_scripts(cwd: Path) -> None:
    scripts = [p for p in rglob(cwd, "*") if is_extensionless_python(p)]
    if scripts:
        print("Found Python scripts without extension (relative paths):")
        for script in scripts:
            print(script.relative_to(cwd))
    else:
        print("No Python scripts without extension found in the current directory or its subdirectories.")


def list_by_prefix(cwd: Path, prefix: str) -> None:
    for p in cwd.iterdir():
        if p.name.startswith(prefix) and not p.is_symlink():
            print(p.name)


def search_by_substring(cwd: Path, substring: str, show_symlinks: bool) -> None:
    matched = []
    for p in cwd.glob("*"):
        if substring in p.name:
            if not show_symlinks and p.is_symlink():
                continue
            matched.append(p)
    for p in sorted(matched):
        if p.is_symlink():
            print(f"- {p.name} -> {p.resolve()}")
        else:
            print(f"- {p.name}")


def main() -> None:

    parser = argparse.ArgumentParser(description="Unified File Utilities CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("clean-bak", help="Recursively delete .bak files")
    p_ext = subparsers.add_parser("extinfo", help="Get file count and total size for an extension")
    p_ext.add_argument("extension", help="File extension to scan for (e.g., 'py' or '.py')")
    subparsers.add_parser("find-scripts", help="Find extensionless Python scripts recursively")
    p_prefix = subparsers.add_parser("prefix", help="List items in current directory starting with prefix")
    p_prefix.add_argument("prefix", help="Prefix string to match")
    p_search = subparsers.add_parser("search", help="Search items in current directory containing substring")
    p_search.add_argument("substring", nargs="?", default="", help="Substring to match in filenames")
    p_search.add_argument("-s", "--show-symlinks", action="store_true", help="Include symlinks in the output")
    args = parser.parse_args()
    cwd = Path.cwd()
    if args.command == "clean-bak":
        clean_bak_files(cwd)
    elif args.command == "extinfo":
        get_extension_info(cwd, args.extension)
    elif args.command == "find-scripts":
        find_extensionless_scripts(cwd)
    elif args.command == "prefix":
        list_by_prefix(cwd, args.prefix)
    elif args.command == "search":
        search_by_substring(cwd, args.substring, args.show_symlinks)


if __name__ == "__main__":
    raise SystemExit(main())
