#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement dostounix.py, a parallel in-place converter that rewrites DOS/Windows CRLF line endings as Unix LF in Termux.

## Goal
Convert every eligible text file named as an argument, or — with no arguments — every eligible file under the current directory recursively, replacing CRLF byte sequences with LF in place.

## Interface
Constants:
- _RGLIB_SKIP_DIRS: directory names never descended into: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle.
- WORKERS = 8; CHUNK_SIZE = 64 (currently unused; keep declared).
Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive walk matching pattern against each entry name with fnmatchcase; never follows symlinks (files or directories); unreadable directories are silently ignored; patterns containing a slash delegate to Path.rglob.
- _iter_files(paths): each argument is expanduser().resolve(); a directory yields every regular file from rglob that dh.is_binary reports as text and dh.should_skip does not veto; a file argument passes the same two filters.
- _collect_files(args: list[str]) -> list[Path]: an empty argument list means the current directory.
- _convert_file(path_str: str) -> tuple[Path, bool, str]: pool worker returning (path, changed, error string).
- _run_parallel(files: list[Path]) -> tuple[int, int, list[str]]: multiprocessing.Pool of 8 processes, one apply_async per file; returns (changed, unchanged, errors) where unchanged is total minus changed minus errors.
- main(argv: list[str] | None = None) -> int.
Argparse: description "Convert DOS/Windows (CRLF) files to Unix (LF) format in-place."; epilog noting recursive processing of the current directory by default; positional paths, nargs="*", metavar FILE_OR_DIR; -q/--quiet store_true; -n/--dry-run store_true. Entry: raise SystemExit(main()).

## Behavior & Invariants
- A file is converted only when its bytes contain a CRLF sequence; LF-only and empty files are left untouched and count as unchanged.
- Conversion writes the fixed bytes to a sibling temp file named originalname.dos2unix.tmp, then atomically replaces the original; OSError and PermissionError become that file's error string, never a crash.
- Dry run: print "Would convert: {path}" per file, then a blank line and "{count} file(s) would be processed."; exit 0 with nothing written.
- No eligible files: print "No files to process." to stderr, exit 0.
- Normal run prints "Converted: {n} file(s)" and "Unchanged: {n} file(s)".
- Errors: print "Errors: {n}" to stderr with the first 10 messages indented two spaces, then "... and N more" when truncated; exit 1 when any error occurred, else 0. Dry-run and no-files paths exit 0.

## Known Issues
- -q/--quiet currently suppresses nothing because no per-file lines are printed; keep the flag and its documented meaning (suppress per-file reporting) without inventing output.

## Constraints
 Stdlib: argparse, fnmatch.fnmatchcase, os, pathlib, sys, multiprocessing.Pool. External dh: is_binary(path) -> bool (binary-content detector) and should_skip(path) -> bool (veto for cache or generated files). No other third-party code.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys

from dh import is_binary, should_skip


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


WORKERS = 8
CHUNK_SIZE = 64


def _iter_files(paths):
    for raw in paths:
        p = Path(raw).expanduser().resolve()
        if p.is_dir():
            yield from (f for f in rglob(p, "*") if f.is_file() and not is_binary(f) and not should_skip(f))
        elif p.is_file() and not is_binary(p) and not should_skip(p):
            yield p


def _collect_files(args: list[str]) -> list[Path]:
    if not args:
        return list(_iter_files([Path.cwd()]))
    return list(_iter_files(args))


def _convert_file(path_str: str) -> tuple[Path, bool, str]:
    path = Path(path_str)
    try:
        data = path.read_bytes()
        if b"\r\n" not in data:
            return (path, False, "")
        new_data = data.replace(b"\r\n", b"\n")
        tmp = path.with_name(path.name + ".dos2unix.tmp")
        tmp.write_bytes(new_data)
        tmp.replace(path)
        return (path, True, "")
    except (OSError, PermissionError) as e:
        return (path, False, f"{e}")


def _run_parallel(files: list[Path]) -> tuple[int, int, list[str]]:
    from multiprocessing import Pool

    changed = 0
    errors: list[str] = []
    with Pool(processes=WORKERS) as pool:
        futures = [pool.apply_async(_convert_file, (str(f),)) for f in files]
        for fut in futures:
            try:
                _, was_changed, err = fut.get()
                if was_changed:
                    changed += 1
                if err:
                    errors.append(err)
            except Exception as e:
                errors.append(f"Unexpected error: {e}")
    return (changed, len(files) - changed - len(errors), errors)


def main(argv: list[str] | None = None) -> int:

    parser = argparse.ArgumentParser(
        description="Convert DOS/Windows (CRLF) files to Unix (LF) format in-place.",
        epilog="If no paths are given, processes all files in the current directory recursively.",
    )
    parser.add_argument(
        "paths", nargs="*", metavar="FILE_OR_DIR", help="Files or directories to process (recursive for directories)."
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="Suppress per-file output; only show summary.")
    parser.add_argument("-n", "--dry-run", action="store_true", help="Show what would be done without modifying files.")
    args = parser.parse_args(argv)
    files = _collect_files(args.paths)
    if not files:
        print("No files to process.", file=sys.stderr)
        return 0
    if args.dry_run:
        for f in files:
            print(f"Would convert: {f}")
        print(f"\n{len(files)} file(s) would be processed.")
        return 0
    changed, unchanged, errors = _run_parallel(files)
    if not args.quiet:
        for f in files:
            pass
    print(f"Converted: {changed} file(s)")
    print(f"Unchanged: {unchanged} file(s)")
    if errors:
        print(f"Errors: {len(errors)}", file=sys.stderr)
        for e in errors[:10]:
            print(f"  {e}", file=sys.stderr)
        if len(errors) > 10:
            print(f"  ... and {len(errors) - 10} more", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
