#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a parallel Lua comment stripper that preserves LDoc annotations, powered by tree-sitter.

## Goal
Remove regular Lua comments (line comments and block comments) from .lua files in place while keeping annotation comments that start with three dashes (LDoc/LuaLS). Accepts files or directories, processes concurrently with a fixed pool of 8, logs with loguru, skips logging for unmodified files, and reports summary stats.

## Interface
Constants: _RGLIB_SKIP_DIRS (shared prune set); LUA_EXTS = {".lua"}; LUA_LANGUAGE resolved once at import: try tspack.get_language("lua"), falling back to Language(tree_sitter_lua.language()) on ImportError or LookupError; _PARSER module-level cache starting None.

- rglob(root, pattern="*", skip_dirs=None): shared contract; recursive fnmatchcase name match via os.scandir, symlinks never followed or yielded, skip_dirs pruning (VCS, caches, virtualenvs, node_modules, build dirs), OSError swallowed, slash patterns delegate to Path.rglob.
- get_parser() -> Parser: lazy singleton Parser(LUA_LANGUAGE).
- collect_comment_ranges(root: Node, content: bytes) -> list[tuple[int, int]]: iterative depth-first traversal with an explicit stack (children pushed reversed so in-order); for each node of type "comment" whose byte text does not start with the three-dash prefix, record (start_byte, end_byte); never descend into comment nodes.
- strip_comments(content: bytes) -> tuple[bytes, int]: parse, collect ranges; none gives (content, 0); otherwise splice out the ranges sorted by start, keeping the bytes between them, and return (new_bytes, count).
- process_file_worker(args: tuple[Path, Path]) -> tuple[str, int, str]: input (path, base); read bytes, strip, write back only when the bytes changed; display path is relative to base when possible (full path otherwise); returns (display_path, count, ""). Any failure returns (str(path), 0, str(exc)).
- iter_lua_files(paths: list[Path]) -> Iterator[Path]: direct files must have a .lua suffix case-insensitively; directories contribute sorted rglob "*.lua" results; duplicates are removed by resolved path, first occurrence kept.
- main() -> int: argparse, description "Remove comments from Lua files in place, preserving '---' annotations (tree-sitter powered)."; positional paths nargs="*" type=Path, help "Files or directories. Defaults to current directory recursively."

## Behavior & Invariants
- No paths: process the current directory recursively. No files found: logger.error "No Lua files to process." and return 1.
- mp.Pool(processes=8) with imap over (path, base) tasks, base = cwd. Changed files print "{rel}: {count} comment(s) removed"; errors print via logger.error "{rel}: ERROR: {err}".
- Final summary line "Summary: {changed}/{total} file(s) changed, {total_comments} comment(s) removed, {errors} error(s)."
- Return 1 when any file errored, else 0.

## Constraints
 (no future import). Stdlib: argparse, collections.abc, fnmatch, os, pathlib, with multiprocessing and loguru imported lazily inside main. Third-party as used: tree_sitter (Language, Node, Parser; Parser takes the Language object), tree_sitter_lua (language() pointer), tspack (get_language(name) preferred language source), loguru (logger.error). Files are read and rewritten as bytes.
"""

import argparse
from collections.abc import Iterator
from fnmatch import fnmatchcase
import os
from pathlib import Path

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

    LUA_LANGUAGE: Language = tspack.get_language("lua")
except (ImportError, LookupError):
    import tree_sitter_lua

    LUA_LANGUAGE: Language = Language(tree_sitter_lua.language())
LUA_EXTS: set[str] = {".lua"}
_PARSER: Parser | None = None


def get_parser() -> Parser:
    global _PARSER
    if _PARSER is None:
        _PARSER = Parser(LUA_LANGUAGE)
    return _PARSER


def collect_comment_ranges(root: Node, content: bytes) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    stack: list[Node] = [root]
    while stack:
        node: Node = stack.pop()
        if node.type == "comment":
            text: bytes = content[node.start_byte : node.end_byte]

            if not text.startswith(b"---"):
                ranges.append((node.start_byte, node.end_byte))
            continue
        for child in reversed(node.children):
            stack.append(child)
    return ranges


def strip_comments(content: bytes) -> tuple[bytes, int]:
    parser: Parser = get_parser()
    tree = parser.parse(content)
    ranges: list[tuple[int, int]] = collect_comment_ranges(tree.root_node, content)
    if not ranges:
        return content, 0
    ranges.sort(key=lambda r: r[0])
    out: bytearray = bytearray()
    last: int = 0
    for start, end in ranges:
        out.extend(content[last:start])
        last = end
    out.extend(content[last:])
    return bytes(out), len(ranges)


def process_file_worker(args: tuple[Path, Path]) -> tuple[str, int, str]:
    path, base = args
    try:
        content: bytes = path.read_bytes()
        new_content, count = strip_comments(content)
        if new_content != content:
            path.write_bytes(new_content)
        try:
            rel: str = str(path.relative_to(base))
        except ValueError:
            rel = str(path)
        return rel, count, ""
    except Exception as exc:
        return str(path), 0, str(exc)


def iter_lua_files(paths: list[Path]) -> Iterator[Path]:
    seen: set[Path] = set()
    for p in paths:
        if p.is_file() and p.suffix.lower() in LUA_EXTS:
            rp: Path = p.resolve()
            if rp not in seen:
                seen.add(rp)
                yield p
        elif p.is_dir():
            for f in sorted(rglob(p, "*.lua")):
                rp = f.resolve()
                if rp not in seen:
                    seen.add(rp)
                    yield f


def main() -> int:
    import multiprocessing as mp
    from loguru import logger

    ap = argparse.ArgumentParser(
        description="Remove comments from Lua files in place, preserving '---' annotations (tree-sitter powered)."
    )
    ap.add_argument(
        "paths", nargs="*", type=Path, help="Files or directories. Defaults to current directory recursively."
    )
    args: argparse.Namespace = ap.parse_args()
    inputs: list[Path] = list(args.paths) if args.paths else [Path(".")]
    files: list[Path] = list(iter_lua_files(inputs))
    if not files:
        logger.error("No Lua files to process.")
        return 1

    base: Path = Path.cwd()
    total_comments: int = 0
    files_changed: int = 0
    errors: int = 0

    tasks: list[tuple[Path, Path]] = [(p, base) for p in files]
    with mp.Pool(processes=8) as pool:
        for rel, count, err in pool.imap(process_file_worker, tasks):
            if err:
                errors += 1
                logger.error(f"{rel}: ERROR: {err}")
                continue
            total_comments += count
            if count > 0:
                files_changed += 1
                print(f"{rel}: {count} comment(s) removed")

    print(
        f"Summary: {files_changed}/{len(files)} file(s) changed, "
        f"{total_comments} comment(s) removed, {errors} error(s)."
    )
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
