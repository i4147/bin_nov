#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a CLI that recursively removes blank lines (optionally whitespace-only lines) from text files using a fixed pool of eight workers, skipping binary files and reporting modified, unchanged, skipped and failed files with colored output.

## Goal

Termux CLI. Inputs: one or more directories (default "."), scanned recursively for every regular file not rejected by dh.should_skip. Each text file is rewritten in place without blank lines; with -s whitespace-only lines are removed too. Binary files are detected and skipped; the run ends with a detailed report and a summary.

## Interface

ANSI constants ANSI_RESET, ANSI_BOLD, ANSI_DIM, ANSI_CYAN, ANSI_GREEN, ANSI_YELLOW, ANSI_RED plus an ANSI class exposing RESET, BOLD, DIM, CYAN, GREEN, YELLOW, RED and a disable() classmethod that sets every one of them to an empty string. Constants NUM_WORKERS 8 and MAX_PREVIEW_FILES 5.

FileResult dataclass: path Path, status str, total_lines int = 0, removed_lines int = 0, error_message str = "", is_bin bool = False. ProcessingStats dataclass: total_files, text_files, binary_files, files_modified, lines_removed, errors_count ints = 0, results list[FileResult] (default factory list).

Functions: remove_blank_lines(path, remove_spaces=False) -> tuple(int, int): read the file utf-8 with errors="ignore", filter, and return (total lines, removed count); OSError on read or write raises OSError("Failed to read file: ...") / OSError("Failed to write file: ..."); the file is rewritten (utf-8, plain write) only when at least one line was removed. process_file_worker(path, remove_spaces=False) -> FileResult: read the first 8192 bytes (OSError here gives status "error" with message "Permission denied"); dh.is_binary(path) gives status "skipped_binary" with is_bin True; otherwise run remove_blank_lines and set status "processed" when lines were removed, else "unchanged"; OSError becomes status "error" with its text and any other exception "error" with "Unexpected error: <e>". discover_files(directories) -> tuple(list[Path], int): each argument is resolved; a missing or non-directory path logs a warning and increments the skipped count; directories are walked with rglob(root, "*") keeping regular files where not dh.should_skip(path). print_header(), print_directory_list(directories), print_mode(remove_spaces), print_separator(), print_results(stats, show_binary=False), print_summary(stats), main() -> int.

CLI: positional directories nargs="*" default ["."] ("Directories to process (default: current directory)"); -s/--space store_true ("Also remove lines containing only whitespace"); --show-binary store_true ("Show all skipped binary files instead of just first 5"); --no-color store_true. Colors are disabled when --no-color is given or stdout is not a tty. Exit 0 unless at least one error occurred, then 1.

## Behavior & Invariants

- Default mode removes only lines that are exactly a bare line terminator (LF, CRLF or CR); whitespace-only lines survive. With -s only lines whose stripped content is non-empty survive. The rewrite is a direct read-modify-write, not a temp-file rename.
- A multiprocessing Pool of 8 workers receives one apply_async per file and results are consumed in submission order; counters update by status: processed adds to files_modified, lines_removed and text_files; unchanged adds to text_files; skipped_binary adds to binary_files; error adds to errors_count.
- Report: boxed header, resolved directory list, mode line, a scan phase ("Scanning for files..." then the found count), worker count, then after processing a progress line with text and binary counts, the results section and the summary. Results: all modified files listed with their total and removed line counts; the first 5 unchanged files (plus "... and N more"); skipped binary files (first 5 unless --show-binary, plus "... and N more binary files"); errors are emitted through loguru with the file path and message. The summary uses thousands separators and a final elapsed-time line closes the run.
- No files found: warning through loguru and exit 0.

## Constraints

Stdlib: argparse, dataclasses, fnmatch, os, pathlib, sys, time, typing, multiprocessing. Third-party exactly: dh (is_binary(path) -> bool, should_skip(path) -> bool), loguru. Keep the scandir-based rglob helper (symlinks never followed, heavy directories skipped), the fixed apply_async pool, and dataclass-based aggregation.

## Spec Gaps

None.
"""

import argparse
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
import time
from typing import Final

from dh import is_binary, should_skip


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


ANSI_RESET: Final[str] = "\x1b[0m"
ANSI_BOLD: Final[str] = "\x1b[1m"
ANSI_DIM: Final[str] = "\x1b[2m"
ANSI_CYAN: Final[str] = "\x1b[36m"
ANSI_GREEN: Final[str] = "\x1b[32m"
ANSI_YELLOW: Final[str] = "\x1b[33m"
ANSI_RED: Final[str] = "\x1b[31m"

# Configuration
NUM_WORKERS: Final[int] = 8
MAX_PREVIEW_FILES: Final[int] = 5


class ANSI:
    RESET: str = ANSI_RESET
    BOLD: str = ANSI_BOLD
    DIM: str = ANSI_DIM
    CYAN: str = ANSI_CYAN
    GREEN: str = ANSI_GREEN
    YELLOW: str = ANSI_YELLOW
    RED: str = ANSI_RED

    @classmethod
    def disable(cls) -> None:
        for attr in dir(cls):
            if not attr.startswith("_") and attr != "disable":
                setattr(cls, attr, "")


@dataclass
class FileResult:
    path: Path
    status: str
    total_lines: int = 0
    removed_lines: int = 0
    error_message: str = ""
    is_bin: bool = False


@dataclass
class ProcessingStats:
    total_files: int = 0
    text_files: int = 0
    binary_files: int = 0
    files_modified: int = 0
    lines_removed: int = 0
    errors_count: int = 0
    results: list[FileResult] = field(default_factory=list)


def remove_blank_lines(path: Path, remove_spaces: bool = False) -> tuple[int, int]:
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
    except OSError as e:
        raise OSError(f"Failed to read file: {e}")

    total_lines: int = len(lines)

    if remove_spaces:
        filtered: list[str] = [line for line in lines if line.strip()]
    else:
        filtered = [line for line in lines if line not in ("\n", "\r\n", "\r")]

    removed_lines: int = total_lines - len(filtered)

    if removed_lines > 0:
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.writelines(filtered)
        except OSError as e:
            raise OSError(f"Failed to write file: {e}")

    return (total_lines, removed_lines)


def process_file_worker(path: Path, remove_spaces: bool = False) -> FileResult:
    result: FileResult = FileResult(path=path, status="error")

    try:
        try:
            with open(path, "rb") as f:
                first_8kb: bytes = f.read(8192)
        except OSError:
            result.status = "error"
            result.error_message = "Permission denied"
            return result

        if is_binary(path):
            result.status = "skipped_binary"
            result.is_bin = True
            return result

        total_lines, removed_lines = remove_blank_lines(path, remove_spaces)
        result.total_lines = total_lines
        result.removed_lines = removed_lines

        if removed_lines > 0:
            result.status = "processed"
        else:
            result.status = "unchanged"

    except OSError as e:
        result.status = "error"
        result.error_message = str(e)
    except Exception as e:
        result.status = "error"
        result.error_message = f"Unexpected error: {e}"

    return result


def discover_files(directories: list[str]) -> tuple[list[Path], int]:
    from loguru import logger

    files: list[Path] = []
    skipped_dirs: int = 0

    for dir_str in directories:
        dir_path = Path(dir_str).resolve()

        if not dir_path.exists():
            logger.warning(f"Directory not found: {dir_path}")
            skipped_dirs += 1
            continue

        if not dir_path.is_dir():
            logger.warning(f"Not a directory: {dir_path}")
            skipped_dirs += 1
            continue

        for path in rglob(dir_path, "*"):
            if path.is_file() and not should_skip(path):
                files.append(path)

    return (files, skipped_dirs)


def print_header() -> None:
    print(f"{ANSI.CYAN}╔════════════════════════════════════════════╗{ANSI.RESET}")
    print(f"{ANSI.CYAN}║{ANSI.RESET}         Blank Line Remover              {ANSI.CYAN}║{ANSI.RESET}")
    print(f"{ANSI.CYAN}╚════════════════════════════════════════════╝{ANSI.RESET}")


def print_directory_list(directories: list[str]) -> None:
    print("Processing directories:")
    for dir_str in directories:
        print(f"  {ANSI.DIM}•{ANSI.RESET} {Path(dir_str).resolve()}")


def print_mode(remove_spaces: bool) -> None:
    if remove_spaces:
        print(f"Mode: {ANSI.BOLD}Remove blank lines and whitespace-only lines{ANSI.RESET}")
    else:
        print(f"Mode: {ANSI.BOLD}Remove blank lines only{ANSI.RESET}")


def print_separator() -> None:
    print(f"{ANSI.CYAN}{'─' * 40}{ANSI.RESET}")


def print_results(stats: ProcessingStats, show_binary: bool = False) -> None:
    from loguru import logger

    processed: list[FileResult] = [r for r in stats.results if r.status == "processed"]
    unchanged: list[FileResult] = [r for r in stats.results if r.status == "unchanged"]
    skipped_binary: list[FileResult] = [r for r in stats.results if r.status == "skipped_binary"]
    errors: list[FileResult] = [r for r in stats.results if r.status == "error"]

    if processed:
        print(f"{ANSI.GREEN}✓ Modified files:{ANSI.RESET}")
        for result in sorted(processed, key=lambda r: r.path):
            try:
                rel_path = result.path.relative_to(Path.cwd())
            except ValueError:
                rel_path = result.path
            print(f"  {ANSI.GREEN}●{ANSI.RESET} {rel_path}")
            print(f"    {ANSI.DIM}Lines: {result.total_lines}  →  Removed: {result.removed_lines}{ANSI.RESET}")

    if unchanged:
        print(f"{ANSI.DIM}○ Unchanged files (no blank lines):{ANSI.RESET}")
        for result in sorted(unchanged, key=lambda r: r.path)[:MAX_PREVIEW_FILES]:
            try:
                rel_path = result.path.relative_to(Path.cwd())
            except ValueError:
                rel_path = result.path
            print(f"  {ANSI.DIM}○ {rel_path}{ANSI.RESET}")
        if len(unchanged) > MAX_PREVIEW_FILES:
            print(f"  {ANSI.DIM}... and {len(unchanged) - MAX_PREVIEW_FILES} more{ANSI.RESET}")

    if skipped_binary:
        print(f"{ANSI.YELLOW}⊘ Skipped binary files: {len(skipped_binary)}{ANSI.RESET}")
        preview: list[FileResult] = (
            skipped_binary if show_binary else sorted(skipped_binary, key=lambda r: r.path)[:MAX_PREVIEW_FILES]
        )
        for result in sorted(preview, key=lambda r: r.path):
            try:
                rel_path = result.path.relative_to(Path.cwd())
            except ValueError:
                rel_path = result.path
            print(f"  {ANSI.YELLOW}⊘ {rel_path}{ANSI.RESET}")
        if not show_binary and len(skipped_binary) > MAX_PREVIEW_FILES:
            print(f"  {ANSI.YELLOW}... and {len(skipped_binary) - MAX_PREVIEW_FILES} more binary files{ANSI.RESET}")

    if errors:
        print(f"{ANSI.RED}✗ Errors:{ANSI.RESET}")
        for result in sorted(errors, key=lambda r: r.path):
            try:
                rel_path = result.path.relative_to(Path.cwd())
            except ValueError:
                rel_path = result.path
            logger.error(f"  {ANSI.RED}✗ {rel_path}{ANSI.RESET}")
            logger.error(f"    {ANSI.DIM}{result.error_message}{ANSI.RESET}")


def print_summary(stats: ProcessingStats) -> None:
    print_separator()
    print(f"{ANSI.BOLD}Summary:{ANSI.RESET}")
    print(f"  Total files found:     {ANSI.BOLD}{stats.total_files:,}{ANSI.RESET}")
    print(f"  Text files processed:  {ANSI.BOLD}{stats.text_files:,}{ANSI.RESET}")
    print(f"  Binary files skipped:  {ANSI.BOLD}{stats.binary_files:,}{ANSI.RESET}")
    print(f"  Files modified:        {ANSI.BOLD}{ANSI.GREEN}{stats.files_modified:,}{ANSI.RESET}")
    print(f"  Lines removed:         {ANSI.BOLD}{ANSI.GREEN}{stats.lines_removed:,}{ANSI.RESET}")
    if stats.errors_count > 0:
        print(f"  Errors:                {ANSI.BOLD}{ANSI.RED}{stats.errors_count:,}{ANSI.RESET}")
    print_separator()


def main() -> int:
    from multiprocessing import Pool
    from multiprocessing.pool import AsyncResult
    from loguru import logger

    parser = argparse.ArgumentParser(
        description="Recursively remove blank lines from text files with parallel processing.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="\nExamples:\n\n  python blank_remover.py\n\n\n  python blank_remover.py src/ tests/ docs/\n\n\n  python blank_remover.py src/ --space\n\n\n  python blank_remover.py . --show-binary\n        ",
    )
    parser.add_argument(
        "directories", nargs="*", default=["."], help="Directories to process (default: current directory)"
    )
    parser.add_argument("-s", "--space", action="store_true", help="Also remove lines containing only whitespace")
    parser.add_argument(
        "--show-binary", action="store_true", help="Show all skipped binary files instead of just first 5"
    )
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI color codes")
    args = parser.parse_args()

    if args.no_color or not sys.stdout.isatty():
        ANSI.disable()

    print_header()
    print_directory_list(args.directories)
    print_mode(args.space)

    print("Scanning for files... ")
    files, _skipped_dirs = discover_files(args.directories)
    print(f"Done! Found {ANSI.BOLD}{len(files):,}{ANSI.RESET} files.")

    if not files:
        logger.warning(f"{ANSI.YELLOW}No files found to process.{ANSI.RESET}")
        return 0

    print(f"Processing files...\n(Using {ANSI.BOLD}{NUM_WORKERS}{ANSI.RESET} worker processes)")

    stats: ProcessingStats = ProcessingStats(total_files=len(files))
    start_time: float = time.time()
    processed_count: int = 0

    with Pool(processes=NUM_WORKERS) as pool:
        async_results: list[AsyncResult[FileResult]] = []
        for path in files:
            async_result: AsyncResult[FileResult] = pool.apply_async(process_file_worker, (path, args.space))
            async_results.append(async_result)

        for async_result in async_results:
            result: FileResult = async_result.get()
            stats.results.append(result)
            processed_count += 1

            if result.status == "processed":
                stats.files_modified += 1
                stats.lines_removed += result.removed_lines
                stats.text_files += 1
            elif result.status == "unchanged":
                stats.text_files += 1
            elif result.status == "skipped_binary":
                stats.binary_files += 1
            elif result.status == "error":
                stats.errors_count += 1

    elapsed: float = time.time() - start_time

    print(
        f"  {ANSI.GREEN}Progress: Complete!{ANSI.RESET} ({ANSI.BOLD}{stats.text_files:,}{ANSI.RESET} text, {ANSI.BOLD}{stats.binary_files:,}{ANSI.RESET} binary)"
    )

    print_separator()
    print_results(stats, args.show_binary)
    print_summary(stats)
    print(f"Completed in {ANSI.DIM}{elapsed:.2f}s{ANSI.RESET}")

    return 0 if stats.errors_count == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
