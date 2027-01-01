#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement py311_compat.py, a Termux CLI that finds .py files that compile under the current interpreter (Python 3.14) but fail to compile under Python 3.11.

## Goal
Recursively scan the current directory for Python files, compile-check each against both interpreters, report matches immediately, and collect them in errors.txt. Requires the current interpreter to be 3.14 and a python3.11 binary on PATH.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips the fixed set of VCS/cache/venv/node_modules/build dirs; slashed patterns delegate to Path.rglob.
- compiles_with_current(path: Path) -> bool: True when compile() of the file bytes succeeds.
- compiles_with_py311(path: Path) -> bool: True when a python3.11 subprocess compile check exits 0; a 30 second timeout counts as failure.
- check_file(path: Path) -> str | None: the path relative to the start directory (posix style) when it compiles with the current interpreter but not with 3.11, else None.
- main() -> None; entry under the main guard via raise SystemExit(main()).

## Behavior & Invariants
- The 3.11 check compiles the file bytes in-process in the child, without writing bytecode caches; the check snippet is the module constant PY311_CHECK and the binary name is the constant PY311 ("python3.11").
- If the running interpreter is not 3.14, print a warning to stderr that results may be inaccurate.
- If python3.11 is not on PATH, exit with the error message "error: python3.11 not found on PATH".
- Checks run on a thread pool; each match prints "match: <relative path>" as it is found.
- No matches: print "No matches found; errors.txt not created." and write nothing.
- Otherwise sort matches and write errors.txt in the start directory, one path per line with a trailing newline, then print "Done. <N> file(s) written to errors.txt".

## Constraints
Termux shebang; no __future__ import; stdlib only (fnmatch, os, pathlib, shutil, subprocess, sys, concurrent.futures imported inside main).
"""

from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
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


HERE = Path.cwd()
PY311: str = "python3.11"
# Compile in-process without writing __pycache__ / .pyc files.
PY311_CHECK: str = "import sys; compile(open(sys.argv[1], 'rb').read(), sys.argv[1], 'exec')"


def compiles_with_current(path: Path) -> bool:
    """Return True if the file compiles with the current interpreter (py3.14)."""
    try:
        compile(path.read_bytes(), str(path), "exec")
        return True
    except (SyntaxError, ValueError, OSError):
        return False


def compiles_with_py311(path: Path) -> bool:
    """Return True if the file compiles with python3.11."""

    try:
        result = subprocess.run([PY311, "-c", PY311_CHECK, str(path)], capture_output=True, timeout=30)
        return result.returncode == 0
    except subprocess.TimeoutExpired:
        return False


def check_file(path: Path) -> str | None:
    """Return the relative path if it's py3.14-valid but py3.11-invalid."""
    if compiles_with_current(path) and not compiles_with_py311(path):
        return path.relative_to(HERE).as_posix()
    return None


def main() -> None:

    from concurrent.futures import ThreadPoolExecutor, as_completed

    if sys.version_info[:2] != (3, 14):
        print(
            f"warning: running under Python {sys.version.split()[0]}, not 3.14. Results may be inaccurate.",
            file=sys.stderr,
        )

    if shutil.which(PY311) is None:
        sys.exit(f"error: {PY311} not found on PATH")

    py_files = [p for p in rglob(HERE, "*.py") if p.is_file()]
    matches: list[str] = []

    with ThreadPoolExecutor() as pool:
        futures = {pool.submit(check_file, p): p for p in py_files}
        for fut in as_completed(futures):
            rel = fut.result()
            if rel is not None:
                matches.append(rel)
                print(f"match: {rel}")

    if not matches:
        print("No matches found; errors.txt not created.")
        return

    matches.sort()
    (HERE / "errors.txt").write_text("\n".join(matches) + "\n", encoding="utf-8")
    print(f"\nDone. {len(matches)} file(s) written to errors.txt")


if __name__ == "__main__":
    raise SystemExit(main())
