#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a line-deduplication CLI that groups the current directory's files by extension, counts stripped lines with a multiprocessing pool, and writes each extension's repeated lines to a per-extension .txt report.

## Goal
Termux CLI. Walk the current working directory recursively, group eligible text files by suffix, count occurrences of every stripped non-empty line, and for each extension write the lines occurring at least twice, most-common first, into "<name>.txt" in the CWD. Logging goes through loguru.

## Interface
- Constants (part of the contract): EXCLUDED_EXTENSIONS: frozenset[str] = frozenset(dh.BIN_EXT), the suffixes treated as binary and never grouped; POOL_WORKERS: int = 8; POOL_METHODS: tuple ("map", "starmap", "imap_unordered", "apply_async"); LineCounter: TypeAlias for Counter[str].
- CLI: parser description is the module docstring; single option --pool-method with choices POOL_METHODS, default "map", help "Multiprocessing pool method to use for line counting."; no positionals. main() returns None and is launched via raise SystemExit(main()), so the normal exit code is 0.
- Functions:
  - process_file(path: Path) -> LineCounter
  - collect_files_by_extension() -> dict[str, list[Path]]
  - process_paths(paths: Sequence[Path], method: str) -> list[LineCounter]
  - collect_lines_for_extension(ext: str, files: Sequence[Path], pool_method: str) -> None
  - parse_args() -> argparse.Namespace
  - main() -> None

## Behavior & Invariants
- File collection: pathlib.Path.walk over Path.cwd() covering all subdirectories; skip files whose name starts with a dot; skip files whose suffix is in EXCLUDED_EXTENSIONS; group by path.suffix, so files without a suffix share the empty-string key. Directory names are not filtered. If nothing is eligible, log "No eligible files found." via logger.info and stop.
- process_file: open with encoding UTF-8 and errors "ignore"; for every raw line, strip it and, if non-empty, increment its counter. Any exception while reading is logged as "Error reading {path}: {exc}" via logger.error and the partial counter is returned; the function never raises. loguru is imported inside the function.
- process_paths: multiprocessing Pool with POOL_WORKERS processes; dispatch by method: map(process_file, paths); starmap over one-tuples; imap_unordered consumed into a list; or apply_async per path followed by result.get() for each. Any other method raises ValueError("Unsupported pool method: {method}"). map, starmap and apply_async preserve input order; imap_unordered returns completion order, which is acceptable because counters merge order-independently.
- Per-extension pass: an empty file list is a no-op. Log "Processing {n} files with extension '{ext}'"; merge every per-file counter into one global Counter. The output name is the extension with its leading dot removed, or "no_extension" when the extension is empty; write "<name>.txt" in the CWD as UTF-8 text. Iterate Counter.most_common() (descending count, ties in insertion order) and write each line with count >= 2 followed by a newline; count the written lines and log "Saved {k} duplicate lines to {file}". Report files are plain .txt written into the CWD and are not excluded from later scans, so rerunning the tool treats previous reports as input.

## Constraints
- stdlib: argparse, collections.Counter, collections.abc.Sequence, pathlib, typing.TypeAlias, multiprocessing.pool imported inside the functions that use it. Third-party: loguru (logger.info and logger.error, imported locally), dh.BIN_EXT (collection of binary-file extensions to exclude). ; from __future__ import annotations; docstring-driven argparse description; entry guard raising SystemExit(main()).
"""

from __future__ import annotations
import argparse
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import TypeAlias

from dh import BIN_EXT  # type: ignore[import-untyped]


EXCLUDED_EXTENSIONS: frozenset[str] = frozenset(BIN_EXT)
POOL_WORKERS: int = 8
POOL_METHODS: tuple[str, ...] = ("map", "starmap", "imap_unordered", "apply_async")

LineCounter: TypeAlias = Counter[str]


def process_file(path: Path) -> LineCounter:
    from loguru import logger

    counter: LineCounter = Counter()
    try:
        with path.open(encoding="utf-8", errors="ignore") as f:
            for raw_line in f:
                line = raw_line.strip()
                if line:
                    counter[line] += 1
    except Exception as exc:  # noqa: BLE001
        logger.error(f"Error reading {path}: {exc}")
    return counter


def collect_files_by_extension() -> dict[str, list[Path]]:
    ext_map: dict[str, list[Path]] = {}
    cwd = Path.cwd()
    for root, _dirnames, filenames in cwd.walk():
        for fname in filenames:
            if fname.startswith("."):
                continue
            path = root / fname
            ext = path.suffix
            if ext in EXCLUDED_EXTENSIONS:
                continue
            ext_map.setdefault(ext, []).append(path)
    return ext_map


def process_paths(paths: Sequence[Path], method: str) -> list[LineCounter]:
    from multiprocessing.pool import AsyncResult, Pool

    with Pool(processes=POOL_WORKERS) as pool:
        if method == "map":
            return pool.map(process_file, paths)

        if method == "starmap":
            return pool.starmap(process_file, [(path,) for path in paths])

        if method == "imap_unordered":
            return list(pool.imap_unordered(process_file, paths))

        if method == "apply_async":
            async_results: list[AsyncResult[LineCounter]] = [pool.apply_async(process_file, (path,)) for path in paths]
            return [result.get() for result in async_results]

    raise ValueError(f"Unsupported pool method: {method}")


def collect_lines_for_extension(ext: str, files: Sequence[Path], pool_method: str) -> None:
    from loguru import logger

    if not files:
        return

    global_counter: LineCounter = Counter()
    logger.info(f"Processing {len(files)} files with extension '{ext}'")

    for result in process_paths(files, pool_method):
        global_counter.update(result)

    output_name = ext.lstrip(".") or "no_extension"
    output_file = Path(f"{output_name}.txt")

    written_lines = 0
    with output_file.open("w", encoding="utf-8") as fo:
        for line, count in global_counter.most_common():
            if count >= 2:
                fo.write(line + "\n")
                written_lines += 1

    logger.info(f"Saved {written_lines} duplicate lines to {output_file}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pool-method",
        choices=POOL_METHODS,
        default="map",
        help="Multiprocessing pool method to use for line counting.",
    )
    return parser.parse_args()


def main() -> None:
    from loguru import logger

    args: argparse.Namespace = parse_args()
    pool_method: str = args.pool_method

    ext_map = collect_files_by_extension()
    if not ext_map:
        logger.info("No eligible files found.")
        return

    for ext, files in ext_map.items():
        collect_lines_for_extension(ext, files, pool_method)


if __name__ == "__main__":
    raise SystemExit(main())
