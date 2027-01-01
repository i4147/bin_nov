#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement remove_req.py, a maintenance script that strips a given dependency from the METADATA files of installed packages in the Termux site-packages tree.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`; stdlib fnmatch (fnmatchcase), os, pathlib, sys.

Provide the shared rglob helper:
- Constant `_RGLIB_SKIP_DIRS`: set of skipped directory names: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle.
- `rglob(root, pattern="*", skip_dirs=None)` — recursive matcher built on os.scandir replacing Path.rglob: fnmatch-case name matching; symlinks are never followed or yielded; recursion skips directories in skip_dirs (default the constant above); unreadable directories are silently ignored; patterns containing a slash delegate to Path.rglob; returns a list of Paths.

Function:
- `process_file(path: Path, text: str) -> None` — read the file, and when the content contains the marker `Requires-Dist: ` followed by text, rewrite the file as UTF-8 without any line containing that marker; lines are re-joined with newlines (a fully removed trailing line yields no trailing newline). Print `<containing directory name> updated.` after a rewrite; files lacking the marker are left untouched and silent.

## Behavior
Under the main guard only (no wrapper function): derive the target package from sys.argv[1]; compute the site-packages root as /data/data/com.termux/files/usr/lib/python<major><minor>/site-packages using the running interpreter's version_info (for example python312); walk it with rglob(cwd, "METADATA") and run process_file with the target on each match. Missing argv[1] raises IndexError; that is acceptable for a personal script.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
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


def process_file(path: Path, text: str) -> None:
    path = Path(path)
    content = path.read_text()
    target = "Requires-Dist: " + text
    if target in content:
        lines = content.splitlines()
        nl = [line for line in lines if target not in line]
        newcontent = "\n".join(nl)
        path.write_text(newcontent, encoding="utf-8")
        print(f"{path.parent.name} updated.")


if __name__ == "__main__":
    major, minor, _, _, _ = sys.version_info
    py_version = f"{major}{minor}"
    cwd = Path(f"/data/data/com.termux/files/usr/lib/python{py_version}/site-packages")
    target = sys.argv[1]
    for path in rglob(cwd, "METADATA"):
        process_file(path, target)
