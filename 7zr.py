#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI tool that compresses and decompresses the files and folders of the current directory with 7-Zip (py7zr) at maximum LZMA2 settings, using a parallel worker pool, and deletes originals only when space is actually saved.

## Goal
Operates solely on the current working directory. Compression mode packs every eligible top-level file into a sibling name-with-.7z archive and every top-level directory into a sibling directory.7z archive; decompression mode extracts every top-level .7z archive to a same-named file or directory and removes the archive. Progress and totals are printed to stdout; status messages go through loguru. Exit status is 0 normally and 1 on interrupt or unexpected error.

## Interface
Constants:
- MAX_WORKERS = 8, multiprocessing pool size
- CHUNK_SIZE = 524288, threshold between in-memory and chunked compression
- SMALL_FILE_THRESHOLD = 32768, chunk granularity used by chunked compression
- TEMP_DIR = Path(tempfile.gettempdir()) / "py7zr_temp"
- SEVENZ_SETTINGS: dict with filters [{"id": py7zr.FILTER_LZMA2, "preset": 9}], dictionary_size 256 MiB, solid True, header_compression True, block_size 4 MiB
- COMPRESSED_EXTENSIONS: (".7z", ".xz", ".gz", ".bz2", ".br", ".zst", ".zip", ".rar")
- _RGLIB_SKIP_DIRS: set of directory names pruned by rglob (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle)

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive scandir-based glob that never follows symlinks, prunes skip_dirs (default _RGLIB_SKIP_DIRS); patterns containing a slash delegate to Path.rglob; returns every entry (files and directories) whose name matches the fnmatch pattern.
- fsz(size: float) -> str: human-readable size, two decimals, units B through PB.
- should_compress(path: Path) -> bool
- get_files(directory: Path, mode: str = "compress") -> list[Path]: mode "compress" yields sorted eligible files, "decompress" yields sorted top-level .7z files; symlinks never included.
- get_dirs(directory: Path) -> list[Path]: sorted non-symlink subdirectories.
- decompress_file(path: Path) -> bool (unreferenced utility, see Known Issues).
- compress_in_memory(infile: Path, outfile: Path) -> bool
- compress_chunk(data: bytes, chunk_id: int, temp_dir: Path) -> Path (pool worker, module-level picklable).
- compress_chunked(in_path: Path, out_path: Path, file_size: int) -> bool
- async compress_folder_async(folder_path: Path, output_path: Path) -> bool
- compress_file(path: Path) -> tuple[bool, int, int]
- async process_compress() -> None; async process_decompress() -> None; async main_async(mode: str = "compress") -> None
- _build_parser() -> argparse.ArgumentParser; main() -> None

CLI contract (prog name is the script name, RawDescriptionHelpFormatter with an epilog listing examples and the 7-Zip settings): mutually exclusive group with -c/--compress (store_true; compression is the default when neither flag is given) and -d/--decompress (store_true). No positionals; all work targets the current directory.

## Behavior & Invariants
Eligibility (should_compress): a regular non-symlink file whose suffix is not in COMPRESSED_EXTENSIONS and whose size is at least 1024 bytes; any OSError or PermissionError means not compressible.

Every archive is created with LZMA2 preset 9 filters, a 256 MiB dictionary, solid mode and header compression (block_size is recorded in SEVENZ_SETTINGS but not passed to SevenZipFile).

In-memory path (files smaller than CHUNK_SIZE): the whole file is read; an empty file fails. A named temporary file with a .7z suffix receives the archive (arcname is the bare file name); the archive bytes are then written to the destination and the temporary file is always removed. OSError, MemoryError and py7zr.Bad7zFile are caught, logged and return False.

Chunked path (files CHUNK_SIZE or larger): a per-file work directory TEMP_DIR/compress_<stem> is created. The file is memory-mapped read-only and split into ceil(file_size / SMALL_FILE_THRESHOLD) chunks; every chunk is submitted with apply_async to a lazily created shared multiprocessing.Pool of MAX_WORKERS processes. The worker writes chunk_NNNNNN.bin (six-digit zero-padded id) into the work directory, compresses it to chunk_NNNNNN.7z (arcname the bare chunk name) and removes the .bin file. Results are collected in submission order; any chunk failure is logged and fails the whole file. The final destination archive then contains every chunk archive as an entry named chunk_NNNNNN.7z. The work directory is removed on every outcome. Note the chunk slice size is SMALL_FILE_THRESHOLD (32 KiB), not CHUNK_SIZE.

Folder path: compression runs in the default asyncio executor via writeall(folder, arcname=folder name). A missing output is a failure. The original size is the sum of rglob(folder, "*") regular file sizes. When the archive is smaller than the source tree, the folder is deleted recursively and the saved percentage is printed; otherwise a "did not save space" warning is logged and the archive is deleted. Any exception deletes a partially written archive and returns False.

compress_file: destination is the source name with its suffix kept and .7z appended (foo.txt becomes foo.txt.7z). An existing destination skips the file with a message. A zero-size file is skipped. After success: a zero-byte archive is deleted and counted as failure; an archive not smaller than the source is deleted with a "no space saved" warning; otherwise the source file is deleted and (True, original, compressed) is returned. Every failure returns (False, 0, 0). OSError, PermissionError and py7zr.Bad7zFile are caught and logged.

Compression pass: creates TEMP_DIR, prints a fixed settings banner (format, filter, dictionary, solid, header compression, block size, workers, chunk size), compresses each subdirectory first with a per-directory success or error log, then each eligible file behind an [i/n] progress line, and prints totals (original, compressed, saved bytes and percent) when at least one file succeeded, else a "no files were successfully compressed" error.

Decompression pass: for each sorted top-level .7z, if the target name already exists the archive is skipped with a warning; otherwise extractall into the target, measure its size (single file or recursive rglob sum), print progress and delete the archive. Totals are printed when at least one archive succeeded, else an error.

main: maps the flags to a mode (decompress only when -d is given), runs the asyncio entry, turns KeyboardInterrupt and unexpected exceptions into exit status 1 with a log line, and always shuts the pool down (close, join, reset to None).

## Constraints
; from __future__ import annotations. Stdlib: argparse, asyncio, fnmatch, mmap, multiprocessing.Pool, os, pathlib, shutil, sys, tempfile, typing (Any, Final). Third-party: py7zr (SevenZipFile read/write/extractall/writeall, Bad7zFile, FILTER_LZMA2) and loguru (logger imported inside every function that logs; default stderr sink). Pool workers must be top-level picklable functions; loguru imports stay inside functions so pool workers never trigger logging setup at import time.

## Known Issues
- decompress_file is implemented but never called; the decompression pass does its own inline extraction. Specify it as a working utility (open the archive, extract into a temp dir, move the extracted entry named like the destination into place, print and unlink) or omit it; it must not participate in the main flow.
- The narrative claims 512 KiB chunks, but chunked compression slices at SMALL_FILE_THRESHOLD (32 KiB); CHUNK_SIZE only selects between in-memory and chunked modes. Keep the implemented behavior.
"""

from __future__ import annotations
import argparse
import asyncio
from fnmatch import fnmatchcase
import mmap
from multiprocessing import Pool
import os
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any, Final

import py7zr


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
CHUNK_SIZE: Final[int] = 524288
SMALL_FILE_THRESHOLD: Final[int] = 32768
TEMP_DIR: Final[Path] = Path(tempfile.gettempdir()) / "py7zr_temp"
SEVENZ_SETTINGS: Final[dict[str, Any]] = {
    "filters": [{"id": py7zr.FILTER_LZMA2, "preset": 9}],
    "dictionary_size": 256 * 1024 * 1024,
    "solid": True,
    "header_compression": True,
    "block_size": 4 * 1024 * 1024,
}
COMPRESSED_EXTENSIONS: Final[tuple[str, ...]] = (".7z", ".xz", ".gz", ".bz2", ".br", ".zst", ".zip", ".rar")

_POOL: Pool | None = None


def fsz(size: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024.0:
            return f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{size:.2f} PB"


def _get_pool() -> Pool:
    global _POOL
    if _POOL is None:
        _POOL = Pool(processes=MAX_WORKERS)
    return _POOL


def _close_pool() -> None:
    global _POOL
    if _POOL is not None:
        _POOL.close()
        _POOL.join()
        _POOL = None


def should_compress(path: Path) -> bool:
    try:
        if not path.is_file() or path.is_symlink():
            return False
        if path.suffix in COMPRESSED_EXTENSIONS:
            return False
        size = path.stat().st_size
        return size >= 1024
    except (OSError, PermissionError):
        return False


def get_files(directory: Path, mode: str = "compress") -> list[Path]:
    if mode == "compress":
        return sorted(p for p in directory.glob("*") if p.is_file() and not p.is_symlink() and should_compress(p))
    return sorted(p for p in directory.glob("*.7z") if p.is_file() and not p.is_symlink())


def get_dirs(directory: Path) -> list[Path]:
    return sorted(p for p in directory.glob("*") if not p.is_symlink() and p.is_dir())


def decompress_file(path: Path) -> bool:
    from loguru import logger

    if path.suffix != ".7z":
        return False
    out_path = path.with_suffix("")
    try:
        with py7zr.SevenZipFile(path, mode="r") as sevenz, tempfile.TemporaryDirectory() as tmpdir:
            sevenz.extractall(path=tmpdir)
            extracted = Path(tmpdir) / out_path.name
            if extracted.exists():
                shutil.move(str(extracted), str(out_path))
        original_size = path.stat().st_size
        decompressed_size = out_path.stat().st_size
        print(f"  ✓ Decompressed {path.name}: {fsz(original_size)} → {fsz(decompressed_size)}")
        path.unlink()
        return True
    except Exception as e:  # noqa: BLE001
        logger.error(f"  ✗ Failed to decompress {path.name}: {e}")
        return False


def compress_in_memory(infile: Path, outfile: Path) -> bool:
    from loguru import logger

    try:
        data = infile.read_bytes()
        if not data:
            return False
        with tempfile.NamedTemporaryFile(delete=False, suffix=".7z") as tmp:
            tmp_path = Path(tmp.name)
        try:
            with py7zr.SevenZipFile(
                tmp_path,
                mode="w",
                filters=SEVENZ_SETTINGS["filters"],
                dictionary_size=SEVENZ_SETTINGS["dictionary_size"],
                solid=SEVENZ_SETTINGS["solid"],
                header_compression=SEVENZ_SETTINGS["header_compression"],
            ) as sevenz:
                sevenz.write(infile, arcname=infile.name)
            compressed = tmp_path.read_bytes()
            outfile.write_bytes(compressed)
            return True
        finally:
            tmp_path.unlink(missing_ok=True)
    except (OSError, MemoryError, py7zr.Bad7zFile) as e:
        logger.error(f"Memory compression failed for {infile.name}: {e}")
        return False


def compress_chunk(data: bytes, chunk_id: int, temp_dir: Path) -> Path:
    chunk_path = temp_dir / f"chunk_{chunk_id:06d}.bin"
    compressed_path = temp_dir / f"chunk_{chunk_id:06d}.7z"
    try:
        chunk_path.write_bytes(data)
        with py7zr.SevenZipFile(
            compressed_path,
            mode="w",
            filters=SEVENZ_SETTINGS["filters"],
            dictionary_size=SEVENZ_SETTINGS["dictionary_size"],
            solid=SEVENZ_SETTINGS["solid"],
            header_compression=SEVENZ_SETTINGS["header_compression"],
        ) as sevenz:
            sevenz.write(chunk_path, arcname=chunk_path.name)
        return compressed_path
    except Exception as e:  # noqa: BLE001
        raise Exception(f"Chunk {chunk_id} compression failed: {e}") from e
    finally:
        if chunk_path.exists():
            chunk_path.unlink()


def compress_chunked(in_path: Path, out_path: Path, file_size: int) -> bool:
    from loguru import logger

    temp_dir = TEMP_DIR / f"compress_{in_path.stem}"
    temp_dir.mkdir(parents=True, exist_ok=True)
    try:
        chunk_count = (file_size + SMALL_FILE_THRESHOLD - 1) // SMALL_FILE_THRESHOLD
        compressed_paths: list[Path | None] = [None] * chunk_count
        pool = _get_pool()
        async_results = []
        with in_path.open("rb") as fin, mmap.mmap(fin.fileno(), length=0, access=mmap.ACCESS_READ) as mm:
            for i in range(chunk_count):
                start = i * SMALL_FILE_THRESHOLD
                end = min((i + 1) * SMALL_FILE_THRESHOLD, file_size)
                chunk = mm[start:end]
                async_results.append(pool.apply_async(compress_chunk, (chunk, i, temp_dir)))
            for i, result in enumerate(async_results):
                try:
                    compressed_paths[i] = result.get()
                except Exception as e:  # noqa: BLE001
                    logger.error(f"Chunk {i} compression failed: {e}")
                    return False
        with py7zr.SevenZipFile(
            out_path,
            mode="w",
            filters=SEVENZ_SETTINGS["filters"],
            dictionary_size=SEVENZ_SETTINGS["dictionary_size"],
            solid=SEVENZ_SETTINGS["solid"],
            header_compression=SEVENZ_SETTINGS["header_compression"],
        ) as sevenz:
            for compressed_path in compressed_paths:
                if compressed_path is not None and compressed_path.exists():
                    sevenz.write(compressed_path, arcname=compressed_path.name)
        return True
    except (OSError, MemoryError, py7zr.Bad7zFile) as e:
        logger.error(f"Chunked compression failed for {in_path.name}: {e}")
        return False
    finally:
        if temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)


async def compress_folder_async(folder_path: Path, output_path: Path) -> bool:
    from loguru import logger

    loop = asyncio.get_running_loop()

    def compress() -> None:
        with py7zr.SevenZipFile(
            output_path,
            mode="w",
            filters=SEVENZ_SETTINGS["filters"],
            dictionary_size=SEVENZ_SETTINGS["dictionary_size"],
            solid=SEVENZ_SETTINGS["solid"],
            header_compression=SEVENZ_SETTINGS["header_compression"],
            recursive=True,
        ) as sevenz:
            sevenz.writeall(folder_path, arcname=folder_path.name)

    try:
        await loop.run_in_executor(None, compress)
        if not output_path.exists():
            return False
        original_size = sum(f.stat().st_size for f in rglob(folder_path, "*") if f.is_file())
        compressed_size = output_path.stat().st_size
        if compressed_size < original_size:
            await loop.run_in_executor(None, shutil.rmtree, folder_path)
            reduction = (original_size - compressed_size) / original_size * 100
            print(f"  ✓ Compressed archive: {reduction:.1f}% saved ({fsz(original_size)} → {fsz(compressed_size)})")
            return True
        logger.warning("  ✗ Archive compression didn't save space")
        output_path.unlink()
        return False
    except Exception as e:  # noqa: BLE001
        logger.error(f"Failed to compress folder {folder_path.name}: {e}")
        if output_path.exists():
            output_path.unlink()
        return False


def compress_file(path: Path) -> tuple[bool, int, int]:
    from loguru import logger

    out_path = path.with_suffix(path.suffix + ".7z")
    if out_path.exists():
        print(f"Skipping {path.name} - output already exists")
        return False, 0, 0
    try:
        original_size = path.stat().st_size
        if not original_size:
            return False, 0, 0
        if original_size < CHUNK_SIZE:
            success = compress_in_memory(path, out_path)
        else:
            success = compress_chunked(path, out_path, original_size)
        if success and out_path.exists():
            compressed_size = out_path.stat().st_size
            if compressed_size == 0:
                logger.warning(f"Compressed file empty for {path.name}")
                out_path.unlink()
                return False, 0, 0
            if compressed_size < original_size:
                path.unlink()
                reduction = (original_size - compressed_size) / original_size * 100
                print(f"  ✓ {path.name}: {reduction:.1f}% saved ({fsz(original_size)} → {fsz(compressed_size)})")
                return True, original_size, compressed_size
            logger.warning(f"  ✗ {path.name}: No space saved, removing compressed file")
            out_path.unlink()
            return False, 0, 0
        return False, 0, 0
    except (OSError, PermissionError, py7zr.Bad7zFile) as e:
        logger.error(f"  ✗ Failed to compress {path.name}: {e}")
        return False, 0, 0


async def process_compress() -> None:
    from loguru import logger

    cwd = Path.cwd()
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    print("\n🔧 7-Zip Compression Settings:")
    print("   Format: 7z")
    print("   Filter: LZMA2 (preset 9 - maximum)")
    print("   Dictionary size: 256 MB")
    print("   Solid compression: Yes")
    print("   Header compression: Yes")
    print("   Block size: 4 MB")
    print(f"   Parallel workers: {MAX_WORKERS}")
    print(f"   Chunk size: {fsz(CHUNK_SIZE)}")

    dirs_to_compress = get_dirs(cwd)
    if dirs_to_compress:
        print(f"\n📁 Compressing {len(dirs_to_compress)} directories...")
        for dir_path in dirs_to_compress:
            relative_path = dir_path.relative_to(cwd)
            print(f"\n  Processing {relative_path}...")
            output_path = dir_path.parent / f"{dir_path.name}.7z"
            if await compress_folder_async(dir_path, output_path):
                logger.success(f"  ✓ Successfully compressed {relative_path} to {dir_path.name}.7z")
            else:
                logger.error(f"  ✗ Failed to compress {relative_path}")

    files_to_compress = get_files(cwd, mode="compress")
    if not files_to_compress:
        print("\n📄 No files to compress")
        return

    print(f"\n📄 Compressing {len(files_to_compress)} files with 7-Zip max compression...")
    total_original = 0
    total_compressed = 0
    successful = 0
    for i, path in enumerate(files_to_compress, 1):
        print(f"\n[{i}/{len(files_to_compress)}] {path.name}")
        success, orig_size, comp_size = compress_file(path)
        if success:
            successful += 1
            total_original += orig_size
            total_compressed += comp_size

    if successful > 0:
        savings = total_original - total_compressed
        savings_percent = savings / total_original * 100
        logger.success(f"\n{'=' * 40}")
        logger.success(f"✅ Compressed {successful}/{len(files_to_compress)} files")
        print(f"📊 Original size:  {fsz(total_original)}")
        print(f"📦 Compressed size: {fsz(total_compressed)}")
        print(f"💾 Space saved:    {fsz(savings)} ({savings_percent:.1f}%)")
        logger.success(f"{'=' * 40}")
    elif files_to_compress:
        logger.error("\n❌ No files were successfully compressed")


async def process_decompress() -> None:
    from loguru import logger

    cwd = Path.cwd()
    files_to_decompress = get_files(cwd, mode="decompress")
    if not files_to_decompress:
        print("\n📄 No .7z files to decompress")
        return

    print(f"\n📄 Decompressing {len(files_to_decompress)} 7-Zip archives...")
    total_original = 0
    total_decompressed = 0
    successful = 0
    for i, path in enumerate(files_to_decompress, 1):
        print(f"\n[{i}/{len(files_to_decompress)}] {path.name}")
        try:
            with py7zr.SevenZipFile(path, mode="r") as sevenz:
                out_path = path.with_suffix("")
                original_size = path.stat().st_size
                total_original += original_size
                if out_path.exists():
                    logger.warning("  Output already exists, skipping...")
                    continue
                sevenz.extractall(path=out_path)
                if out_path.is_file():
                    decompressed_size = out_path.stat().st_size
                else:
                    decompressed_size = sum(f.stat().st_size for f in rglob(out_path, "*") if f.is_file())
                total_decompressed += decompressed_size
                print(f"  ✓ Decompressed {path.name}: {fsz(original_size)} → {fsz(decompressed_size)}")
                path.unlink()
                successful += 1
        except Exception as e:  # noqa: BLE001
            logger.error(f"  ✗ Failed to decompress {path.name}: {e}")

    if successful > 0:
        logger.success(f"\n{'=' * 40}")
        logger.success(f"✅ Decompressed {successful}/{len(files_to_decompress)} archives")
        print(f"📦 Compressed size:   {fsz(total_original)}")
        print(f"📊 Decompressed size: {fsz(total_decompressed)}")
        logger.success(f"{'=' * 40}")
    elif files_to_decompress:
        logger.error("\n❌ No files were successfully decompressed")


async def main_async(mode: str = "compress") -> None:
    from loguru import logger

    if mode == "compress":
        await process_compress()
    elif mode == "decompress":
        await process_decompress()
    else:
        logger.error(f"Unknown mode: {mode}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=("Multi-threaded 7-Zip compression/decompression tool (max compression)"),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s -c
  %(prog)s -d
  %(prog)s
7-Zip Settings:
  - Format: 7z with LZMA2
  - Compression level: 9 (maximum)
  - Dictionary size: 256 MB
  - Solid compression: Enabled
  - Header compression: Enabled
        """,
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("-c", "--compress", action="store_true", help="Compress files and folders with 7-Zip (default)")
    group.add_argument("-d", "--decompress", action="store_true", help="Decompress .7z files")
    return parser


def main() -> None:
    from loguru import logger

    parser = _build_parser()
    args = parser.parse_args()
    mode = "decompress" if args.decompress else "compress"
    try:
        asyncio.run(main_async(mode))
    except KeyboardInterrupt:
        logger.warning("\n\n⚠️  Interrupted by user")
        sys.exit(1)
    except Exception as e:  # noqa: BLE001
        logger.error(f"\n❌ Unexpected error: {e}")
        sys.exit(1)
    finally:
        _close_pool()


if __name__ == "__main__":
    raise SystemExit(main())
