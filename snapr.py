#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Snappy compression and decompression CLI that walks a directory tree, processes files with a fixed pool of 8 worker processes, and can tar subdirectories before compressing them.

## Goal
Compress (-c) or decompress (-d) every eligible file under a given directory using Snappy via cramjam, removing originals by default, with optional tarring of each immediate subdirectory before compression. Progress and failures are logged via loguru; exit status reflects any failure.

## Interface
- COMPRESSED_EXT = ".snappy"; POOL_SIZE = 8.
- compress_file(path: Path, remove_original: bool = True) -> tuple[bool, str]
- decompress_file(path: Path, remove_original: bool = True) -> tuple[bool, str]
- process_file_worker(args: tuple[Path, str, bool]) -> tuple[bool, str]
- find_files(directory: Path, operation: str, recursive: bool = True) -> list[Path]
- create_tar_archive(directory: Path, remove_original: bool = True) -> Path | None
- tar_subdirectories(base_dir: Path, remove_original: bool = True) -> list[Path]
- process_files(paths: list[Path], operation: str, remove_original: bool = True) -> tuple[int, int]
- parse_args() -> argparse.Namespace; main() -> int.
- CLI (description "Compress or decompress files recursively using Snappy (cramjam)", RawDescriptionHelpFormatter with an epilog of four example invocations): positional directory (str, "Directory to process"); required mutually exclusive group -c/--compress and -d/--decompress (both store_true); -t/--tar ("Tar subdirectories first before compression"); --keep-original ("Keep original files (default: remove them)"); --no-recursive; -v/--verbose.

## Behavior & Invariants
- compress_file: the output name is the original name with ".snappy" appended after the existing suffix (a.png -> a.png.snappy). The whole file is read into memory, compressed with cramjam.snappy.compress (result wrapped in bytes()), and written; when remove_original the source is unlinked. Prints "Compressed: {src} -> {dst} ({a} -> {b} bytes, {ratio:.1f}%)" where ratio is compressed_size / original_size * 100, defined as 0.0 for empty input. Any exception -> loguru error "Error compressing {path}: {e}" and (False, str(e)).
- decompress_file: rejects names whose suffix is not ".snappy" with (False, "File {path} doesn't have .snappy extension"); the output name strips that final suffix; decompress with cramjam.snappy.decompress, write, optional unlink, print the analogous "Decompressed: {src} -> {dst} ({a} -> {b} bytes)" line; same error contract ("Error decompressing {path}: {e}").
- process_file_worker dispatches on the operation string ("compress" or "decompress"), otherwise (False, "Unknown operation: {op}").
- find_files: compress mode globs "**/*" (recursive) or "*" and keeps regular files whose suffix is not ".snappy"; decompress mode keeps only ".snappy" files.
- create_tar_archive: target is the directory path with its suffix replaced by ".tar"; tarfile.open in "w" mode adds the whole directory with arcname set to the directory's own name; when removing originals the directory tree is deleted with shutil.rmtree and "Removed original directory: {d}" prints; prints "Creating tar archive: {t}" and "Created tar archive: {t}"; failures -> loguru error "Error creating tar archive for {d}: {e}" and None. tar_subdirectories archives every immediate subdirectory of the base directory and returns the created tar paths.
- process_files: empty list -> loguru warning "No files found to {operation}" and (0, 0); otherwise prints "Processing {n} files with 8 workers", builds (path, operation, remove_original) tuples, and runs a multiprocessing.Pool of 8 with one apply_async(process_file_worker, ...) per file, collecting results in submission order; unsuccessful results and worker exceptions increment the failure count with loguru error lines; the pool is closed and joined in a finally block. Returns (successes, failures).
- main: loguru handlers are replaced with a stderr sink at DEBUG when verbose else INFO. Missing or non-directory target -> error log "Directory not found: {d}" and exit 1. Prints "Starting {op} operation on {dir}" and "Remove original: {bool}, Recursive: {bool}". With -t and -c, tars subdirectories first ("Tarring subdirectories...", then "Created {n} tar archives"). Collects files; none -> warning and exit 0. After processing prints "Found {n} files to {op}" beforehand and "Completed {op} operation", "Success: {n}, Failed: {m}" afterward; exit 1 when any failure occurred, else 0.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python. No __future__ import.
- Stdlib: argparse, pathlib, shutil, sys, typing; tarfile, cramjam, loguru, and multiprocessing imported lazily inside the functions that use them.
- Third-party: cramjam (snappy.compress and snappy.decompress accept bytes and return buffer objects that must be wrapped with bytes()) and loguru (logger.error with f-strings).
"""

import argparse
from pathlib import Path
import shutil
import sys
from typing import Any, Tuple


COMPRESSED_EXT: str = ".snappy"
POOL_SIZE: int = 8


def compress_file(path: Path, remove_original: bool = True) -> tuple[bool, str]:
    import cramjam  # type: ignore[import-untyped]
    from loguru import logger

    try:
        compressed_path: Path = path.with_suffix(path.suffix + COMPRESSED_EXT)
        with open(path, "rb") as f:
            data: bytes = f.read()
        compressed_data: bytes = bytes(cramjam.snappy.compress(data))
        with open(compressed_path, "wb") as f:
            f.write(compressed_data)
        if remove_original:
            path.unlink()
        original_size: int = len(data)
        compressed_size: int = len(compressed_data)
        ratio: float = (compressed_size / original_size * 100) if original_size > 0 else 0.0
        print(f"Compressed: {path} -> {compressed_path} ({original_size} -> {compressed_size} bytes, {ratio:.1f}%)")
        return True, f"Compressed {path.name}"
    except Exception as e:
        logger.error(f"Error compressing {path}: {e!s}")
        return False, str(e)


def decompress_file(path: Path, remove_original: bool = True) -> tuple[bool, str]:
    import cramjam  # type: ignore[import-untyped]
    from loguru import logger

    try:
        if path.suffix != COMPRESSED_EXT:
            return False, f"File {path} doesn't have {COMPRESSED_EXT} extension"
        output_path: Path = path.with_suffix("")
        with open(path, "rb") as f:
            compressed_data: bytes = f.read()
        decompressed_data: bytes = bytes(cramjam.snappy.decompress(compressed_data))
        with open(output_path, "wb") as f:
            f.write(decompressed_data)
        if remove_original:
            path.unlink()
        print(f"Decompressed: {path} -> {output_path} ({len(compressed_data)} -> {len(decompressed_data)} bytes)")
        return True, f"Decompressed {path.name}"
    except Exception as e:
        logger.error(f"Error decompressing {path}: {e!s}")
        return False, str(e)


def process_file_worker(args: tuple[Path, str, bool]) -> tuple[bool, str]:
    path, operation, remove_original = args
    if operation == "compress":
        return compress_file(path, remove_original)
    if operation == "decompress":
        return decompress_file(path, remove_original)
    return False, f"Unknown operation: {operation}"


def find_files(directory: Path, operation: str, recursive: bool = True) -> list[Path]:
    files: list[Path] = []
    if operation == "compress":
        pattern: str = "**/*" if recursive else "*"
        for path in directory.glob(pattern):
            if path.is_file() and path.suffix != COMPRESSED_EXT:
                files.append(path)
    else:
        pattern = f"**/*{COMPRESSED_EXT}" if recursive else f"*{COMPRESSED_EXT}"
        for path in directory.glob(pattern):
            if path.is_file():
                files.append(path)
    return files


def create_tar_archive(directory: Path, remove_original: bool = True) -> Path | None:
    import tarfile
    from loguru import logger

    try:
        tar_path: Path = directory.with_suffix(".tar")
        print(f"Creating tar archive: {tar_path}")
        with tarfile.open(tar_path, "w") as tar:
            tar.add(directory, arcname=directory.name)
        if remove_original:
            shutil.rmtree(directory)
            print(f"Removed original directory: {directory}")
        print(f"Created tar archive: {tar_path}")
        return tar_path
    except Exception as e:
        logger.error(f"Error creating tar archive for {directory}: {e!s}")
        return None


def tar_subdirectories(base_dir: Path, remove_original: bool = True) -> list[Path]:
    tar_files: list[Path] = []
    for item in base_dir.iterdir():
        if item.is_dir():
            tar_path: Path | None = create_tar_archive(item, remove_original)
            if tar_path is not None:
                tar_files.append(tar_path)
    return tar_files


def process_files(paths: list[Path], operation: str, remove_original: bool = True) -> tuple[int, int]:
    import multiprocessing
    from loguru import logger

    if not paths:
        logger.warning(f"No files found to {operation}")
        return 0, 0

    print(f"Processing {len(paths)} files with {POOL_SIZE} workers")
    success_count: int = 0
    failure_count: int = 0

    args_list: list[tuple[Path, str, bool]] = [(fp, operation, remove_original) for fp in paths]

    pool: multiprocessing.pool.Pool = multiprocessing.Pool(processes=POOL_SIZE)
    try:
        async_results: list[tuple[Path, Any]] = [
            (args[0], pool.apply_async(process_file_worker, (args,))) for args in args_list
        ]
        for path, async_result in async_results:
            try:
                success, message = async_result.get()
                if success:
                    success_count += 1
                else:
                    failure_count += 1
                    logger.error(f"Failed to process {path}: {message}")
            except Exception as e:
                failure_count += 1
                logger.error(f"Error processing {path}: {e!s}")
    finally:
        pool.close()
        pool.join()

    return success_count, failure_count


def parse_args() -> argparse.Namespace:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Compress or decompress files recursively using Snappy (cramjam)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python snappy_tool.py -c .
  python snappy_tool.py -d /path/to/directory
  python snappy_tool.py -c -t .
  python snappy_tool.py -c --keep-original .
        """,
    )
    parser.add_argument("directory", type=str, help="Directory to process")
    group: argparse._MutuallyExclusiveGroup = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("-c", "--compress", action="store_true", help="Compress files")
    group.add_argument("-d", "--decompress", action="store_true", help="Decompress files")
    parser.add_argument("-t", "--tar", action="store_true", help="Tar subdirectories first before compression")
    parser.add_argument("--keep-original", action="store_true", help="Keep original files (default: remove them)")
    parser.add_argument("--no-recursive", action="store_true", help="Do not process subdirectories recursively")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable verbose logging")
    return parser.parse_args()


def main() -> int:
    from loguru import logger

    args: argparse.Namespace = parse_args()

    if args.verbose:
        logger.remove()
        logger.add(sys.stderr, level="DEBUG")
    else:
        logger.remove()
        logger.add(sys.stderr, level="INFO")

    base_dir: Path = Path(args.directory)
    if not base_dir.exists() or not base_dir.is_dir():
        logger.error(f"Directory not found: {base_dir}")
        return 1

    remove_original: bool = not args.keep_original
    operation: str = "compress" if args.compress else "decompress"
    recursive: bool = not args.no_recursive

    print(f"Starting {operation} operation on {base_dir}")
    print(f"Remove original: {remove_original}, Recursive: {recursive}")

    if args.tar and args.compress:
        print("Tarring subdirectories...")
        tar_files: list[Path] = tar_subdirectories(base_dir, remove_original)
        print(f"Created {len(tar_files)} tar archives")

    files_to_process: list[Path] = find_files(base_dir, operation, recursive)

    if not files_to_process:
        logger.warning(f"No files found to {operation}")
        return 0

    print(f"Found {len(files_to_process)} files to {operation}")

    success_count: int
    failure_count: int
    success_count, failure_count = process_files(files_to_process, operation, remove_original)

    print(f"Completed {operation} operation")
    print(f"Success: {success_count}, Failed: {failure_count}")

    return 1 if failure_count > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
