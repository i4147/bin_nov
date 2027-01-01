#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a shfmt wrapper CLI that formats shell scripts under the working directory (or one explicitly given file) using a multiprocessing pool, with optional quarantine of failed files.

## Goal
Format shell scripts in place with shfmt -w. One explicitly named file is formatted directly without a pool and needs no .sh extension or shebang — only "not binary". Otherwise collect shell scripts under CWD (all .sh files plus extension-less files whose first line is a bash/sh shebang, excluding binaries) and format them through a fixed 8-worker pool. Failed files are logged and can be moved into an error/ subdirectory.

## Interface
Constants: POOL_WORKERS = 8; POOL_METHODS = ("starmap", "map", "imap_unordered", "apply_async"); SHEBANG_READ_BYTES = 256; ERROR_DIR_NAME = "error"; FormatResult is a type alias for tuple[bool, str].
Functions:
- has_shell_shebang(path: Path) -> bool — first line (read up to 256 bytes, decode ignoring errors) starts with "#!" and contains "bash" or "sh"; OSError gives False.
- is_shell_file(path: Path) -> bool — regular file, and (.sh suffix, or no suffix with a shell shebang), and not binary.
- is_formattable_file(path: Path) -> bool — regular file and not binary.
- process_file(path_str: str) -> FormatResult
- _process_file_tuple(item: tuple[str]) -> FormatResult — adapter calling process_file(item[0]).
- _run_pool(paths: Sequence[str], method: str) -> list[FormatResult]
- collect_shell_files(cwd: Path) -> list[Path]
- move_failed_files(failed: Sequence[Path], cwd: Path) -> list[Path]
- parse_args() -> argparse.Namespace
- main() -> int
CLI: positional paths (nargs "*"); --pool-method with choices POOL_METHODS, default "starmap"; -m/--move (store_true). The argparse description is the module docstring.

## Behavior & Invariants
- process_file logs "Formatting:  {name}" (loguru info), runs runcmd(["shfmt", "-w", path], show_output=True) and returns (False, path_str) with an error log "shfmt failed on {name}: {stderr}" when the exit code is nonzero, else (True, path_str).
- _run_pool opens an 8-process Pool and dispatches per method: starmap calls pool.starmap(process_file, one-argument tuples); map, imap_unordered and apply_async go through _process_file_tuple (apply_async collects .get() of every AsyncResult). Unsupported method raises ValueError.
- collect_shell_files: dh.get_files(cwd) filtered to .sh-suffix or no-suffix-with-shebang files that are not binary.
- Single-file mode (exactly one CLI path): warn "Not a formattable file (missing or binary), skipping: {p}" and return 0 when not formattable; otherwise log "Single file mode: formatting {name} directly.", format it, and with -m move it on failure; always return 0.
- Multi mode: CLI paths are filtered through is_shell_file; empty result warns "No shell files found to format." and returns 0. Otherwise log "Processing {n} files...", run the pool, collect failures (paths made relative to CWD when possible), log "Failed files:" bullets, and with -m move them.
- move_failed_files: creates error/ under CWD; skips files already inside error/ (resolved-parent check) and missing files with warnings; destination name collisions get ".1", ".2", ... inserted before the suffix; shutil.move each file, logging "Moved to error dir: {src} -> {dest}" or "Failed to move {src} to {dest}: {exc}"; returns the moved destinations.
- main returns 0 in every path.

## Constraints
Shebang; from __future__ import annotations; stdlib argparse, collections.abc, pathlib, shutil, typing; multiprocessing.pool imported lazily. Third-party loguru (lazy imports inside functions; info/error/warning calls). dh externals as used: get_files(root) -> list[Path] of all files below root; is_binary(path) -> bool; runcmd(cmd: list[str], show_output: bool = False) -> (rc, stdout, stderr).
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from pathlib import Path
import shutil
from typing import Final, TypeAlias

from dh import get_files, is_binary, runcmd  # type: ignore[import-untyped]


POOL_WORKERS: Final[int] = 8

POOL_METHODS: Final[tuple[str, ...]] = ("starmap", "map", "imap_unordered", "apply_async")

SHEBANG_READ_BYTES: Final[int] = 256

ERROR_DIR_NAME: Final[str] = "error"

FormatResult: TypeAlias = tuple[bool, str]


def has_shell_shebang(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            first = f.readline(SHEBANG_READ_BYTES).decode("utf-8", errors="ignore").strip()
        return first.startswith("#!") and ("bash" in first or "sh" in first)
    except OSError:
        return False


def is_shell_file(path: Path) -> bool:
    if not path.is_file():
        return False
    if path.suffix == ".sh" or (not path.suffix and has_shell_shebang(path)):
        return not is_binary(path)
    return False


def is_formattable_file(path: Path) -> bool:
    if not path.is_file():
        return False
    return not is_binary(path)


def process_file(path_str: str) -> FormatResult:
    from loguru import logger

    path = Path(path_str)
    logger.info(f"Formatting:  {path.name}")

    res_code, _, stderr = runcmd(["shfmt", "-w", str(path)], show_output=True)
    if res_code != 0:
        logger.error(f"shfmt failed on {path.name}: {stderr.strip()}")
        return (False, path_str)
    return (True, path_str)


def _process_file_tuple(item: tuple[str]) -> FormatResult:
    return process_file(item[0])


def _run_pool(paths: Sequence[str], method: str) -> list[FormatResult]:
    from multiprocessing.pool import AsyncResult, Pool

    with Pool(processes=POOL_WORKERS) as pool:
        if method == "starmap":
            return pool.starmap(process_file, [(p,) for p in paths])

        if method == "map":
            return pool.map(_process_file_tuple, [(p,) for p in paths])

        if method == "imap_unordered":
            return list(pool.imap_unordered(_process_file_tuple, [(p,) for p in paths]))

        if method == "apply_async":
            async_results: list[AsyncResult[FormatResult]] = [
                pool.apply_async(_process_file_tuple, ((p,),)) for p in paths
            ]
            return [result.get() for result in async_results]

    raise ValueError(f"Unsupported pool method: {method}")


def collect_shell_files(cwd: Path) -> list[Path]:
    files = [p for p in get_files(cwd) if (not p.suffix and has_shell_shebang(p)) or p.suffix == ".sh"]

    return [p for p in files if not is_binary(p)]


def move_failed_files(failed: Sequence[Path], cwd: Path) -> list[Path]:
    from loguru import logger

    error_dir: Path = cwd / ERROR_DIR_NAME
    error_dir.mkdir(exist_ok=True)

    moved: list[Path] = []
    for src in failed:
        try:
            src_resolved = src.resolve()
        except OSError:
            src_resolved = src

        if error_dir.resolve() in src_resolved.parents:
            logger.warning(f"Skipping move (already in error dir): {src}")
            continue

        if not src.exists():
            logger.warning(f"Skipping move (missing): {src}")
            continue

        dest: Path = error_dir / src.name
        if dest.exists():
            stem: str = src.stem
            suffix: str = src.suffix
            counter: int = 1
            while dest.exists():
                dest = error_dir / f"{stem}.{counter}{suffix}"
                counter += 1

        try:
            shutil.move(str(src), str(dest))
            logger.info(f"Moved to error dir: {src} -> {dest}")
            moved.append(dest)
        except OSError as exc:
            logger.error(f"Failed to move {src} to {dest}: {exc}")

    return moved


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument(
        "paths",
        nargs="*",
        help="Optional file(s) to format. A single file is formatted directly "
        "(no Pool); the file does not need a .sh extension. If omitted, "
        "shell files under CWD are used.",
    )

    parser.add_argument(
        "--pool-method",
        choices=POOL_METHODS,
        default="starmap",
        help="Multiprocessing pool method to use for formatting (default: starmap).",
    )

    parser.add_argument(
        "-m",
        "--move",
        action="store_true",
        help=f"Move files that failed formatting into the '{ERROR_DIR_NAME}' subdirectory under CWD.",
    )

    return parser.parse_args()


def main() -> int:
    from loguru import logger

    args: argparse.Namespace = parse_args()
    pool_method: str = args.pool_method
    move_errors: bool = args.move

    cwd: Path = Path.cwd()

    if len(args.paths) == 1:
        single = Path(args.paths[0])

        if not is_formattable_file(single):
            logger.warning(f"Not a formattable file (missing or binary), skipping: {single}")
            return 0

        logger.info(f"Single file mode: formatting {single.name} directly.")
        success, p_str = process_file(str(single))

        if not success:
            failed_path = Path(p_str)
            try:
                failed_path = failed_path.relative_to(cwd)
            except ValueError:
                pass

            if move_errors:
                move_failed_files([failed_path], cwd)

        return 0

    if args.paths:
        non_binary_files: list[Path] = [Path(p) for p in args.paths if is_shell_file(Path(p))]
    else:
        non_binary_files = collect_shell_files(cwd)

    if not non_binary_files:
        logger.warning("No shell files found to format.")
        return 0

    file_strings: list[str] = [str(f) for f in non_binary_files]
    logger.info(f"Processing {len(file_strings)} files...")

    results: list[FormatResult] = _run_pool(file_strings, pool_method)

    failed: list[Path] = []
    for success, p_str in results:
        if not success:
            try:
                failed.append(Path(p_str).relative_to(cwd))
            except ValueError:
                failed.append(Path(p_str))

    if failed:
        logger.warning("Failed files:")
        for f in failed:
            logger.warning(f"  - {f}")

        if move_errors:
            move_failed_files(failed, cwd)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
