#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a tree-sitter based comment stripper for JavaScript, TypeScript, JSX and TSX files that removes comment nodes in parallel and validates the cleaned output by re-parsing.

## Goal
Given files or directories (default: current directory), parse each target file with the matching tree-sitter grammar, delete every comment node while preserving line structure, re-parse to prove the result is still valid, and only then rewrite the file. Failures are collected and logged via loguru; the process exits 1 when any file failed.

## Interface
- Constants: _RGLIB_SKIP_DIRS, a set of heavy directories (VCS dirs, __pycache__, caches, venvs, node_modules, dist, build, target, IDE dirs, __pypackages__, .gradle); MAX_WORKERS = 8; SUPPORTED_EXTENSIONS = (.js, .ts, .jsx, .tsx).
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks (files or directories); prunes skip_dirs (default _RGLIB_SKIP_DIRS); a pattern containing a slash delegates to Path.rglob; unreadable directories are skipped; entries matching the pattern are returned regardless of type.
- _resolve_language(tspack_name: str, module_name: str, factory_name: str = "language") -> Language: try tspack.get_language(tspack_name), treating ImportError and LookupError as absence; otherwise import module_name and wrap the factory call in tree_sitter.Language. Module-level grammars: JavaScript via tspack javascript or tree_sitter_javascript; TypeScript via tspack typescript or tree_sitter_typescript.language_typescript; TSX via tspack tsx or tree_sitter_typescript.language_tsx. _LANGUAGE_BY_EXTENSION maps .js and .jsx to the JS grammar, .ts to TS, .tsx to TSX.
- _collect_comment_ranges(node, out): depth-first gather of (start_byte, end_byte) of every node of type comment.
- _has_error(node) -> bool: node.is_error or node.is_missing anywhere in the subtree.
- _remove_ranges(source: bytes, ranges) -> bytes: ranges sorted; each removed span is replaced by exactly the newline bytes (0x0A) it contained, so line numbering is preserved.
- process_file(file_path: Path) -> str | None: None on success, otherwise a diagnostic string.
- _gather_files(paths: list[Path]) -> list[Path]: direct files kept when their suffix is supported; directories scanned once per supported extension via rglob with patterns of the form *{ext}.
- main() -> None; entry raises SystemExit(main()).

## Behavior & Invariants
- Parser construction uses the new API: Parser(language). A parse with error or missing nodes aborts with "Error: original file {path} contains syntax errors"; an unsupported suffix returns "Unsupported extension: {path}".
- Files with no comment ranges are left untouched (None). After removal the cleaned bytes are re-parsed; any error aborts with "Error: cleaned result for {path} contains syntax errors" and no write happens. Success writes the bytes back.
- Any exception while handling a file returns "Error processing {path}: {e}".
- main collects paths from argv (default the current directory); with no files it logs an info line and returns; a multiprocessing Pool of MAX_WORKERS maps process_file with imap_unordered; failures are logged with logger.error and the process exits 1; success logs "Processed {N} file(s)" via logger.info.

## Constraints
Shebang line: #!/data/data/com.termux/files/usr/bin/env python. No from __future__ import (the source predates it). Stdlib: fnmatch, importlib, os, pathlib, sys, typing (Final); multiprocessing.pool and loguru imported inside main. Third-party: tree_sitter (Language, Parser, Node and Tree types), tspack (a grammar bundler exposing get_language(name)), loguru.
"""

from fnmatch import fnmatchcase
import importlib
import os
from pathlib import Path
import sys
from typing import Final

import tree_sitter
from tree_sitter import Language, Parser
import tspack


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


MAX_WORKERS: Final[int] = 8
SUPPORTED_EXTENSIONS: Final[tuple[str, ...]] = (".js", ".ts", ".jsx", ".tsx")


def _tspack_language(name: str) -> Language | None:
    try:
        return tspack.get_language(name)
    except (ImportError, LookupError):
        return None


def _binding_language(module_name: str, factory_name: str = "language") -> Language:
    module = importlib.import_module(module_name)
    return Language(getattr(module, factory_name)())


def _resolve_language(tspack_name: str, module_name: str, factory_name: str = "language") -> Language:
    lang = _tspack_language(tspack_name)
    return lang if lang is not None else _binding_language(module_name, factory_name)


_JS_LANGUAGE: Final[Language] = _resolve_language("javascript", "tree_sitter_javascript")
_TS_LANGUAGE: Final[Language] = _resolve_language("typescript", "tree_sitter_typescript", "language_typescript")
_TSX_LANGUAGE: Final[Language] = _resolve_language("tsx", "tree_sitter_typescript", "language_tsx")

_LANGUAGE_BY_EXTENSION: Final[dict[str, Language]] = {
    ".js": _JS_LANGUAGE,
    ".jsx": _JS_LANGUAGE,
    ".ts": _TS_LANGUAGE,
    ".tsx": _TSX_LANGUAGE,
}


def _collect_comment_ranges(node: tree_sitter.Node, out: list[tuple[int, int]]) -> None:
    if node.type == "comment":
        out.append((node.start_byte, node.end_byte))
        return
    for child in node.children:
        _collect_comment_ranges(child, out)


def _has_error(node: tree_sitter.Node) -> bool:
    if node.is_error or node.is_missing:
        return True
    return any(_has_error(child) for child in node.children)


def _remove_ranges(source: bytes, ranges: list[tuple[int, int]]) -> bytes:
    ranges.sort()
    parts: list[bytes] = []
    prev: int = 0
    for start, end in ranges:
        parts.append(source[prev:start])
        newline_count: int = source[start:end].count(b"\n")
        parts.append(b"\n" * newline_count)
        prev = end
    parts.append(source[prev:])
    return b"".join(parts)


def process_file(file_path: Path) -> str | None:
    try:
        language: Language | None = _LANGUAGE_BY_EXTENSION.get(file_path.suffix)
        if language is None:
            return f"Unsupported extension: {file_path}"

        source: bytes = file_path.read_bytes()
        parser: Parser = Parser(language)

        original_tree: tree_sitter.Tree = parser.parse(source)
        if _has_error(original_tree.root_node):
            return f"Error: original file {file_path} contains syntax errors"

        ranges: list[tuple[int, int]] = []
        _collect_comment_ranges(original_tree.root_node, ranges)
        if not ranges:
            return None

        cleaned: bytes = _remove_ranges(source, ranges)

        cleaned_tree: tree_sitter.Tree = parser.parse(cleaned)
        if _has_error(cleaned_tree.root_node):
            return f"Error: cleaned result for {file_path} contains syntax errors"

        file_path.write_bytes(cleaned)
        return None
    except Exception as e:
        return f"Error processing {file_path}: {e}"


def _gather_files(paths: list[Path]) -> list[Path]:
    files: list[Path] = []
    for path in paths:
        if path.is_file():
            if path.suffix in SUPPORTED_EXTENSIONS:
                files.append(path)
        elif path.is_dir():
            for ext in SUPPORTED_EXTENSIONS:
                files.extend(rglob(path, f"*{ext}"))
    return files


def main() -> None:
    from multiprocessing.pool import Pool
    from loguru import logger

    if len(sys.argv) > 1:
        paths: list[Path] = [Path(arg) for arg in sys.argv[1:]]
    else:
        paths = [Path.cwd()]

    files_to_process: list[Path] = _gather_files(paths)

    if not files_to_process:
        logger.info("No files to process")
        return

    with Pool(processes=MAX_WORKERS) as pool:
        results: list[str | None] = list(pool.imap_unordered(process_file, files_to_process))

    errors: list[str] = [r for r in results if r is not None]
    if errors:
        for error in errors:
            logger.error(error)
        sys.exit(1)

    logger.info("Processed {} file(s)", len(files_to_process))


if __name__ == "__main__":
    raise SystemExit(main())
