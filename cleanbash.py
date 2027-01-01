#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a tree-sitter-powered CLI that removes comments from bash scripts in place, collapses runs of blank lines, and only writes back results that still parse as valid bash.

## Goal
For each target script (explicit files, directories, or the current directory), parse with tree-sitter's bash grammar, delete every comment node while keeping the shebang, trim spaces and tabs left behind by inline comments, collapse runs of three or more consecutive blank lines to a single blank line, verify the result parses cleanly, and write it back. Report per-file comment counts and a summary.

## Interface
Constants: after trying tspack.get_language("bash") and falling back to Language(tree_sitter_bash.language()) on ImportError or LookupError, build PARSER = Parser(BASH_LANGUAGE); SHEBANG_PREFIXES is a tuple of byte prefixes: "#!/bin/bash", "#!/bin/sh", "#!/usr/bin/env bash", "#!/usr/bin/env sh", "#!/bin/env bash", "#!/bin/env sh", "#!/usr/bin/env zsh", "#!/bin/zsh"; _BLANK_RUN_RE matches three or more consecutive lines that contain only optional spaces or tabs before their newline.
rglob plus _RGLIB_SKIP_DIRS: standard scandir-based recursive fnmatch walk (symlinks skipped, standard prune set, OSError silent).
Functions:
- is_bash_file(path: Path) -> bool
- find_comment_ranges(source: bytes) -> list[tuple[int, int, bool]]
- strip_comments(source: bytes) -> tuple[bytes, int]
- normalize_blank_lines(source: bytes) -> bytes
- validate_bash_source(source: bytes) -> bool
- process_file(path: Path) -> tuple[str, int, str]
- iter_targets(targets: Iterable[Path]) -> Generator[Path, None, None]
- main() -> int
CLI: positional paths (nargs "*", type Path; default is the current directory).
Note: this module does NOT use from __future__ import annotations.

## Behavior & Invariants
- is_bash_file: suffix .sh or .bash case-insensitively, or the first line starts with any SHEBANG_PREFIXES; unreadable gives False.
- find_comment_ranges: walk the parse tree; for each comment node record (start_byte, end_byte, is_inline); the shebang comment (starting at byte 0 of a source beginning with "#!") is excluded; is_inline is True when anything non-whitespace precedes the comment on its line; results sorted by start.
- strip_comments: cut every recorded range out of the source; for inline comments also pop immediately preceding spaces and tabs; returns (new bytes, number of comments removed).
- normalize_blank_lines: replace blank-line runs of three or more with exactly one blank line (two consecutive newlines).
- validate_bash_source: reparse and return False when any node is an ERROR node or is_missing, else True.
- process_file returns (relpath, count, error): "read error: {e}" on unreadable input; count 0 stops further processing with an empty error; validation failure returns (rel, 0, "validation error: result is not valid bash, skipped") leaving the file untouched; "write error: {e}" on write failure; success returns (rel, count, "").
- iter_targets: resolve each target; files accepted when is_bash_file; directories contribute their sorted rglob walk filtered to bash files; results de-duplicated across targets.
- main: no targets found prints "no bash scripts found" to stderr and returns 1. mp.Pool(8) with one apply_async per file, results collected in submission order: errors print "{rel}: {err}" to stderr; otherwise "{rel}: {count} comment(s) removed"; tally touched files, total comments and errors; print "Done: {touched}/{n} file(s) modified, {total} comment(s) removed, {errors} error(s)."; return 2 when any error occurred else 0. In the entry guard call mp.set_start_method("spawn", force=True) before invoking main.

## Constraints
; NO from __future__ import annotations; stdlib argparse, collections.abc, multiprocessing, os, pathlib, re, sys; third-party tree_sitter (Language, Node, Parser), tspack (get_language) with tree_sitter_bash as fallback.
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
