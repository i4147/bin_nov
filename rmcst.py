#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement strip_inline_comments, a libcst-based CLI that removes trailing inline comments from Python files in place across 8 worker processes, validating the result still parses before writing.

## Goal
Remove comments that share a physical line with code (libcst TrailingWhitespace comments) while keeping standalone comment lines, shebangs and block comments. Files are rewritten in place only when at least one inline comment was removed and the transformed source still parses as valid Python. Paths stream through a pool so memory stays flat; per-file results and a summary are printed; the exit code reflects errors.

## Interface
CLI: prog "strip_inline_comments"; positional paths (nargs "*", type Path, metavar PATH); default root is the current directory.
Constants: NUM_WORKERS = 8; CHUNKSIZE = 4; SKIP_DIRS = frozenset of .git, .hg, .svn, .tox, .nox, .venv, venv, env, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, node_modules, build, dist, .eggs.
Functions:
- _atomic_write(path: Path, data: bytes) -> None
- process_file(path: Path) -> tuple[Path, int, str | None]
- iter_python_files(roots: Iterable[Path]) -> Iterator[Path]
- build_parser() -> argparse.ArgumentParser
- main(argv: list[str] | None = None) -> int
Class InlineCommentRemover(cst.CSTTransformer): attribute comments_removed (int); leave_TrailingWhitespace(original_node, updated_node) -> cst.TrailingWhitespace.

## Behavior & Invariants
- Transformer: when a TrailingWhitespace node carries a comment, increment comments_removed and return the node with empty whitespace and no comment; otherwise return it unchanged.
- process_file returns (path, 0, error) with these message prefixes: "read error: ", "encoding error: " (detect via tokenize.detect_encoding, then decode), "libcst parse error: " (cst.ParserSyntaxError), "parse error: {Type}: {exc}" (any other parse failure), "transform error: {Type}: {exc}", "post-transform validation failed: {exc}" (ast.parse of the result fails), "write error: " (OSError or UnicodeEncodeError while writing). When comments_removed is 0 return (path, 0, None) without writing; on success write the transformed source re-encoded with the detected encoding via _atomic_write and return (path, count, None).
- _atomic_write: stat the original for its permission mode (stat failure means None); create a temp file via tempfile.mkstemp in the target's parent named with prefix ".{name}." and suffix ".tmp", write the bytes, chmod to the saved mode when known, then os.replace over the target; on any failure unlink the temp file and re-raise.
- iter_python_files: de-duplicate by resolved path; file roots yield only when the suffix is .py; directory roots are walked recursively pruning SKIP_DIRS names from the pending directory list, warning on traversal errors to stderr ("warning: {exc}"); nonexistent roots print "warning: skipping non-existent path: {root}" to stderr; per-root OSError prints "warning: cannot access {root}: {exc}".
- main: mp.Pool(NUM_WORKERS) with pool.imap_unordered(process_file, iter_python_files(roots), chunksize=CHUNKSIZE). Per result: errors print "ERROR  {path}: {error}" to stderr and are counted; removals print "{path}: removed {n} inline comment(s)". No files at all prints "No Python files found." to stderr and returns 1. Summary line "Processed {n} file(s): {changed} changed, {total} inline comment(s) removed, {errors} error(s)." goes to stdout, or to stderr when errors occurred. Return 2 if any error else 0.

## Constraints
Shebang; from __future__ import annotations; stdlib argparse, ast, io, os, pathlib, sys, tempfile, tokenize, typing; third-party libcst (parse_module, CSTTransformer, SimpleWhitespace); multiprocessing imported inside main.
"""

from __future__ import annotations
import argparse
import ast
import io
import os
from pathlib import Path
import sys
import tempfile
import tokenize
from typing import Iterable, Iterator

import libcst as cst


NUM_WORKERS = 8
CHUNKSIZE = 4

SKIP_DIRS: frozenset[str] = frozenset({
    ".git",
    ".hg",
    ".svn",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "node_modules",
    "build",
    "dist",
    ".eggs",
})


class InlineCommentRemover(cst.CSTTransformer):
    def __init__(self) -> None:
        super().__init__()
        self.comments_removed: int = 0

    def leave_TrailingWhitespace(
        self, original_node: cst.TrailingWhitespace, updated_node: cst.TrailingWhitespace
    ) -> cst.TrailingWhitespace:
        if updated_node.comment is None:
            return updated_node

        self.comments_removed += 1

        return updated_node.with_changes(whitespace=cst.SimpleWhitespace(""), comment=None)


def _atomic_write(path: Path, data: bytes) -> None:
    try:
        mode: int | None = path.stat().st_mode
    except OSError:
        mode = None

    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        if mode is not None:
            try:
                os.chmod(tmp_path, mode)
            except OSError:
                pass
        os.replace(tmp_path, path)
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def process_file(path: Path) -> tuple[Path, int, str | None]:

    try:
        source_bytes = path.read_bytes()
    except OSError as exc:
        return path, 0, f"read error: {exc}"

    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(source_bytes).readline)
        source = source_bytes.decode(encoding)
    except (SyntaxError, UnicodeDecodeError) as exc:
        return path, 0, f"encoding error: {exc}"

    try:
        module = cst.parse_module(source)
    except cst.ParserSyntaxError as exc:
        return path, 0, f"libcst parse error: {exc}"
    except Exception as exc:
        return path, 0, f"parse error: {type(exc).__name__}: {exc}"

    transformer = InlineCommentRemover()
    try:
        new_module = module.visit(transformer)
    except Exception as exc:  # defensive
        return path, 0, f"transform error: {type(exc).__name__}: {exc}"

    if transformer.comments_removed == 0:
        return path, 0, None

    new_source = new_module.code
    try:
        ast.parse(new_source, filename=str(path))
    except SyntaxError as exc:
        return path, 0, f"post-transform validation failed: {exc}"

    try:
        _atomic_write(path, new_source.encode(encoding))
    except (OSError, UnicodeEncodeError) as exc:
        return path, 0, f"write error: {exc}"

    return path, transformer.comments_removed, None


def iter_python_files(roots: Iterable[Path]) -> Iterator[Path]:
    seen: set[Path] = set()

    def _on_error(exc: OSError) -> None:
        print(f"warning: {exc}", file=sys.stderr)

    for root in roots:
        try:
            if root.is_file():
                if root.suffix == ".py":
                    key = root.resolve()
                    if key not in seen:
                        seen.add(key)
                        yield root
            elif root.is_dir():
                for dirpath, dirnames, filenames in root.walk(on_error=_on_error):
                    dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
                    for name in filenames:
                        if not name.endswith(".py"):
                            continue
                        candidate = dirpath / name
                        try:
                            key = candidate.resolve()
                        except OSError:
                            continue
                        if key in seen:
                            continue
                        seen.add(key)
                        yield candidate
            else:
                print(f"warning: skipping non-existent path: {root}", file=sys.stderr)
        except OSError as exc:
            print(f"warning: cannot access {root}: {exc}", file=sys.stderr)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="strip_inline_comments",
        description=(
            "Remove inline (trailing) comments from Python files using libcst. "
            "Files are modified in place. Standalone comments are preserved."
        ),
    )
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        metavar="PATH",
        help=("Files or directories to process. Defaults to the current directory, walked recursively."),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    import multiprocessing as mp

    args = build_parser().parse_args(argv)
    roots: list[Path] = args.paths or [Path.cwd()]

    total_files = 0
    changed_files = 0
    total_removed = 0
    error_count = 0

    with mp.Pool(processes=NUM_WORKERS) as pool:
        results = pool.imap_unordered(process_file, iter_python_files(roots), chunksize=CHUNKSIZE)
        for path, removed, error in results:
            total_files += 1
            if error is not None:
                error_count += 1
                print(f"ERROR  {path}: {error}", file=sys.stderr)
            elif removed > 0:
                changed_files += 1
                total_removed += removed
                print(f"{path}: removed {removed} inline comment(s)")

    if total_files == 0:
        print("No Python files found.", file=sys.stderr)
        return 1

    summary = (
        f"\nProcessed {total_files} file(s): "
        f"{changed_files} changed, "
        f"{total_removed} inline comment(s) removed, "
        f"{error_count} error(s)."
    )
    print(summary, file=sys.stderr if error_count else sys.stdout)

    return 2 if error_count else 0


if __name__ == "__main__":
    raise SystemExit(main())
