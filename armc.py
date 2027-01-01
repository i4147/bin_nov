#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a parallel CLI that strips all comments from Python files in place using tree-sitter, validating each rewrite with ast.parse before writing.

## Goal
Remove every Python comment except the shebang line from .py files under the given paths (default: current directory, recursive), rewriting files in place only when the stripped source still parses, then report per-file results and a summary. Termux/Android.

## Interface
- loguru configured at import: stderr sink, INFO level, format "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level:7}</level> | <level>{message}</level>".
- PY_LANGUAGE: tspack.get_language("python") when tspack imports, otherwise Language(tree_sitter_python.language()); the tspack attempt tolerates ImportError and LookupError.
- class ProcessResult(NamedTuple): path: Path, removed_count: int, unremoved_count: int, modified: bool, error: str | None = None.
- is_shebang(byte_content: bytes, node) -> bool: the node starts on row 0 and the content begins with the bytes "#!".
- remove_comments_from_code(source_bytes: bytes) -> tuple[bytes, int]: parse with tree-sitter; walk with a cursor depth-first (first child, next sibling, parent); collect comment nodes except shebangs; delete their byte ranges from a bytearray in descending start order; return (cleaned bytes, count); with no comments return the input unchanged and 0.
- check_remaining_comments(source_bytes: bytes) -> int: the same walk counting non-shebang comments.
- process_single_file(path: Path) -> ProcessResult: reads bytes; zero removals returns an unmodified result; validates the cleaned bytes with ast.parse(cleaned, filename=str(path)) — a SyntaxError yields error "AST validation failed after stripping comments: {e}" and no write; otherwise counts lingering comments, writes the bytes, and returns the modified result; every other exception becomes error=str(exc).
- collect_python_files(inputs: list[str]) -> list[Path]: empty input becomes ["."]; each entry resolved; files kept when the suffix is .py; directories searched with rglob "*.py"; anything else logs the warning "Skipping invalid target or non-Python path: {item}"; returns a deduplicated list (order unspecified).
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive fnmatch over entry names below root, returning Paths for files and directories; skips symlinks; prunes the default _RGLIB_SKIP_DIRS set (VCS, caches, venvs, node_modules, build/dist/target, IDE dirs); unreadable directories yield nothing; slashed patterns delegate to pathlib.Path.rglob.
- main() -> None: argparse description "Recursively strip comments from Python files in-place using Tree-sitter."; positional paths, nargs="*" ("Files or directories to scan (defaults to recursively checking current directory)."). No targets prints "No Python files found to process."; otherwise prints "Dispatched {n} target files to 8 multiprocessing workers...", runs mp.Pool(8) with apply_async per file followed by close and join, then collects results: errors via logger.error("Error processing {path}: {error}"); modified files print "Modified: {path} | Removed comments: {n}"; lingering comments log the warning "Lingering comments detected in {path}: {k} remain."; closes with "--- Execution Summary ---", "Total files scanned:  {n}", "Files modified:        {m}", "Comments stripped:     {c}" (two-space alignment after the labels, as shown).

## Behavior & Invariants
- A file is never rewritten unless the stripped source parses; shebang lines always survive.
- Worker failures never crash the run; they surface as error results in the summary.

## Constraints
 Stdlib plus loguru, tree_sitter (Language, Parser), tree_sitter_python (fallback grammar) and tspack (preferred grammar provider with get_language("python")); multiprocessing imported lazily in main. Entry: main() under the __main__ guard through SystemExit.
"""

from __future__ import annotations
import argparse
import ast
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
from typing import NamedTuple

from loguru import logger
from tree_sitter import Language, Parser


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


logger.remove()
logger.add(
    sys.stderr,
    format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level:7}</level> | <level>{message}</level>",
    level="INFO",
)
try:
    import tspack

    PY_LANGUAGE = tspack.get_language("python")
except (ImportError, LookupError):
    import tree_sitter_python as tspython

    PY_LANGUAGE = Language(tspython.language())


class ProcessResult(NamedTuple):
    path: Path
    removed_count: int
    unremoved_count: int
    modified: bool
    error: str | None = None


def is_shebang(byte_content: bytes, node) -> bool:
    return node.start_point[0] == 0 and byte_content.startswith(b"#!")


def remove_comments_from_code(source_bytes: bytes) -> tuple[bytes, int]:
    parser = Parser(PY_LANGUAGE)
    tree = parser.parse(source_bytes)
    comment_nodes = []
    cursor = tree.walk()

    def visit_node():
        if cursor.node.type == "comment":
            if not is_shebang(source_bytes, cursor.node):
                comment_nodes.append(cursor.node)
            return
        if cursor.goto_first_child():
            while True:
                visit_node()
                if not cursor.goto_next_sibling():
                    break
            cursor.goto_parent()

    visit_node()
    if not comment_nodes:
        return source_bytes, 0
    comment_nodes.sort(key=lambda n: n.start_byte, reverse=True)
    buffer = bytearray(source_bytes)
    for node in comment_nodes:
        del buffer[node.start_byte : node.end_byte]
    return bytes(buffer), len(comment_nodes)


def check_remaining_comments(source_bytes: bytes) -> int:
    parser = Parser(PY_LANGUAGE)
    tree = parser.parse(source_bytes)
    remaining = 0
    cursor = tree.walk()

    def count_comments():
        nonlocal remaining
        if cursor.node.type == "comment":
            if not is_shebang(source_bytes, cursor.node):
                remaining += 1
            return
        if cursor.goto_first_child():
            while True:
                count_comments()
                if not cursor.goto_next_sibling():
                    break
            cursor.goto_parent()

    count_comments()
    return remaining


def process_single_file(path: Path) -> ProcessResult:
    try:
        source_bytes = path.read_bytes()
        cleaned_bytes, removed_count = remove_comments_from_code(source_bytes)
        if removed_count == 0:
            return ProcessResult(path, 0, 0, False)
        try:
            ast.parse(cleaned_bytes, filename=str(path))
        except SyntaxError as e:
            return ProcessResult(path, 0, 0, False, error=f"AST validation failed after stripping comments: {e}")
        unremoved_count = check_remaining_comments(cleaned_bytes)
        path.write_bytes(cleaned_bytes)
        return ProcessResult(path, removed_count, unremoved_count, True)
    except Exception as exc:
        return ProcessResult(path, 0, 0, False, error=str(exc))


def collect_python_files(inputs: list[str]) -> list[Path]:
    files: set[Path] = set()
    if not inputs:
        inputs = ["."]
    for item in inputs:
        p = Path(item).resolve()
        if p.is_file() and p.suffix == ".py":
            files.add(p)
        elif p.is_dir():
            files.update(f for f in rglob(p, "*.py") if f.is_file())
        else:
            logger.warning(f"Skipping invalid target or non-Python path: {item}")
    return list(files)


def main() -> None:
    import multiprocessing as mp

    parser = argparse.ArgumentParser(
        description="Recursively strip comments from Python files in-place using Tree-sitter."
    )
    parser.add_argument(
        "paths", nargs="*", help="Files or directories to scan (defaults to recursively checking current directory)."
    )
    args = parser.parse_args()
    targets = collect_python_files(args.paths)
    if not targets:
        print("No Python files found to process.")
        return
    print(f"Dispatched {len(targets)} target files to 8 multiprocessing workers...")
    async_results = []
    with mp.Pool(processes=8) as pool:
        for path in targets:
            res = pool.apply_async(process_single_file, args=(path,))
            async_results.append(res)
        pool.close()
        pool.join()
    total_removed = 0
    total_modified = 0
    for async_res in async_results:
        res: ProcessResult = async_res.get()
        if res.error:
            logger.error(f"Error processing {res.path}: {res.error}")
            continue
        if res.modified:
            total_modified += 1
            total_removed += res.removed_count
            print(f"Modified: {res.path} | Removed comments: {res.removed_count}")
            if res.unremoved_count > 0:
                logger.warning(f"Lingering comments detected in {res.path}: {res.unremoved_count} remain.")
    print("--- Execution Summary ---")
    print(f"Total files scanned:  {len(targets)}")
    print(f"Files modified:        {total_modified}")
    print(f"Comments stripped:     {total_removed}")


if __name__ == "__main__":
    raise SystemExit(main())
