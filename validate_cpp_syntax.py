#!/data/data/com.termux/files/usr/bin/env python
"""
Auto syntax-checker for C/C++/header files in Termux (or any Unix with
clang).

Usage:
    ./syntax_check.py [files_or_dirs ...] If no paths are given, scans
    the current directory (non-recursive) for *.c, *.cpp, *.h, *.hpp
    files.
    Reports only files that fail.
    Uses multiprocessing with 8 workers.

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
