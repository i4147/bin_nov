#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement sortbysize.py, a CLI script that measures every direct child of a directory by size and writes a JSON list sorted largest-first.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`; stdlib fnmatch (fnmatchcase), json, operator, os, pathlib.

Provide the shared rglob helper:
- Constant `_RGLIB_SKIP_DIRS`: set of skipped directory names: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle.
- `rglob(root, pattern="*", skip_dirs=None)` — recursive matcher built on os.scandir replacing Path.rglob: fnmatch-case name matching; symlinks are never followed or yielded; recursion skips directories in skip_dirs (default the constant above); unreadable directories are silently ignored; patterns containing a slash delegate to Path.rglob; returns a list of Paths.

Function:
- `sort_by_size(root_folder: Path)` — iterate root_folder.glob("*"), skipping symlinks. Directories get a size equal to the sum of st_size over all real (non-symlink) files found by rglob(path, "*"); files get their own st_size. Build a list of dicts with keys name and size, sorted by size descending (operator.itemgetter), and return it. Missing/unreadable entries surface stat errors; that is acceptable.

## Behavior
Under the main guard: measure the cwd, then write <cwd name>.json in the cwd (UTF-8) containing json.dump of the result with indent 2. No console output.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import json
import operator
import os
from pathlib import Path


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


def sort_by_size(root_folder: Path):
    items = []
    for path in root_folder.glob("*"):
        if path.is_symlink():
            continue
        if path.is_dir():
            size = sum(p.stat().st_size for p in rglob(path, "*") if p.is_file() and (not p.is_symlink()))
        if path.is_file():
            size = path.stat().st_size
        items.append({"name": path.name, "size": size})
    items.sort(key=operator.itemgetter("size"), reverse=True)
    return items


if __name__ == "__main__":
    cwd = Path.cwd()
    data = sort_by_size(cwd)
    outfile = Path(cwd.name + ".json")
    with outfile.open("w", encoding="utf-8") as out:
        json.dump(data, out, indent=2)
