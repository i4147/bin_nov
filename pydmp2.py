#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: A scandir-based recursive glob helper plus a CLI that deletes empty directories under the current one.

## Interface
- _RGLIB_SKIP_DIRS: module-level set of directory names never descended into: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: Path.rglob replacement built on os.scandir. Recursively matches pattern using case-sensitive fnmatchcase below root; a pattern containing "/" is delegated to Path.rglob with equivalent semantics; symlinked files and directories are never followed and never matched; OSError while listing a directory silently ends that branch; directories named in skip_dirs (default _RGLIB_SKIP_DIRS) are not descended into but may still match the pattern themselves; matched directories as well as files are included; returns paths in walk order, not sorted.
- main() -> None: the CLI half.

## Behavior & Invariants (CLI)
- Scans Path.cwd() with pattern "*"; iterates sorted(rglob(root, "*"), reverse=True) so deeper paths are visited before shallower ones. A path that is a directory with no entries is printed as "removing empty dir: {path}" and removed with rmdir; empty subdirectories therefore disappear first, enabling parent removal. Finally prints "total {count} empty dirs removed". Exit code 0.

## Constraints
Stdlib only: __future__ annotations, fnmatch.fnmatchcase, os, pathlib. No third-party modules. Shebang: #!/data/data/com.termux/files/usr/bin/env python.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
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


def main() -> None:
    count = 0
    root = Path.cwd()
    for path in sorted(rglob(root, "*"), reverse=True):
        if path.is_dir() and not any(path.iterdir()):
            print(f"removing empty dir: {path}")
            path.rmdir()
            count += 1
    print(f"total {count} empty dirs removed")


if __name__ == "__main__":
    raise SystemExit(main())
