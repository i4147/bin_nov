#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement jg.py, a destructive maintenance script that finds Git repositories under the current directory and wipes every file and subdirectory inside each repository folder except the .git directory itself, then lists what remains in the cwd.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`; stdlib fnmatch (fnmatchcase), os, pathlib, shutil.

Provide the shared rglob helper:
- Constant `_RGLIB_SKIP_DIRS`: set of skipped directory names: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle.
- `rglob(root, pattern="*", skip_dirs=None)` — recursive matcher built on os.scandir replacing Path.rglob: fnmatch-case name matching; symlinks are never followed or yielded; recursion skips directories in skip_dirs (default the constant above); unreadable directories are silently ignored; patterns containing a slash delegate to Path.rglob; returns a list of Paths.

Functions:
- `process_dir(pardir: Path) -> bool` — return False immediately when pardir lacks a .git child. Otherwise, for each direct child of pardir: directories other than .git are removed with shutil.rmtree, files are unlinked; .git itself is always preserved. Return True.
- `find_targets(cwd: Path) -> None` — walk with rglob(cwd, "*") and for every directory named .git call process_dir on its parent (so nested repositories are handled too).

## Behavior
Under the main guard only: run find_targets over Path.cwd(), then print each direct child of the cwd as a path relative to it. The tool performs permanent deletion and must not prompt; the .git directories are deliberately left in place. Entry: no callable entry function beyond the guard body.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil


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


def process_dir(pardir: Path) -> bool:
    dotgit = pardir / ".git"
    if not dotgit.exists():
        return False
    for path in pardir.glob("*"):
        if path.is_dir() and path.name != ".git":
            shutil.rmtree(str(path))
        if path.is_file():
            path.unlink()
    return True


def find_targets(cwd: Path) -> None:
    for dpath in rglob(cwd, "*"):
        if dpath.is_dir() and dpath.name == ".git":
            parent_of_dotgit = dpath.parent
            process_dir(parent_of_dotgit)


if __name__ == "__main__":
    cwd = Path.cwd()
    find_targets(cwd)
    for p in cwd.glob("*"):
        print(p.relative_to(cwd))
