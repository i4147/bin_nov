#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement rmempty.py, a Termux CLI tool that finds and deletes zero-byte files in the current directory tree, with a user abort window.

## Goal
Scan the current working directory recursively, list all empty regular files (except __init__.py), show them, offer a timed abort window, then delete them and report counts. Exit 0 whether or not files were found; exit 1 if the user aborts.

## Interface
- rglob(root, pattern="*", skip_dirs=None): recursive fnmatch matcher built on os.scandir; returns a list of Path; never follows or returns symlinks; silently ignores unreadable directories (OSError); does not descend into names in the skip-dir set (default _RGLIB_SKIP_DIRS: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); entries in skipped dirs are still matched if their name fits the pattern; a pattern containing a slash delegates to pathlib root.rglob(pattern).
- TIMEOUT: int abort-window seconds, module constant (default 0).
- get_files(folder: Path) -> list[Path]: rglob matches that are regular files, not symlinks, and have no path component exactly equal to ".git".
- wait_for_keypress(timeout: int) -> bool: returns False immediately when timeout <= 0; otherwise flush stdout, use select.select on sys.stdin for the timeout; if readable, drain one line and return True, else False.
- main() -> int. Entry: raise SystemExit(main()).

## Behavior and Invariants
Empty means stat size 0 and name not "__init__.py". No empty files: print "no empty empty files..." - precisely: cprint "no empty files found" in cyan and exit 0. Otherwise print "{count} empty files found." in cyan, each file as four-space-dash-relative-path in yellow, then "Press any key within {TIMEOUT} seconds to abort." in magenta. If the keypress arrives: "Aborted by user." in red, return 1. Deletion loop: only unlink files that still exist; per-file failures (any Exception) print "Failed to remove {path}: {error}" in red and count as failed; finally print "Deleted: {n}, Failed: {m}" in green and return 0. All console output goes through dh.cprint, which accepts the message plus either a positional or a color keyword (cyan, yellow, magenta, red, green).

## Constraints
; from __future__ import annotations. Stdlib: fnmatch (fnmatchcase), os, pathlib, select, sys. External dh: cprint (colored print) and get_files is redefined locally, so only cprint is needed from dh.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import select
import sys

from dh import cprint, get_files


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


TIMEOUT = 0


def get_files(folder: Path) -> list[Path]:
    return [p for p in rglob(folder, "*") if p.is_file() and not p.is_symlink() and ".git" not in p.parts]


def wait_for_keypress(timeout: int) -> bool:
    if timeout <= 0:
        return False

    sys.stdout.flush()
    r, _, _ = select.select([sys.stdin], [], [], timeout)
    if r:
        sys.stdin.readline()
        return True
    return False


def main() -> int:
    cwd = Path.cwd()
    files = get_files(cwd)
    empty_files = [p for p in files if p.stat().st_size == 0 and p.name != "__init__.py"]
    found = len(empty_files)
    if not found:
        cprint("no empty files found", color="cyan")
        sys.exit(0)
    cprint(f"{found} empty files found.", color="cyan")
    for empty_file in empty_files:
        cprint(f"    - {empty_file.relative_to(cwd)}", "yellow")
    cprint(f"Press any key within {TIMEOUT} seconds to abort.", "magenta")
    if wait_for_keypress(TIMEOUT):
        cprint("Aborted by user.", "red")
        return 1
    deleted = 0
    failed = 0
    for empty_file in empty_files:
        try:
            if empty_file.exists():
                empty_file.unlink()
                deleted += 1
        except Exception as e:
            failed += 1
            cprint(f"Failed to remove {empty_file}: {e}", "red")
    cprint(f"Deleted: {deleted}, Failed: {failed}", color="green")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
