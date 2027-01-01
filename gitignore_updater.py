#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a parallel tool that appends one given line to every .gitignore file found under the supplied paths, with per-file safety checks and a summary report.

## Goal
Positional argv only (no argparse): the first argument is the line to append; the rest are search paths (default "."). The tool validates the line, locates .gitignore files, appends the line to each that lacks it using at most 4 worker processes, and prints a summary. Exit 1 on invalid input, interruption, pool failure, or any failed file; exit 0 otherwise, including when no files are found.

## Interface
- loguru configured at import: default sink removed; stderr sink at INFO with format "{time:YYYY-MM-DD HH:mm:ss,SSS} - {level} - {message}".
- @dataclass ProcessResult: path: Path; success: bool; modified: bool; error: str | None = None; message: str = "".
- validate_input_line(line: str) -> str: non-string -> ValueError "Input line must be a string"; blank after strip -> ValueError "Input line cannot be empty"; embedded newline or carriage-return characters are removed with a warning naming the result; returns the stripped line.
- line_exists_in_file(path: Path, target_line: str) -> bool: exact match against lines after removing line terminators, read UTF-8 with errors ignored; OSError logs a warning and yields False.
- append_line_to_gitignore(path: Path, target_line: str) -> ProcessResult (see Behavior).
- find_gitignore_files(search_paths: list[Path]) -> list[Path]: nonexistent paths warn "Path does not exist: {p}"; symlink paths warn "Skipping symlink: {p}"; a file path counts only when named .gitignore; directories are searched with rglob(".gitignore") keeping real non-symlink files; unreadable dirs warn "Cannot access directory {p}: {e}".
- process_gitignore_wrapper(args: tuple[Path, str]) -> ProcessResult: pool adapter unpacking (path, line).
- main() -> int.

## Behavior & Invariants
- append_line_to_gitignore: unwritable parent (os.access W_OK) -> failure with error "Permission denied" and message "No write permission for {parent}"; an existing file already containing the line -> success, not modified, message "Line already exists"; a UnicodeDecodeError during the UTF-8 read falls back to errors=ignore with warning "Encoding issues in {path}, using fallback"; a missing trailing newline is repaired before appending; success message "Line added successfully"; any unexpected exception -> error result carrying the exception text and message "Failed to process: {TypeName}", logged as error.
- main flow: fewer than two argv items -> loguru usage error lines and exit 1; print "Target line: {line!r}"; invalid line -> "Invalid input: {e}" exit 1; print each resolved "Search path: {p}" (invalid path -> exit 1); print "Scanning for .gitignore files..."; none found -> warning "No .gitignore files found" exit 0; print "Found {n} .gitignore file(s)" and "Using {k} worker(s)" with k = min(4, cpu_count or 1); multiprocessing Pool.map; KeyboardInterrupt -> "Interrupted by user" exit 1; any pool exception -> "Multiprocessing error: {e}" exit 1; summary block of 40 equals signs framing "SUMMARY" plus totals for processed, successful, modified, skipped (successful minus modified), and failed files, then failed files as "  {path}: {message}".

## Constraints
Stdlib dataclasses, fnmatch, os, pathlib, sys, typing, multiprocessing. Third-party loguru. rglob helper with the standard _RGLIB_SKIP_DIRS skip set. Shebang and from __future__ import annotations required.
"""

from __future__ import annotations
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
from typing import Optional

from loguru import logger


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
logger.add(sys.stderr, level="INFO", format="{time:YYYY-MM-DD HH:mm:ss,SSS} - {level} - {message}")


@dataclass
class ProcessResult:
    path: Path
    success: bool
    modified: bool
    error: str | None = None
    message: str = ""


def validate_input_line(line: str) -> str:
    if not isinstance(line, str):
        raise ValueError("Input line must be a string")
    normalized = line.strip()
    if not normalized:
        raise ValueError("Input line cannot be empty")
    if "\n" in normalized or "\r" in normalized:
        normalized = normalized.replace("\n", "").replace("\r", "")
        logger.warning(f"Removed newline characters from input: {normalized!r}")
    return normalized


def line_exists_in_file(path: Path, target_line: str) -> bool:
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                if line.rstrip("\n\r") == target_line:
                    return True
        return False
    except OSError as e:
        logger.warning(f"Error reading {path}: {e}")
        return False


def append_line_to_gitignore(path: Path, target_line: str) -> ProcessResult:
    try:
        if not os.access(path.parent, os.W_OK):
            return ProcessResult(
                path=path,
                success=False,
                modified=False,
                error="Permission denied",
                message=f"No write permission for {path.parent}",
            )
        if path.exists() and line_exists_in_file(path, target_line):
            return ProcessResult(path=path, success=True, modified=False, message="Line already exists")
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            content = path.read_text(encoding="utf-8", errors="ignore")
            logger.warning(f"Encoding issues in {path}, using fallback")
        needs_newline = content and not content.endswith("\n")
        new_content = content
        if needs_newline:
            new_content += "\n"
        new_content += target_line + "\n"
        path.write_text(new_content, encoding="utf-8")
        return ProcessResult(path=path, success=True, modified=True, message="Line added successfully")
    except Exception as e:
        logger.error(f"Unexpected error processing {path}: {e}")
        return ProcessResult(
            path=path, success=False, modified=False, error=str(e), message=f"Failed to process: {type(e).__name__}"
        )


def find_gitignore_files(search_paths: list[Path]) -> list[Path]:
    gitignore_files = []
    for search_path in search_paths:
        if not search_path.exists():
            logger.warning(f"Path does not exist: {search_path}")
            continue
        if search_path.is_symlink():
            logger.warning(f"Skipping symlink: {search_path}")
            continue
        if search_path.is_file():
            if search_path.name == ".gitignore":
                gitignore_files.append(search_path)
            continue
        if search_path.is_dir():
            try:
                for gitignore in rglob(search_path, ".gitignore"):
                    if gitignore.is_file() and not gitignore.is_symlink():
                        gitignore_files.append(gitignore)
            except (PermissionError, OSError) as e:
                logger.warning(f"Cannot access directory {search_path}: {e}")
                continue
    return gitignore_files


def process_gitignore_wrapper(args: tuple[Path, str]) -> ProcessResult:
    path, target_line = args
    return append_line_to_gitignore(path, target_line)


def main() -> int:
    from multiprocessing import Pool, cpu_count

    if len(sys.argv) < 2:
        logger.error("Usage: python gitignore_updater.py <line> [path1] [path2] ...")
        logger.error("  <line>: The line to add to all .gitignore files")
        logger.error("  [paths]: Optional paths to search (defaults to current directory)")
        return 1
    target_line = sys.argv[1]
    search_paths_arg = sys.argv[2:] if len(sys.argv) > 2 else ["."]
    try:
        target_line = validate_input_line(target_line)
        print(f"Target line: {target_line!r}")
    except ValueError as e:
        logger.error(f"Invalid input: {e}")
        return 1
    search_paths = []
    for path_str in search_paths_arg:
        try:
            path = Path(path_str).resolve()
            search_paths.append(path)
            print(f"Search path: {path}")
        except (ValueError, OSError) as e:
            logger.error(f"Invalid path {path_str}: {e}")
            return 1
    print("Scanning for .gitignore files...")
    gitignore_files = find_gitignore_files(search_paths)
    if not gitignore_files:
        logger.warning("No .gitignore files found")
        return 0
    print(f"Found {len(gitignore_files)} .gitignore file(s)")
    tasks = [(path, target_line) for path in gitignore_files]
    num_workers = min(4, cpu_count() or 1)
    print(f"Using {num_workers} worker(s)")
    results = []
    try:
        with Pool(processes=num_workers) as pool:
            results = pool.map(process_gitignore_wrapper, tasks)
    except KeyboardInterrupt:
        logger.error("Interrupted by user")
        return 1
    except Exception as e:
        logger.error(f"Multiprocessing error: {e}")
        return 1
    successful = sum(1 for r in results if r.success)
    modified = sum(1 for r in results if r.modified)
    skipped = successful - modified
    failed = len(results) - successful
    print("=" * 40)
    print("SUMMARY")
    print("=" * 40)
    print(f"Total files processed: {len(results)}")
    print(f"Successfully processed: {successful}")
    print(f"Files modified: {modified}")
    print(f"Files skipped (already exist): {skipped}")
    print(f"Failed: {failed}")
    if failed > 0:
        print("\nFailed files:")
        for result in results:
            if not result.success:
                print(f"  {result.path}: {result.message}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
