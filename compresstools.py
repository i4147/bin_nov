#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement compresstools, a Termux multi-format compression CLI that compresses or decompresses files in the current directory tree with one of seven algorithms (Zstandard, XZ, 7-Zip, Gzip, Bzip2, Brotli, LZ4), deleting originals only when compression actually saved space, plus full 7-Zip folder archiving and archive extraction.

## Goal
Runs on Termux/Android. The user selects exactly one compression method (mutually exclusive flags, default Zstandard) and a mode (compress by default, decompress with -d). Compression mode: walks the current working directory, first archives every directory (7-Zip only), then compresses every eligible loose file to name + original suffix + codec extension (for example file.txt becomes file.txt.zst), deleting the original file only when the compressed output is non-empty and strictly smaller. Decompression mode: extracts supported archives and restores single compressed files by stripping the codec suffix, deleting the compressed file afterwards. Exit 0 on completion; exit 1 when the selected compressor is unavailable, on Ctrl-C ("Interrupted by user"), or on any unexpected error.

## Interface
Module constants: MAX_WORKERS = 4; CHUNK_SIZE = 1024 * 1024; COMPRESSORS, a dict rebuilt by setup_compressors() with one entry per codec: zstd (ext .zst, tar pattern *.tar.zst, settings level 22), xz (ext .xz, tar pattern *.tar.xz, settings preset 9), py7zr (ext .7z, tar pattern *.7z, settings compression_level 7), gzip (ext .gz, tar pattern *.tar.gz, settings compresslevel 9), bz2 (ext .bz2, tar pattern *.tar.bz2, settings compresslevel 9), brotli (ext .br, tar pattern *.tar.br, settings quality 11, lgwin 22), lz4 (ext .lz4, tar pattern *.tar.lz4, settings compression_level 12); every entry also carries available: True.
Functions:
- setup_compressors() -> None: populates the global COMPRESSORS table exactly as listed above; must run before any other use.
- should_compress(path: Path, compressor: str) -> bool: True only for regular, non-symlink files whose suffix is none of .xz .gz .bz2 .br .zst .7z .zip .rar .lz4 and whose size is at least 1024 bytes; any OSError or PermissionError during stat returns False.
- compress_in_memory(path: Path, out_path: Path, compressor: str) -> bool: reads the whole file and writes the compressed bytes in one shot; the py7zr branch instead creates a SevenZipFile at out_path and writes the single file under its own name. Returns True on success; any exception prints "    Error compressing: {e}" (four-space indent) and returns False.
- compress_chunked(path: Path, out_path: Path, original_size: int, compressor: str) -> bool: streams the input in CHUNK_SIZE pieces with each codec's incremental API (zstandard stream_writer; gzip.open / bz2.open / lzma.open writers; Brotli Compressor.process per chunk then finish; LZ4 create_compression_context plus compress_chunk per chunk; py7zr archives the file directly). Same error contract as compress_in_memory.
- decompress_file(path: Path, compressor: str) -> bool: writes the decompressed bytes to path.with_suffix("") using each codec's reader (LZ4 decompresses the whole input in memory; py7zr extracts the archive into path.parent); on success unlinks the compressed file, prints a check-mark line "  Decompressed {name} to {out name}" (with a check-mark prefix), and returns True; on exception prints a cross-mark "  Error decompressing {name}: {e}" and returns False.
- decompress_archive(archive_path: Path, compressor: str) -> bool: only py7zr is supported (SevenZipFile extractall into the archive's parent, unlink the archive, check-mark print); any other codec prints a warning-sign line "  Archive decompression not fully implemented for {codec}" and returns False; exceptions print "  Error decompressing archive: {e}".
- compress_folder_async(dir_path: Path, archive_path: str, compressor: str) -> bool: async coroutine (sync body); only py7zr, creating archive_path + codec extension and writeall(dir_path, arcname=dir name); other codecs print "  Folder compression not fully implemented for {codec}" and return False; exceptions print "  Error compressing folder: {e}".
- process_compress(compressor: str) -> None (async); process_decompress(compressor: str) -> None (async); main_async(compressor: str, mode: str = "compress") -> None (async dispatcher, prints "Unknown mode: {mode}" for anything else); check_compressor_availability(compressor: str) -> bool; main() -> None.
CLI (ArgumentParser, description "Multi-format compression/decompression tool", RawDescriptionHelpFormatter, epilog listing methods and examples like "prog -z", "prog -x -d"):
- Mutually exclusive group: -z/--zstd, -x/--xz, -7/--7z, -g/--gzip, -b/--bz2, -r/--brotli, -l/--lz4, all store_true, none defaulting.
- -d/--decompress (store_true).
Compressor resolution: default "zstd"; flags map xz, gzip, bz2, brotli, zstd, lz4 to their names and -7 to "py7zr" (the 7z value is read through the args dict, since the attribute name starts with a digit). Entry: if __name__ == "__main__": raise SystemExit(main()).

## Behavior & Invariants
Compression pass (process_compress):
- Prints a settings banner: the codec name uppercased with a wrench prefix, one line per setting ("   key: value"), "   Parallel workers: 4", "   Chunk size: {fsz(CHUNK_SIZE)}".
- Directories first: dh.get_dirs(cwd) results, processed in sorted order; each prints "  Processing {relative path}..." and the archive outcome lines "  Successfully compressed {rel}" or "  Failed to compress {rel}". Only 7-Zip actually produces archives.
- Files next: dh.get_files(cwd) filtered by should_compress. Empty list prints "  No files to compress" (page emoji prefix) and returns. Otherwise a banner announces the count and codec. Each sorted file is announced as "[{i}/{n}] {name}"; its size joins the running original total before anything else. Output path exists means "Skipping {name} - output already exists". Files smaller than CHUNK_SIZE use compress_in_memory, larger use compress_chunked.
- After a successful compression: if the output is non-empty and smaller than the original, the original is unlinked (destructive, irreversible) and a check-mark line reports the saved percentage and the size pair via dh.fsz; the file counts as successful and its compressed size joins the totals. If no space was saved the output is unlinked and a cross-mark line says so. Failures print a cross-mark "Failed to compress {name}".
- Summary block when at least one file succeeded: a 40-equals separator, "Compressed {successful}/{n} files", original size, compressed size, and space saved with percentage, all sizes via fsz. When files existed but none succeeded: "No files were successfully compressed".
Decompression pass (process_decompress):
- Archive phase: glob the cwd for files matching the codec's archive pattern (cwd-level names ending in the tar suffix, e.g. .tar.zst); each is announced and handed to decompress_archive.
- Single-file phase: dh.get_files(cwd) entries whose suffix equals the codec extension (the archive-pattern endswith filter that follows is a no-op because the pattern contains an asterisk, so compound names like name.tar.zst also reach the single-file path and decompress to name.tar). Empty list prints "No files to decompress". Each file is announced "[{i}/{n}] {name}", its compressed size joins the totals, and a successful decompress_file counts and adds the restored file's size to the decompressed total.
- Summary block mirrors the compression one (counts, compressed size, decompressed size).
check_compressor_availability consults COMPRESSORS[codec]["available"]; when False it prints an error plus pip/pkg install hints (zstandard, brotli, py7zr, lz4 each with their Termux package variant) and main exits 1. With the stock setup the flag is always True, so this is a guard rail only.
main wraps asyncio.run(main_async(compressor, mode)); KeyboardInterrupt prints "Interrupted by user" (with a warning prefix and blank lines) and exits 1; any other exception prints "Unexpected error: {e}" and exits 1.

## Constraints

- Stdlib: argparse, asyncio, bz2, gzip, lzma, pathlib.Path, sys.
- Third-party as used: brotlicffi (imported as brotli: compress with quality/lgwin; Compressor.process/finish; Decompressor.process/finish), lz4.frame (compress, create_compression_context, compress_chunk, decompress), py7zr (SevenZipFile write/writeall/extractall), zstandard (ZstdCompressor with level, stream_writer; ZstdDecompressor stream_reader). All four are imported lazily inside the worker functions, not at module top.
- dh as used: fsz(size) rendering byte counts human-readable; get_dirs(root) and get_files(root) returning Path collections discovered under the working directory.
- Keep the sequential per-file loop (no actual worker pool), the 1 MiB in-memory versus chunked threshold, the compress-then-delete-original-if-smaller policy, and the asyncio.run wrapper around the (effectively synchronous) async functions.
- Exact console shape matters: numbered progress lines, indented error lines for codec exceptions, check/cross/warning markers, and the 40-character summary rules are part of the contract.

## Known Issues
- Saved-percentage math multiplies the saved fraction by 40 instead of 100, so reported percentages are 2.5x too small (both the per-file line and the summary line). Correct behavior: report true percentages of the original size.
- MAX_WORKERS (4) is advertised in the settings banner but no parallelism exists; the run is strictly sequential. Keep the sequential execution and treat the banner value as informational, or implement the pool the banner implies.
- The decompression file filter compares names against a pattern containing an asterisk, which never matches; net effect is that compound-suffix archives also flow through the single-file decompressor, which incidentally handles them correctly.
- Skipped (pre-existing output) files still contribute their original size to the summary totals.
"""

from __future__ import annotations
import argparse
import asyncio
import bz2
import gzip
import lzma
from pathlib import Path
import sys

from dh import fsz, get_dirs, get_files


MAX_WORKERS = 4
CHUNK_SIZE = 1024 * 1024
COMPRESSORS = {}


def setup_compressors() -> None:
    global COMPRESSORS
    COMPRESSORS = {
        "zstd": {"ext": ".zst", "tar_ext": "*.tar.zst", "settings": {"level": 22}, "available": True},
        "xz": {"ext": ".xz", "tar_ext": "*.tar.xz", "settings": {"preset": 9}, "available": True},
        "py7zr": {"ext": ".7z", "tar_ext": "*.7z", "settings": {"compression_level": 7}, "available": True},
        "gzip": {"ext": ".gz", "tar_ext": "*.tar.gz", "settings": {"compresslevel": 9}, "available": True},
        "bz2": {"ext": ".bz2", "tar_ext": "*.tar.bz2", "settings": {"compresslevel": 9}, "available": True},
        "brotli": {"ext": ".br", "tar_ext": "*.tar.br", "settings": {"quality": 11, "lgwin": 22}, "available": True},
        "lz4": {"ext": ".lz4", "tar_ext": "*.tar.lz4", "settings": {"compression_level": 12}, "available": True},
    }


def should_compress(path: Path, compressor: str) -> bool:
    try:
        if not path.is_file() or path.is_symlink():
            return False
        compressed_extensions = (".xz", ".gz", ".bz2", ".br", ".zst", ".7z", ".zip", ".rar", ".lz4")
        if path.suffix in compressed_extensions:
            return False
        size = path.stat().st_size
        return size >= 1024
    except (OSError, PermissionError):
        return False


def compress_in_memory(path: Path, out_path: Path, compressor: str) -> bool:
    import brotlicffi as brotli
    import lz4.frame
    import py7zr
    import zstandard as zstd

    try:
        with open(path, "rb") as f:
            data = f.read()
        with open(out_path, "wb") as f:
            if compressor == "zstd":
                cctx = zstd.ZstdCompressor(level=COMPRESSORS["zstd"]["settings"]["level"])
                f.write(cctx.compress(data))
            elif compressor == "gzip":
                f.write(gzip.compress(data, compresslevel=COMPRESSORS["gzip"]["settings"]["compresslevel"]))
            elif compressor == "bz2":
                f.write(bz2.compress(data, compresslevel=COMPRESSORS["bz2"]["settings"]["compresslevel"]))
            elif compressor == "brotli":
                f.write(
                    brotli.compress(
                        data,
                        quality=COMPRESSORS["brotli"]["settings"]["quality"],
                        lgwin=COMPRESSORS["brotli"]["settings"]["lgwin"],
                    )
                )
            elif compressor == "lz4":
                f.write(lz4.frame.compress(data, compression_level=COMPRESSORS["lz4"]["settings"]["compression_level"]))
            elif compressor == "xz":
                cctx = lzma.LZMACompressor(preset=COMPRESSORS["xz"]["settings"]["preset"])
                f.write(cctx.compress(data))
                f.write(cctx.flush())
            elif compressor == "py7zr":
                with py7zr.SevenZipFile(out_path, "w") as archive:
                    archive.write(path, arcname=path.name)
                return True
        return True
    except Exception as e:
        print(f"    Error compressing: {e}")
        return False


def compress_chunked(path: Path, out_path: Path, original_size: int, compressor: str) -> bool:
    import brotlicffi as brotli
    import lz4.frame
    import py7zr
    import zstandard as zstd

    try:
        if compressor == "zstd":
            cctx = zstd.ZstdCompressor(level=COMPRESSORS["zstd"]["settings"]["level"])
            with open(path, "rb") as inf, open(out_path, "wb") as outf, cctx.stream_writer(outf) as writer:
                while True:
                    chunk = inf.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    writer.write(chunk)
        elif compressor == "gzip":
            with (
                open(path, "rb") as inf,
                gzip.open(out_path, "wb", compresslevel=COMPRESSORS["gzip"]["settings"]["compresslevel"]) as outf,
            ):
                while True:
                    chunk = inf.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    outf.write(chunk)
        elif compressor == "bz2":
            with (
                open(path, "rb") as inf,
                bz2.open(out_path, "wb", compresslevel=COMPRESSORS["bz2"]["settings"]["compresslevel"]) as outf,
            ):
                while True:
                    chunk = inf.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    outf.write(chunk)
        elif compressor == "brotli":
            with open(path, "rb") as inf, open(out_path, "wb") as outf:
                compressor_obj = brotli.Compressor(
                    quality=COMPRESSORS["brotli"]["settings"]["quality"],
                    lgwin=COMPRESSORS["brotli"]["settings"]["lgwin"],
                )
                while True:
                    chunk = inf.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    outf.write(compressor_obj.process(chunk))
                outf.write(compressor_obj.finish())
        elif compressor == "lz4":
            context = lz4.frame.create_compression_context()
            with open(path, "rb") as inf, open(out_path, "wb") as outf:
                while True:
                    chunk = inf.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    compressed = lz4.frame.compress_chunk(
                        context, chunk, compression_level=COMPRESSORS["lz4"]["settings"]["compression_level"]
                    )
                    outf.write(compressed)
        elif compressor == "xz":
            with (
                open(path, "rb") as inf,
                lzma.open(out_path, "wb", preset=COMPRESSORS["xz"]["settings"]["preset"]) as outf,
            ):
                while True:
                    chunk = inf.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    outf.write(chunk)
        elif compressor == "py7zr":
            with py7zr.SevenZipFile(out_path, "w") as archive:
                archive.write(path, arcname=path.name)
        return True
    except Exception as e:
        print(f"    Error compressing: {e}")
        return False


def decompress_file(path: Path, compressor: str) -> bool:
    import brotlicffi as brotli
    import lz4.frame
    import py7zr
    import zstandard as zstd

    try:
        out_path = path.with_suffix("")
        if compressor == "zstd":
            dctx = zstd.ZstdDecompressor()
            with open(path, "rb") as inf, open(out_path, "wb") as outf, dctx.stream_reader(inf) as reader:
                while True:
                    chunk = reader.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    outf.write(chunk)
        elif compressor == "gzip":
            with gzip.open(path, "rb") as inf, open(out_path, "wb") as outf:
                while True:
                    chunk = inf.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    outf.write(chunk)
        elif compressor == "bz2":
            with bz2.open(path, "rb") as inf, open(out_path, "wb") as outf:
                while True:
                    chunk = inf.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    outf.write(chunk)
        elif compressor == "brotli":
            decompressor = brotli.Decompressor()
            with open(path, "rb") as inf, open(out_path, "wb") as outf:
                while True:
                    chunk = inf.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    outf.write(decompressor.process(chunk))
                outf.write(decompressor.finish())
        elif compressor == "lz4":
            with open(path, "rb") as inf, open(out_path, "wb") as outf:
                decompressed = lz4.frame.decompress(inf.read())
                outf.write(decompressed)
        elif compressor == "xz":
            with lzma.open(path, "rb") as inf, open(out_path, "wb") as outf:
                while True:
                    chunk = inf.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    outf.write(chunk)
        elif compressor == "py7zr":
            with py7zr.SevenZipFile(path, "r") as archive:
                archive.extractall(path=path.parent)
        path.unlink()
        print(f"  ✓ Decompressed {path.name} to {out_path.name}")
        return True
    except Exception as e:
        print(f"  ✗ Error decompressing {path.name}: {e}")
        return False


def decompress_archive(archive_path: Path, compressor: str) -> bool:
    import py7zr

    try:
        if compressor == "py7zr":
            with py7zr.SevenZipFile(archive_path, "r") as archive:
                archive.extractall(path=archive_path.parent)
        else:
            print(f"  ⚠️  Archive decompression not fully implemented for {compressor}")
            return False
        archive_path.unlink()
        print(f"  ✓ Decompressed archive {archive_path.name}")
        return True
    except Exception as e:
        print(f"  ✗ Error decompressing archive: {e}")
        return False


async def compress_folder_async(dir_path: Path, archive_path: str, compressor: str) -> bool:
    import py7zr

    try:
        if compressor == "py7zr":
            with py7zr.SevenZipFile(f"{archive_path}{COMPRESSORS[compressor]['ext']}", "w") as archive:
                archive.writeall(dir_path, arcname=dir_path.name)
        else:
            print(f"  ⚠️  Folder compression not fully implemented for {compressor}")
            return False
        return True
    except Exception as e:
        print(f"  ✗ Error compressing folder: {e}")
        return False


async def process_compress(compressor: str) -> None:
    cwd = Path.cwd()
    print(f"\n🔧 {compressor.upper()} Compression settings:")
    for key, value in COMPRESSORS[compressor]["settings"].items():
        print(f"   {key}: {value}")
    print(f"   Parallel workers: {MAX_WORKERS}")
    print(f"   Chunk size: {fsz(CHUNK_SIZE)}")
    dirs_to_compress = get_dirs(cwd)
    if dirs_to_compress:
        print(f"\n📁 Compressing {len(dirs_to_compress)} directories...")
        for dir_path in sorted(dirs_to_compress):
            relative_path = dir_path.relative_to(cwd)
            print(f"\n  Processing {relative_path}...")
            archive_path = str(dir_path.parent / dir_path.name)
            if await compress_folder_async(dir_path, archive_path, compressor):
                print(f"  ✓ Successfully compressed {relative_path}")
            else:
                print(f"  ✗ Failed to compress {relative_path}")
    files_to_compress = [p for p in get_files(cwd) if should_compress(p, compressor)]
    if not files_to_compress:
        print("\n📄 No files to compress")
        return
    print(f"\n📄 Compressing {len(files_to_compress)} files with {compressor.upper()}...")
    total_original = 0
    total_compressed = 0
    successful = 0
    for i, path in enumerate(sorted(files_to_compress), 1):
        print(f"\n[{i}/{len(files_to_compress)}] {path.name}")
        original_size = path.stat().st_size
        total_original += original_size
        out_path = path.with_suffix(path.suffix + COMPRESSORS[compressor]["ext"])
        if out_path.exists():
            print(f"Skipping {path.name} - output already exists")
            continue
        if original_size < CHUNK_SIZE:
            success = compress_in_memory(path, out_path, compressor)
        else:
            success = compress_chunked(path, out_path, original_size, compressor)
        if success and out_path.exists():
            compressed_size = out_path.stat().st_size
            if compressed_size > 0 and compressed_size < original_size:
                path.unlink()
                reduction = (original_size - compressed_size) / original_size * 40
                print(f"  ✓ {path.name}: {reduction:.1f}% saved ({fsz(original_size)} → {fsz(compressed_size)})")
                successful += 1
                total_compressed += compressed_size
            else:
                print(f"  ✗ {path.name}: No space saved, removing compressed file")
                out_path.unlink()
        else:
            print(f"  ✗ Failed to compress {path.name}")
    if successful > 0:
        savings = total_original - total_compressed
        savings_percent = savings / total_original * 40
        print(f"\n{'=' * 40}")
        print(f"✅ Compressed {successful}/{len(files_to_compress)} files")
        print(f"📊 Original size:  {fsz(total_original)}")
        print(f"📦 Compressed size: {fsz(total_compressed)}")
        print(f"💾 Space saved:    {fsz(savings)} ({savings_percent:.1f}%)")
        print(f"{'=' * 40}")
    elif files_to_compress:
        print("\n❌ No files were successfully compressed")


async def process_decompress(compressor: str) -> None:
    cwd = Path.cwd()
    archive_ext = COMPRESSORS[compressor]["tar_ext"]
    archives = [p for p in cwd.glob(f"*{archive_ext}") if p.is_file()]
    if archives:
        print(f"\n📦 Decompressing {len(archives)} archives...")
        for archive in sorted(archives):
            print(f"\n  Decompressing {archive.name}...")
            decompress_archive(archive, compressor)
    files_to_decompress = [p for p in get_files(cwd) if p.suffix == COMPRESSORS[compressor]["ext"]]
    if not files_to_decompress:
        print("\n📄 No files to decompress")
        return
    files_to_decompress = [p for p in files_to_decompress if not p.name.endswith(COMPRESSORS[compressor]["tar_ext"])]
    if not files_to_decompress:
        return
    print(f"\n📄 Decompressing {len(files_to_decompress)} {compressor.upper()} files...")
    total_original = 0
    total_decompressed = 0
    successful = 0
    for i, path in enumerate(sorted(files_to_decompress), 1):
        print(f"\n[{i}/{len(files_to_decompress)}] {path.name}")
        original_size = path.stat().st_size
        total_original += original_size
        if decompress_file(path, compressor):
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
        print("\n❌ No files were successfully decompressed")


async def main_async(compressor: str, mode: str = "compress") -> None:
    if mode == "compress":
        await process_compress(compressor)
    elif mode == "decompress":
        await process_decompress(compressor)
    else:
        print(f"Unknown mode: {mode}")


def check_compressor_availability(compressor: str) -> bool:
    if not COMPRESSORS[compressor]["available"]:
        print(f"\n❌ Error: {compressor.upper()} compression is not available.")
        print("Please install the required library:")
        if compressor == "zstd":
            print("  pip install zstandard")
            print("  or for Termux: pkg install python-zstandard")
        elif compressor == "brotli":
            print("  pip install brotli")
            print("  or for Termux: pkg install python-brotli")
        elif compressor == "py7zr":
            print("  pip install py7zr")
            print("  or for Termux: pkg install python-py7zr")
        elif compressor == "lz4":
            print("  pip install lz4")
            print("  or for Termux: pkg install python-lz4")
        return False
    return True


def main() -> None:
    setup_compressors()
    parser = argparse.ArgumentParser(
        description="Multi-format compression/decompression tool",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Compression Methods:
  -z, --zstd     Zstandard compression (max level 22)
  -x, --xz       LZMA/XZ compression (preset 9)
  -7, --7z       7-Zip compression (LZMA2 max)
  -g, --gzip     Gzip compression (level 9)
  -b, --bz2      Bzip2 compression (level 9)
  -r, --brotli   Brotli compression (quality 11)
  -l, --lz4      LZ4 compression (HC mode max)
Examples:
  %(prog)s -z
  %(prog)s -x -d
  %(prog)s -7
  %(prog)s -g
  %(prog)s -b -d
  %(prog)s -r
  %(prog)s -l
        """,
    )
    method_group = parser.add_mutually_exclusive_group()
    method_group.add_argument("-z", "--zstd", action="store_true", help="Use Zstandard compression")
    method_group.add_argument("-x", "--xz", action="store_true", help="Use XZ/LZMA compression")
    method_group.add_argument("-7", "--7z", action="store_true", help="Use 7-Zip compression")
    method_group.add_argument("-g", "--gzip", action="store_true", help="Use Gzip compression")
    method_group.add_argument("-b", "--bz2", action="store_true", help="Use Bzip2 compression")
    method_group.add_argument("-r", "--brotli", action="store_true", help="Use Brotli compression")
    method_group.add_argument("-l", "--lz4", action="store_true", help="Use LZ4 compression")
    parser.add_argument("-d", "--decompress", action="store_true", help="Decompress files")
    args = parser.parse_args()
    compressor = "zstd"
    if args.xz:
        compressor = "xz"
    elif args.gzip:
        compressor = "gzip"
    elif args.bz2:
        compressor = "bz2"
    elif args.brotli:
        compressor = "brotli"
    elif args.zstd:
        compressor = "zstd"
    elif args.lz4:
        compressor = "lz4"
    elif args.__dict__.get("7z"):
        compressor = "py7zr"
    if not check_compressor_availability(compressor):
        sys.exit(1)
    mode = "decompress" if args.decompress else "compress"
    try:
        asyncio.run(main_async(compressor, mode))
    except KeyboardInterrupt:
        print("\n\n⚠️  Interrupted by user")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
