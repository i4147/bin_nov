#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI tool that finds Python test files under a base directory, moves them into a central staging tree while preserving relative directory structure, saves a JSON undo log, and can reverse the move from that log.

## Goal

On Android/Termux, collect every Python file whose stem marks it as a test (contains "_test" or "test_") below a base directory, move it to TESTS_DIR/<relative-path>, and record a JSON mapping of original path to new path so the operation can be undone later. Forward mode fills the staging tree and writes the log; reverse mode reads the log, moves files back to their original locations, and prunes empty directories under the staging tree. Stdout shows progress and summary lines (emoji-prefixed); loguru emits per-file success/error/warning records. Exit code 0 on success, including the "no test files found" case; 1 on any failure.

## Interface

Module constants (part of the contract):
- TESTS_DIR: Path = Path.home() / "tmp" / "tests"
- MOVED_FILES_LOG: Path = Path.home() / "tmp" / "moved_files.json"
- POOL_WORKERS: int = 8
- MoveResult = tuple[str, bool, str] (source path string, success flag, human message)
- _RGLIB_SKIP_DIRS: set of heavy directory names: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle

Functions:
- rglob(root, pattern: str = "*", skip_dirs=None) -> list[Path]: recursive fnmatch-pattern matcher built on os.scandir; never follows or returns symlinks; prunes skip_dirs by name; when the pattern contains a slash it delegates to pathlib rglob for equivalent semantics.
- is_test_file(path: Path) -> bool: True iff path.stem contains "_test" or "test_".
- get_relative_path(path: Path, base_dir: Path) -> Path: path relative to base_dir; if path is not below base_dir, return it unchanged.
- move_file(source: Path, dest: Path) -> MoveResult: create dest.parent (parents=True, exist_ok=True), then shutil.move; returns (str(source), True, "Moved to {dest}") or (str(source), False, "Error: {exception}"); never raises.
- find_test_files(base_dir: Path) -> list[Path]: all "*.py" files under base_dir passing is_test_file.
- move_files_parallel(test_files: list[Path], base_dir: Path) -> tuple[dict[str, str], list[tuple[str, str]]]
- reverse_move(moved_files_log: Path) -> tuple[dict[str, str], list[tuple[str, str]]]
- save_log(file_mapping: dict[str, str], log_path: Path) -> None
- cleanup_empty_dirs(root: Path) -> None
- main() -> int

## Behavior & Invariants

- Walking: rglob recurses via os.scandir; symlinks (files and directories) are always skipped; a directory whose name is in skip_dirs is not descended into but the directory entry itself can still match the pattern; an OSError while listing a directory silently ends that branch. Returned order is scan order, not sorted.
- Parallel move: a multiprocessing.Pool of POOL_WORKERS workers; one apply_async(move_file, ...) per file with dest = TESTS_DIR / get_relative_path(source, base_dir). Results are consumed in submission order; each success adds str(source) -> str(dest) to the mapping and logs via logger.success; each failure is logged via logger.error and excluded from the mapping. pool.close() and pool.join() always run in a finally block. multiprocessing.Pool and loguru logger are imported inside the functions that use them.
- Reverse: if the log file is missing, raise FileNotFoundError naming the path. Load the JSON mapping; for each entry whose moved path currently exists, submit a move back to the original path through the same pool; entries whose moved path is missing are skipped without error. Returns the full mapping as loaded plus per-file result tuples in submission order.
- save_log: create the log parent directory, dump JSON with indent=2, print a "Log saved to: {path}" line.
- cleanup_empty_dirs: take rglob(root, "*"), sort in reverse string order so deeper paths come first, and rmdir each directory found empty; per-directory OSError is skipped and any top-level OSError is swallowed.
- main flow: forward mode prints the search directory, then either a "no test files" warning (return 0) or the found count and destination; it moves in parallel, saves the log, and prints the moved count. Reverse mode prints the log path, runs reverse_move, prints the reversed count, then cleans empty dirs under TESTS_DIR. FileNotFoundError logs via logger.error and returns 1; any other exception logs an "unexpected error" message and returns 1.
- CLI: argparse with description "Move Python test files to ~/tmp/tests with directory structure preservation."; flags: --reverse (store_true), --dir (type Path, default Path.cwd()), --log (type Path, default MOVED_FILES_LOG). No positionals. Entry: raise SystemExit(main()) under the __main__ guard.

## Constraints

- ; from __future__ import annotations first.
- Stdlib: argparse, fnmatch.fnmatchcase, json, os, pathlib.Path, shutil, typing.Any, multiprocessing.Pool. Third-party: loguru only (logger.success, logger.error, logger.warning).
- Keep the scandir-based walker (do not swap for os.walk; pathlib rglob only for slashed patterns), the fixed 8-worker pool, and pathlib for all path handling (shutil.move receives str() forms).
- Complete type annotations; docstrings on the module and every function.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import shutil
from typing import Any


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


TESTS_DIR: Path = Path.home() / "tmp" / "tests"
MOVED_FILES_LOG: Path = Path.home() / "tmp" / "moved_files.json"
POOL_WORKERS: int = 8

MoveResult = tuple[str, bool, str]


def is_test_file(path: Path) -> bool:
    stem: str = path.stem
    return "_test" in stem or "test_" in stem


def get_relative_path(path: Path, base_dir: Path) -> Path:
    try:
        return path.relative_to(base_dir)
    except ValueError:
        return path


def move_file(source: Path, dest: Path) -> MoveResult:
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(dest))
        return str(source), True, f"Moved to {dest}"
    except Exception as e:  # noqa: BLE001
        return str(source), False, f"Error: {e!s}"


def find_test_files(base_dir: Path) -> list[Path]:
    test_files: list[Path] = []
    for py_file in rglob(base_dir, "*.py"):
        if is_test_file(py_file):
            test_files.append(py_file)
    return test_files


def move_files_parallel(test_files: list[Path], base_dir: Path) -> tuple[dict[str, str], list[tuple[str, str]]]:
    from multiprocessing import Pool
    from loguru import logger

    file_mapping: dict[str, str] = {}
    results: list[tuple[str, str]] = []
    pool: Pool = Pool(processes=POOL_WORKERS)
    try:
        async_results: list[tuple[Any, Path, Path]] = []
        for source_file in test_files:
            relative_path: Path = get_relative_path(source_file, base_dir)
            dest_file: Path = TESTS_DIR / relative_path
            async_result = pool.apply_async(move_file, (source_file, dest_file))
            async_results.append((async_result, source_file, dest_file))

        for async_result, source_file, dest_file in async_results:
            _source_str, success, message = async_result.get()
            if success:
                file_mapping[str(source_file)] = str(dest_file)
                results.append((str(source_file), message))
                logger.success(message)
            else:
                results.append((str(source_file), message))
                logger.error(message)
    finally:
        pool.close()
        pool.join()
    return file_mapping, results


def reverse_move(moved_files_log: Path) -> tuple[dict[str, str], list[tuple[str, str]]]:
    from multiprocessing import Pool
    from loguru import logger

    if not moved_files_log.exists():
        raise FileNotFoundError(f"Log file not found: {moved_files_log}")

    with open(moved_files_log) as f:
        file_mapping: dict[str, str] = json.load(f)

    results: list[tuple[str, str]] = []
    pool: Pool = Pool(processes=POOL_WORKERS)
    try:
        async_results: list[tuple[Any, Path, Path]] = []
        for original_path, moved_path in file_mapping.items():
            moved_file: Path = Path(moved_path)
            original_file: Path = Path(original_path)
            if moved_file.exists():
                async_result = pool.apply_async(move_file, (moved_file, original_file))
                async_results.append((async_result, moved_file, original_file))

        for async_result, source_file, _dest_file in async_results:
            _source_str, success, message = async_result.get()
            if success:
                results.append((str(source_file), message))
                logger.success(message)
            else:
                results.append((str(source_file), message))
                logger.error(message)
    finally:
        pool.close()
        pool.join()
    return file_mapping, results


def save_log(file_mapping: dict[str, str], log_path: Path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "w") as f:
        json.dump(file_mapping, f, indent=2)
    print(f"📋 Log saved to: {log_path}")


def cleanup_empty_dirs(root: Path) -> None:
    try:
        for parent in sorted(rglob(root, "*"), reverse=True):
            if parent.is_dir():
                try:
                    if not any(parent.iterdir()):
                        parent.rmdir()
                except OSError:
                    continue
    except OSError:
        pass


def main() -> int:
    from loguru import logger

    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description=("Move Python test files to ~/tmp/tests with directory structure preservation.")
    )
    parser.add_argument(
        "--reverse", action="store_true", help="Reverse the move operation (return files to original locations)."
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=Path.cwd(),
        help="Base directory to search for test files (default: current directory).",
    )
    parser.add_argument(
        "--log", type=Path, default=MOVED_FILES_LOG, help=f"Path to log file (default: {MOVED_FILES_LOG})."
    )
    args: argparse.Namespace = parser.parse_args()

    try:
        if args.reverse:
            print(f"🔄 Reversing move operation from log: {args.log}")
            _file_mapping, results = reverse_move(args.log)
            print(f"✅ Reversed {len(results)} files")
            cleanup_empty_dirs(TESTS_DIR)
        else:
            print(f"🔍 Searching for test files in: {args.dir}")
            test_files: list[Path] = find_test_files(args.dir)
            if not test_files:
                logger.warning("❌ No test files found.")
                return 0
            print(f"📦 Found {len(test_files)} test file(s)")
            print(f"📍 Destination: {TESTS_DIR}")
            file_mapping, _results = move_files_parallel(test_files, args.dir)
            save_log(file_mapping, args.log)
            print(f"✅ Moved {len(file_mapping)} file(s)")
    except FileNotFoundError as e:
        logger.error(f"❌ Error: {e}")
        return 1
    except Exception as e:  # noqa: BLE001
        logger.error(f"❌ Unexpected error: {e}")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
