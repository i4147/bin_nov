#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement compress_files_500k, a Termux CLI that recursively compresses every file above 500 KB under the current directory into a single-file archive (replacing the original), decompresses those archives back with -d, and can list candidates with optional test-compression size-reduction percentages.

## Goal
Free disk space under the current folder: each large file (> 500 KB, not already an archive) is streamed through the chosen algorithm in 1 MiB chunks, written atomically as <name>.<ext>, and the original is removed only after a successful write. The reverse mode (-d) restores archives to their original names, except 7z which is never decompressed. List mode never modifies files.

## Interface
CLI (argparse, description "Recursively compress or decompress files under the current folder.", no positional arguments — the scan root is always the current directory):
- `-b` (choices "xz", "zstd", "gz", "bz2", "br", "lz4", "7z", default "xz"): compression algorithm.
- `-d` (store_true): decompress supported archives instead of compressing.
- `-l` / `--list` (store_true): print matching filenames without compressing or deleting.
- `-s` / `--show-reduction` (store_true): with --list, test-compress each candidate and show its size reduction.
- Exit code 0 on normal completion (individual file failures are reported, not fatal).

Constants: `THRESHOLD` = 500 * 1024 bytes; `CHUNK_SIZE` = 1 MiB; `ARCHIVE_SUFFIXES` = dict mapping ".xz", ".gz", ".bz2", ".br", ".zst", ".lz4", ".7z" to empty strings (used as the "already compressed" suffix table); `_RGLIB_SKIP_DIRS` = the standard heavy-directory set (.git, __pycache__, venvs, caches, node_modules, build/dist/target, editor dirs) used as rglob's default.

Functions:
- `rglob(root, pattern="*", skip_dirs=None) -> list[Path]`: os.scandir-based recursive fnmatch matcher, never following symlinks, pruning skip_dirs; delegates to pathlib for patterns containing a slash.
- `list_matches(root: Path, algorithm: str, show_reduction: bool) -> None`: report candidates (see Behavior).
- `compress_stream(source: Path, destination: Path, algorithm: str) -> None`: stream-compress one file by algorithm name.
- `decompress_stream(source: Path, destination: Path, algorithm: str) -> None`: stream-decompress one file by algorithm name.
- `algorithm_for(path: Path) -> tuple[str | None, Path | None]`: names ending .tar.gz/.tar.bz2/.tar.xz return (None, None); otherwise the first matching suffix from .xz, .gz, .bz2, .br, .zst, .lz4, .7z yields (algorithm name, path with that suffix stripped); no match yields (None, None).
- `compress_tree(root: Path, algorithm: str) -> None`, `decompress_tree(root: Path) -> None`, `main() -> None`.

Imports: argparse, bz2, fnmatch.fnmatchcase, gzip, lzma, os, pathlib, shutil, sys, tempfile, typing.TYPE_CHECKING, dh (atomic_write). Lazy imports inside compress_stream: brotli, lz4.frame, py7zr, zstandard — all four are imported unconditionally when the function is called, so they must be installed regardless of the chosen algorithm. Lazy imports inside decompress_stream: brotli, lz4.frame, zstandard. dh.atomic_write(path, data, format="bytes") writes a file atomically; it also accepts mode_from=<path> to copy the source file's permission mode.

## Behavior and Invariants
- Algorithm contracts (compression): xz via lzma.open preset 6; gz via gzip.open compresslevel 6; bz2 via bz2.open compresslevel 9 — all three streamed with copyfileobj in CHUNK_SIZE reads; zstd via zstandard.ZstdCompressor(level=3).copy_stream; br via brotli.Compressor() default quality, 1 MiB chunks through process() plus the finish() tail; lz4 via lz4.frame.open streamed; 7z via py7zr.SevenZipFile write with arcname = file name. Decompression: xz/gz/bz2 via the matching stdlib module opened "rb" streamed; zstd via ZstdDecompressor().copy_stream; br via brotli.Decompressor().process chunks; lz4 via lz4.frame.open "rb" streamed; 7z decompression is deliberately unsupported.
- Candidate rule: regular files strictly larger than THRESHOLD whose lowercased name does not end with any archive suffix. The file list is collected with rglob("*") before processing.
- Compression mode per file: destination is the name plus the algorithm's suffix; when it already exists print "SKIP <source>: output already exists: <name>" and continue. Otherwise create a NamedTemporaryFile (prefix ".compress-", delete=False, same directory), compress into it, atomically write its bytes to the destination with the source file's mode preserved (atomic_write with mode_from=source), unlink the original only after that write, and print "<source>: <original with thousands separators> -> <compressed> bytes (<ratio to 1 decimal>% of original; saved <saved> bytes)". Any exception prints "ERROR compressing <source>: <error>" to stderr; the temp file is always removed in a finally block. After the loop print an empty line plus "Compressed N file(s); net space freed: N bytes" with freed = sum of per-file savings.
- Decompression mode per file: determine (algorithm, destination) via algorithm_for; skip non-archives, print "SKIP <source>: 7z extraction is not supported by this single-file script" for 7z, and "SKIP <source>: output already exists: <name>" for existing destinations. Otherwise NamedTemporaryFile (prefix ".decompress-"), stream-decompress into it, atomically write the bytes to the destination (default mode, no mode_from), unlink the archive, and print "<source>: <archive size> -> <output size> bytes (archive is <ratio>% of output; net space freed <bytes>)". Errors print "ERROR decompressing <source>: <error>" to stderr with the same finally cleanup; summary line "Decompressed N file(s); net space freed: N bytes".
- List mode: without --show-reduction simply print each candidate path. With it, test-compress each candidate into a temp file (prefix ".compress-test-", same directory) using the selected algorithm, print "<path>  (<reduction to 1 decimal>% reduction)" where reduction = (original - compressed) / original * 100, and print "ERROR testing <path>: <error>" to stderr on failure; temp files are always cleaned up. List mode never deletes or replaces anything.
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, stdlib + dh + brotli + lz4 + py7zr + zstandard, main-guard entry raising SystemExit(main()).
"""

from __future__ import annotations
import argparse
import bz2
from fnmatch import fnmatchcase
import gzip
import lzma
import os
from pathlib import Path
import shutil
import sys
import tempfile
from typing import TYPE_CHECKING

from dh import atomic_write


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


THRESHOLD: int = 500 * 1024
CHUNK_SIZE: int = 1024 * 1024
ARCHIVE_SUFFIXES: dict[str, str] = {".xz": "", ".gz": "", ".bz2": "", ".br": "", ".zst": "", ".lz4": "", ".7z": ""}


def list_matches(root: Path, algorithm: str, show_reduction: bool) -> None:

    suffixes = (".xz", ".gz", ".bz2", ".br", ".zst", ".lz4", ".7z")
    for source in rglob(root, "*"):
        if not source.is_file() or source.stat().st_size <= THRESHOLD:
            continue
        if source.name.lower().endswith(suffixes):
            continue
        if not show_reduction:
            print(source)
            continue
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(dir=source.parent, prefix=".compress-test-", delete=False) as temp:
                temp_path = Path(temp.name)
            compress_stream(source, temp_path, algorithm)
            original_size = source.stat().st_size
            compressed_size = temp_path.stat().st_size
            reduction = (original_size - compressed_size) / original_size * 100
            print(f"{source}  ({reduction:.1f}% reduction)")
        except Exception as exc:
            print(f"ERROR testing {source}: {exc}", file=sys.stderr)
        finally:
            if temp_path and temp_path.exists():
                temp_path.unlink()


def compress_stream(source: Path, destination: Path, algorithm: str) -> None:

    import brotli
    import lz4.frame
    import py7zr
    import zstandard

    if algorithm == "xz":
        with source.open("rb") as src, lzma.open(destination, "wb", preset=6) as dst:
            shutil.copyfileobj(src, dst, CHUNK_SIZE)
    elif algorithm == "gz":
        with source.open("rb") as src, gzip.open(destination, "wb", compresslevel=6) as dst:
            shutil.copyfileobj(src, dst, CHUNK_SIZE)
    elif algorithm == "bz2":
        with source.open("rb") as src, bz2.open(destination, "wb", compresslevel=9) as dst:
            shutil.copyfileobj(src, dst, CHUNK_SIZE)
    elif algorithm == "zstd":
        compressor = zstandard.ZstdCompressor(level=3)
        with source.open("rb") as src, destination.open("wb") as dst:
            compressor.copy_stream(src, dst)
    elif algorithm == "br":
        compressor = brotli.Compressor()
        with source.open("rb") as src, destination.open("wb") as dst:
            while chunk := src.read(CHUNK_SIZE):
                dst.write(compressor.process(chunk))
            dst.write(compressor.finish())
    elif algorithm == "lz4":
        with source.open("rb") as src, lz4.frame.open(destination, "wb") as dst:
            shutil.copyfileobj(src, dst, CHUNK_SIZE)
    elif algorithm == "7z":
        with py7zr.SevenZipFile(destination, "w") as archive:
            archive.write(source, arcname=source.name)


def decompress_stream(source: Path, destination: Path, algorithm: str) -> None:

    import brotli
    import lz4.frame
    import zstandard

    if algorithm == "xz":
        opener = lzma.open
        with opener(source, "rb") as src, destination.open("wb") as dst:
            shutil.copyfileobj(src, dst, CHUNK_SIZE)
    elif algorithm == "gz":
        with gzip.open(source, "rb") as src, destination.open("wb") as dst:
            shutil.copyfileobj(src, dst, CHUNK_SIZE)
    elif algorithm == "bz2":
        with bz2.open(source, "rb") as src, destination.open("wb") as dst:
            shutil.copyfileobj(src, dst, CHUNK_SIZE)
    elif algorithm == "zstd":
        with source.open("rb") as src, destination.open("wb") as dst:
            zstandard.ZstdDecompressor().copy_stream(src, dst)
    elif algorithm == "br":
        decompressor = brotli.Decompressor()
        with source.open("rb") as src, destination.open("wb") as dst:
            while chunk := src.read(CHUNK_SIZE):
                dst.write(decompressor.process(chunk))
    elif algorithm == "lz4":
        with lz4.frame.open(source, "rb") as src, destination.open("wb") as dst:
            shutil.copyfileobj(src, dst, CHUNK_SIZE)


def algorithm_for(path: Path):
    name = path.name.lower()
    if name.endswith((".tar.gz", ".tar.bz2", ".tar.xz")):
        return None, None
    for suffix, algorithm in (
        (".xz", "xz"),
        (".gz", "gz"),
        (".bz2", "bz2"),
        (".br", "br"),
        (".zst", "zstd"),
        (".lz4", "lz4"),
        (".7z", "7z"),
    ):
        if name.endswith(suffix):
            return algorithm, path.with_name(path.name[: -len(suffix)])
    return None, None


def compress_tree(root: Path, algorithm: str) -> None:

    freed = 0
    processed = 0
    files = list(rglob(root, "*"))
    for source in files:
        if not source.is_file() or source.stat().st_size <= THRESHOLD:
            continue
        if source.name.lower().endswith(tuple(ARCHIVE_SUFFIXES)):
            continue
        suffix = {"xz": ".xz", "gz": ".gz", "bz2": ".bz2", "zstd": ".zst", "br": ".br", "lz4": ".lz4", "7z": ".7z"}[
            algorithm
        ]
        destination = source.with_name(source.name + suffix)
        if destination.exists():
            print(f"SKIP {source}: output already exists: {destination.name}")
            continue
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(dir=source.parent, prefix=".compress-", delete=False) as temp:
                temp_path = Path(temp.name)
            compress_stream(source, temp_path, algorithm)
            compressed_size = temp_path.stat().st_size
            original_size = source.stat().st_size

            atomic_write(destination, temp_path.read_bytes(), format="bytes", mode_from=source)
            temp_path = None
            source.unlink()
            ratio = compressed_size / original_size * 100 if original_size else 0
            saved = original_size - compressed_size
            freed += saved
            processed += 1
            print(
                f"{source}: {original_size:,} -> {compressed_size:,} bytes "
                f"({ratio:.1f}% of original; saved {saved:,} bytes)"
            )
        except Exception as exc:
            print(f"ERROR compressing {source}: {exc}", file=sys.stderr)
        finally:
            if temp_path and temp_path.exists():
                temp_path.unlink()
    print(f"\nCompressed {processed} file(s); net space freed: {freed:,} bytes")


def decompress_tree(root: Path) -> None:

    archives = list(rglob(root, "*"))
    freed = 0
    processed = 0
    for source in archives:
        if not source.is_file():
            continue
        algorithm, destination = algorithm_for(source)
        if not algorithm:
            continue
        if algorithm == "7z":
            print(f"SKIP {source}: 7z extraction is not supported by this single-file script")
            continue
        if destination.exists():
            print(f"SKIP {source}: output already exists: {destination.name}")
            continue
        archive_size = source.stat().st_size
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(dir=source.parent, prefix=".decompress-", delete=False) as temp:
                temp_path = Path(temp.name)
            decompress_stream(source, temp_path, algorithm)
            output_size = temp_path.stat().st_size

            atomic_write(destination, temp_path.read_bytes(), format="bytes")
            temp_path = None
            source.unlink()
            net_freed = archive_size - output_size
            freed += net_freed
            processed += 1
            ratio = archive_size / output_size * 100 if output_size else 0
            print(
                f"{source}: {archive_size:,} -> {output_size:,} bytes "
                f"(archive is {ratio:.1f}% of output; net space freed {net_freed:,} bytes)"
            )
        except Exception as exc:
            print(f"ERROR decompressing {source}: {exc}", file=sys.stderr)
        finally:
            if temp_path and temp_path.exists():
                temp_path.unlink()
    print(f"\nDecompressed {processed} file(s); net space freed: {freed:,} bytes")


def main() -> None:

    parser = argparse.ArgumentParser(description="Recursively compress or decompress files under the current folder.")
    parser.add_argument(
        "-b",
        choices=("xz", "zstd", "gz", "bz2", "br", "lz4", "7z"),
        default="xz",
        help="compression algorithm (default: xz)",
    )
    parser.add_argument("-d", action="store_true", help="decompress supported archive files instead of compressing")
    parser.add_argument(
        "-l", "--list", action="store_true", help="print matching filenames without compressing or deleting files"
    )
    parser.add_argument(
        "-s",
        "--show-reduction",
        action="store_true",
        help="with --list, test-compress files and show their size reduction",
    )
    args = parser.parse_args()
    if args.list:
        list_matches(Path(), args.b, args.show_reduction)
    elif args.d:
        decompress_tree(Path())
    else:
        compress_tree(Path(), args.b)


if __name__ == "__main__":
    raise SystemExit(main())
