#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an environment-variable name harvester: scan every file under the current directory for shell-style assignments of uppercase names and write the sorted unique names to env_vars.txt.

## Interface
- rglob(root, pattern="*", skip_dirs=None): standard scandir recursive matcher (fnmatchcase patterns, never follows symlinks, skips _RGLIB_SKIP_DIRS, ignores unreadable dirs).
- main(): no argparse, no parameters.
- Matching rule: a line contributes when, anchored at line start, it begins with a name made of uppercase letters, underscores and digits followed by an equals sign; the captured name is everything before the equals sign.

## Behavior & Invariants
Iterate rglob(Path(), "*") over the cwd; skip any path containing a ".git" part. Files are opened utf-8 explicitly through builtins.open (the module imports builtins and uses builtins.open rather than the builtin directly). Every matched name goes into a set. A file that cannot be processed prints "Could not process file <path>: <e>" and scanning continues. Output: write the sorted unique names, one per line each with a trailing newline, to env_vars.txt, then print "Found <n> unique environment variable names. Saved to env_vars.txt". A write failure prints "Could not write to output file env_vars.txt: <e>" instead of crashing.

## Constraints
; from __future__ import annotations; stdlib only: builtins, fnmatch, os, pathlib, re.
"""

from __future__ import annotations
import builtins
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


def main():
    env_vars = set()
    env_var_pattern = re.compile(r"^([A-Z_0-9]+)=")
    for path in rglob(Path(), "*"):
        if ".git" in path.parts:
            continue
        if path.is_file():
            try:
                with builtins.open(path, encoding="utf-8") as f:
                    for line in f:
                        match = env_var_pattern.match(line)
                        if match:
                            env_vars.add(match.group(1))
            except Exception as e:
                print(f"Could not process file {path}: {e}")
    output_filename = "env_vars.txt"
    try:
        with builtins.open(output_filename, "w", encoding="utf-8") as f:
            f.writelines(var + "\n" for var in sorted(env_vars))
        print(f"Found {len(env_vars)} unique environment variable names. Saved to {output_filename}")
    except Exception as e:
        print(f"Could not write to output file {output_filename}: {e}")


if __name__ == "__main__":
    raise SystemExit(main())
