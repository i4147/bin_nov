#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations
import argparse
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


PATTERNS = {
    "import_stmt": re.compile(r"^(import pkg_resources|from pkg_resources import .*)", re.MULTILINE),
    "get_dist": re.compile(r"pkg_resources\.get_distribution\((.*?)\)\.version"),
    "parse_version": re.compile(r"pkg_resources\.parse_version\("),
    "resource_filename": re.compile(r"pkg_resources\.resource_filename\("),
    "requirement": re.compile(r"pkg_resources\.Requirement\.parse\("),
}


def fix_content(content):
    new_content = content
    if "pkg_resources.get_distribution" in new_content:
        new_content = PATTERNS["get_dist"].sub(r"importlib.metadata.version(\1)", new_content)
        if "import importlib.metadata" not in new_content:
            new_content = "import importlib.metadata\n" + new_content
    if "pkg_resources.parse_version" in new_content:
        new_content = PATTERNS["parse_version"].sub("packaging.version.parse(", new_content)
        if "from packaging import version" not in new_content:
            new_content = "from packaging import version\n" + new_content
    new_content = re.sub(r"^import pkg_resources\n?", "", new_content, flags=re.MULTILINE)
    return new_content


def process_files(autofix=False):
    count_found = 0
    python_files = list(rglob(Path("."), "*.py"))
    for path in python_files:
        if path.name == os.path.basename(__file__):
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except Exception as e:
            print(f"Could not read {path}: {e}")
            continue
        matches = [name for name, regex in PATTERNS.items() if regex.search(content)]
        if matches:
            count_found += 1
            print(f"[{'FIXING' if autofix else 'FOUND'}] {path}")
            for m in matches:
                print(f"  - Detected: {m}")
            if autofix:
                fixed_code = fix_content(content)
                path.write_text(fixed_code, encoding="utf-8")
                print(f"  - Applied basic fixes to {path}")
    print(f"\nSummary: Found {count_found} files containing pkg_resources usage.")
    if not autofix and count_found > 0:
        print("Run with -a to attempt automatic replacement.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Detect and fix pkg_resources usage.")
    parser.add_argument(
        "-a", "--autofix", action="store_true", help="Attempt to automatically replace simple patterns."
    )
    args = parser.parse_args()
    process_files(autofix=args.autofix)
