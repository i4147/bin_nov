#!/data/data/com.termux/files/usr/bin/env python
"""
Remove comments from bash/shell scripts in place, using tree-sitter
for accurate parsing (so '#' inside strings, parameter expansions,
etc. is never mistaken for a comment).

After stripping comments, runs of 2+ consecutive blank lines are
collapsed to a single blank line, and the resulting source is
re-parsed and checked for syntax errors before it is written back to
disk.
Files that would become invalid are left untouched and reported as
errors.

"""

import argparse
from collections.abc import Generator, Iterable
from fnmatch import fnmatchcase
import multiprocessing as mp
import os
from pathlib import Path
import re
import sys

from tree_sitter import Language, Node, Parser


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
    import tspack

    BASH_LANGUAGE: Language = tspack.get_language("bash")
except (ImportError, LookupError):
    import tree_sitter_bash

    BASH_LANGUAGE: Language = Language(tree_sitter_bash.language())
PARSER: Parser = Parser(BASH_LANGUAGE)

SHEBANG_PREFIXES: tuple[bytes, ...] = (
    b"#!/bin/bash",
    b"#!/bin/sh",
    b"#!/usr/bin/env bash",
    b"#!/usr/bin/env sh",
    b"#!/bin/env bash",
    b"#!/bin/env sh",
    b"#!/usr/bin/env zsh",
    b"#!/bin/zsh",
)

_BLANK_RUN_RE = re.compile(rb"(?:[ \t]*\n){3,}")


def is_bash_file(path: Path) -> bool:
    if path.suffix.lower() in (".sh", ".bash"):
        return True
    try:
        with path.open("rb") as fh:
            first_line = fh.readline()
    except OSError:
        return False
    return any(first_line.startswith(p) for p in SHEBANG_PREFIXES)


def find_comment_ranges(source: bytes) -> list[tuple[int, int, bool]]:
    tree = PARSER.parse(source)
    out: list[tuple[int, int, bool]] = []

    def walk(node: Node) -> None:
        if node.type == "comment":
            start, end = node.start_byte, node.end_byte
            if not (start == 0 and source.startswith(b"#!")):
                line_start = source.rfind(b"\n", 0, start) + 1
                prefix = source[line_start:start]
                is_inline = bool(prefix.strip())
                out.append((start, end, is_inline))
        for child in node.children:
            walk(child)

    walk(tree.root_node)
    out.sort(key=lambda r: r[0])
    return out


def strip_comments(source: bytes) -> tuple[bytes, int]:
    ranges = find_comment_ranges(source)
    if not ranges:
        return source, 0
    out = bytearray()
    last = 0
    for start, end, is_inline in ranges:
        out.extend(source[last:start])
        if is_inline:
            while out and out[-1:] in (b" ", b"\t"):
                out.pop()
        last = end
    out.extend(source[last:])
    return bytes(out), len(ranges)


def normalize_blank_lines(source: bytes) -> bytes:
    return _BLANK_RUN_RE.sub(b"\n\n", source)


def validate_bash_source(source: bytes) -> bool:
    tree = PARSER.parse(source)

    def has_error(node: Node) -> bool:
        if node.type == "ERROR" or node.is_missing:
            return True
        return any(has_error(child) for child in node.children)

    return not has_error(tree.root_node)


def process_file(path: Path) -> tuple[str, int, str]:
    rel = os.path.relpath(path)
    try:
        source = path.read_bytes()
    except OSError as e:
        return rel, 0, f"read error: {e}"

    stripped, count = strip_comments(source)
    if count == 0:
        return rel, 0, ""

    normalized = normalize_blank_lines(stripped)

    if not validate_bash_source(normalized):
        return rel, 0, "validation error: result is not valid bash, skipped"

    try:
        path.write_bytes(normalized)
    except OSError as e:
        return rel, 0, f"write error: {e}"
    return rel, count, ""


def iter_targets(targets: Iterable[Path]) -> Generator[Path, None, None]:
    seen: set[Path] = set()
    for target in targets:
        try:
            target = target.resolve()
        except OSError:
            continue
        if target.is_file():
            if is_bash_file(target) and target not in seen:
                seen.add(target)
                yield target
        elif target.is_dir():
            for p in sorted(rglob(target, "*")):
                if p.is_file() and is_bash_file(p) and p not in seen:
                    seen.add(p)
                    yield p


def main() -> int:
    ap = argparse.ArgumentParser(description="Remove comments from bash scripts in place (tree-sitter powered).")
    ap.add_argument(
        "paths", nargs="*", type=Path, help="Files or directories to process. Defaults to the current directory."
    )
    args = ap.parse_args()
    targets: list[Path] = args.paths or [Path.cwd()]
    files = list(iter_targets(targets))
    if not files:
        print("no bash scripts found", file=sys.stderr)
        return 1

    total_removed = 0
    files_touched = 0
    errors = 0
    with mp.Pool(processes=8) as pool:
        results = [pool.apply_async(process_file, (f,)) for f in files]
        for res in results:
            rel, count, err = res.get()
            if err:
                errors += 1
                print(f"{rel}: {err}", file=sys.stderr)
            else:
                if count:
                    files_touched += 1
                total_removed += count
                print(f"{rel}: {count} comment(s) removed")

    print(
        f"\nDone: {files_touched}/{len(files)} file(s) modified, {total_removed} comment(s) removed, {errors} error(s)."
    )
    return 0 if errors == 0 else 2


if __name__ == "__main__":
    mp.set_start_method("spawn", force=True)
    raise SystemExit(main())
