#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement brer, a multi-processed Brotli compression/decompression CLI for Termux that operates on the current working directory: compress eligible top-level files to .br (in memory or chunked through an 8-process pool) and whole directories to .tar.br (removing sources on success), and decompress .br files and .tar.br archives back, always deleting compressed inputs after success and keeping outputs only when they save space.

## Goal
Runs on Termux/Android. Default mode compresses; -d switches to decompress. Compression: every top-level non-symlink directory becomes name.tar.br (tar of the directory plus Brotli at maximum quality), the source directory is removed when the archive saved space; every eligible top-level file becomes name.origext.br, original unlinked only when the output is smaller. Decompression: every top-level .tar.br is Brotli-decompressed to a tar, extracted into a directory named after the archive stem, and both intermediates removed; every remaining top-level .br file is decompressed in memory to its stem and the .br removed. Exit 0 on normal completion (even when nothing matched); exit 1 on Ctrl-C (warning "Interrupted by user") or unexpected error (error "Unexpected error: {e}"); the worker pool is shut down in a finally block.

## Interface
Constants (all Final): MAX_WORKERS = 8; CHUNK_SIZE = 524288 (512 KiB, in-memory vs chunked threshold); CHUNK_SIZE_SMALL = 32768 (32 KiB chunked unit); BROTLI_QUALITY = 11; BROTLI_LGWIN = 24; MIN_COMPRESS_SIZE = 1024; _POOL module-global, initially None.
Functions:
- rglob(root, pattern="*", skip_dirs=None): recursive fnmatch glob over os.scandir; never follows symlinks; skips directories named in skip_dirs (default _RGLIB_SKIP_DIRS: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); unreadable directories are silently skipped; slashed patterns delegate to pathlib rglob.
- fsz(size: int) -> str: human-readable size; exact integer bytes below 1 KiB ("512B"), otherwise one decimal with KB, MB, GB, TB units (binary 1024 steps).
- get_pool() -> Pool: lazily creates multiprocessing.Pool(processes=MAX_WORKERS) cached in _POOL. shutdown_pool() -> None: closes, joins, resets it.
- compress_chunk(data: bytes) -> bytes: brotli.compress(data, quality=11, lgwin=24, mode=brotli.MODE_GENERIC); the pool worker entry point.
- decompress_file(path: Path) -> bool: only .br suffixes; reads all bytes (empty input returns False), brotli.decompress, writes path.with_suffix(""), prints a check-mark line "  Decompressed {name}: {in size} to {out size}" with fsz sizes, unlinks the .br, returns True; failures log "  Failed to decompress {name}: {e}" and return False.
- compress_in_memory(infile: Path, outfile: Path) -> bool: whole-file brotli.compress at max quality; empty input returns False; output written in one write_bytes. Errors (OSError, MemoryError, brotli.error) log "Memory compression failed for {name}: {e}".
- compress_chunked(in_path: Path, out_path: Path, file_size: int) -> bool: mmap-reads the input in 32 KiB slices, submits each to the pool with apply_async(compress_chunk), collects results in submission order (any chunk failure logs "Chunk {idx} compression failed: {e}" and aborts with False), writes the concatenated chunks to out_path opened with 1 MiB buffering; returns True only when every chunk succeeded. OSError/MemoryError/brotli.error log "Chunked compression failed for {name}: {e}".
- create_tar_archive(source_dir: Path, output_path: Path) -> bool: tarfile at output_path containing every regular file found by rglob(source_dir, "*"), each stored under its path relative to source_dir.parent.
- compress_tar_to_br(tar_path: Path, br_path: Path) -> bool: tar under CHUNK_SIZE compresses in memory, otherwise chunked; empty output warns and is removed; when the .br is smaller the .tar is unlinked, a check-mark line reports the true saved percentage and sizes, True is returned; when no space is saved the .br is removed, a warning says the .tar is kept, False is returned.
- compress_folder_async(folder_path: Path, output_base_name: str) -> bool: async; prints "  Creating tar archive...", runs create_tar_archive in the default executor, prints "  Compressing tar archive with Brotli (max quality)...", runs compress_tar_to_br; on success removes the source directory with shutil.rmtree (via the executor) and returns True; any exception logs "Failed to compress folder {name}: {e}" and removes leftover tar/br files.
- compress_file(path: Path) -> tuple[bool, int, int]: output path is path with ".br" appended to the existing suffix; existing output prints "Skipping {name} - output already exists" and returns (False, 0, 0); empty files likewise; under CHUNK_SIZE compresses in memory else chunked; empty output warns and is removed; smaller output unlinks the original, prints a check-mark line "{name}: {percent:.1f}% saved ({orig} to {comp})" and returns (True, original, compressed); larger-or-equal output prints a cross-mark line "{name}: No space saved, removing compressed file", unlinks the output, returns (False, 0, 0); OSError/PermissionError/brotli.error log "  Failed to compress {name}: {e}".
- should_compress(path: Path) -> bool: regular non-symlink file whose suffix is none of .br .xz .gz .bz2 .7z .zip .tar and whose size is at least MIN_COMPRESS_SIZE; stat errors return False.
- get_files(directory: Path, mode: str = "compress") -> list[Path]: top-level glob only; compress mode yields non-symlink files passing should_compress; decompress mode yields non-symlink *.br files.
- get_dirs(directory: Path) -> list[Path]: top-level non-symlink directories.
- extract_tar_archive(tar_path: Path, extract_dir: Path) -> bool: tarfile extractall into extract_dir; errors log "  Failed to extract tar archive: {e}".
- process_compress() -> None (async); process_decompress() -> None (async); main_async(mode: str = "compress") -> None (async dispatcher; unknown modes log an error); main() -> None.
CLI (ArgumentParser, description "Multi-processed Brotli compression/decompression tool (max compression)", RawDescriptionHelpFormatter, epilog with usage examples and Brotli settings): mutually exclusive -c/--compress (store_true, default behavior) and -d/--decompress (store_true). Entry: if __name__ == "__main__": raise SystemExit(main()).

## Behavior & Invariants
Compression pass:
- Settings banner: a wrench-emoji-headed "Brotli Compression Settings:" block listing Quality 11/11 (maximum), Window size 16MB, Workers 8, and the chunk size via fsz.
- Directories first, sorted: banner "Compressing {n} directories..."; per directory "  Processing {relative path}..." then the folder coroutine with output base str(parent/name); success prints "  Successfully compressed {rel} to {name}.tar.br", failure logs a cross-mark error line. The source directory tree is deleted after a space-saving archive.
- Files next: none prints "No files to compress" (page emoji prefix); otherwise a banner announces the count, and each sorted file is processed as "[{i}/{n}] {name}" through compress_file; totals accumulate only successful pairs.
- Summary when at least one file succeeded: 40-equals rule, "Compressed {successful}/{n} files", original size, compressed size, and space saved with true percentage (one decimal), sizes via fsz; when files existed but none succeeded an error line says so.
Decompression pass:
- Archive phase: top-level *.tar.br, sorted, banner "Decompressing {n} archives..."; each announced, Brotli-decompressed to name.tar, extracted into directory name (the archive stem without extensions) via the executor, then the tar and the archive are unlinked and a check-mark line confirms; extraction failure logs a cross-mark line; any exception logs "  Failed to decompress {name}: {e}" and removes the leftover tar.
- File phase: top-level .br files; names whose suffix list is exactly [.tar, .br] are excluded (handled by the archive phase); none prints "No .br files to decompress"; each is processed "[{i}/{n}] {name}" with decompress_file, which deletes the .br and restores the original bytes; totals mirror the compression summary (compressed size, decompressed size).
- Pool discipline: the pool is created lazily on first chunked compression, reused across files, and always closed/joined in main's finally; chunk compression is the only pooled work (tar, rmtree, extraction run in the asyncio default executor).
- Logging uses loguru for all errors and warnings; stdout prints carry progress and success lines; markers are check/cross glyphs for success/failure and decorative emoji prefixes for banners.

## Constraints
- ; from __future__ import annotations; full type annotations in the source style.
- Stdlib: argparse, asyncio, fnmatch.fnmatchcase, mmap, multiprocessing.Pool, os, pathlib.Path, shutil, sys, tarfile (lazy import).
- Third-party as used: brotli (compress with quality/lgwin/mode, decompress, error exception type, MODE_GENERIC; imported lazily inside every function that uses it, including pool workers); loguru (logger.error/warning).
- Keep: the scandir-based rglob, top-level-only file and directory discovery (directory.glob("*"), no recursion for targets), the 512 KiB in-memory threshold with 32 KiB pooled chunks, the mmap chunked path, the delete-original-only-when-smaller policy, and the tar-then-brotli folder pipeline with rmtree on success.

## Known Issues
- A failed chunked compression aborts without removing the partially written output file, so the next run reports "output already exists" forever. Intended behavior: unlink the partial output when chunked compression fails.
- Decompression totals accumulate the compressed size of files that later fail to decompress (the size is added before the attempt), so the summary can overstate input sizes; intended: count only successful items.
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
CHUNK_SIZE: Final[int] = 524288
CHUNK_SIZE_SMALL: Final[int] = 32768
BROTLI_QUALITY: Final[int] = 11
BROTLI_LGWIN: Final[int] = 24
MIN_COMPRESS_SIZE: Final[int] = 1024

_POOL: Pool | None = None


def fsz(size: int) -> str:
    value: float = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            return f"{value:.1f}{unit}" if unit != "B" else f"{int(value)}B"
        value /= 1024.0
    return f"{value:.1f}TB"


def get_pool() -> Pool:
    global _POOL
    if _POOL is None:
        _POOL = Pool(processes=MAX_WORKERS)
    return _POOL


def compress_chunk(data: bytes) -> bytes:
    import brotli

    return brotli.compress(data, quality=BROTLI_QUALITY, lgwin=BROTLI_LGWIN, mode=brotli.MODE_GENERIC)


def decompress_file(path: Path) -> bool:
    import brotli
    from loguru import logger

    if path.suffix != ".br":
        return False
    out_path: Path = path.with_suffix("")
    try:
        compressed_data: bytes = path.read_bytes()
        if not compressed_data:
            return False
        decompressed_data: bytes = brotli.decompress(compressed_data)
        out_path.write_bytes(decompressed_data)
        original_size: int = path.stat().st_size
        decompressed_size: int = out_path.stat().st_size
        print(f"  ✓ Decompressed {path.name}: {fsz(original_size)} → {fsz(decompressed_size)}")
        path.unlink()
        return True
    except Exception as e:
        logger.error(f"  ✗ Failed to decompress {path.name}: {e}")
        return False


def compress_in_memory(infile: Path, outfile: Path) -> bool:
    import brotli
    from loguru import logger

    try:
        data: bytes = infile.read_bytes()
        if not data:
            return False
        compressed: bytes = brotli.compress(data, quality=BROTLI_QUALITY, lgwin=BROTLI_LGWIN, mode=brotli.MODE_GENERIC)
        outfile.write_bytes(compressed)
        return True
    except (OSError, MemoryError, brotli.error) as e:
        logger.error(f"Memory compression failed for {infile.name}: {e}")
        return False


def compress_chunked(in_path: Path, out_path: Path, file_size: int) -> bool:
    import brotli
    from loguru import logger

    try:
        chunk_count: int = (file_size + CHUNK_SIZE_SMALL - 1) // CHUNK_SIZE_SMALL
        pool: Pool = get_pool()
        with (
            out_path.open("wb", buffering=1024 * 1024) as fout,
            in_path.open("rb") as fin,
            mmap.mmap(fin.fileno(), length=0, access=mmap.ACCESS_READ) as mm,
        ):
            async_results = []
            for i in range(chunk_count):
                start: int = i * CHUNK_SIZE_SMALL
                end: int = min((i + 1) * CHUNK_SIZE_SMALL, file_size)
                chunk: bytes = mm[start:end]
                async_results.append(pool.apply_async(compress_chunk, (chunk,)))
            results: list[bytes | None] = [None] * chunk_count
            for idx, ar in enumerate(async_results):
                try:
                    results[idx] = ar.get()
                except Exception as e:
                    logger.error(f"Chunk {idx} compression failed: {e}")
                    return False
            for compressed_chunk in results:
                if compressed_chunk:
                    fout.write(compressed_chunk)
                else:
                    return False
            return True
    except (OSError, MemoryError, brotli.error) as e:
        logger.error(f"Chunked compression failed for {in_path.name}: {e}")
        return False


def create_tar_archive(source_dir: Path, output_path: Path) -> bool:
    import tarfile
    from loguru import logger

    try:
        with tarfile.open(output_path, "w") as tar:
            for item in rglob(source_dir, "*"):
                if item.is_file():
                    arcname: Path = item.relative_to(source_dir.parent)
                    tar.add(item, arcname=str(arcname))
        return True
    except Exception as e:
        logger.error(f"  Failed to create tar archive: {e}")
        return False


def compress_tar_to_br(tar_path: Path, br_path: Path) -> bool:
    from loguru import logger

    try:
        tar_size: int = tar_path.stat().st_size
        if tar_size < CHUNK_SIZE:
            success: bool = compress_in_memory(tar_path, br_path)
        else:
            success = compress_chunked(tar_path, br_path, tar_size)
        if success and br_path.exists():
            br_size: int = br_path.stat().st_size
            if br_size == 0:
                logger.warning(f"Compressed archive empty for {tar_path.name}")
                br_path.unlink()
                return False
            if br_size < tar_size:
                tar_path.unlink()
                reduction: float = (tar_size - br_size) / tar_size * 100
                print(f"  ✓ Compressed archive: {reduction:.1f}% saved ({fsz(tar_size)} → {fsz(br_size)})")
                return True
            logger.warning("  ✗ Archive compression didn't save space, keeping .tar")
            br_path.unlink()
            return False
        return False
    except Exception as e:
        logger.error(f"  ✗ Failed to compress tar archive: {e}")
        return False


async def compress_folder_async(folder_path: Path, output_base_name: str) -> bool:
    from loguru import logger

    loop: asyncio.AbstractEventLoop = asyncio.get_running_loop()
    tar_path: Path = Path(output_base_name + ".tar")
    br_path: Path = Path(output_base_name + ".tar.br")
    try:
        print("  Creating tar archive...")
        success: bool = await loop.run_in_executor(None, create_tar_archive, folder_path, tar_path)
        if not success or not tar_path.exists():
            logger.error("  Failed to create tar archive")
            return False
        print("  Compressing tar archive with Brotli (max quality)...")
        if compress_tar_to_br(tar_path, br_path):
            await loop.run_in_executor(None, shutil.rmtree, folder_path)
            return True
        return False
    except Exception as e:
        logger.error(f"Failed to compress folder {folder_path.name}: {e}")
        if tar_path.exists():
            tar_path.unlink()
        if br_path.exists():
            br_path.unlink()
        return False


def compress_file(path: Path) -> tuple[bool, int, int]:
    import brotli
    from loguru import logger

    out_path: Path = path.with_suffix(path.suffix + ".br")
    if out_path.exists():
        print(f"Skipping {path.name} - output already exists")
        return False, 0, 0
    try:
        original_size: int = path.stat().st_size
        if not original_size:
            return False, 0, 0
        if original_size < CHUNK_SIZE:
            success: bool = compress_in_memory(path, out_path)
        else:
            success = compress_chunked(path, out_path, original_size)
        if success and out_path.exists():
            compressed_size: int = out_path.stat().st_size
            if compressed_size == 0:
                logger.warning(f"Compressed file empty for {path.name}")
                out_path.unlink()
                return False, 0, 0
            if compressed_size < original_size:
                path.unlink()
                reduction: float = (original_size - compressed_size) / original_size * 100
                print(f"  ✓ {path.name}: {reduction:.1f}% saved ({fsz(original_size)} → {fsz(compressed_size)})")
                return True, original_size, compressed_size
            print(f"  ✗ {path.name}: No space saved, removing compressed file")
            out_path.unlink()
            return False, 0, 0
        return False, 0, 0
    except (OSError, PermissionError, brotli.error) as e:
        logger.error(f"  ✗ Failed to compress {path.name}: {e}")
        return False, 0, 0


def should_compress(path: Path) -> bool:
    try:
        if not path.is_file() or path.is_symlink():
            return False
        compressed_extensions: tuple[str, ...] = (".br", ".xz", ".gz", ".bz2", ".7z", ".zip", ".tar")
        if path.suffix in compressed_extensions:
            return False
        size: int = path.stat().st_size
        return size >= MIN_COMPRESS_SIZE
    except (OSError, PermissionError):
        return False


def get_files(directory: Path, mode: str = "compress") -> list[Path]:
    if mode == "compress":
        return [p for p in directory.glob("*") if p.is_file() and not p.is_symlink() and should_compress(p)]
    return [p for p in directory.glob("*.br") if p.is_file() and not p.is_symlink()]


def get_dirs(directory: Path) -> list[Path]:
    return [p for p in directory.glob("*") if not p.is_symlink() and p.is_dir()]


def extract_tar_archive(tar_path: Path, extract_dir: Path) -> bool:
    import tarfile
    from loguru import logger

    try:
        with tarfile.open(tar_path, "r") as tar:
            tar.extractall(path=extract_dir)
        return True
    except Exception as e:
        logger.error(f"  Failed to extract tar archive: {e}")
        return False


async def process_compress() -> None:
    from loguru import logger

    cwd: Path = Path.cwd()
    print("\n🔧 Brotli Compression Settings:")
    print(f"   Quality: {BROTLI_QUALITY}/11 (maximum)")
    print("   Window size: 16MB")
    print(f"   Workers: {MAX_WORKERS}")
    print(f"   Chunk size: {fsz(CHUNK_SIZE)}")

    dirs_to_compress: list[Path] = get_dirs(cwd)
    if dirs_to_compress:
        print(f"\n📁 Compressing {len(dirs_to_compress)} directories...")
        for dir_path in sorted(dirs_to_compress):
            relative_path: Path = dir_path.relative_to(cwd)
            print(f"\n  Processing {relative_path}...")
            archive_path: str = str(dir_path.parent / dir_path.name)
            if await compress_folder_async(dir_path, archive_path):
                print(f"  ✓ Successfully compressed {relative_path} to {dir_path.name}.tar.br")
            else:
                logger.error(f"  ✗ Failed to compress {relative_path}")

    files_to_compress: list[Path] = get_files(cwd, mode="compress")
    if not files_to_compress:
        print("\n📄 No files to compress")
        return

    print(f"\n📄 Compressing {len(files_to_compress)} files with Brotli max compression...")
    total_original: int = 0
    total_compressed: int = 0
    successful: int = 0

    for i, path in enumerate(sorted(files_to_compress), 1):
        print(f"\n[{i}/{len(files_to_compress)}] {path.name}")
        success, orig_size, comp_size = compress_file(path)
        if success:
            successful += 1
            total_original += orig_size
            total_compressed += comp_size

    if successful > 0:
        savings: int = total_original - total_compressed
        savings_percent: float = savings / total_original * 100
        print(f"\n{'=' * 40}")
        print(f"✅ Compressed {successful}/{len(files_to_compress)} files")
        print(f"📊 Original size:  {fsz(total_original)}")
        print(f"📦 Compressed size: {fsz(total_compressed)}")
        print(f"💾 Space saved:    {fsz(savings)} ({savings_percent:.1f}%)")
        print(f"{'=' * 40}")
    elif files_to_compress:
        logger.error("\n❌ No files were successfully compressed")


async def process_decompress() -> None:
    import brotli
    from loguru import logger

    cwd: Path = Path.cwd()
    archives: list[Path] = [p for p in cwd.glob("*.tar.br") if p.is_file()]
    if archives:
        print(f"\n📦 Decompressing {len(archives)} archives...")
        for archive in sorted(archives):
            print(f"\n  Decompressing {archive.name}...")
            tar_path: Path | None = None
            try:
                tar_path = archive.with_suffix("")
                print("    Decompressing Brotli...")
                compressed_data: bytes = archive.read_bytes()
                tar_data: bytes = brotli.decompress(compressed_data)
                tar_path.write_bytes(tar_data)
                extract_dir: str = archive.stem
                print(f"    Extracting tar to {extract_dir}/...")
                loop: asyncio.AbstractEventLoop = asyncio.get_running_loop()
                success: bool = await loop.run_in_executor(None, extract_tar_archive, tar_path, Path(extract_dir))
                if success:
                    tar_path.unlink()
                    archive.unlink()
                    print(f"  ✓ Extracted {archive.name} to {extract_dir}/")
                else:
                    logger.error(f"  ✗ Failed to extract {archive.name}")
            except Exception as e:
                logger.error(f"  ✗ Failed to decompress {archive.name}: {e}")
                if tar_path is not None and tar_path.exists():
                    tar_path.unlink()

    files_to_decompress: list[Path] = get_files(cwd, mode="decompress")
    if not files_to_decompress:
        print("\n📄 No .br files to decompress")
        return

    files_to_decompress = [p for p in files_to_decompress if p.suffixes != [".tar", ".br"]]
    if not files_to_decompress:
        return

    print(f"\n📄 Decompressing {len(files_to_decompress)} Brotli files...")
    total_original: int = 0
    total_decompressed: int = 0
    successful: int = 0

    for i, path in enumerate(sorted(files_to_decompress), 1):
        print(f"\n[{i}/{len(files_to_decompress)}] {path.name}")
        original_size: int = path.stat().st_size
        total_original += original_size
        if decompress_file(path):
            successful += 1
            out_path: Path = path.with_suffix("")
            if out_path.exists():
                total_decompressed += out_path.stat().st_size

    if successful > 0:
        print(f"\n{'=' * 40}")
        print(f"✅ Decompressed {successful}/{len(files_to_decompress)} files")
        print(f"📦 Compressed size:   {fsz(total_original)}")
        print(f"📊 Decompressed size: {fsz(total_decompressed)}")
        print(f"{'=' * 40}")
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


def shutdown_pool() -> None:
    global _POOL
    if _POOL is not None:
        _POOL.close()
        _POOL.join()
        _POOL = None


def main() -> None:
    from loguru import logger

    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Multi-processed Brotli compression/decompression tool (max compression)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s -c
  %(prog)s -d
  %(prog)s
Brotli Settings:
  - Quality: 11/11 (maximum compression)
  - Window size: 16MB (lgwin=24)
  - Mode: Generic
        """,
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("-c", "--compress", action="store_true", help="Compress files and folders with Brotli (default)")
    group.add_argument("-d", "--decompress", action="store_true", help="Decompress .br and .tar.br files")
    args: argparse.Namespace = parser.parse_args()

    mode: str = "decompress" if args.decompress else "compress"
    try:
        asyncio.run(main_async(mode))
    except KeyboardInterrupt:
        logger.warning("\n\n⚠️  Interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.error(f"\n❌ Unexpected error: {e}")
        sys.exit(1)
    finally:
        shutdown_pool()


if __name__ == "__main__":
    raise SystemExit(main())
