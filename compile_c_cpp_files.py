#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Compile every .c and .cpp file under the current directory in parallel with clang/clang++.

## Goal
Recursively find *.c and *.cpp files below the cwd, compile each with clang or clang++ to an extensionless output beside the source using a 4-process pool, print per-file results plus a summary, and exit 1 when any compile failed (0 otherwise).

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: the common scandir-based matcher (symlinks skipped, _RGLIB_SKIP_DIRS pruned, unreadable dirs silent, slashed patterns delegate to Path.rglob).
- compile_file(args) -> tuple[str, bool, str]: args = (path, compiler, output_path); runs [compiler, path, "-o", output] with captured text output and timeout 60. Success → "✓ Compiled: {name} -> {output name}"; non-zero rc → "✗ Failed: {name}" plus the compiler stderr; subprocess.TimeoutExpired → "✗ Timeout: {name}"; other exceptions → "✗ Error: {name} - {e}". Returns (path string, success flag, message).
- main() -> None; the process exit status comes from sys.exit(0 if failed == 0 else 1) inside main.

## Behavior
Prints "Scanning directory: {cwd}", then the counts ("Found {c} .c file(s) and {cpp} .cpp file(s)") and "Starting compilation with 4 workers...". No candidates → "No .c or .cpp files found." and exit 0. multiprocessing.Pool is imported lazily; processes=4 with pool.map. A results section framed by "=" * 40 lines carries the header "Compilation Results:", one message per file, then "Summary: {ok} successful, {bad} failed".

## Constraints
 with the annotations future import; stdlib only: fnmatch, os, pathlib, subprocess, sys, multiprocessing.
"""

from __future__ import annotations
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


def compile_file(args):
    path, compiler, output_path = args
    try:
        cmd = [compiler, str(path), "-o", str(output_path)]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if result.returncode == 0:
            return (str(path), True, f"✓ Compiled: {path.name} -> {output_path.name}")
        else:
            return (str(path), False, f"✗ Failed: {path.name}\n{result.stderr}")
    except subprocess.TimeoutExpired:
        return (str(path), False, f"✗ Timeout: {path.name}")
    except Exception as e:
        return (str(path), False, f"✗ Error: {path.name} - {e!s}")


def main():
    from multiprocessing import Pool

    root_dir = Path.cwd()
    print(f"Scanning directory: {root_dir}\n")
    c_files = list(rglob(root_dir, "*.c"))
    cpp_files = list(rglob(root_dir, "*.cpp"))
    tasks = []
    for c_file in c_files:
        output_path = c_file.with_suffix("")
        tasks.append((c_file, "clang", output_path))
    for cpp_file in cpp_files:
        output_path = cpp_file.with_suffix("")
        tasks.append((cpp_file, "clang++", output_path))
    if not tasks:
        print("No .c or .cpp files found.")
        return
    print(f"Found {len(c_files)} .c file(s) and {len(cpp_files)} .cpp file(s)")
    print(f"Starting compilation with 4 workers...\n")
    with Pool(processes=4) as pool:
        results = pool.map(compile_file, tasks)
    print("\n" + "=" * 40)
    print("Compilation Results:")
    print("=" * 40 + "\n")
    successful = 0
    failed = 0
    for _path, success, message in results:
        print(message)
        if success:
            successful += 1
        else:
            failed += 1
    print("\n" + "=" * 40)
    print(f"Summary: {successful} successful, {failed} failed")
    print("=" * 40)
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    raise SystemExit(main())
