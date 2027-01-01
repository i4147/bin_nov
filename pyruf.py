#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement pyruf.py, a Termux wrapper that runs ruff over Python files below the current directory, including extension-less Python scripts via stdin.

## Goal
Forward a ruff subcommand (plus flags) to ruff for regular Python files and directories, while additionally routing extension-less files whose first line mentions python through ruff's stdin interface so ruff can lint or format them despite the missing suffix.

## Interface
- _RGLIB_SKIP_DIRS and rglob(root, pattern="*", skip_dirs=None): the shared helper contract.
- is_extensionless_python(file_path: Path) -> bool: true only for regular files with no suffix whose first bytes line contains the substring python; IO errors count as false.
- main() -> None; entry raise SystemExit(main()). No argparse; raw argv handling.

## Behavior & Invariants
- With no arguments, or when any argument is -h, --help, -V, or --version: run ["ruff"] + arguments unchanged with inherited stdio and exit with ruff's return code.
- Otherwise argv[0] is the ruff subcommand; the remaining arguments split into flags (leading dash) and targets; no targets means ["."].
- Target routing: a directory is passed to ruff natively and also scanned via rglob for extension-less python files, skipping any path with a dot-prefixed component; a file argument goes to the stdin path when it is extension-less python, else native.
- Extension-less processing: read the file's bytes; command ["ruff", subcommand, "--stdin-filename", str(file)] + flags + ["-"], run with the bytes as input and captured output.
  - For subcommand format without --check or --diff: when the return code is 0 and stdout is non-empty, atomically write stdout back to the file via dh.atomic_write (bytes, temp file plus rename) — this reformats in place.
  - Otherwise relay the captured stdout and stderr to the real stdout and stderr byte streams.
  - Non-zero return codes propagate as the process exit code; processing exceptions print "Error processing {file}: {e}" to stderr and set exit code 1.
- Native targets: one ruff invocation ["ruff", subcommand] + flags + native targets with inherited stdio; non-zero return codes propagate.
- Exit: sys.exit with the last non-zero code seen; 0 when everything passed.

## Constraints
 Stdlib: fnmatch.fnmatchcase, os, pathlib, subprocess, sys, typing. External dh: atomic_write only (binary writes when no encoding is given). The ruff binary must be on PATH; ruff is never imported as a Python module.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import subprocess
import sys
from typing import TYPE_CHECKING

from dh import atomic_write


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
    if file_path.is_file() and not file_path.suffix:
        try:
            with open(file_path, "rb") as f:
                first_line = f.readline()
                return b"python" in first_line
        except (IOError, UnicodeDecodeError):
            return False
    return False


def main() -> None:

    args = sys.argv[1:]
    if not args or any(arg in args for arg in ("-h", "--help", "-V", "--version")):
        sys.exit(subprocess.run(["ruff"] + args).returncode)
    subcommand = args[0]
    remaining_args = args[1:]
    targets = []
    flags = []
    for arg in remaining_args:
        if arg.startswith("-"):
            flags.append(arg)
        else:
            targets.append(arg)
    if not targets:
        targets = ["."]
    extensionless_files = []
    native_targets = []
    for target in targets:
        path = Path(target)
        if path.is_dir():
            native_targets.append(str(path))
            for p in rglob(path, "*"):
                if not any(part.startswith(".") for part in p.parts) and is_extensionless_python(p):
                    extensionless_files.append(p)
        elif path.is_file():
            if is_extensionless_python(path):
                extensionless_files.append(path)
            else:
                native_targets.append(str(path))
    exit_code = 0
    for file_path in extensionless_files:
        try:
            content = file_path.read_bytes()
            cmd = ["ruff", subcommand, "--stdin-filename", str(file_path)] + flags + ["-"]
            result = subprocess.run(cmd, input=content, capture_output=True)
            if subcommand == "format" and "--check" not in flags and "--diff" not in flags:
                if result.returncode == 0 and result.stdout:
                    atomic_write(file_path, result.stdout)
            else:
                if result.stdout:
                    sys.stdout.buffer.write(result.stdout)
                if result.stderr:
                    sys.stderr.buffer.write(result.stderr)
            if result.returncode != 0:
                exit_code = result.returncode
        except Exception as e:
            print(f"Error processing {file_path}: {e}", file=sys.stderr)
            exit_code = 1
    if native_targets:
        native_cmd = ["ruff", subcommand] + flags + native_targets
        native_result = subprocess.run(native_cmd)
        if native_result.returncode != 0:
            exit_code = native_result.returncode
    sys.exit(exit_code)


if __name__ == "__main__":
    raise SystemExit(main())
