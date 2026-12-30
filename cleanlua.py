#!/data/data/com.termux/files/usr/bin/env python
"""
A parallelized CLI tool using tree-sitter to strip regular comments
from Lua files in-place while preserving LDoc/LuaLS annotations
(starting with '---').
It accepts paths or directories, processes files concurrently with
multiprocessing.Pool.imap, logs output using loguru, skips logging
un-modified files, and reports summary stats upon completion.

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
