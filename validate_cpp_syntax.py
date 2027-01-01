#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement validate_cpp_syntax.py, a parallel clang-based syntax checker for C, C++, and header files in Termux.

## Goal
Syntax-check files passed as arguments; with no arguments, check the .c/.cpp/.h/.hpp files directly in the current directory (non-recursive). Directory arguments are scanned recursively. Only failing files are reported. Exit status 1 when anything fails.

## Interface
- _RGLIB_SKIP_DIRS and rglob(root, pattern="*", skip_dirs=None): the shared helper contract (scandir walk, skip-set, no symlink following, slashed patterns delegated to Path.rglob, unreadable directories ignored).
- Extension sets: CPP_EXTS {.cpp, .cc, .cxx}; C_EXTS {.c}; HEADER_CPP_EXTS {.hpp, .hh, .hxx}; HEADER_C_EXTS {.h}; ALL_EXTS their union; NUM_WORKERS = 8.
- run(cmd, input_bytes=None) -> tuple[int, str]: subprocess with stdout piped and stderr merged into it, decoded with errors replaced; FileNotFoundError yields (127, "command not found: ...").
- check_file(path: Path) -> tuple[Path, bool, str]: pick the command from the lowercased suffix.
- gather_files(paths): see Behavior.
- main(): entry raise SystemExit(main()); no argparse; multiprocessing imported inside main.

## Behavior & Invariants
- Commands: .cpp/.cc/.cxx run clang++ -std=c++17 -Wall -Wextra -Werror -fsyntax-only on the path; .c runs clang -std=c11 -Wall -Wextra -fsyntax-only (no -Werror); .hpp/.hh/.hxx pipe an include line naming the header into clang++ -x c++ -fsyntax-only - with -I of the header's directory; .h does the same with clang -x c; any other suffix returns success with empty output.
- gather_files: with no arguments, the sorted direct children of cwd whose suffix matches ALL_EXTS; a directory argument contributes its sorted rglob matches; a plain file argument is taken as-is; nonexistent paths warn "warning: skipping non-existent path: {arg}" on stderr.
- main: no files prints "No C/C++/header files found." to stderr, exit 0; otherwise print "Checking {n} file(s) with 8 workers..." to stderr, run an 8-process Pool with imap_unordered, and for each failure print a "=== FAIL: {path} ===" header followed by the compiler output rstripped; summary to stderr: "All files passed syntax check." or "{n} file(s) failed."; exit 1 on any failure, else 0.

## Constraints
- ; no from __future__ import. Stdlib only: fnmatch.fnmatchcase, os, pathlib, subprocess, sys, multiprocessing. No third-party modules; clang and clang++ must exist on PATH (Termux: pkg install clang).
"""

from fnmatch import fnmatchcase
import os
from pathlib import Path
import subprocess
import sys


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


CPP_EXTS = {".cpp", ".cc", ".cxx"}
C_EXTS = {".c"}
HEADER_CPP_EXTS = {".hpp", ".hh", ".hxx"}
HEADER_C_EXTS = {".h"}

ALL_EXTS = CPP_EXTS | C_EXTS | HEADER_CPP_EXTS | HEADER_C_EXTS

NUM_WORKERS = 8


def run(cmd, input_bytes=None):
    try:
        proc = subprocess.run(cmd, input=input_bytes, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return proc.returncode, proc.stdout.decode(errors="replace")
    except FileNotFoundError as e:
        return 127, f"command not found: {e}"


def check_file(path: Path):
    ext = path.suffix.lower()

    if ext in CPP_EXTS:
        cmd = ["clang++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-fsyntax-only", str(path)]
        rc, out = run(cmd)
    elif ext in C_EXTS:
        cmd = ["clang", "-std=c11", "-Wall", "-Wextra", "-fsyntax-only", str(path)]
        rc, out = run(cmd)
    elif ext in HEADER_CPP_EXTS:
        include_line = f'#include "{path.name}"\n'.encode()
        cmd = ["clang++", "-x", "c++", "-fsyntax-only", "-", "-I", str(path.parent)]
        rc, out = run(cmd, input_bytes=include_line)
    elif ext in HEADER_C_EXTS:
        include_line = f'#include "{path.name}"\n'.encode()
        cmd = ["clang", "-x", "c", "-fsyntax-only", "-", "-I", str(path.parent)]
        rc, out = run(cmd, input_bytes=include_line)
    else:
        return path, True, ""

    return path, rc == 0, out


def gather_files(paths):
    files = []
    if not paths:
        cwd = Path.cwd()
        for p in sorted(cwd.iterdir()):
            if p.is_file() and p.suffix.lower() in ALL_EXTS:
                files.append(p)
        return files

    for arg in paths:
        p = Path(arg)
        if p.is_dir():
            for f in sorted(rglob(p, "*")):
                if f.is_file() and f.suffix.lower() in ALL_EXTS:
                    files.append(f)
        elif p.is_file():
            files.append(p)
        else:
            print(f"warning: skipping non-existent path: {arg}", file=sys.stderr)
    return files


def main():
    import multiprocessing as mp

    args = sys.argv[1:]
    files = gather_files(args)

    if not files:
        print("No C/C++/header files found.", file=sys.stderr)
        return 0

    print(f"Checking {len(files)} file(s) with {NUM_WORKERS} workers...", file=sys.stderr)

    failures = 0
    with mp.Pool(processes=NUM_WORKERS) as pool:
        for path, ok, output in pool.imap_unordered(check_file, files):
            if not ok:
                failures += 1
                print(f"\n=== FAIL: {path} ===")
                print(output.rstrip())

    if failures == 0:
        print("\nAll files passed syntax check.", file=sys.stderr)
    else:
        print(f"\n{failures} file(s) failed.", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
