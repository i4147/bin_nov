#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a bytecode-compiler CLI with two subcommands: compile byte-compiles Python targets with optimization options, and measure compiles the tree and reports the directory size change.

## Goal
compile: set the pycache prefix, gather .py files from the targets (default "."), skip symlinks and .git content, and byte-compile each (a single file inline, otherwise a process pool). measure: snapshot the CWD size via dh.gsz, compile every discovered file with default settings through a pool of -P workers, snapshot again, and print the signed size difference.

## Interface
Subparsers (required, dest "command"):
- compile: positional targets (nargs "*", default ["."]); -o/--optimize int with choices 0, 1, 2, default 0; -l/--legacy store_true (write NAME.pyc beside the source); -d/--delete-source store_true (remove the .py after compiling); -p/--pycache-prefix default "__pycache__" (help: directory prefix for pycache files).
- measure: positional targets (nargs "*", default [], help: specific files or directories to process); -P/--pool-size int default 8 (number of worker processes).
rglob plus _RGLIB_SKIP_DIRS: standard scandir-based recursive fnmatch walk (symlinks skipped, standard prune set, OSError silent, patterns containing a slash delegate to Path.rglob).
Functions:
- get_py_files(target: Path) -> list[Path]
- compile_single_file(file_path: Path, optimize: int = 0, legacy: bool = False, delete_source: bool = False) -> bool
- cmd_compile(args: argparse.Namespace) -> None
- cmd_measure(args: argparse.Namespace) -> None
- main() -> None

## Behavior & Invariants
- get_py_files: nonexistent or symlinked targets give []; anything with .git in its parts gives []; a .py file returns itself; a directory returns its rglob "*.py" hits filtered to real non-symlink files outside .git.
- compile_single_file: refuses missing, symlinked or .git paths (returns False); with legacy compile to the source path with a .pyc suffix, otherwise let py_compile choose its default cached location; py_compile.compile with doraise=True and the given optimize level; unlink the source afterwards when delete_source is set; returns True on success.
- cmd_compile: sets both os.environ["PYTHONPYCACHEPREFIX"] and sys.pycache_prefix to the -p value; an empty file list prints "No Python files found to process"; a single file compiles inline; multiple files run in a default ProcessPoolExecutor with one future per file whose results are consumed.
- cmd_measure: initial = gsz of the CWD; the file list comes from the targets or, when empty, from the CWD itself; ProcessPoolExecutor(max_workers=args.pool_size) compiles every file with optimize 0, no legacy output and no source deletion; final = gsz of the CWD; diff = initial minus final; the sign is "+" when the tree grew, "-" when it shrank, "" when equal; print exactly "space changed :{sign} {fsz(diff)}".
- main dispatches to the chosen subcommand handler via parser.set_defaults(func=...).

## Constraints
Shebang; from __future__ import annotations; stdlib argparse, fnmatch, os, pathlib, py_compile, sys, typing; concurrent.futures imported lazily. dh: fsz(n) -> human-readable size string; gsz(path) -> recursive byte size of a file or directory.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import py_compile
import sys
from typing import TYPE_CHECKING

from dh import fsz, gsz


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


def get_py_files(target: Path) -> list[Path]:
    if not target.exists() or target.is_symlink():
        return []
    if ".git" in target.parts:
        return []
    if target.is_file() and target.suffix == ".py":
        return [target]
    if target.is_dir():
        files = []
        for p in rglob(target, "*.py"):
            if p.is_file() and not p.is_symlink() and ".git" not in p.parts:
                files.append(p)
        return files
    return []


def compile_single_file(file_path: Path, optimize: int = 0, legacy: bool = False, delete_source: bool = False) -> bool:

    file_path = Path(file_path)
    if not file_path.exists() or file_path.is_symlink() or ".git" in file_path.parts:
        return False
    if file_path.is_file():
        pyc_file = file_path.with_suffix(".pyc") if legacy else None
        py_compile.compile(
            str(file_path), cfile=str(pyc_file) if pyc_file is not None else None, optimize=optimize, doraise=True
        )
        if delete_source:
            file_path.unlink()
        return True
    return False


def cmd_compile(args: argparse.Namespace) -> None:

    from concurrent.futures import ProcessPoolExecutor

    os.environ["PYTHONPYCACHEPREFIX"] = args.pycache_prefix
    sys.pycache_prefix = args.pycache_prefix
    targets = [Path(p) for p in args.targets]
    py_files: list[Path] = []
    for target in targets:
        py_files.extend(get_py_files(target))
    if not py_files:
        print("No Python files found to process")
        return
    if len(py_files) == 1:
        compile_single_file(py_files[0], optimize=args.optimize, legacy=args.legacy, delete_source=args.delete_source)
        return
    with ProcessPoolExecutor() as executor:
        futures = [
            executor.submit(compile_single_file, f, args.optimize, args.legacy, args.delete_source) for f in py_files
        ]
        for future in futures:
            future.result()


def cmd_measure(args: argparse.Namespace) -> None:

    from concurrent.futures import ProcessPoolExecutor

    cwd = Path.cwd()
    initial_size = gsz(cwd)
    if args.targets:
        py_files = []
        for t in args.targets:
            py_files.extend(get_py_files(Path(t)))
    else:
        py_files = get_py_files(cwd)
    with ProcessPoolExecutor(max_workers=args.pool_size) as executor:
        futures = [executor.submit(compile_single_file, f, 0, False, False) for f in py_files]
        for future in futures:
            future.result()
    final_size = gsz(cwd)
    size_diff = initial_size - final_size
    if final_size > initial_size:
        sign = "+"
    elif initial_size > final_size:
        sign = "-"
    else:
        sign = ""
    print(f"space changed :{sign} {fsz(size_diff)}")


def main() -> None:

    parser = argparse.ArgumentParser(description="Unified Python Bytecode Compiler and Disk Space Tracker")
    subparsers = parser.add_subparsers(dest="command", required=True)
    compile_parser = subparsers.add_parser(
        "compile", help="Compile Python files with custom optimization and output options"
    )
    compile_parser.add_argument("targets", nargs="*", default=["."], help="Files or directories to compile")
    compile_parser.add_argument(
        "-o", "--optimize", type=int, choices=[0, 1, 2], default=0, help="Optimization level (0, 1, or 2)"
    )
    compile_parser.add_argument(
        "-l", "--legacy", action="store_true", help="Create legacy .pyc file beside original file"
    )
    compile_parser.add_argument(
        "-d", "--delete-source", action="store_true", help="Delete source .py files after compilation"
    )
    compile_parser.add_argument(
        "-p", "--pycache-prefix", default="__pycache__", help="Directory prefix for pycache files"
    )
    compile_parser.set_defaults(func=cmd_compile)
    measure_parser = subparsers.add_parser(
        "measure", help="Compile Python files and report space change in current directory"
    )
    measure_parser.add_argument("targets", nargs="*", default=[], help="Specific files or directories to process")
    measure_parser.add_argument("-P", "--pool-size", type=int, default=8, help="Number of worker processes")
    measure_parser.set_defaults(func=cmd_measure)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
