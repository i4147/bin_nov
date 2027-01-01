#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a parallel cleaner that removes outputs and execution counts from Jupyter notebooks given as files or directories, reporting per-notebook results.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list of Path: scandir walk matching fnmatchcase; never follows symlinks; skips _RGLIB_SKIP_DIRS (default skip set: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); slash patterns delegate to Path.rglob; matching directories included.
- MAX_WORKERS = 8 (Final); StripResult = tuple of (Path, bool, str).
- find_notebook_files(paths: list of Path) -> set of Path: nonexistent path -> loguru warning "{path} does not exist, skipping."; a file with a suffix other than .ipynb -> warning "{path} is not a .ipynb file, skipping."; .ipynb files are added resolved; directories are scanned with rglob "*.ipynb" excluding any path containing ".ipynb_checkpoints"; results are resolved and deduplicated.
- strip_notebook_output(notebook_path: Path) -> StripResult: json.load utf-8; missing "cells" key -> (path, False, "Not a valid notebook (no 'cells' key)"); cells not a list -> (path, False, "Not a valid notebook ('cells' is not a list)"); for each dict cell of cell_type "code": non-empty outputs -> cell outputs set to an empty list; an execution_count key with a non-None value -> set to None; any change -> rewrite in place with json.dump indent 1, ensure_ascii False, plus one trailing newline, return (path, True, "Outputs stripped"); unchanged -> (path, True, "No outputs to strip"); JSONDecodeError -> (path, False, "Invalid JSON: {exc}"); any other exception -> (path, False, "Error: {exc}").
- process_notebooks(paths: list of Path) -> None; main() -> None.

## CLI contract
description "Strip outputs from Jupyter notebook (.ipynb) files", RawDescriptionHelpFormatter, epilog with usage examples (bare, a notebook file, dir1/ dir2/, a glob, and "."). Positional paths nargs "*" default ["."] ("Files or directories to process (default: current directory)"). KeyboardInterrupt during processing -> loguru warning "Interrupted by user", exit 1.

## Behavior & Invariants
- No notebooks -> "No .ipynb files found to process."; otherwise "Found {n} notebook(s) to process...".
- multiprocessing.Pool(8) apply_async over the sorted resolved paths; results reported in submission order: check-mark or cross-mark, then "{relative path}: {message}" (path relative to cwd when possible).
- Summary: any failures -> loguru warning "Processed: {s} succeeded, {f} failed"; otherwise stdout "Successfully processed {s} notebook(s)".
- Only code cells are touched; markdown cells untouched; a modified notebook is fully re-serialized with indent 1 (formatting of the whole file changes).

## Constraints
Stdlib: argparse, fnmatch.fnmatchcase, json, os, pathlib, sys, typing.Final; multiprocessing (Pool and AsyncResult) and loguru imported lazily inside functions. Third-party: loguru. Shebang only; no __future__ import in source.
"""

import argparse
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import sys
from typing import Final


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

StripResult = tuple[Path, bool, str]


def find_notebook_files(paths: list[Path]) -> set[Path]:
    from loguru import logger

    notebook_files: set[Path] = set()

    for path in paths:
        if not path.exists():
            logger.warning(f"{path} does not exist, skipping.")
            continue

        if path.is_file():
            if path.suffix == ".ipynb":
                notebook_files.add(path.resolve())
            else:
                logger.warning(f"{path} is not a .ipynb file, skipping.")
        elif path.is_dir():
            for nb_file in rglob(path, "*.ipynb"):
                if ".ipynb_checkpoints" not in str(nb_file):
                    notebook_files.add(nb_file.resolve())

    return notebook_files


def strip_notebook_output(notebook_path: Path) -> StripResult:
    try:
        with notebook_path.open("r", encoding="utf-8") as f:
            notebook: dict[str, object] = json.load(f)

        if "cells" not in notebook:
            return (notebook_path, False, "Not a valid notebook (no 'cells' key)")

        cells: object = notebook["cells"]
        if not isinstance(cells, list):
            return (notebook_path, False, "Not a valid notebook ('cells' is not a list)")

        modified: bool = False
        for cell in cells:
            if not isinstance(cell, dict):
                continue
            if cell.get("cell_type") == "code":
                if cell.get("outputs"):
                    cell["outputs"] = []
                    modified = True
                if "execution_count" in cell and cell["execution_count"] is not None:
                    cell["execution_count"] = None
                    modified = True

        if modified:
            with notebook_path.open("w", encoding="utf-8") as f:
                json.dump(notebook, f, indent=1, ensure_ascii=False)
                f.write("\n")
            return (notebook_path, True, "Outputs stripped")

        return (notebook_path, True, "No outputs to strip")
    except json.JSONDecodeError as exc:
        return (notebook_path, False, f"Invalid JSON: {exc}")
    except Exception as exc:
        return (notebook_path, False, f"Error: {exc}")


def process_notebooks(paths: list[Path]) -> None:
    from multiprocessing import Pool
    from multiprocessing.pool import AsyncResult
    from loguru import logger

    notebook_files: set[Path] = find_notebook_files(paths)
    if not notebook_files:
        print("No .ipynb files found to process.")
        return

    print(f"Found {len(notebook_files)} notebook(s) to process...")

    ordered: list[Path] = sorted(notebook_files)
    results: list[StripResult] = []

    with Pool(processes=MAX_WORKERS) as pool:
        async_results: list[AsyncResult[StripResult]] = [
            pool.apply_async(strip_notebook_output, (path,)) for path in ordered
        ]
        for async_res in async_results:
            path, success, message = async_res.get()
            results.append((path, success, message))
            status: str = "✓" if success else "✗"
            relative_path: Path = path.relative_to(Path.cwd()) if path.is_relative_to(Path.cwd()) else path
            print(f"{status} {relative_path}: {message}")

    successful: int = sum(1 for _, success, _ in results if success)
    failed: int = len(results) - successful

    if failed > 0:
        logger.warning(f"Processed: {successful} succeeded, {failed} failed")
    else:
        print(f"Successfully processed {successful} notebook(s)")


def main() -> None:
    from loguru import logger

    parser = argparse.ArgumentParser(
        description="Strip outputs from Jupyter notebook (.ipynb) files",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s
  %(prog)s notebook.ipynb
  %(prog)s dir1/ dir2/
  %(prog)s *.ipynb
  %(prog)s .
        """,
    )
    parser.add_argument(
        "paths", nargs="*", default=["."], help="Files or directories to process (default: current directory)"
    )
    args: argparse.Namespace = parser.parse_args()

    paths: list[Path] = [Path(p) for p in args.paths]
    try:
        process_notebooks(paths)
    except KeyboardInterrupt:
        logger.warning("Interrupted by user")
        sys.exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
