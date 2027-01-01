#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement collect_env_vars.py, a CLI script that scans text files under the current directory for environment-variable assignments and writes the unique variable names to env_vars.txt.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`; stdlib fnmatch (fnmatchcase), os, pathlib, re.

Provide the shared rglob helper:
- Constant `_RGLIB_SKIP_DIRS`: set of skipped directory names: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle.
- `rglob(root, pattern="*", skip_dirs=None)` — recursive matcher built on os.scandir replacing Path.rglob: fnmatch-case name matching; symlinks are never followed or yielded; recursion skips directories named in skip_dirs (default the constant above); unreadable directories are silently ignored; patterns containing a slash delegate to Path.rglob; returns a list of Paths.

## Behavior
Under the main guard: collect a set of variable names by scanning every file produced by rglob over the filesystem root starting from the empty-relative Path (so matches are cwd-relative), reading each UTF-8 and applying the regex matching uppercase letters, underscores, and digits from line start up to an equals sign; accumulate the captured names into a set. Files that cannot be read print `Could not process file <path>: <error>` and scanning continues. After scanning, write env_vars.txt in the cwd as UTF-8, one sorted name per line each newline-terminated, then print `Found <N> unique environment variable names. Saved to env_vars.txt`.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re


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


if __name__ == "__main__":
    cwd = Path.cwd()

    env_vars = set()
    env_var_pattern = re.compile("^([A-Z_0-9]+)=")
    for path in rglob(Path(), "*"):
        if path.is_file():
            try:
                with open(path, encoding="utf-8") as f:
                    for line in f:
                        match = env_var_pattern.match(line)
                        if match:
                            env_vars.add(match.group(1))
            except Exception as e:
                print(f"Could not process file {path}: {e}")
    output_filename = "env_vars.txt"
    with open(output_filename, "w", encoding="utf-8") as f:
        f.writelines(var + "\n" for var in sorted(env_vars))
    print(f"Found {len(env_vars)} unique environment variable names. Saved to {output_filename}")
