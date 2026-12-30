#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations
from datetime import datetime
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
import time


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


def check_file_age(path):
    try:
        mod_time = path.stat().st_mtime
        current_time = time.time()
        age_minutes = (current_time - mod_time) / 60
        if age_minutes <= n_minutes:
            mod_datetime = datetime.fromtimestamp(mod_time)
            return str(path), mod_datetime
    except (OSError, PermissionError):
        pass
    return None


def main():
    from multiprocessing import Pool

    global n_minutes
    if len(sys.argv) < 2:
        print("Usage: python script.py <minutes>")
        sys.exit(1)
    try:
        n_minutes = int(sys.argv[1])
    except ValueError:
        print(f"Error: '{sys.argv[1]}' is not a valid integer")
        sys.exit(1)
    if n_minutes < 0:
        print("Error: minutes must be a non-negative number")
        sys.exit(1)
    cwd = Path.cwd()
    all_files = [p for p in rglob(cwd, "*") if p.is_file() and not p.is_symlink() and ".git" not in p.parts]
    if not all_files:
        print("No files found in current directory")
        return
    print(f"Checking {len(all_files)} files for modifications in last {n_minutes} minute(s)...")
    print()
    pool = Pool(8)
    results = pool.map(check_file_age, all_files)
    pool.close()
    pool.join()
    recent_files = [r for r in results if r is not None]
    recent_files.sort(key=lambda x: x[1], reverse=True)
    if recent_files:
        print(f"Found {len(recent_files)} file(s) modified in the last {n_minutes} minute(s):\n")
        for path, mod_time in recent_files:
            print(f"{mod_time.strftime('%Y-%m-%d %H:%M:%S')} - {Path(path).relative_to(cwd)}")
    else:
        print(f"No files modified in the last {n_minutes} minute(s)")


if __name__ == "__main__":
    raise SystemExit(main())
