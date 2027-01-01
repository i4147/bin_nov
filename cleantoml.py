#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a parallel TOML comment stripper that rewrites files in place using tree-sitter parsing.

## Goal
Remove TOML comments from .toml files in place (tree-sitter parsed, so string values are never touched), also trimming the whitespace immediately preceding each comment; print a per-file table with timing and size deltas. Fixed pool of 8 workers. No argparse: command-line arguments are raw paths.

## Interface
Constants: _RGLIB_SKIP_DIRS (shared prune set); _WORKERS: Final[int] = 8; _NAME_WIDTH: Final[int] = 50; _parser module-level cache starting None.

- rglob(root, pattern="*", skip_dirs=None): shared contract; recursive fnmatchcase name match via os.scandir, symlinks never followed or yielded, skip_dirs pruning (VCS, caches, virtualenvs, node_modules, build dirs), OSError swallowed, slash patterns delegate to Path.rglob.
- _get_parser() -> Any: lazy singleton; try Parser(tspack.get_language("toml")), falling back to Parser(Language(tree_sitter_toml.language())) on ImportError or LookupError; tree_sitter and tree_sitter_toml are imported lazily inside.
- remove_toml_comments(content: str) -> str: encode utf-8 and parse; collect the byte ranges of every node of type "comment" via an iterative depth-first traversal with an explicit stack; no ranges returns the original content unchanged. Otherwise delete the ranges from a bytearray in descending start order, extending each deletion backwards over immediately preceding space and tab bytes (0x20 and 0x09); decode utf-8 and return.
- process_file(path: Path) -> tuple[str, float, int, int]: read utf-8, measure the before size as the utf-8 byte length, clean, write back, and return (str(path), elapsed milliseconds, before, after). Any exception prints "Error processing {path}: {e}" to stderr and returns (str(path), elapsed milliseconds, 0, 0).
- collect_toml_files(paths: list[Path]) -> list[Path]: existing files with lowercased suffix .toml pass through; directories contribute rglob "*.toml" results; other paths are silently ignored.
- main() -> int: sys.argv[1:] become Paths, otherwise the current directory.

## Behavior & Invariants
- No files found: print "No .toml files found to process." and exit 0. Otherwise print "Found {n} TOML file(s) to process...", a separator, and the header row Filename(50), Time (ms)(10), Before(12), After(12), Ratio(8).
- mp.Pool(_WORKERS) with imap_unordered; each row prints as it completes: the name truncated to the width with a leading "..." plus the final 47 characters when longer than 48, elapsed time right-aligned to 2 decimals, sizes via dh.fsz, and ratio as after over before in percent with 1 decimal (0.0 when before is 0).
- Footer: a separator, "Total: {n} file(s) processed in {total_ms} ms" (2 decimals), "Size reduction: {fsz(before)} -> {fsz(after)} ({pct}% of original)" (1 decimal). Exit 0.

## Constraints
; from __future__ import annotations. Stdlib: fnmatch, os, pathlib, sys, time, typing, with multiprocessing imported lazily in main. Third-party as used: tree_sitter (Language, Parser), tree_sitter_toml (language()), tspack (get_language("toml") as the preferred language source), dh.fsz (human-readable size string).
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
import time
from typing import Any, Final, Optional

from dh import fsz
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


_parser: Optional[Any] = None

_WORKERS: Final[int] = 8

_NAME_WIDTH: Final[int] = 50


def _get_parser() -> Any:
    from tree_sitter import Language, Parser
    import tree_sitter_toml as tstoml

    global _parser
    if _parser is None:
        try:
            _parser = Parser(tspack.get_language("toml"))
        except (ImportError, LookupError):
            _parser = Parser(Language(tstoml.language()))
    return _parser


def remove_toml_comments(content: str) -> str:
    parser: Any = _get_parser()
    source: bytes = content.encode("utf-8")
    tree: Any = parser.parse(source)

    ranges: list[tuple[int, int]] = []
    stack: list[Any] = [tree.root_node]
    while stack:
        node: Any = stack.pop()
        if node.type == "comment":
            ranges.append((node.start_byte, node.end_byte))
        else:
            stack.extend(node.children)

    if not ranges:
        return content

    result: bytearray = bytearray(source)

    for start, end in sorted(ranges, reverse=True):
        s: int = start

        while s > 0 and result[s - 1] in (0x20, 0x09):
            s -= 1
        del result[s:end]

    return result.decode("utf-8")


def process_file(path: Path) -> tuple[str, float, int, int]:
    start_time: float = time.perf_counter()
    try:
        with open(path, encoding="utf-8") as f:
            content: str = f.read()
        before_size: int = len(content.encode("utf-8"))
        cleaned_content: str = remove_toml_comments(content)
        with open(path, "w", encoding="utf-8") as f:
            f.write(cleaned_content)
        after_size: int = len(cleaned_content.encode("utf-8"))
        time_taken: float = (time.perf_counter() - start_time) * 1000.0
        return (str(path), time_taken, before_size, after_size)
    except Exception as e:
        print(f"Error processing {path}: {e}", file=sys.stderr)
        time_taken = (time.perf_counter() - start_time) * 1000.0
        return (str(path), time_taken, 0, 0)


def collect_toml_files(paths: list[Path]) -> list[Path]:
    toml_files: list[Path] = []
    for path in paths:
        if path.is_file():
            if path.suffix.lower() == ".toml":
                toml_files.append(path)
        elif path.is_dir():
            toml_files.extend(rglob(path, "*.toml"))
    return toml_files


def main() -> int:
    from multiprocessing import Pool

    paths: list[Path]
    if len(sys.argv) > 1:
        paths = [Path(arg) for arg in sys.argv[1:]]
    else:
        paths = [Path.cwd()]

    toml_files: list[Path] = collect_toml_files(paths)
    if not toml_files:
        print("No .toml files found to process.")
        return 0

    print(f"Found {len(toml_files)} TOML file(s) to process...")
    print("-" * 40)
    print(f"{'Filename':<50} {'Time (ms)':<10} {'Before':<12} {'After':<12} {'Ratio':<8}")
    print("-" * 40)

    results: list[tuple[str, float, int, int]] = []
    with Pool(processes=_WORKERS) as pool:
        for result in pool.imap_unordered(process_file, toml_files):
            results.append(result)
            filename, time_taken, before_size, after_size = result
            ratio: float = after_size / before_size * 100.0 if before_size > 0 else 0.0
            display_name: str = filename if len(filename) <= _NAME_WIDTH - 2 else "..." + filename[-(_NAME_WIDTH - 3) :]
            print(
                f"{display_name:<{_NAME_WIDTH}} {time_taken:>8.2f}  "
                f"{fsz(before_size):<12} {fsz(after_size):<12} {ratio:>6.1f}%"
            )

    print("-" * 40)
    total_before: int = sum(r[2] for r in results)
    total_after: int = sum(r[3] for r in results)
    total_ratio: float = total_after / total_before * 100.0 if total_before > 0 else 0.0
    total_time: float = sum(r[1] for r in results)
    print(f"Total: {len(results)} file(s) processed in {total_time:.2f} ms")
    print(f"Size reduction: {fsz(total_before)} -> {fsz(total_after)} ({total_ratio:.1f}% of original)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
