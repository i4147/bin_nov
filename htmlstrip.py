#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a three-subcommand HTML tag remover (tag via BeautifulSoup, meta via regex, all via a line regex) with dry-run default for single-file mode and loguru-based reporting.

## Goal

One CLI replacing three standalone scripts: remove a named tag from a directory tree with BeautifulSoup, remove meta tags matching a regex, and strip every tag from one file with per-line reporting. Dependencies: beautifulsoup4 only for the tag subcommand; meta and all are stdlib-only.

## Interface

Constants: DEFAULT_TAG_EXTS = (".html", ".txt"); DEFAULT_META_EXTS = (".html",); DEFAULT_META_PATTERN = the regex <meta[^>]*>; DEFAULT_PRESERVE_MARKERS = ("<:", ">:"); ALL_TAGS_REGEX matching any <...> angle-bracket span; HAS_BS4 flag with BeautifulSoup imported inside try/except ImportError (None when absent); _META_RX_CACHE dict of compiled patterns.

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]
- _read_text(path: Path) -> str
- _iter_files(root: Path, extensions: Sequence[str]) -> Iterable[Path]
- _normalize_exts(raw: Sequence[str], default: Sequence[str]) -> list[str]
- _remove_tag_from_file(path: Path, tag: str) -> bool
- cmd_tag(args: argparse.Namespace) -> int
- _meta_rx(pattern: str) -> re.Pattern[str]
- _remove_meta_from_file(path: Path, pattern: str) -> Optional[bool]
- cmd_meta(args: argparse.Namespace) -> int
- _strip_all_tags(source: str, preserve_markers: Sequence[str]) -> tuple[str, list[str]]
- cmd_all(args: argparse.Namespace) -> int
- build_parser() -> argparse.ArgumentParser
- main(argv: Optional[Sequence[str]] = None) -> int

CLI: prog "htmlstrip.py", RawDescriptionHelpFormatter, epilog showing the module documentation; subcommand required (dest command), handlers set via func defaults.
- tag: tagname (tag to remove, e.g. script, style, iframe); directory nargs="?" default "." (root directory); --extensions nargs="*" default list(DEFAULT_TAG_EXTS).
- meta: directory nargs="?" default "."; --pattern default DEFAULT_META_PATTERN (regex matching tags to remove); --extensions nargs="*" default list(DEFAULT_META_EXTS).
- all: file (file to process); -w/--write store_true (write changes in place, default dry-run); --preserve-marker action append default None (substring; any line containing it is kept verbatim; repeatable; default markers apply when absent).
Exit codes: tag 0 normally, 1 on a bad directory, 2 when beautifulsoup4 is missing; all 1 on missing file or IO errors; main converts handler exceptions.

## Behavior & Invariants

Extension handling: extension arguments without a leading dot get one; all comparisons are lowercase. File iteration uses the shared rglob helper (never follows symlinks, skips heavy directories) and yields files whose suffix matches.

tag: requires BeautifulSoup — without it log an error mentioning pip install beautifulsoup4 and return 2; a non-directory root logs and returns 1. Per file: read as UTF-8 falling back to latin-1 on UnicodeDecodeError; parse with the html.parser tree builder; find_all(tag); decompose every match; rewrite str(soup) as UTF-8; print "Removed <{tag}> from {path}" and count the file. Read, parse, and write failures log "Cannot read {path}: {exc}", "Parse failed for {path}: {exc}", "Cannot write {path}: {exc}" respectively and return False; files lacking the tag log info "No <{tag}> found in {path}". Final print "Done. Modified {total} file(s)."

meta: resolves the root, prints a start banner and finally a blank line plus "Finished processing. Modified {total} file(s)." Per file: read UTF-8 errors="ignore"; substitute the cached case-insensitive compiled pattern; unchanged text prints "No meta tags found or removed in: {path}" and returns False; changed text is rewritten as UTF-8, prints "Removed meta tags from: {path}", returns True; read or write OSError logs "Cannot read {path}: {exc}" / "Cannot write {path}: {exc}" and returns None. Only True counts toward the modified total.

all: single file; read strict UTF-8 (failure logs and returns 1). Markers are the accumulated --preserve-marker values, else the defaults. Line processing: a line containing any marker substring is kept verbatim; otherwise every <...> span is removed; lines that changed are reported prefixed with "-{original line}". With -w rewrite the file (failure logs and returns 1) then print a blank line plus "File updated: {path}"; otherwise print a blank line plus "File not updated. Re-run with -w to write changes in place."

main: reconfigure loguru — remove the default sink, add a stderr sink at INFO level with format "{level}: {message}"; dispatch to the subcommand handler; KeyboardInterrupt logs the warning "Operation cancelled by user" and returns 130; any other exception logs "Unexpected error: {e}" with traceback and returns 1.

## Constraints

; from __future__ import annotations. Third parties: beautifulsoup4 (graceful absence handled), loguru for logging (imported lazily inside functions). Stdlib: argparse, fnmatch, os, pathlib, re, sys, typing. Keep the meta and all modes regex/line-based and stdlib-only.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import Iterable, Optional, Sequence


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


try:
    from bs4 import BeautifulSoup  # type: ignore[import-untyped]

    HAS_BS4 = True
except ImportError:
    BeautifulSoup = None  # type: ignore[assignment]
    HAS_BS4 = False

DEFAULT_TAG_EXTS: tuple[str, ...] = (".html", ".txt")
DEFAULT_META_EXTS: tuple[str, ...] = (".html",)
DEFAULT_META_PATTERN: str = r"<meta[^>]*>"
DEFAULT_PRESERVE_MARKERS: tuple[str, ...] = ("<:", ">:")
ALL_TAGS_REGEX = re.compile(r"<[^>]*>")


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="latin-1")


def _iter_files(root: Path, extensions: Sequence[str]) -> Iterable[Path]:
    exts = tuple(e.lower() if e.startswith(".") else "." + e.lower() for e in extensions)
    for p in rglob(root, "*"):
        if p.is_file() and p.suffix.lower() in exts:
            yield p


def _normalize_exts(raw: Sequence[str], default: Sequence[str]) -> list[str]:
    if not raw:
        return list(default)
    return [e.lower() if e.startswith(".") else "." + e.lower() for e in raw]


def _remove_tag_from_file(path: Path, tag: str) -> bool:
    from loguru import logger

    try:
        src = _read_text(path)
    except OSError as e:
        logger.error("Cannot read {}: {}", path, e)
        return False

    try:
        soup = BeautifulSoup(src, "html.parser")
    except Exception as e:  # noqa: BLE001
        logger.error("Parse failed for {}: {}", path, e)
        return False

    found = soup.find_all(tag)
    if not found:
        logger.info("No <{}> found in {}", tag, path)
        return False
    for el in found:
        el.decompose()

    try:
        path.write_text(str(soup), encoding="utf-8")
    except OSError as e:
        logger.error("Cannot write {}: {}", path, e)
        return False

    print(f"Removed <{tag}> from {path}")
    return True


def cmd_tag(args: argparse.Namespace) -> int:
    from loguru import logger

    if not HAS_BS4:
        logger.error("The 'tag' subcommand requires beautifulsoup4 (pip install beautifulsoup4).")
        return 2

    root = Path(args.directory)
    if not root.is_dir():
        logger.error("Not a directory: {}", root)
        return 1

    exts = _normalize_exts(args.extensions, DEFAULT_TAG_EXTS)
    total = 0
    for f in _iter_files(root, exts):
        if _remove_tag_from_file(f, args.tagname):
            total += 1

    print(f"Done. Modified {total} file(s).")
    return 0


_META_RX_CACHE: dict[str, re.Pattern[str]] = {}


def _meta_rx(pattern: str) -> re.Pattern[str]:
    if pattern not in _META_RX_CACHE:
        _META_RX_CACHE[pattern] = re.compile(pattern, re.IGNORECASE)
    return _META_RX_CACHE[pattern]


def _remove_meta_from_file(path: Path, pattern: str) -> Optional[bool]:
    from loguru import logger

    try:
        src = path.read_text(encoding="utf-8", errors="ignore")
    except OSError as e:
        logger.error("Cannot read {}: {}", path, e)
        return None

    rx = _meta_rx(pattern)
    new_src = rx.sub("", src)

    if new_src == src:
        print(f"No meta tags found or removed in: {path}")
        return False

    try:
        path.write_text(new_src, encoding="utf-8")
    except OSError as e:
        logger.error("Cannot write {}: {}", path, e)
        return None

    print(f"Removed meta tags from: {path}")
    return True


def cmd_meta(args: argparse.Namespace) -> int:
    root = Path(args.directory).resolve()
    print(f"Starting to remove meta tags from HTML files in '{root}' and its subdirectories...\n")

    exts = _normalize_exts(args.extensions, DEFAULT_META_EXTS)
    total = 0
    for f in _iter_files(root, exts):
        if _remove_meta_from_file(f, args.pattern):
            total += 1

    print(f"\nFinished processing. Modified {total} file(s).")
    return 0


def _strip_all_tags(source: str, preserve_markers: Sequence[str]) -> tuple[str, list[str]]:
    lines = source.split("\n")
    new_lines: list[str] = []
    removed: list[str] = []
    for line in lines:
        if any(marker in line for marker in preserve_markers):
            new_lines.append(line)
            continue
        cleaned = ALL_TAGS_REGEX.sub("", line)
        new_lines.append(cleaned)
        if cleaned != line:
            removed.append(line)
    return "\n".join(new_lines), removed


def cmd_all(args: argparse.Namespace) -> int:
    from loguru import logger

    path = Path(args.file)
    if not path.is_file():
        logger.error("Not a file: {}", path)
        return 1

    try:
        source = path.read_text(encoding="utf-8")
    except OSError as e:
        logger.error("Cannot read {}: {}", path, e)
        return 1

    markers = list(args.preserve_marker) if args.preserve_marker else list(DEFAULT_PRESERVE_MARKERS)
    new_source, removed = _strip_all_tags(source, markers)

    for line in removed:
        print(f"-{line}")

    if args.write:
        try:
            path.write_text(new_source, encoding="utf-8")
        except OSError as e:
            logger.error("Cannot write {}: {}", path, e)
            return 1
        print(f"\nFile updated: {path}")
    else:
        print("\nFile not updated. Re-run with -w to write changes in place.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="htmlstrip.py",
        description="Unified HTML tag / meta tag remover.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("tag", help="Remove a named tag using BeautifulSoup (remove_tag.py).")
    p.add_argument("tagname", help="Tag to remove (e.g. script, style, iframe)")
    p.add_argument("directory", nargs="?", default=".", help="Root directory (default: .)")
    p.add_argument(
        "--extensions",
        nargs="*",
        default=list(DEFAULT_TAG_EXTS),
        help=f"File extensions to process (default: {' '.join(DEFAULT_TAG_EXTS)})",
    )
    p.set_defaults(func=cmd_tag)

    p = sub.add_parser("meta", help="Remove <meta ...> tags via regex (rmeta.py).")
    p.add_argument("directory", nargs="?", default=".", help="Root directory (default: .)")
    p.add_argument(
        "--pattern",
        default=DEFAULT_META_PATTERN,
        help=f"Regex matching tags to remove (default: {DEFAULT_META_PATTERN})",
    )
    p.add_argument(
        "--extensions",
        nargs="*",
        default=list(DEFAULT_META_EXTS),
        help=f"File extensions to process (default: {' '.join(DEFAULT_META_EXTS)})",
    )
    p.set_defaults(func=cmd_meta)

    p = sub.add_parser("all", help="Strip every <...> tag from one file (strip_tags.py).")
    p.add_argument("file", help="File to process")
    p.add_argument("-w", "--write", action="store_true", help="Write changes in place (default: dry-run)")
    p.add_argument(
        "--preserve-marker",
        action="append",
        default=None,
        help=("Substring; any line containing it is kept verbatim (repeatable; default: '<:' and '>:')"),
    )
    p.set_defaults(func=cmd_all)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    from loguru import logger

    parser = build_parser()
    args = parser.parse_args(argv)
    logger.remove()
    logger.add(sys.stderr, level="INFO", format="{level}: {message}")

    try:
        return args.func(args)
    except KeyboardInterrupt:
        logger.warning("Operation cancelled by user")
        return 130
    except Exception as e:  # noqa: BLE001
        logger.error("Unexpected error: {}", e, exc_info=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
