#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a syntax-error triage tool that copies invalid Python files into per-directory error folders.

## Goal
Check Python files (explicit paths, directories searched recursively, default the current directory) with ast.parse; files that fail to parse or cannot be read are copied into an "error" subdirectory next to the original, with collision-avoiding names. A --dry-run flag reports intended actions without touching the filesystem. Fixed pool of 8 workers; loguru for logging; pathlib for all filesystem work; originals are never deleted.

## Interface
Constants: POOL_SIZE: Final[int] = 8 (fixed worker count, no CLI control); ERROR_DIR_NAME: Final[str] = "error".

- process_file(args: tuple[Path, int, int, bool]) -> None: unpack (path, counter, total, dry_run); print "[{counter}/{total}] {path.name}", prefixed with "[DRY RUN] " when dry-running. Read as utf-8 and ast.parse; a valid file prints "  ✅ {path.name} - Valid Python syntax" in dry-run mode (nothing further otherwise) and returns. On SyntaxError, ValueError, UnicodeDecodeError or OSError: target is {parent}/error/{name}; dry-run prints "  🔍 Would move to: {target} | Error: {e}" and returns; otherwise create the error dir (exist_ok), and when the target exists pick {stem}_{i}{suffix} with increasing i; copy the raw bytes to the target and logger.warning "  ⚠️  copied to: {target} | Error: {e}"; a copy failure logs logger.error "  ❌ Failed to move {path}: {err}".
- get_files_to_process(paths: list[str]) -> list[Path]: per argument, an existing .py file is included, a directory contributes get_pyfiles(dir), anything else logs logger.warning "⚠️  Skipping: {arg} (not a .py file or directory)". With no arguments, use get_pyfiles(cwd). Deduplicate by resolved path preserving first-occurrence order.
- process_files(files: list[Path], dry_run: bool = False) -> None: no-op when empty; multiprocessing Pool of POOL_SIZE with apply_async per file (the tuple passed as a single argument); result.get() exceptions log logger.error "  ❌ Unexpected error in worker: {e}".
- build_parser() -> argparse.ArgumentParser: description "Check Python files for syntax errors and move invalid ones to 'error' directories", epilog "Example: python script.py --dry-run /path/to/project"; positional paths nargs="*", help "Files or directories to process (default: current directory)"; --dry-run/-n store_true, help "Show what would be done without actually moving files".
- main() -> int.

## Behavior & Invariants
- Collection failure: logger.error "❌ Error collecting files: {e}" and exit 1. No files: print "ℹ️  No Python files found to process." and exit 0. Otherwise print "📁 Found {n} Python file(s) to process"; dry-run also prints a mode banner "🔍 DRY RUN MODE - No files will be moved", dashes, and at the end dashes plus "🔍 DRY RUN COMPLETE - No files were moved".
- KeyboardInterrupt during processing: logger.warning of an interrupted-by-user message and exit 1; unexpected processing errors log "❌ Error processing files: {e}" and exit 1; success exits 0.

## Constraints
; from __future__ import annotations. Stdlib: argparse, ast, pathlib, typing, with multiprocessing and loguru imported lazily inside functions. Third-party as used: dh.get_pyfiles(directory: Path) -> iterable of .py file Paths below the directory (recursive discovery); loguru (logger.warning, logger.error).
"""

from __future__ import annotations
import argparse
import ast
from pathlib import Path
from typing import Any, Final

from dh import get_pyfiles


POOL_SIZE: Final[int] = 8
"""Fixed number of worker processes used for concurrent file processing."""

ERROR_DIR_NAME: Final[str] = "error"
"""Name of the subdirectory where invalid Python files are copied."""


def process_file(args: tuple[Path, int, int, bool]) -> None:
    from loguru import logger

    path, counter, total, dry_run = args
    path = Path(path)
    prefix = "[DRY RUN] " if dry_run else ""
    print(f"{prefix}[{counter}/{total}] {path.name}")

    try:
        content: str = path.read_text(encoding="utf-8")
        ast.parse(content)
        if dry_run:
            print(f"  ✅ {path.name} - Valid Python syntax")
        return
    except (SyntaxError, ValueError, UnicodeDecodeError, OSError) as e:
        error_dir: Path = path.parent / ERROR_DIR_NAME
        new_path: Path = error_dir / path.name

        if dry_run:
            print(f"  🔍 Would move to: {new_path} | Error: {e}")
            return

        error_dir.mkdir(exist_ok=True)
        if new_path.exists():
            base: str = path.stem
            ext: str = path.suffix
            idx: int = 1
            while new_path.exists():
                new_path = error_dir / f"{base}_{idx}{ext}"
                idx += 1

        try:
            raw: bytes = path.read_bytes()
            new_path.write_bytes(raw)
            logger.warning(f"  ⚠️  copied to: {new_path} | Error: {e}")
        except OSError as move_error:
            logger.error(f"  ❌ Failed to move {path}: {move_error}")


def get_files_to_process(paths: list[str]) -> list[Path]:
    from loguru import logger

    files: list[Path] = []
    if paths:
        for path_str in paths:
            p: Path = Path(path_str)
            if p.is_file() and p.suffix == ".py":
                files.append(p)
            elif p.is_dir():
                files.extend(get_pyfiles(p))
            else:
                logger.warning(f"⚠️  Skipping: {path_str} (not a .py file or directory)")
    else:
        files = get_pyfiles(Path.cwd())

    seen: set[Path] = set()
    unique_files: list[Path] = []
    for f in files:
        resolved: Path = f.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique_files.append(f)
    return unique_files


def process_files(files: list[Path], dry_run: bool = False) -> None:
    from multiprocessing import Pool
    from loguru import logger

    total: int = len(files)
    if total == 0:
        return

    args_list: list[tuple[Path, int, int, bool]] = [(path, idx, total, dry_run) for idx, path in enumerate(files, 1)]

    with Pool(processes=POOL_SIZE) as pool:
        async_results: list[Any] = [pool.apply_async(process_file, (arg,)) for arg in args_list]
        for result in async_results:
            try:
                result.get()
            except Exception as e:  # noqa: BLE001
                logger.error(f"  ❌ Unexpected error in worker: {e}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=("Check Python files for syntax errors and move invalid ones to 'error' directories"),
        epilog="Example: python script.py --dry-run /path/to/project",
    )
    parser.add_argument("paths", nargs="*", help="Files or directories to process (default: current directory)")
    parser.add_argument(
        "--dry-run", "-n", action="store_true", help="Show what would be done without actually moving files"
    )
    return parser


def main() -> int:
    from loguru import logger

    parser: argparse.ArgumentParser = build_parser()
    args: argparse.Namespace = parser.parse_args()

    try:
        files: list[Path] = get_files_to_process(args.paths)
    except Exception as e:  # noqa: BLE001
        logger.error(f"❌ Error collecting files: {e}")
        return 1

    if not files:
        print("ℹ️  No Python files found to process.")
        return 0

    print(f"📁 Found {len(files)} Python file(s) to process")
    if args.dry_run:
        print("🔍 DRY RUN MODE - No files will be moved")
        print("-" * 40)

    try:
        process_files(files, dry_run=bool(args.dry_run))
    except KeyboardInterrupt:
        logger.warning("\n⚠️  Interrupted by user")
        return 1
    except Exception as e:  # noqa: BLE001
        logger.error(f"❌ Error processing files: {e}")
        return 1

    if args.dry_run:
        print("-" * 40)
        print("🔍 DRY RUN COMPLETE - No files were moved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
