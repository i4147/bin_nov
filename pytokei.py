#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pytokei_merged.py, a stdlib-only counter of code, comment and blank lines per language for a directory tree, with shebang detection for extensionless scripts and substring excludes.

## Goal
Termux LOC statistics tool: walk a root, classify files by suffix (or by shebang when extensionless), count code, comment and blank lines per language plus totals, and print a report unless suppressed.

## Interface
Constants: _RGLIB_SKIP_DIRS (skip-name set); LANGUAGE_EXTENSIONS mapping python (.py .pyi), javascript (.js), java (.java), c (.c), cpp (.cpp .h), html (.html), css (.css), ruby (.rb), php (.php), bash (.sh .bash); COMMENT_PATTERNS giving each language a line-start comment regex (python and ruby hash comments, javascript, java, c, cpp and php slash-slash comments, html less-than-bang-dash-dash, css slash-star); SHEBANG_PATTERNS mapping python, bash, ruby, perl, node and sh to their shebang prefixes; DEFAULT_EXCLUDES = [".git"].

- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: the shared scandir walk (symlinks skipped, skip dirs pruned, unreadable dirs ignored).
- is_binary(path: Path) -> bool: True when the first 8192 bytes contain a NUL byte; OSError gives False.
- _contains_exclude(path: Path, excludes: set[str]) -> bool: any exclude string appears as a substring of the full path string.
- detect_shebang(path: Path, excludes: set[str]) -> str | None: binary files print "<path> is binary" and return None; excluded paths return None; the utf-8 first line is matched against every shebang prefix (first match wins); read errors print "Error reading file <path>:<exc>"; no match returns None.
- count_file(path: Path, language: str, excludes: set[str]) -> tuple[int, int, int]: excluded or binary paths return three zeros (binary also prints the warning); otherwise per line: blank lines count as blank, lines matching the language comment regex as comments, the rest as code; utf-8 read errors print the error message and return zeros.
- _add(stats: dict[str, Any], language: str, code: int, comments: int, blank: int) -> None: accumulates into stats["languages"][language] and stats["total"].
- analyze(root: Path, excludes: set[str]) -> dict[str, Any]: stats initialized with a total bucket and one bucket per LANGUAGE_EXTENSIONS language, each {code, comments, blank}. Files from rglob: extensionless files go through shebang detection first; otherwise the lowercase suffix is matched against LANGUAGE_EXTENSIONS (the first language whose list contains it wins); other files are skipped.
- print_report(stats: dict[str, Any]) -> None: total code, comment and blank lines, then "Language-based statistics:" and per-language blocks (capitalized name, code, comment and blank lines) for languages with code greater than zero.
- build_parser() -> argparse.ArgumentParser: prog "pytokei_merged.py", RawDescriptionHelpFormatter, epilog the module docstring, description "Count lines of code, comments, and blanks by language.".
- main(argv: Sequence[str] | None = None) -> int. Guard: raise SystemExit(main()).

CLI: root (nargs "?", default "."); --no-report (store_true, suppress the final report); --exclude (append action, default DEFAULT_EXCLUDES, repeatable substring excludes).

## Behavior & Invariants
The root must be a directory, else "Error: <root> is not a directory" and exit 1. Excludes form a set of substrings applied to every counted or shebang-checked path. Exit 0 after analysis; the report prints only without --no-report.

## Known Issues
Two defects in the original: COMMENT_PATTERNS had no bash entry, so the empty fallback pattern matched every non-blank .sh line and bash code was counted entirely as comments (the fixed behavior gives bash the hash comment pattern); and shebang detection could return perl, node or sh, languages with no stats bucket, crashing the accumulator with KeyError (the fixed behavior restricts shebang detection to languages the tool actually tracks: python, bash, ruby, and skips the rest).

## Constraints
; from __future__ import annotations. Stdlib only: argparse, fnmatch, os, pathlib, re, sys, typing.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import Any, Sequence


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


LANGUAGE_EXTENSIONS: dict[str, list[str]] = {
    "python": [".py", ".pyi"],
    "javascript": [".js"],
    "java": [".java"],
    "c": [".c"],
    "cpp": [".cpp", ".h"],
    "html": [".html"],
    "css": [".css"],
    "ruby": [".rb"],
    "php": [".php"],
    "bash": [".sh", ".bash"],
}

COMMENT_PATTERNS: dict[str, str] = {
    "python": r"^\s*#",
    "javascript": r"^\s*//",
    "java": r"^\s*//",
    "c": r"^\s*//",
    "cpp": r"^\s*//",
    "html": r"^\s*<!--",
    "css": r"^\s*/\*",
    "ruby": r"^\s*#",
    "php": r"^\s*//",
}

SHEBANG_PATTERNS: dict[str, list[str]] = {
    "python": ["#!/usr/bin/env python", "#!/usr/bin/python3", "#!/bin/python3"],
    "bash": ["#!/bin/bash"],
    "ruby": ["#!/usr/bin/ruby", "#!/bin/ruby"],
    "perl": ["#!/usr/bin/perl"],
    "node": ["#!/usr/bin/node", "#!/bin/node"],
    "sh": ["#!/bin/sh"],
}

DEFAULT_EXCLUDES: list[str] = [".git"]


def is_binary(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            chunk = f.read(8192)
        return b"\x00" in chunk
    except OSError:
        return False


def _contains_exclude(path: Path, excludes: set[str]) -> bool:
    s = str(path)
    return any(ex in s for ex in excludes)


def detect_shebang(path: Path, excludes: set[str]) -> str | None:
    if is_binary(path):
        print(f"{path} is binary")
        return None
    if _contains_exclude(path, excludes):
        return None
    try:
        with path.open(encoding="utf-8") as f:
            first = f.readline().strip()
        for lang, shebangs in SHEBANG_PATTERNS.items():
            for shebang in shebangs:
                if first.startswith(shebang):
                    return lang
    except Exception as exc:
        print(f"Error reading file {path}:{exc}")
    return None


def count_file(path: Path, language: str, excludes: set[str]) -> tuple[int, int, int]:
    if _contains_exclude(path, excludes):
        return (0, 0, 0)
    if is_binary(path):
        print(f"{path} is binary")
        return (0, 0, 0)

    code = comments = blank = 0
    pattern = COMMENT_PATTERNS.get(language, "")

    try:
        with path.open(encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    blank += 1
                elif re.match(pattern, line):
                    comments += 1
                else:
                    code += 1
    except Exception as exc:
        print(f"Error reading file {path}:{exc}")
        return (0, 0, 0)

    return (code, comments, blank)


def _add(stats: dict[str, Any], language: str, code: int, comments: int, blank: int) -> None:
    stats["languages"][language]["code"] += code
    stats["languages"][language]["comments"] += comments
    stats["languages"][language]["blank"] += blank
    stats["total"]["code"] += code
    stats["total"]["comments"] += comments
    stats["total"]["blank"] += blank


def analyze(root: Path, excludes: set[str]) -> dict[str, Any]:
    stats: dict[str, Any] = {
        "total": {"code": 0, "comments": 0, "blank": 0},
        "languages": {lang: {"code": 0, "comments": 0, "blank": 0} for lang in LANGUAGE_EXTENSIONS},
    }

    for path in rglob(root, "*"):
        if not path.is_file():
            continue

        suffix = path.suffix.lower()

        if not suffix:
            lang = detect_shebang(path, excludes)
            if lang:
                c, m, b = count_file(path, lang, excludes)
                _add(stats, lang, c, m, b)
                continue

        for lang, exts in LANGUAGE_EXTENSIONS.items():
            if suffix in exts:
                c, m, b = count_file(path, lang, excludes)
                _add(stats, lang, c, m, b)
                break

    return stats


def print_report(stats: dict[str, Any]) -> None:
    print(f"Total lines of code:{stats['total']['code']}")
    print(f"Total comment lines:{stats['total']['comments']}")
    print(f"Total blank lines:{stats['total']['blank']}\n")
    print("Language-based statistics:")

    for lang, counts in stats["languages"].items():
        if counts["code"] > 0:
            print(f"\n{lang.capitalize()}:")
            print(f"  Code lines:{counts['code']}")
            print(f"  Comment lines:{counts['comments']}")
            print(f"  Blank lines:{counts['blank']}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pytokei_merged.py",
        description="Count lines of code, comments, and blanks by language.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("root", nargs="?", default=".", help="Root directory to analyze. Default: current directory.")
    parser.add_argument(
        "--no-report", action="store_true", help="Suppress final statistics report (pytokei2.py behavior)."
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=DEFAULT_EXCLUDES,
        help="Substrings to exclude from paths. Can be repeated. Default: .git",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    root = Path(args.root)
    if not root.is_dir():
        print(f"Error: {root} is not a directory")
        return 1

    excludes = set(args.exclude)
    stats = analyze(root, excludes)

    if not args.no_report:
        print_report(stats)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
