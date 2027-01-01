#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a log-file cleaner for Termux: recursively find *.log files under the current directory and strip terminal escape noise (ANSI colors, control characters) from them in place.

## Interface
- rglob(root, pattern="*", skip_dirs=None): standard scandir recursive matcher (fnmatchcase patterns, never follows symlinks, skips _RGLIB_SKIP_DIRS, ignores unreadable dirs, slash patterns delegate to pathlib rglob).
- LOG_EXT = ".log". PATTERNS: an ordered list of raw regex pattern strings removing, in sequence: the caret-notation escape-bracket prefix; ANSI CSI color sequences made of digits, capital letters and semicolons inside brackets; short bracket-digit-letter sequences; bare bracketed digit, capital and semicolon runs; the caret-M carriage-return notation; the two-character charset selectors open-paren-B and open-paren-0; escape-prefixed CSI sequences; escape followed by an open paren and a letter; carriage-return characters; and the shift control bytes 0x0f and 0x0e. Compose these patterns from that description.
- clean_line(line: str) -> str: apply every PATTERNS substitution in order, then collapse runs of two or more spaces into one.
- clean_file(path: Path) -> None; main() -> None.

## Behavior & Invariants
Collect rglob(cwd, "*.log"). None found: "No .log files found." and return. Otherwise print "Found N log file(s). Cleaning..." then per file: read utf-8 with errors=ignore, clean every line, rewrite the same path utf-8, print a check-marked "Cleaned: <path>"; any exception prints an X-marked "Error processing <path>: <e>" and continues. End with "Done. Processed N file(s).".

## Constraints
; from __future__ import annotations; stdlib only: fnmatch, os, pathlib, re.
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


LOG_EXT = ".log"
PATTERNS = [
    r"\^\[",
    r"\[[\dA-Z;]+m",
    r"\[\d+[A-Z]",
    r"\[[\dA-Z;]+",
    r"\^M",
    r"\(B",
    r"\(0",
    r"\x1b\[[0-9;]*[A-Za-z]",
    r"\x1b\([0-9AB]",
    r"\r",
    r"\x0f",
    r"\x0e",
]


def clean_line(line: str) -> str:
    cleaned = line
    for pattern in PATTERNS:
        cleaned = re.sub(pattern, "", cleaned)
    return re.sub(r" {2,}", " ", cleaned)


def clean_file(path: Path) -> None:
    try:
        with path.open(encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
        cleaned_lines = [clean_line(line) for line in lines]
        with path.open("w", encoding="utf-8") as f:
            f.writelines(cleaned_lines)
        print(f"✓ Cleaned: {path}")
    except Exception as e:
        print(f"✗ Error processing {path}: {e}")


def main() -> None:
    cwd = Path.cwd()
    log_files = list(rglob(cwd, f"*{LOG_EXT}"))
    if not log_files:
        print(f"No {LOG_EXT} files found.")
        return
    print(f"Found {len(log_files)} log file(s). Cleaning...\n")
    for log_file in log_files:
        clean_file(log_file)
    print(f"\nDone. Processed {len(log_files)} file(s).")


if __name__ == "__main__":
    raise SystemExit(main())
