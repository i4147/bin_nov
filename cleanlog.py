#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a script that turns raw terminal log captures into plain text in place, replaying carriage-return overwrites and backspaces, stripping ANSI escapes and control characters, and collapsing nothing else.

## Goal

Convert captured terminal output files (typical .txt/.log recordings of interactive sessions) into the text a human actually saw: overlay effects from carriage returns, character erasure from backspaces, ANSI escape sequences, and stray control characters are all resolved or removed. Files are rewritten in place. Without arguments every .txt/.log file below the current directory is processed; explicit path arguments are processed as given. Runs as a Termux CLI script and as an importable module.

## Interface

- _RGLIB_SKIP_DIRS: module constant, a set of common heavy directory names to skip when scanning (version-control dirs, caches, venv names, node_modules, site-packages, build/dist/target, editor dirs, and similar).
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive filename matcher built on os.scandir. Matches fnmatch syntax against entry names; never follows symlinks (symlinked files and dirs are skipped); prunes directories whose name is in skip_dirs; silently ignores unreadable directories (OSError) instead of failing. A pattern containing a slash delegates to pathlib's rglob with equivalent semantics. Returns paths for matching entries; the root itself is never included.
- ANSI_ESCAPE_RE: compiled verbose regex matching complete ESC-initiated sequences: CSI sequences (ESC, bracket, parameters and intermediates, final byte), OSC strings terminated by BEL or ST, DCS/SOS/PM/APC strings up to ST, and single-character escape codes in the range @ through underscore.
- CONTROL_CHARS_RE: compiled regex matching control characters except tab, newline, and carriage return (covers NUL through backspace, vertical tab, form feed, the shift-out/shift-in range through ESC unit separator, and DEL).
- apply_carriage_returns(text: str) -> str: per physical line (split on newline), simulate terminal overwrite: split on carriage return and fold left to right so each later segment overwrites the same number of leading characters of the accumulated content, retaining whatever tail extends beyond the new segment. Lines without carriage returns pass through unchanged.
- apply_backspaces(text: str) -> str: repeatedly remove each non-newline character immediately followed by a backspace (so a backspace never erases across a line boundary), then delete any leftover backspaces, iterating until a fixpoint.
- clean(text: str) -> str: full pipeline in order: normalize CRLF to LF; remove ANSI escape sequences; apply carriage-return overwrites; apply backspaces; remove remaining control characters.
- clean_file(path: Path) -> bool: read with UTF-8 and errors="replace"; unreadable file prints "error: cannot read {path}: {e}" to stderr and returns False. Clean the text and rewrite the file atomically via dh.atomic_write (UTF-8); write failure prints "error: cannot write {path}: {e}" and returns False. On success print "cleaned: {path}" and return True.
- main() -> int: arguments come from sys.argv[1:]. With arguments, each is a Path to process verbatim. Without, paths are all files under the current directory (via rglob) whose lowercase suffix is .txt or .log. If the path list is empty print "no files to clean" to stderr and return 1. Each non-file argument prints "error: not a file: {p}" to stderr and counts as a failure; otherwise clean_file it and count its failures. Return 1 if any failures occurred, else 0. Entry point: raise SystemExit(main()) under the main guard.

## Behavior & Invariants

- Conversion is destructive: the source file content is replaced by the cleaned text (atomic write, not append).
- Cleaning must be idempotent: cleaning already-clean text yields identical text.
- CRLF normalization happens before control-character stripping so line splitting sees LF only.
- Error paths never raise; they print to stderr and are reflected in the exit code.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: fnmatch (fnmatchcase), os, pathlib, re, sys, typing. Third-party: dh (atomic_write(path, text, encoding=...) for atomic in-place replacement).
- No argparse: manual sys.argv handling as specified.

## Spec Gaps

- The exact docstring text of the module is not specified; a short summary plus a "cleanlog [files ...]" usage line is sufficient.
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
