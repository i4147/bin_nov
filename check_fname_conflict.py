#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement check_fname_conflict.py, a Termux script that flags .py file names shadowing standard-library or installed third-party modules.

## Goal
Compare the lowercased stem of every Python file under the current directory against sys.stdlib_module_names and against distribution names from a pip freeze listing at /sdcard/data/pip.txt; exit 1 when any conflict exists.

## Interface
Constants: PIP_LIST = Path("/sdcard/data/pip.txt"); TARGET_DIR = Path.cwd().
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips the fixed set of VCS/cache/venv/node_modules/build dirs; slashed patterns delegate to Path.rglob.
- load_third_party(path: Path) -> set[str]: missing file prints a warning to stderr and returns an empty set; each line is stripped, blank and hash-comment lines skipped, the name taken before any ==, >=, or <= version specifier and before whitespace, hyphens converted to underscores, lowercased.
- main() -> int; entry under the main guard via raise SystemExit(main()).

## Behavior & Invariants
- The stdlib set is sys.stdlib_module_names lowercased; when unavailable (pre-3.10) a warning is printed to stderr and the stdlib check is empty.
- Status lines print the scanned directory plus the stdlib and third-party entry counts, followed by a blank line.
- For each sorted walked *.py file, a lowercased stem matching either set is reported as "❌ <relative path>  →  conflicts with: stdlib, 3rd-party" listing the hit categories.
- Zero conflicts print "✅ No conflicts found."; otherwise a count line prints and main returns 1; success returns 0.

## Constraints
Termux shebang; from __future__ import annotations; stdlib only (fnmatch, os, pathlib, sys). Output lines use emoji status markers as shown (warning, folder, package, cross, checkmark); keep them in the corresponding messages.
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


PIP_LIST: Path = Path("/sdcard/data/pip.txt")
TARGET_DIR = Path.cwd()


def load_third_party(path: Path) -> set[str]:

    names: set[str] = set()
    if not path.is_file():
        print(f"⚠️  {path} not found — skipping 3rd-party check", file=sys.stderr)
        return names
    for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name = line.split("==")[0].split(">=")[0].split("<=")[0]
        name = name.split()[0].strip()
        name = name.replace("-", "_").lower()
        if name:
            names.add(name)
    return names


def main() -> int:

    stdlib = {n.lower() for n in getattr(sys, "stdlib_module_names", set())}
    third_party = load_third_party(PIP_LIST)
    if not stdlib:
        print("⚠️  sys.stdlib_module_names unavailable (needs Python 3.10+)", file=sys.stderr)
    print(f"📂 Scanning: {TARGET_DIR}")
    print(f"📦 stdlib entries: {len(stdlib)} | 3rd-party entries: {len(third_party)}\n")
    conflicts = 0
    for py in sorted(rglob(TARGET_DIR, "*.py")):
        stem = py.stem.lower()
        hits = []
        if stem in stdlib:
            hits.append("stdlib")
        if stem in third_party:
            hits.append("3rd-party")
        if hits:
            conflicts += 1
            rel = py.relative_to(TARGET_DIR)
            print(f"❌ {rel}  →  conflicts with: {', '.join(hits)}")
    if conflicts == 0:
        print("✅ No conflicts found.")
    else:
        print(f"\n⚠️  {conflicts} conflicting file(s).")
    return 1 if conflicts else 0


if __name__ == "__main__":
    raise SystemExit(main())
