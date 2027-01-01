#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement smart_archiver.py, a Termux CLI compression tool that picks the best compression algorithm per file from its extension and content, compresses single files or directories into archives, and decompresses its own outputs.

## Goal

A command-line utility for Android/Termux that compresses files with an automatically chosen algorithm (zstd, brotli, lzma, gzip, bz2, lz4), creates compressed tar archives of directory trees, and reverses both operations. Input: file paths (compress/decompress) or a directory (archive/benchmark). Output: compressed sibling files, tar archives, and a machine-readable result dict per file. All work is in-memory (files are read whole with open(path, "rb").read()); the tool targets files that fit in RAM.

## Interface

Module-level API:

- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive filename matcher built on os.scandir. Never follows symlinks (symlinked files and dirs are skipped entirely). Skips the default heavy-directory table (git/hg/svn metadata, __pycache__, mypy/pytest/ruff caches, tox/nox, venvs and env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle) unless a custom skip set is passed. A pattern containing a slash delegates to pathlib rglob; otherwise fnmatch-case matching applies to every entry name (both files and directories are matched). Unreadable directories are silently ignored.
- EXTENSION_MAP: dict mapping lowercase file extensions to {"algo": str, "level": int}. Contract: text formats (.txt .log .csv .json .xml .html .css .js .md .yaml .yml .sql) map to brotli level 11; source code (.py .c .cpp .h .java .go .rs .rb .php .swift .kt) to zstd 19; already-compressed/media formats (.zip .gz .bz2 .xz .7z .rar .zst .br .jpg .jpeg .png .gif .webp .mp4 .avi .mkv .mov .wmv .flv .mp3 .flac .aac .ogg .docx .xlsx .pptx .epub) to lz4 1; opaque binaries (.bmp .exe .dll .so .bin .pdf .wav .tar) to zstd 19.
- DEFAULT_SETTINGS: small_text = brotli 11; large_text = zstd 19; small_binary = zstd 19; large_binary = zstd 21; already_compressed = lz4 1.
- compress_zstd(data: bytes, level: int) -> bytes; compress_brotli_standard(data, level) -> bytes (brotli.compress with quality=level); compress_brotli_streaming(data, level, chunk_size=512*1024) -> bytes (incremental brotli Compressor fed 512 KiB chunks, then finish, parts joined); compress_lzma (lzma preset), compress_gzip (GzipFile into BytesIO with compresslevel), compress_bz2 (compresslevel), compress_lz4 (lz4.frame compression_level). Third-party imports are local to each function.
- compress_data(data: bytes, algo: str, level: int, is_large: bool = False) -> bytes: dispatch table; brotli uses the streaming variant when is_large else the standard one; unknown algo raises ValueError(f"Unknown algorithm: {algo}").
- is_already_compressed(data: bytes, sample_size: int = 4096) -> bool: True when data starts with a known compressed/image magic number (gzip 1F 8B, bzip2 BZh, xz FD 37 7A 58 5A, zip PK 03 04, zstd 28 B5 2F FD, PNG 89 50 4E 47, JPEG FF D8 FF, rar Rar!, 7z 37 7A BC AF 27 1C). Data shorter than 4 bytes is False. sample_size is accepted for API compatibility but unused.
- choose_algorithm(path, data=None, file_size=None) -> dict[str, str | int]: extension map hit wins. Otherwise file_size defaults to len(data) or the file stat size; already-compressed magic yields lz4 1; otherwise a text heuristic on the first 8192 bytes (no NUL byte and over 80 percent printable/whitespace) classifies text vs binary, and the 10 MiB / 100 MiB size thresholds select small_text, large_text, small_binary or large_binary (binary between the thresholds is small_binary).
- compress_single_file(path, output_path=None, remove_original=False, verbose=False) -> dict[str, Any]: reads the file, chooses algorithm, compresses (is_large when data exceeds 50 MiB), writes the output. Default output name is str(path) + "." + algo; an output_path ending in a slash is treated as a directory and gets name + "." + algo inside it; anything else is the literal output file path. remove_original unlinks the source after a successful write. Result dict keys: file, output, algorithm, level, original_size, compressed_size, ratio (percent), time (seconds), success=True. Any exception yields {"file", "success": False, "error": str(e)} with the error logged only in verbose mode; it never raises.
- compress_multiple_files(paths, output_dir=None, max_workers=None, remove_original=False, verbose=False) -> list[dict]: creates output_dir (parents allowed) when given, then a ProcessPoolExecutor with max_workers (default 8) submits compress_single_file per path, passing output_dir/name + ".compressed" as output when output_dir is set; results are collected in completion order via as_completed. Verbose mode logs a debug line per completed file.
- create_tar_archive(source_dir, output_path=None, compression="auto", level=None, parallel=False, max_workers=None) -> tuple[Path, dict[str, Any]]: builds an uncompressed tar first with tarfile.open(path, "w"), adding every non-symlink regular file found by rglob with arcname relative to source_dir; default output name is source_dir.name plus a YYYYMMDD_HHMMSS timestamp. Known compression suffixes (.gz .xz .zst .br) are stripped from the requested name; for an explicit algorithm the suffix is also removed via with_suffix(""). Then, unless compression == "none", the tar bytes are re-read and compressed: "auto" re-runs choose_algorithm on the tar bytes with total_size as file_size; a named algorithm uses the given level or defaults (brotli 11, zstd 19, anything else 9); anything else raises ValueError. Writes tar_path + "." + algo, deletes the plain tar, prints a summary (path, MB size, ratio percent, elapsed seconds, algorithm and level), and returns (final_path, {"file_count", "original_size", "compressed_size", "ratio", "time", "algorithm", "level"}). With compression "none" the plain tar stays and the result dict has file_count, original_size, time only. parallel and max_workers are accepted for compatibility; file addition is sequential.
- decompress_file(compressed_path, output_dir=None, verbose=False) -> Path | str: maps suffix (.zstd/.zst to zstd, .br to brotli, .lz4, .xz to lzma, .gz to gzip, .bz2) to a decompressor; unknown suffix raises ValueError(f"Unknown compression format: {ext}"). Decompresses fully in memory. Output file is output_dir/stem when output_dir is given, else the input path minus its suffix; if the resulting name still ends in .tar that suffix is also stripped. When the payload is a tar archive (output path ends .tar) it is extracted with tarfile.extractall into output_dir or parent/stem (directory created if missing), the tar file is deleted, and the extraction directory Path is returned; otherwise the output Path is returned. gzip/brotli/lz4/zstd decompression helpers are imported locally.

CLI (argparse, description "Smart Archiver - Automatically chooses best compression algorithm", RawDescriptionHelpFormatter with an examples epilog): subcommands compress, archive, decompress, benchmark on dest "command".
- compress: positional files nargs "+" (glob patterns, expanded via Path().glob in order); -o/--output-dir; -p/--parallel store_true; -j/--jobs int default 8; --remove store_true; -v/--verbose store_true. Parallel path used only when --parallel and more than one expanded file; otherwise files are compressed sequentially in-process. After a parallel run a summary is printed: successful count out of total, failed count as a warning, and total original versus compressed MB with the overall ratio percent. If no patterns match anything, log error "No files found matching ..." and exit 1.
- archive: positional directory; -o/--output; -c/--compression default "auto" with choices auto, zstd, brotli, lz4, lzma, gzip, bz2, none; -l/--level int; --parallel store_true; -v/--verbose store_true; forwards to create_tar_archive.
- decompress: positional files nargs "+"; -o/--output-dir; -v/--verbose; calls decompress_file per file.
- benchmark: positional input (file or directory); -o/--output JSON path; -v/--verbose. Uses benchmark_hybrid(data, len(data)) from the external module hybrid_compression_benchmark. Directory input is first tarred into a temporary directory; with -o the results are filtered to int/float/str values and dumped as JSON (indent 2) and the save location printed. File input computes the benchmark only (results are not persisted).
- No subcommand: print help and exit 1.

Exit codes: 1 for missing subcommand or no matching compress patterns; argparse errors exit 2; compression failures inside compress_single_file do not change the exit code.

## Behavior & Invariants

- Logging: loguru configured at startup to remove the default handler and add stderr at INFO level with a colored timestamp, level name, and message format. All progress chatter ("Creating archive from ...", "Archived N files (X MB)", algorithm and result lines) goes to stdout via print; loguru carries warnings/errors/debug lines.
- Errors are contained: a failed file never aborts a batch; per-file results carry success False plus the error string.
- Time measurement uses time.time() around each operation; ratio is always compressed divided by original times 100 (percent, one decimal when printed).
- Empty files: choose_algorithm sees empty data as text (empty sample passes the no-NUL test but the printable ratio over an empty sample must be guarded to avoid division by zero; an empty file should fall through to small_text/large_text by size).
- Files already compressed by magic detection get lz4 level 1 so recompression does not waste CPU.
- The tar archive step reads the whole tar into memory before compressing; archives larger than available RAM will fail - acceptable for the Termux use case.
- decompress output naming: for input document.txt.zstd the output file is document.txt (or directory/document.txt with -o); for archive.tar.zstd the payload tar is extracted into a directory and removed, so only the extracted tree remains.

## Constraints

- . Python 3.10+ union syntax in annotations is fine (no __future__ import in source).
- Stdlib modules used: argparse, bz2, datetime, fnmatch, gzip, io (BytesIO), json, lzma, os, pathlib, sys, tempfile, time, typing, tarfile, concurrent.futures (imported inside compress_multiple_files).
- Third-party dependencies, exactly: loguru (logger), zstandard, brotli, lz4.frame (all imported lazily inside the compress/decompress functions), plus hybrid_compression_benchmark (provides benchmark_hybrid(data: bytes, size: int) -> dict mapping algorithm name to a dict of metrics; only called by the benchmark subcommand). zstandard usage: ZstdCompressor(level=...).compress and ZstdDecompressor().decompress; brotli usage: compress(data, quality=...), Compressor with process/finish, decompress; lz4.frame usage: compress(data, compression_level=...), decompress.
- Keep the compress-then-tar round trip architecture (plain tar built first, then whole-file compression of the tar) and the per-extension preset tables as the source of algorithm truth.

## Known Issues

- create_tar_archive accepts parallel and max_workers but never uses them; the contract is that they are inert compatibility parameters and addition stays sequential.
- is_already_compressed ignores its sample_size argument; keep the signature for compatibility.
- In the sequential compress path the CLI passes --output-dir directly as compress_single_file's output_path; a value without a trailing slash would be misread as a literal output filename. Intended behavior: an -o directory must be treated as a directory in both serial and parallel modes (parallel mode appends ".compressed" while serial mode appends the algorithm suffix; keep those suffixes as specified above).
- benchmark with a single file input computes results but discards them; intended behavior is to honor -o for both input kinds.

## Spec Gaps

- The exact metric keys returned by hybrid_compression_benchmark.benchmark_hybrid are external and unspecified here; the benchmark command must only filter non-numeric values when serializing.
"""

import argparse
import bz2
from datetime import datetime
from fnmatch import fnmatchcase
import gzip
from io import BytesIO
import json
import lzma
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import Any, List, Tuple

from loguru import logger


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


EXTENSION_MAP: dict[str, dict[str, str | int]] = {
    ".txt": {"algo": "brotli", "level": 11},
    ".log": {"algo": "brotli", "level": 11},
    ".csv": {"algo": "brotli", "level": 11},
    ".json": {"algo": "brotli", "level": 11},
    ".xml": {"algo": "brotli", "level": 11},
    ".html": {"algo": "brotli", "level": 11},
    ".css": {"algo": "brotli", "level": 11},
    ".js": {"algo": "brotli", "level": 11},
    ".md": {"algo": "brotli", "level": 11},
    ".yaml": {"algo": "brotli", "level": 11},
    ".yml": {"algo": "brotli", "level": 11},
    ".sql": {"algo": "brotli", "level": 11},
    ".py": {"algo": "zstd", "level": 19},
    ".c": {"algo": "zstd", "level": 19},
    ".cpp": {"algo": "zstd", "level": 19},
    ".h": {"algo": "zstd", "level": 19},
    ".java": {"algo": "zstd", "level": 19},
    ".go": {"algo": "zstd", "level": 19},
    ".rs": {"algo": "zstd", "level": 19},
    ".rb": {"algo": "zstd", "level": 19},
    ".php": {"algo": "zstd", "level": 19},
    ".swift": {"algo": "zstd", "level": 19},
    ".kt": {"algo": "zstd", "level": 19},
    ".zip": {"algo": "lz4", "level": 1},
    ".gz": {"algo": "lz4", "level": 1},
    ".bz2": {"algo": "lz4", "level": 1},
    ".xz": {"algo": "lz4", "level": 1},
    ".7z": {"algo": "lz4", "level": 1},
    ".rar": {"algo": "lz4", "level": 1},
    ".zst": {"algo": "lz4", "level": 1},
    ".br": {"algo": "lz4", "level": 1},
    ".jpg": {"algo": "lz4", "level": 1},
    ".jpeg": {"algo": "lz4", "level": 1},
    ".png": {"algo": "lz4", "level": 1},
    ".gif": {"algo": "lz4", "level": 1},
    ".bmp": {"algo": "zstd", "level": 19},
    ".webp": {"algo": "lz4", "level": 1},
    ".mp4": {"algo": "lz4", "level": 1},
    ".avi": {"algo": "lz4", "level": 1},
    ".mkv": {"algo": "lz4", "level": 1},
    ".mov": {"algo": "lz4", "level": 1},
    ".wmv": {"algo": "lz4", "level": 1},
    ".flv": {"algo": "lz4", "level": 1},
    ".mp3": {"algo": "lz4", "level": 1},
    ".flac": {"algo": "lz4", "level": 1},
    ".wav": {"algo": "zstd", "level": 19},
    ".aac": {"algo": "lz4", "level": 1},
    ".ogg": {"algo": "lz4", "level": 1},
    ".exe": {"algo": "zstd", "level": 19},
    ".dll": {"algo": "zstd", "level": 19},
    ".so": {"algo": "zstd", "level": 19},
    ".bin": {"algo": "zstd", "level": 19},
    ".pdf": {"algo": "zstd", "level": 19},
    ".docx": {"algo": "lz4", "level": 1},
    ".xlsx": {"algo": "lz4", "level": 1},
    ".pptx": {"algo": "lz4", "level": 1},
    ".epub": {"algo": "lz4", "level": 1},
    ".tar": {"algo": "zstd", "level": 19},
}

DEFAULT_SETTINGS: dict[str, dict[str, str | int]] = {
    "small_text": {"algo": "brotli", "level": 11},
    "large_text": {"algo": "zstd", "level": 19},
    "small_binary": {"algo": "zstd", "level": 19},
    "large_binary": {"algo": "zstd", "level": 21},
    "already_compressed": {"algo": "lz4", "level": 1},
}


def compress_zstd(data: bytes, level: int) -> bytes:
    import zstandard as zstd

    compressor = zstd.ZstdCompressor(level=level)
    return compressor.compress(data)


def compress_brotli_standard(data: bytes, level: int) -> bytes:
    import brotli

    return brotli.compress(data, quality=level)


def compress_brotli_streaming(data: bytes, level: int, chunk_size: int = 512 * 1024) -> bytes:
    import brotli

    compressor = brotli.Compressor(quality=level)
    result_parts: list[bytes] = []
    for i in range(0, len(data), chunk_size):
        chunk = data[i : i + chunk_size]
        result_parts.append(compressor.process(chunk))
    result_parts.append(compressor.finish())
    return b"".join(result_parts)


def compress_lzma(data: bytes, level: int) -> bytes:
    return lzma.compress(data, preset=level)


def compress_gzip(data: bytes, level: int) -> bytes:
    out = BytesIO()
    with gzip.GzipFile(fileobj=out, mode="wb", compresslevel=level) as gz:
        gz.write(data)
    return out.getvalue()


def compress_bz2(data: bytes, level: int) -> bytes:
    return bz2.compress(data, compresslevel=level)


def compress_lz4(data: bytes, level: int) -> bytes:
    import lz4.frame

    return lz4.frame.compress(data, compression_level=level)


def compress_data(data: bytes, algo: str, level: int, is_large: bool = False) -> bytes:
    if algo == "zstd":
        return compress_zstd(data, level)
    elif algo == "brotli":
        if is_large:
            return compress_brotli_streaming(data, level)
        else:
            return compress_brotli_standard(data, level)
    elif algo == "lzma":
        return compress_lzma(data, level)
    elif algo == "gzip":
        return compress_gzip(data, level)
    elif algo == "bz2":
        return compress_bz2(data, level)
    elif algo == "lz4":
        return compress_lz4(data, level)
    else:
        raise ValueError(f"Unknown algorithm: {algo}")


def is_already_compressed(data: bytes, sample_size: int = 4096) -> bool:
    if len(data) < 4:
        return False

    magic_bytes: list[tuple[bytes, str]] = [
        (b"\x1f\x8b", "gzip"),
        (b"BZh", "bzip2"),
        (b"\xfd7zXZ", "xz"),
        (b"PK\x03\x04", "zip"),
        (b"(\xb5/\xfd", "zstd"),
        (b"\x89PNG\r\n\x1a\n", "png"),
        (b"\xff\xd8\xff", "jpeg"),
        (b"Rar!", "rar"),
        (b"7z\xbc\xaf'\x1c", "7z"),
    ]

    return any(data.startswith(magic) for magic, _ in magic_bytes)


def choose_algorithm(path: str | Path, data: bytes | None = None, file_size: int | None = None) -> dict[str, str | int]:
    ext = Path(path).suffix.lower()
    if ext in EXTENSION_MAP:
        return EXTENSION_MAP[ext]

    if file_size is None and data is not None:
        file_size = len(data)
    elif file_size is None:
        file_size = Path(path).stat().st_size

    if data is not None and is_already_compressed(data):
        return DEFAULT_SETTINGS["already_compressed"]

    is_text = False
    if data is not None:
        sample = data[: min(8192, len(data))]
        if b"\x00" not in sample:
            printable = sum(32 <= b <= 126 or b in (9, 10, 13) for b in sample)
            is_text = printable / len(sample) > 0.8

    if is_text:
        if file_size < 10 * 1024 * 1024:
            return DEFAULT_SETTINGS["small_text"]
        else:
            return DEFAULT_SETTINGS["large_text"]
    elif file_size < 10 * 1024 * 1024:
        return DEFAULT_SETTINGS["small_binary"]
    elif file_size > 100 * 1024 * 1024:
        return DEFAULT_SETTINGS["large_binary"]
    else:
        return DEFAULT_SETTINGS["small_binary"]


def compress_single_file(
    path: str | Path, output_path: str | Path | None = None, remove_original: bool = False, verbose: bool = False
) -> dict[str, Any]:
    start_time = time.time()
    try:
        with open(path, "rb") as f:
            data = f.read()

        settings = choose_algorithm(path, data)
        algo = str(settings["algo"])
        level = int(settings["level"])
        is_large = len(data) > 50 * 1024 * 1024

        compressed_data = compress_data(data, algo, level, is_large)

        if output_path is None:
            output_path = str(path) + f".{algo}"
        elif str(output_path).endswith(("/", "\\")):
            output_path = Path(output_path) / (Path(path).name + f".{algo}")
        else:
            output_path = Path(output_path)

        with open(output_path, "wb") as f:
            f.write(compressed_data)

        if remove_original:
            Path(path).unlink()

        elapsed = time.time() - start_time
        original_size = len(data)
        compressed_size = len(compressed_data)
        ratio = compressed_size / original_size * 100

        if verbose:
            print(
                f"✓ {Path(path).name}: {algo.upper()}:{level} "
                f"{original_size:,d} → {compressed_size:,d} bytes ({ratio:.1f}%) "
                f"in {elapsed:.2f}s"
            )

        return {
            "file": str(path),
            "output": str(output_path),
            "algorithm": algo,
            "level": level,
            "original_size": original_size,
            "compressed_size": compressed_size,
            "ratio": ratio,
            "time": elapsed,
            "success": True,
        }
    except Exception as e:
        if verbose:
            logger.error(f"✗ Failed to compress {path}: {e}")
        return {"file": str(path), "success": False, "error": str(e)}


def compress_multiple_files(
    paths: list[str | Path],
    output_dir: str | Path | None = None,
    max_workers: int | None = None,
    remove_original: bool = False,
    verbose: bool = False,
) -> list[dict[str, Any]]:
    from concurrent.futures import ProcessPoolExecutor, as_completed

    if max_workers is None:
        max_workers = 8

    if output_dir:
        Path(output_dir).mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []

    with ProcessPoolExecutor(max_workers=max_workers) as executor:
        futures: dict[Any, str | Path] = {}
        for path in paths:
            output_path = Path(output_dir) / (Path(path).name + ".compressed") if output_dir else None
            future = executor.submit(compress_single_file, path, output_path, remove_original, verbose)
            futures[future] = path

        for future in as_completed(futures):
            result = future.result()
            results.append(result)
            if verbose and result["success"]:
                file_name = Path(result["file"]).name
                logger.debug(f"  Completed: {file_name} ({result['algorithm']})")

    return results


def create_tar_archive(
    source_dir: str | Path,
    output_path: str | Path | None = None,
    compression: str = "auto",
    level: int | None = None,
    parallel: bool = False,
    max_workers: int | None = None,
) -> tuple[Path, dict[str, Any]]:
    import tarfile

    start_time = time.time()
    source_dir = Path(source_dir)

    if output_path is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = f"{source_dir.name}_{timestamp}.tar"

    tar_path = Path(str(output_path).replace(".gz", "").replace(".xz", "").replace(".zst", "").replace(".br", ""))

    if compression != "none" and compression != "auto":
        tar_path = tar_path.with_suffix("")

    print(f"Creating archive from {source_dir}...")
    file_count = 0
    total_size = 0

    with tarfile.open(tar_path, "w") as tar:
        for item in rglob(source_dir, "*"):
            if item.is_file() and not item.is_symlink():
                tar.add(item, arcname=item.relative_to(source_dir))
                file_count += 1
                total_size += item.stat().st_size
                if file_count % 1000 == 0:
                    logger.debug(f"  Added {file_count} files...")

    print(f"\nArchived {file_count} files ({total_size / 1024 / 1024:.2f} MB)")

    if compression != "none":
        with open(tar_path, "rb") as f:
            tar_data = f.read()

        if compression == "auto":
            settings = choose_algorithm(tar_path, tar_data, total_size)
            algo = str(settings["algo"])
            level = int(settings["level"])
        elif compression in ["zstd", "brotli", "lz4", "lzma", "gzip", "bz2"]:
            algo = compression
            level = level or (11 if algo == "brotli" else 19 if algo == "zstd" else 9)
        else:
            raise ValueError(f"Unsupported compression: {compression}")

        print(f"Compressing with {algo.upper()} (level {level})...")
        is_large = len(tar_data) > 50 * 1024 * 1024
        compressed_data = compress_data(tar_data, algo, level, is_large)

        compressed_path = Path(f"{tar_path}.{algo}")
        with open(compressed_path, "wb") as f:
            f.write(compressed_data)

        Path(tar_path).unlink()
        final_path = compressed_path
        elapsed = time.time() - start_time
        compressed_size = len(compressed_data)
        ratio = compressed_size / total_size * 100

        print(f"\n✓ Archive created: {final_path}")
        print(f"  Size: {compressed_size / 1024 / 1024:.2f} MB ({ratio:.1f}% of original)")
        print(f"  Time: {elapsed:.2f}s")
        print(f"  Algorithm: {algo.upper()} level {level}")

        return final_path, {
            "file_count": file_count,
            "original_size": total_size,
            "compressed_size": compressed_size,
            "ratio": ratio,
            "time": elapsed,
            "algorithm": algo,
            "level": level,
        }
    else:
        elapsed = time.time() - start_time
        print(f"\n✓ Archive created: {tar_path}")
        print(f"  Size: {total_size / 1024 / 1024:.2f} MB")
        print(f"  Time: {elapsed:.2f}s")

        return tar_path, {"file_count": file_count, "original_size": total_size, "time": elapsed}


def decompress_file(
    compressed_path: str | Path, output_dir: str | Path | None = None, verbose: bool = False
) -> Path | str:
    import tarfile
    import brotli
    import lz4.frame
    import zstandard as zstd

    compressed_path = Path(compressed_path)
    ext = compressed_path.suffix.lower()

    algo_map = {
        ".zstd": "zstd",
        ".zst": "zstd",
        ".br": "brotli",
        ".lz4": "lz4",
        ".xz": "lzma",
        ".gz": "gzip",
        ".bz2": "bz2",
    }

    algo = algo_map.get(ext)
    if not algo:
        raise ValueError(f"Unknown compression format: {ext}")

    with open(compressed_path, "rb") as f:
        compressed_data = f.read()

    if algo == "zstd":
        decompressor = zstd.ZstdDecompressor()
        data = decompressor.decompress(compressed_data)
    elif algo == "brotli":
        data = brotli.decompress(compressed_data)
    elif algo == "lz4":
        data = lz4.frame.decompress(compressed_data)
    elif algo == "lzma":
        data = lzma.decompress(compressed_data)
    elif algo == "gzip":
        with gzip.GzipFile(fileobj=BytesIO(compressed_data)) as gz:
            data = gz.read()
    elif algo == "bz2":
        data = bz2.decompress(compressed_data)
    else:
        raise ValueError(f"Decompression not implemented for {algo}")

    if output_dir:
        output_path = Path(output_dir) / compressed_path.stem
    else:
        output_path = compressed_path.with_suffix("")
        if output_path.suffix in [".tar"]:
            output_path = output_path.with_suffix("")

    with open(output_path, "wb") as f:
        f.write(data)

    if output_path.suffix == ".tar":
        extract_dir = output_dir or output_path.parent / output_path.stem
        extract_dir.mkdir(exist_ok=True)
        with tarfile.open(output_path, "r") as tar:
            tar.extractall(extract_dir)
        Path(output_path).unlink()
        if verbose:
            print(f"✓ Extracted to: {extract_dir}")
        return extract_dir

    if verbose:
        print(f"✓ Decompressed to: {output_path}")
    return output_path


def main() -> None:
    import tarfile
    from hybrid_compression_benchmark import benchmark_hybrid

    parser = argparse.ArgumentParser(
        description="Smart Archiver - Automatically chooses best compression algorithm",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python smart_archiver.py compress document.txt
  python smart_archiver.py compress *.log --parallel --output-dir compressed/
  python smart_archiver.py archive myfolder/ --compression auto
  python smart_archiver.py archive myfolder/ --compression zstd --level 22
  python smart_archiver.py decompress document.txt.zstd
        """,
    )

    subparsers = parser.add_subparsers(dest="command", help="Commands")

    compress_parser = subparsers.add_parser("compress", help="Compress files")
    compress_parser.add_argument("files", nargs="+", help="Files to compress")
    compress_parser.add_argument("-o", "--output-dir", help="Output directory")
    compress_parser.add_argument("-p", "--parallel", action="store_true", help="Enable parallel compression")
    compress_parser.add_argument("-j", "--jobs", type=int, default=8, help="Number of parallel jobs (default: 8)")
    compress_parser.add_argument("--remove", action="store_true", help="Remove original files after compression")
    compress_parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")

    archive_parser = subparsers.add_parser("archive", help="Create compressed archive")
    archive_parser.add_argument("directory", help="Directory to archive")
    archive_parser.add_argument("-o", "--output", help="Output file path")
    archive_parser.add_argument(
        "-c",
        "--compression",
        default="auto",
        choices=["auto", "zstd", "brotli", "lz4", "lzma", "gzip", "bz2", "none"],
        help="Compression algorithm (default: auto)",
    )
    archive_parser.add_argument("-l", "--level", type=int, help="Compression level (algorithm-specific)")
    archive_parser.add_argument("--parallel", action="store_true", help="Use parallel processing for file addition")
    archive_parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")

    decompress_parser = subparsers.add_parser("decompress", help="Decompress files")
    decompress_parser.add_argument("files", nargs="+", help="Files to decompress")
    decompress_parser.add_argument("-o", "--output-dir", help="Output directory")
    decompress_parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")

    benchmark_parser = subparsers.add_parser("benchmark", help="Benchmark different algorithms")
    benchmark_parser.add_argument("input", help="Input file or directory")
    benchmark_parser.add_argument("-o", "--output", help="Output JSON file for results")
    benchmark_parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(1)

    if args.command == "compress":
        files: list[Path] = []
        for pattern in args.files:
            files.extend(Path().glob(pattern))

        if not files:
            logger.error(f"No files found matching {args.files}")
            sys.exit(1)

        if args.parallel and len(files) > 1:
            results = compress_multiple_files(
                files,
                output_dir=args.output_dir,
                max_workers=args.jobs,
                remove_original=args.remove,
                verbose=args.verbose,
            )

            successful = sum(1 for r in results if r["success"])
            failed = len(results) - successful
            total_original = sum(r.get("original_size", 0) for r in results if r["success"])
            total_compressed = sum(r.get("compressed_size", 0) for r in results if r["success"])

            print(f"\n{'=' * 40}")
            print("COMPRESSION SUMMARY")
            print(f"  Successful: {successful}/{len(results)} files")
            if failed:
                logger.warning(f"  Failed: {failed} files")
            if successful:
                print(f"  Total size: {total_original / 1024 / 1024:.2f} MB → {total_compressed / 1024 / 1024:.2f} MB")
                print(f"  Overall ratio: {total_compressed / total_original * 100:.1f}%")
        else:
            for path in files:
                compress_single_file(path, args.output_dir, args.remove, args.verbose)

    elif args.command == "archive":
        create_tar_archive(
            args.directory,
            output_path=args.output,
            compression=args.compression,
            level=args.level,
            parallel=args.parallel,
            max_workers=args.jobs,
        )

    elif args.command == "decompress":
        for path in args.files:
            decompress_file(path, args.output_dir, args.verbose)

    elif args.command == "benchmark":
        input_path = Path(args.input)
        if input_path.is_dir():
            with tempfile.TemporaryDirectory() as tmpdir:
                tar_path = Path(tmpdir) / "data.tar"
                with tarfile.open(tar_path, "w") as tar:
                    for item in rglob(input_path, "*"):
                        if item.is_file():
                            tar.add(item, arcname=item.relative_to(input_path))
                data = tar_path.read_bytes()
                results = benchmark_hybrid(data, len(data))

                if args.output:
                    serializable = {}
                    for name, info in results.items():
                        serializable[name] = {k: v for k, v in info.items() if isinstance(v, (int, float, str))}
                    with open(args.output, "w") as f:
                        json.dump(serializable, f, indent=2)
                    print(f"\nResults saved to {args.output}")
        else:
            with open(input_path, "rb") as f:
                data = f.read()
            results = benchmark_hybrid(data, len(data))


if __name__ == "__main__":
    logger.remove()
    logger.add(
        sys.stderr,
        level="INFO",
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
    )
    raise SystemExit(main())
