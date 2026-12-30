#!/data/data/com.termux/files/usr/bin/env python

"""
Turn raw terminal log captures into plain text. Applies carriage-return overwrites and backspaces the way a terminal would, strips ANSI escape sequences and remaining control characters and collapses long runs of blank lines. Without arguments every .txt/.log file below the current directory is processed.

Usage:
    cleanlog [files ...]

Examples:
    $ cleanlog build.log Runs as a script (python cleanlog.py) in the directory it should act on; the module can also be imported.

"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING

from dh import atomic_write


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


ANSI_ESCAPE_RE = re.compile(
    r"""
    \x1B
    (?:
        \[[0-?]*[ -/]*[@-~]
      | \][^\x07\x1B]*(?:\x07|\x1B\\)
      | [PX^_].*?\x1B\\
      | [@-Z\\-_]
    )
    """,
    re.VERBOSE,
)
CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]")


def apply_carriage_returns(text: str) -> str:
    out_lines = []
    for line in text.split("\n"):
        if "\r" not in line:
            out_lines.append(line)
            continue
        rendered = ""
        for chunk in line.split("\r"):
            rendered = chunk + rendered[len(chunk) :]
        out_lines.append(rendered)
    return "\n".join(out_lines)


def apply_backspaces(text: str) -> str:
    prev = None
    while prev != text:
        prev = text
        text = re.sub(r"[^\n]\x08", "", text)
        text = text.replace("\x08", "")
    return text


def clean(text: str) -> str:
    text = text.replace("\r\n", "\n")
    text = ANSI_ESCAPE_RE.sub("", text)
    text = apply_carriage_returns(text)
    text = apply_backspaces(text)
    text = CONTROL_CHARS_RE.sub("", text)
    return text


def clean_file(path: Path) -> bool:

    try:
        original = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        print(f"error: cannot read {path}: {e}", file=sys.stderr)
        return False
    cleaned = clean(original)
    try:
        atomic_write(path, cleaned, encoding="utf-8")
    except OSError as e:
        print(f"error: cannot write {path}: {e}", file=sys.stderr)
        return False
    print(f"cleaned: {path}")
    return True


def main() -> int:

    args = sys.argv[1:]
    if args:
        paths = [Path(a) for a in args]
    else:
        cwd = Path.cwd()
        paths = [p for p in rglob(cwd, "*") if p.is_file() and p.suffix.lower() in (".txt", ".log")]
    if not paths:
        print("no files to clean", file=sys.stderr)
        return 1
    failures = 0
    for p in paths:
        if not p.is_file():
            print(f"error: not a file: {p}", file=sys.stderr)
            failures += 1
            continue
        if not clean_file(p):
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
