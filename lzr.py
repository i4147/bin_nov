#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI tool that losslessly compresses the current directory's top-level files and folders to maximum-compression LZ4 (creating .lz4 and .tar.lz4 artifacts and deleting originals only when space was actually saved), or reverses that process in decompress mode.

## Goal
The module is a compression/decompression utility for Termux/Android that operates only on the current working directory's top level. Compress mode (default): each qualifying top-level file becomes a .lz4 file and each top-level directory becomes a .tar.lz4 archive; originals are removed only when compression actually saved space. Decompress mode: each top-level .tar.lz4 archive is decompressed to a tar file, extracted into a directory, and cleaned up; each remaining top-level .lz4 file is decompressed in place. It prints a settings banner, per-item progress lines "[i/n] name", percentage-saved lines, and final summary blocks with aggregate sizes (via a 40-character equals-sign frame).

## Interface
CLI: argparse with description "Multi-threaded LZ4 compression/decompression tool (max compression)", RawDescriptionHelpFormatter, and an epilog showing examples (-c, -d, no args) plus the LZ4 settings. A mutually exclusive flag group offers -c/--compress (store_true, "Compress files and folders with LZ4 (default)") and -d/--decompress (store_true, "Decompress .lz4 and .tar.lz4 files"). No flag controls parallelism. Mode is "decompress" only when -d is given, else "compress"; dispatch goes through main_async(mode). Entry: if __name__ == "__main__": raise SystemExit(main()). main returns None; exit code 0 normally, 1 after a KeyboardInterrupt (logs "Interrupted by user") or any unexpected exception (logs "Unexpected error: ...").

Public module API (exact signatures):
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]
- fsz(size: int) -> str
- decompress_file(path: Path) -> bool
- compress_in_memory(infile: Path, outfile: Path) -> bool
- compress_chunk(data: bytes) -> bytes
- compress_chunked(in_path: Path, out_path: Path, file_size: int) -> bool
- create_tar_archive(source_dir: Path, output_path: Path) -> bool
- compress_tar_to_lz4(tar_path: Path, lz4_path: Path) -> bool
- async compress_folder_async(folder_path: Path, output_base_name: str) -> bool
- compress_file(path: Path) -> tuple[bool, int, int]
- get_files(directory: Path, mode: str = "compress") -> list[Path]
- get_dirs(directory: Path) -> list[Path]
- should_compress(path: Path) -> bool
- extract_tar_archive(tar_path: Path, extract_dir: Path) -> bool
- async process_compress() -> None; async process_decompress() -> None
- async main_async(mode: str = "compress") -> None (unknown mode logs "Unknown mode: ...")
- main() -> None

Constants (Final): MAX_WORKERS = 8; CHUNK_SIZE = 524288; CHUNK_SIZE_SMALL = 32768; LZ4_COMPRESS_LEVEL = 9; LZ4_ACCELERATION = 1; COMPRESSED_EXTENSIONS = (".lz4", ".xz", ".gz", ".bz2", ".br", ".zst", ".7z", ".zip", ".rar"); MIN_COMPRESS_SIZE = 1024.

## Behavior & Invariants
LZ4 frame settings for every compression: compression_level 9 (maximum high compression), block_size lz4.frame.BLOCKSIZE_MAX4MB, block_linked True, content_checksum True (see Known Issues).

Eligibility: should_compress is False for non-files, symlinks, names whose suffix is in COMPRESSED_EXTENSIONS, and sizes below 1024 bytes; stat errors make a path ineligible. get_files(directory, "compress") returns top-level regular non-symlink files passing should_compress; mode "decompress" returns top-level *.lz4 files (non-symlink). get_dirs returns all top-level non-symlink directories, hidden ones included.

File compression (compress_file): the output path is the input name with ".lz4" appended after its existing suffix ("a.txt" becomes "a.txt.lz4"; an extensionless name simply gains ".lz4"). An existing output means warn and skip, returning (False, 0, 0). An empty input is skipped. Inputs below 512 KiB are compressed fully in memory; larger inputs use the chunked path. Afterwards: a 0-byte output is deleted and the compression fails; an output not smaller than the input is deleted while the original is kept with a "No space saved" warning; otherwise the original is deleted, "name: X% saved (orig -> comp)" is printed, and (True, original_size, compressed_size) is returned. OSError, PermissionError, and LZ4FrameError are caught, logged, and reported as (False, 0, 0).

Chunked compression: chunk count is ceil(file_size / 32768); the input is opened read-only and mmapped, sliced into 32768-byte chunks, and the chunks are compressed by a multiprocessing.Pool of exactly 8 workers via apply_async on the module-level picklable compress_chunk. Results are collected in submission order and only after every chunk succeeds are they written sequentially to an output stream opened with a 1 MiB write buffer. Any chunk failure (worker exception re-raised at .get()) or write-path OSError/MemoryError/LZ4FrameError aborts with False and a log line. The output file is truncated/created before compression starts, so an aborted chunked run leaves an empty output file behind.

Directory compression: create_tar_archive writes an uncompressed tar (tarfile mode "w"); members are the regular files found by rglob below the folder, stored with arcnames relative to the folder's parent so member paths start with the folder name. compress_tar_to_lz4 applies the same size-based policy to the tar (in memory below 512 KiB, chunked above): a 0-byte result fails; a result not smaller than the tar keeps the .tar and deletes the .lz4 with a warning; a smaller result deletes the .tar and prints the percentage saved. compress_folder_async builds "<base>.tar" and "<base>.tar.lz4" from output_base_name: tar creation and folder removal run in executor threads while compression runs inline; on success the source folder is removed with shutil.rmtree; on failure any partial .tar/.lz4 are deleted.

Decompression: for each sorted top-level *.tar.lz4 archive the payload is read and decompressed to a sibling file named by the archive minus its final ".lz4" suffix, then extracted with tarfile.extractall into a directory named by the archive minus only its final ".lz4" suffix (so "data.tar.lz4" extracts into "data.tar/"). On success both the temporary tar and the archive are deleted; on failure the partial tar is deleted and the archive kept. Remaining top-level .lz4 files (those whose full suffix list is exactly [".tar", ".lz4"] are excluded) are handled by decompress_file: output is the name minus the final ".lz4" suffix; an empty compressed file fails without writing anything; success prints a "Decompressed name: origSize -> newSize" line and deletes the .lz4. In the decompress summary the compressed-side total counts every attempted file while the decompressed-side total counts only successful ones.

Orchestration: process_compress prints the settings banner (level, mode, acceleration, block size, block linking, checksum, worker count, chunk size), then compresses sorted directories first and sorted files second, with per-item "[i/n] name" lines and aggregate summaries; process_decompress mirrors this for archives then .lz4 files. Everything runs under asyncio.run inside main.

rglob: an os.scandir-based recursive walk matching fnmatch patterns against basenames, never following or yielding symlinks, pruning the standard heavy-directory skip table (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); unreadable directories are silently skipped; patterns containing a slash delegate to Path.rglob. fsz formats byte counts as two-decimal B/KB/MB/GB/TB strings with 1024-based divisors.

Diagnostics use loguru's logger; user-facing progress uses print. Heavy imports (loguru, lz4.frame, tarfile, multiprocessing.Pool) are performed lazily inside the functions that need them.

## Known Issues
- The source passed mode="high_compression" and acceleration= to lz4.frame.compress and referenced the constant lz4.frame.BLOCKSIZE_MAX; none of these exist in python-lz4 4.x, causing TypeError or AttributeError at runtime. The fixed contract is the settings line above: compression_level=9, block_size=lz4.frame.BLOCKSIZE_MAX4MB, block_linked=True, content_checksum=True.
- The chunked path emitted concatenated independent LZ4 frames, but lz4.frame.decompress returns only the first frame's data, so chunk-compressed files did not round-trip. The fixed contract: the decompression side must read every frame in the file (for example via lz4.frame.LZ4FrameFile or frame-by-frame streaming decompression) so chunk-compressed archives restore exactly; compression may keep per-chunk frames and the 8-worker pool.

## Constraints
Required stdlib: argparse, asyncio, fnmatch, mmap, os, pathlib, shutil, sys, tarfile, typing, multiprocessing. Third-party exactly: lz4 (python-lz4, use the 4.x API above) and loguru. Must keep: asyncio orchestration (executor threads for tar creation, extraction, and rmtree), the fixed Pool of 8 workers with apply_async, mmap-based chunk slicing, ordered sequential output writes with the 1 MiB buffer, the "delete the original only when smaller" rule, lazy imports, and the skip-table rglob walk. Style: shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations"; full strict type hints.
"""

from __future__ import annotations
import argparse
import asyncio
from fnmatch import fnmatchcase
import mmap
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
LZ4_COMPRESS_LEVEL: Final[int] = 9
LZ4_ACCELERATION: Final[int] = 1
COMPRESSED_EXTENSIONS: Final[tuple[str, ...]] = (".lz4", ".xz", ".gz", ".bz2", ".br", ".zst", ".7z", ".zip", ".rar")
MIN_COMPRESS_SIZE: Final[int] = 1024


def fsz(size: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.2f} {unit}"
        value /= 1024
    return f"{value:.2f} {units[-1]}"


def decompress_file(path: Path) -> bool:
    from loguru import logger
    import lz4.frame

    if path.suffix != ".lz4":
        return False
    out_path = path.with_suffix("")
    try:
        compressed_data = path.read_bytes()
        if not compressed_data:
            return False
        decompressed_data = lz4.frame.decompress(compressed_data)
        out_path.write_bytes(decompressed_data)
        original_size = path.stat().st_size
        decompressed_size = out_path.stat().st_size
        print(f"  ✓ Decompressed {path.name}: {fsz(original_size)} → {fsz(decompressed_size)}")
        path.unlink()
        return True
    except Exception as e:
        logger.error(f"  ✗ Failed to decompress {path.name}: {e}")
        return False


def compress_in_memory(infile: Path, outfile: Path) -> bool:
    from loguru import logger
    import lz4.frame

    try:
        data = infile.read_bytes()
        if not data:
            return False
        compressed = lz4.frame.compress(
            data,
            compression_level=LZ4_COMPRESS_LEVEL,
            mode="high_compression",
            acceleration=LZ4_ACCELERATION,
            content_checksum=True,
            block_size=lz4.frame.BLOCKSIZE_MAX,
            block_linked=True,
        )
        outfile.write_bytes(compressed)
        return True
    except (OSError, MemoryError, lz4.frame.LZ4FrameError) as e:
        logger.error(f"Memory compression failed for {infile.name}: {e}")
        return False


def compress_chunk(data: bytes) -> bytes:
    import lz4.frame

    return lz4.frame.compress(
        data,
        compression_level=LZ4_COMPRESS_LEVEL,
        mode="high_compression",
        acceleration=LZ4_ACCELERATION,
        content_checksum=True,
        block_size=lz4.frame.BLOCKSIZE_MAX,
        block_linked=True,
    )


def compress_chunked(in_path: Path, out_path: Path, file_size: int) -> bool:
    from multiprocessing import Pool
    from loguru import logger
    import lz4.frame

    try:
        chunk_count = (file_size + CHUNK_SIZE_SMALL - 1) // CHUNK_SIZE_SMALL
        with (
            out_path.open("wb", buffering=1024 * 1024) as fout,
            in_path.open("rb") as fin,
            mmap.mmap(fin.fileno(), length=0, access=mmap.ACCESS_READ) as mm,
        ):
            chunks = [mm[i * CHUNK_SIZE_SMALL : min((i + 1) * CHUNK_SIZE_SMALL, file_size)] for i in range(chunk_count)]
            with Pool(processes=MAX_WORKERS) as pool:
                async_results = [pool.apply_async(compress_chunk, (chunk,)) for chunk in chunks]
                results: list[bytes | None] = [None] * chunk_count
                for idx, async_result in enumerate(async_results):
                    try:
                        results[idx] = async_result.get()
                    except Exception as e:
                        logger.error(f"Chunk {idx} compression failed: {e}")
                        return False
            for compressed_chunk in results:
                if compressed_chunk:
                    fout.write(compressed_chunk)
                else:
                    return False
            return True
    except (OSError, MemoryError, lz4.frame.LZ4FrameError) as e:
        logger.error(f"Chunked compression failed for {in_path.name}: {e}")
        return False


def create_tar_archive(source_dir: Path, output_path: Path) -> bool:
    import tarfile
    from loguru import logger

    try:
        with tarfile.open(output_path, "w") as tar:
            for item in rglob(source_dir, "*"):
                if item.is_file():
                    arcname = item.relative_to(source_dir.parent)
                    tar.add(item, arcname=arcname)
        return True
    except Exception as e:
        logger.error(f"  Failed to create tar archive: {e}")
        return False


def compress_tar_to_lz4(tar_path: Path, lz4_path: Path) -> bool:
    from loguru import logger

    try:
        tar_size = tar_path.stat().st_size
        if tar_size < CHUNK_SIZE:
            success = compress_in_memory(tar_path, lz4_path)
        else:
            success = compress_chunked(tar_path, lz4_path, tar_size)
        if success and lz4_path.exists():
            lz4_size = lz4_path.stat().st_size
            if lz4_size == 0:
                logger.warning(f"Compressed archive empty for {tar_path.name}")
                lz4_path.unlink()
                return False
            if lz4_size < tar_size:
                tar_path.unlink()
                reduction = (tar_size - lz4_size) / tar_size * 100
                print(f"  ✓ Compressed archive: {reduction:.1f}% saved ({fsz(tar_size)} → {fsz(lz4_size)})")
                return True
            else:
                logger.warning("  ✗ Archive compression didn't save space, keeping .tar")
                lz4_path.unlink()
                return False
        return False
    except Exception as e:
        logger.error(f"  ✗ Failed to compress tar archive: {e}")
        return False


async def compress_folder_async(folder_path: Path, output_base_name: str) -> bool:
    from loguru import logger

    loop = asyncio.get_running_loop()
    tar_path = Path(output_base_name + ".tar")
    lz4_path = Path(output_base_name + ".tar.lz4")
    try:
        print("  Creating tar archive...")
        success = await loop.run_in_executor(None, create_tar_archive, folder_path, tar_path)
        if not success or not tar_path.exists():
            logger.error("  Failed to create tar archive")
            return False
        print("  Compressing tar archive with LZ4 (max compression)...")
        if compress_tar_to_lz4(tar_path, lz4_path):
            await loop.run_in_executor(None, shutil.rmtree, folder_path)
            return True
        else:
            return False
    except Exception as e:
        logger.error(f"Failed to compress folder {folder_path.name}: {e}")
        if tar_path.exists():
            tar_path.unlink()
        if lz4_path.exists():
            lz4_path.unlink()
        return False


def compress_file(path: Path) -> tuple[bool, int, int]:
    from loguru import logger
    import lz4.frame

    out_path = path.with_suffix(path.suffix + ".lz4")
    if out_path.exists():
        logger.warning(f"Skipping {path.name} - output already exists")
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
            else:
                logger.warning(f"  ✗ {path.name}: No space saved, removing compressed file")
                out_path.unlink()
                return False, 0, 0
        else:
            return False, 0, 0
    except (OSError, PermissionError, lz4.frame.LZ4FrameError) as e:
        logger.error(f"  ✗ Failed to compress {path.name}: {e}")
        return False, 0, 0


def get_files(directory: Path, mode: str = "compress") -> list[Path]:
    if mode == "compress":
        return [p for p in directory.glob("*") if p.is_file() and not p.is_symlink() and should_compress(p)]
    else:
        return [p for p in directory.glob("*.lz4") if p.is_file() and not p.is_symlink()]


def get_dirs(directory: Path) -> list[Path]:
    return [p for p in directory.glob("*") if not p.is_symlink() and p.is_dir()]


def should_compress(path: Path) -> bool:
    try:
        if not path.is_file() or path.is_symlink():
            return False
        if path.suffix in COMPRESSED_EXTENSIONS:
            return False
        size = path.stat().st_size
        return size >= MIN_COMPRESS_SIZE
    except (OSError, PermissionError):
        return False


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

    cwd = Path.cwd()
    print("\n🔧 LZ4 Compression Settings:")
    print(f"   Level: {LZ4_COMPRESS_LEVEL}/9 (maximum)")
    print("   Mode: High Compression (HC)")
    print(f"   Acceleration: {LZ4_ACCELERATION} (slowest/max compression)")
    print("   Block size: Max (4MB)")
    print("   Block linking: Enabled")
    print("   Content checksum: Enabled")
    print(f"   Parallel workers: {MAX_WORKERS}")
    print(f"   Chunk size: {fsz(CHUNK_SIZE)}")
    dirs_to_compress = get_dirs(cwd)
    if dirs_to_compress:
        print(f"\n📁 Compressing {len(dirs_to_compress)} directories...")
        for dir_path in sorted(dirs_to_compress):
            relative_path = dir_path.relative_to(cwd)
            print(f"\n  Processing {relative_path}...")
            archive_path = str(dir_path.parent / dir_path.name)
            if await compress_folder_async(dir_path, archive_path):
                print(f"  ✓ Successfully compressed {relative_path} to {dir_path.name}.tar.lz4")
            else:
                logger.error(f"  ✗ Failed to compress {relative_path}")
    files_to_compress = get_files(cwd, mode="compress")
    if not files_to_compress:
        print("\n📄 No files to compress")
        return
    print(f"\n📄 Compressing {len(files_to_compress)} files with LZ4 max compression...")
    total_original = 0
    total_compressed = 0
    successful = 0
    for i, path in enumerate(sorted(files_to_compress), 1):
        print(f"\n[{i}/{len(files_to_compress)}] {path.name}")
        success, orig_size, comp_size = compress_file(path)
        if success:
            successful += 1
            total_original += orig_size
            total_compressed += comp_size
    if successful > 0:
        savings = total_original - total_compressed
        savings_percent = savings / total_original * 100 if total_original else 0.0
        print(f"\n{'=' * 40}")
        print(f"✅ Compressed {successful}/{len(files_to_compress)} files")
        print(f"📊 Original size:  {fsz(total_original)}")
        print(f"📦 Compressed size: {fsz(total_compressed)}")
        print(f"💾 Space saved:    {fsz(savings)} ({savings_percent:.1f}%)")
        print(f"{'=' * 40}")
    elif files_to_compress:
        logger.error("\n❌ No files were successfully compressed")


async def process_decompress() -> None:
    from loguru import logger
    import lz4.frame

    cwd = Path.cwd()
    archives = [p for p in cwd.glob("*.tar.lz4") if p.is_file()]
    if archives:
        print(f"\n📦 Decompressing {len(archives)} archives...")
        for archive in sorted(archives):
            print(f"\n  Decompressing {archive.name}...")
            tar_path: Path | None = None
            try:
                tar_path = archive.with_suffix("")
                print("    Decompressing LZ4...")
                compressed_data = archive.read_bytes()
                tar_data = lz4.frame.decompress(compressed_data)
                tar_path.write_bytes(tar_data)
                extract_dir = archive.stem
                print(f"    Extracting tar to {extract_dir}/...")
                loop = asyncio.get_running_loop()
                success = await loop.run_in_executor(None, extract_tar_archive, tar_path, Path(extract_dir))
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
    files_to_decompress = get_files(cwd, mode="decompress")
    if not files_to_decompress:
        print("\n📄 No .lz4 files to decompress")
        return
    files_to_decompress = [p for p in files_to_decompress if p.suffixes != [".tar", ".lz4"]]
    if not files_to_decompress:
        return
    print(f"\n📄 Decompressing {len(files_to_decompress)} LZ4 files...")
    total_original = 0
    total_decompressed = 0
    successful = 0
    for i, path in enumerate(sorted(files_to_decompress), 1):
        print(f"\n[{i}/{len(files_to_decompress)}] {path.name}")
        original_size = path.stat().st_size
        total_original += original_size
        if decompress_file(path):
            successful += 1
            out_path = path.with_suffix("")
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


def main() -> None:
    from loguru import logger

    parser = argparse.ArgumentParser(
        description="Multi-threaded LZ4 compression/decompression tool (max compression)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s -c
  %(prog)s -d
  %(prog)s
LZ4 Settings:
  - Level: 9 (maximum high compression)
  - Mode: High Compression (HC) for better ratios
  - Acceleration: 1 (slowest/max compression)
  - Block size: 4MB (maximum)
  - Content checksum: Enabled for integrity
  - Use case: Excellent balance of speed and compression
  - Note: Decompression is extremely fast (often > 500 MB/s)
        """,
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("-c", "--compress", action="store_true", help="Compress files and folders with LZ4 (default)")
    group.add_argument("-d", "--decompress", action="store_true", help="Decompress .lz4 and .tar.lz4 files")
    args = parser.parse_args()
    mode = "decompress" if args.decompress else "compress"
    try:
        asyncio.run(main_async(mode))
    except KeyboardInterrupt:
        logger.warning("\n\n⚠️  Interrupted by user")
        sys.exit(1)
    except Exception as e:
        logger.error(f"\n❌ Unexpected error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
