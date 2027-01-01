#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement distinfo2.py, a Termux CLI tool that tidies the current directory after one or more wheels were extracted in place.

## Goal
Running the script in a directory containing extracted *.dist-info folders removes junk files that pip-created wheels carry (license copies, INSTALLER, REQUESTED, etc.), deletes each dist-info "licenses" subdirectory, and flags dist-info dirs left nearly empty. Output is human-readable prints to stdout.

## Interface
- rglob(root, pattern="*", skip_dirs=None): recursive fnmatch matcher below root using os.scandir; returns a list of Path objects, never follows or returns symlinks, silently ignores unreadable dirs (OSError), and skips the default heavy-directory set for recursion. If pattern contains a slash, delegate to pathlib's root.rglob(pattern). Skip-set default _RGLIB_SKIP_DIRS is a module constant containing .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle. A dir in skip_dirs is neither descended into nor matched... it is still appended if its name matches the pattern.
- ALLOWED: list of dist-info filenames kept (METADATA, RECORD, WHEEL, top_level.txt) - informational constant. NOT_ALLOWED: list of filenames to delete (REQUESTED, INSTALLER, direct_url.json, pbr.json, toplevel.txt, many LICENSE/COPYING/NOTICE/AUTHORS variants).
- process_lic(path: Path) -> None: path is a dist-info directory.
- main() -> None; entry: if __name__ == "__main__": raise SystemExit(main()).

## Behavior and Invariants
process_lic: if path/licenses exists and the parent dir name contains "dist-info", rmtree it and print that it was removed. Then for each name in NOT_ALLOWED, if path/name exists, print its path and unlink it.
main: from the current working directory, walk with rglob(cwd, "*"); for each result that is a directory whose name contains "dist-info": run process_lic on it; afterwards, if fewer than 2 entries remain inside it, print "{path.name} empty pkg" via dh.cprint with color "cyan".

## Constraints
; from __future__ import annotations. Stdlib only: fnmatch (fnmatchcase), os, pathlib, shutil, sys. External dh: cprint(text, color=...) prints colored text.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import sys

from dh import cprint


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


major, minor, _, _, _ = sys.version_info
py_version = f"{major}.{minor}"
ALLOWED = ["METADATA", "RECORD", "WHEEL", "top_level.txt"]
NOT_ALLOWED = [
    "REQUESTED",
    "INSTALLER",
    "direct_url.json",
    "AUTHORS",
    "AUTHORS.md",
    "AUTHORS.rst",
    "AUTHORS.txt",
    "BSD-0-Clause.rst",
    "BSD-2-Clause.rst",
    "CONTRIBUTORS.txt",
    "COPYING",
    "COPYING.GPL",
    "COPYING.LESSER",
    "COPYING.LGPL",
    "COPYING.MPL",
    "COPYING.rst",
    "COPYING.txt",
    "DESCRIPTION.rst",
    "LICENCE",
    "LICENCE.rst",
    "LICENSE",
    "LICENSE-APACHE",
    "LICENSE.APACHE2",
    "LICENSE.markdown-it",
    "LICENSE.md",
    "LICENSE.rst",
    "LICENSE.txt",
    "LICENSE_numpy.txt",
    "LICENSE_scipy.txt",
    "NOTICE",
    "NOTICE.txt",
    "gpl-3-0.txt",
    "pbr.json",
    "toplevel.txt",
    "LICENSE",
    "LICENSE.md",
    "LICENSE.txt",
]


def process_lic(path: Path) -> None:
    lic_dir = path / "licenses"
    if lic_dir.exists() and "dist-info" in lic_dir.parent.name:
        shutil.rmtree(lic_dir)
        print(f"{lic_dir} removed.")
    for k in NOT_ALLOWED:
        nap = path / k
        if nap.exists():
            print(nap)
            nap.unlink()


def main() -> None:
    cwd = Path.cwd()
    for path in rglob(cwd, "*"):
        if path.is_dir() and "dist-info" in path.name:
            process_lic(path)
            if len(list(path.iterdir())) < 2:
                cprint(f"{path.name} empty pkg", color="cyan")


if __name__ == "__main__":
    raise SystemExit(main())
