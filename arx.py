#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a multi-format archive extractor that verifies integrity, unwraps tar/zip/7z containers and raw zstd/brotli/lz4 streams, deletes archives after success, and recursively extracts nested archives found in the output.

## Goal
Termux CLI (python arx.py [archives...]): with arguments, extract exactly those files; without, recursively scan the CWD. One run unwraps several nesting layers because archives discovered among the extracted files are extracted too. Parallel across a worker pool; per-archive failures never abort the run.

## Interface
No argparse; sys.argv entries are archive paths (only existing files kept, resolved, deduplicated, sorted); no arguments means find_archives(".") over the CWD. Nothing to do prints three lines (nothing found, the supported formats list, and the usage hint "python extractor.py [archive1.tar archive2.zip ...]") and exits 1. Otherwise a multiprocessing Pool with dh.MAX_WORKERS processes maps extract_archive and prints "Summary: {s} successful, {f} failed/skipped".
Shared walker rglob(root, pattern="*", skip_dirs=None): scandir-based recursive fnmatch walk, symlink-safe, pruning _RGLIB_SKIP_DIRS, delegating slashed patterns to pathlib.
Constants: CHUNK_SIZE = 1048576; SUFFIX_TYPES, an ordered tuple of pairs suffix to type where the first matching suffix wins: .tar.gz gz, .tgz gz, .tar.xz xz, .tar.zst tar.zst, .tar.br tar.br, .tar.bz2 bz2, .tar.lz4 tar.lz4, .tar.7z 7z, .tar tar, .zip zip, .whl zip, .zst zst, .br br, .lz4 lz4, .7z 7z; SUPPORTED_EXT is the suffix set; TarReadMode is a Literal of r:, r:gz, r:xz, r:bz2 with TARFILE_MODES mapping tar, gz, xz, bz2 to those modes; STREAM_BACKENDS maps tar.zst and zst to zstd, tar.br and br to brotli, tar.lz4 and lz4 to lz4; RAW_TYPES is the set zst, br, lz4; ARCHIVE_ERRORS collects tarfile.TarError, lzma.LZMAError, gzip.BadGzipFile, zipfile.BadZipFile, OSError, EOFError, ValueError, RuntimeError, every existing py7zr exception class among Py7zrError, ArchiveError, Bad7zFile, zstandard.ZstdError, brotli.error, lz4.block.LZ4BlockError. brotli is imported as brotli with brotlicffi as fallback.
Functions: get_compression_type(path: Path) -> str | None; zstd_reader(source: BinaryIO) -> BinaryIO (ZstdDecompressor().stream_reader with read_across_frames=True, retried without the keyword on TypeError); decompression_stream(path, compression_type) contextmanager yielding a reader (lz4.frame.open for lz4; otherwise an open binary file wrapped by zstd_reader or BrotliStreamReader, closing the reader then the file); open_tar(path, compression_type) contextmanager yielding a TarFile (direct mode from TARFILE_MODES, else tarfile.open(fileobj=stream, mode="r|") over the decompression stream); check_integrity(archive_path: Path) -> bool; scan_archives(directory: Path) -> list[Path] (union of rglob matches for every supported suffix, sorted unique existing files); nested_candidates(extract_dir: Path, names: list[str]) -> list[Path]; extract_archive(archive_path: Path) -> bool; find_archives(directory: str = ".") -> list[Path].
BrotliStreamReader(io.RawIOBase): wraps a binary source with brotli.Decompressor and an internal buffer; readable() True; _fill reads CHUNK_SIZE bytes and appends decompressor.process output, and when the source ends while the decompressor is not finished raises brotli.error("Truncated brotli stream"); read(size=-1) returns up to size buffered bytes, draining fully for negative or missing sizes.

## Behavior and Invariants
- Integrity gate: zip verified with testzip() returning None; 7z with SevenZipFile.test(); raw types read the whole decompressed stream in CHUNK_SIZE slices; tar containers read all members. Any ARCHIVE_ERRORS failure prints "Integrity check failed for {name}: {e}" and fails the check.
- extract_archive returns False for a missing path without messages. It prints "Processing: {name}"; integrity or format failures print "Skipping {name} (...)" and return False. Zip and 7z extractall into the archive's parent directory; tar extractall uses filter="data"; raw streams decompress into the sibling path archive.with_suffix("") (an identical name raises ValueError "Cannot derive decompressed name") copied via shutil.copyfileobj. On success the archive file is unlinked (missing_ok) and "Successfully extracted and removed: {name}" printed; extraction errors print "Extraction failed for {name}: {e}" and return False without deleting.
- Nesting: after a successful extraction, every extracted name that is a real file inside the extract directory (resolved-path containment required) whose suffix maps to a known type is extracted recursively, so a .tar inside a .tar.gz or the .tar produced by a .tar.zst is unwrapped in the same run; nested failures are non-fatal.
- Pool workers must be the module-level extract_archive; per-archive prints interleave freely.

## Constraints
Stdlib: contextlib, fnmatch, gzip, io, lzma, os, pathlib, shutil, sys, tarfile, typing, zipfile, multiprocessing. Third-party contracts as used: py7zr (SevenZipFile read mode, test, extractall, getnames, exceptions module), zstandard (ZstdDecompressor.stream_reader, ZstdError), lz4.frame.open and lz4.block.LZ4BlockError, brotli or brotlicffi (Decompressor with process and is_finished, module-level error), dh.MAX_WORKERS. Shebang and the annotations future import required.
"""

from __future__ import annotations
from contextlib import contextmanager
from fnmatch import fnmatchcase
import gzip
import io
import lzma
import os
from pathlib import Path
import shutil
import sys
import tarfile
from typing import TYPE_CHECKING, Any, BinaryIO, Generator, Literal
import zipfile

from dh import MAX_WORKERS
import lz4.block
import lz4.frame
import py7zr
import zstandard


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


try:
    import brotli
except ImportError:
    import brotlicffi as brotli


CHUNK_SIZE: int = 1024 * 1024

SUFFIX_TYPES: tuple[tuple[str, str], ...] = (
    (".tar.gz", "gz"),
    (".tgz", "gz"),
    (".tar.xz", "xz"),
    (".tar.zst", "tar.zst"),
    (".tar.br", "tar.br"),
    (".tar.bz2", "bz2"),
    (".tar.lz4", "tar.lz4"),
    (".tar.7z", "7z"),
    (".tar", "tar"),
    (".zip", "zip"),
    (".whl", "zip"),
    (".zst", "zst"),
    (".br", "br"),
    (".lz4", "lz4"),
    (".7z", "7z"),
)
SUPPORTED_EXT: set[str] = {suffix for suffix, _ in SUFFIX_TYPES}
TarReadMode = Literal["r:", "r:gz", "r:xz", "r:bz2"]
TARFILE_MODES: dict[str, TarReadMode] = {"tar": "r:", "gz": "r:gz", "xz": "r:xz", "bz2": "r:bz2"}
STREAM_BACKENDS: dict[str, str] = {
    "tar.zst": "zstd",
    "zst": "zstd",
    "tar.br": "brotli",
    "br": "brotli",
    "tar.lz4": "lz4",
    "lz4": "lz4",
}
RAW_TYPES: frozenset[str] = frozenset({"zst", "br", "lz4"})
PY7ZR_ERRORS: tuple[type[BaseException], ...] = tuple(
    getattr(py7zr.exceptions, name)
    for name in ("Py7zrError", "ArchiveError", "Bad7zFile")
    if hasattr(py7zr.exceptions, name)
)
ARCHIVE_ERRORS: tuple[type[BaseException], ...] = (
    tarfile.TarError,
    lzma.LZMAError,
    gzip.BadGzipFile,
    zipfile.BadZipFile,
    OSError,
    EOFError,
    ValueError,
    RuntimeError,
    *PY7ZR_ERRORS,
    zstandard.ZstdError,
    brotli.error,
    lz4.block.LZ4BlockError,
)


def get_compression_type(path: Path) -> str | None:
    name: str = path.name.lower()
    for suffix, compression_type in SUFFIX_TYPES:
        if name.endswith(suffix):
            return compression_type
    return None


class BrotliStreamReader(io.RawIOBase):
    def __init__(self, source: BinaryIO) -> None:
        super().__init__()
        self._source: BinaryIO = source
        self._decompressor: brotli.Decompressor = brotli.Decompressor()
        self._buffer: bytes = b""
        self._finished: bool = False

    def readable(self) -> bool:
        return True

    def _fill(self) -> None:
        chunk: bytes = self._source.read(CHUNK_SIZE)
        if not chunk:
            if not self._decompressor.is_finished():
                msg = "Truncated brotli stream"
                raise brotli.error(msg)
            self._finished = True
            return
        self._buffer += self._decompressor.process(chunk)

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            while not self._finished:
                self._fill()
            data: bytes = self._buffer
            self._buffer = b""
            return data
        while len(self._buffer) < size and not self._finished:
            self._fill()
        data = self._buffer[:size]
        self._buffer = self._buffer[size:]
        return data


def zstd_reader(source: BinaryIO) -> BinaryIO:
    dctx: zstandard.ZstdDecompressor = zstandard.ZstdDecompressor()
    try:
        return dctx.stream_reader(source, read_across_frames=True)
    except TypeError:
        return dctx.stream_reader(source)


@contextmanager
def decompression_stream(path: Path, compression_type: str) -> Generator[Any, None, None]:
    backend: str | None = STREAM_BACKENDS.get(compression_type)
    if backend is None:
        msg = f"Unsupported stream compression: {compression_type}"
        raise ValueError(msg)
    if backend == "lz4":
        with lz4.frame.open(str(path), "rb") as source:
            yield source
        return
    source: BinaryIO = open(path, "rb")
    try:
        if backend == "zstd":
            reader: Any = zstd_reader(source)
        else:
            reader = BrotliStreamReader(source)
        try:
            yield reader
        finally:
            reader.close()
    finally:
        source.close()


@contextmanager
def open_tar(path: Path, compression_type: str) -> Generator[tarfile.TarFile, None, None]:
    mode: str | None = TARFILE_MODES.get(compression_type)
    if mode is not None:
        with tarfile.open(path, mode) as tar:
            yield tar
        return
    with decompression_stream(path, compression_type) as reader, tarfile.open(fileobj=reader, mode="r|") as tar:
        yield tar


def check_integrity(archive_path: Path) -> bool:
    compression_type: str | None = get_compression_type(archive_path)
    if compression_type is None:
        return False
    try:
        if compression_type == "zip":
            with zipfile.ZipFile(archive_path, "r") as zf:
                return zf.testzip() is None
        if compression_type == "7z":
            with py7zr.SevenZipFile(archive_path, mode="r") as z:
                z.test()
            return True
        if compression_type in RAW_TYPES:
            with decompression_stream(archive_path, compression_type) as reader:
                while reader.read(CHUNK_SIZE):
                    pass
            return True
        with open_tar(archive_path, compression_type) as tar:
            tar.getmembers()
        return True
    except ARCHIVE_ERRORS as e:
        print(f"Integrity check failed for {archive_path.name}: {e}")
        return False


def scan_archives(directory: Path) -> list[Path]:

    found: set[Path] = set()
    for pattern in SUPPORTED_EXT:
        found.update(path for path in rglob(directory, f"*{pattern}") if path.is_file())
    return sorted(found)


def nested_candidates(extract_dir: Path, names: list[str]) -> list[Path]:

    base: Path = extract_dir.resolve()
    candidates: set[Path] = set()
    for name in names:
        path: Path = extract_dir / name
        if not path.is_file():
            continue
        if get_compression_type(path) is None:
            continue
        if not path.resolve().is_relative_to(base):
            continue
        candidates.add(path)
    return sorted(candidates)


def extract_archive(archive_path: Path) -> bool:

    archive_path = Path(archive_path)
    if not archive_path.exists():
        return False
    print(f"Processing: {archive_path.name}")
    if not check_integrity(archive_path):
        print(f"Skipping {archive_path.name} (integrity check failed)")
        return False
    compression_type: str | None = get_compression_type(archive_path)
    if compression_type is None:
        print(f"Skipping {archive_path.name} (unsupported format)")
        return False
    extract_dir: Path = archive_path.parent
    names: list[str] = []
    try:
        if compression_type == "zip":
            with zipfile.ZipFile(archive_path, "r") as zf:
                zf.extractall(path=extract_dir)
                names = zf.namelist()
        elif compression_type == "7z":
            with py7zr.SevenZipFile(archive_path, mode="r") as z:
                z.extractall(path=extract_dir)
                names = z.getnames()
        elif compression_type in RAW_TYPES:
            target: Path = archive_path.with_suffix("")
            if target == archive_path:
                msg = f"Cannot derive decompressed name for {archive_path.name}"
                raise ValueError(msg)
            src: BinaryIO
            dst: BinaryIO
            with decompression_stream(archive_path, compression_type) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            names = [target.name]
        else:
            with open_tar(archive_path, compression_type) as tar:
                tar.extractall(path=extract_dir, filter="data")
                names = [member.name for member in tar.getmembers() if member.isfile()]
        archive_path.unlink(missing_ok=True)
        print(f"Successfully extracted and removed: {archive_path.name}")
    except ARCHIVE_ERRORS as e:
        print(f"Extraction failed for {archive_path.name}: {e}")
        return False
    for nested in nested_candidates(extract_dir, names):
        extract_archive(nested)
    return True


def find_archives(directory: str = ".") -> list[Path]:

    return scan_archives(Path(directory))


def main() -> None:

    from multiprocessing import Pool

    if len(sys.argv) > 1:
        archives: list[Path] = sorted({Path(arg).resolve() for arg in sys.argv[1:] if Path(arg).is_file()})
    else:
        archives = find_archives()
    if not archives:
        print("No archive files found or specified.")
        print(f"Supported formats: {', '.join(sorted(SUPPORTED_EXT))}")
        print("Usage: python extractor.py [archive1.tar archive2.zip ...]")
        sys.exit(1)
    print(f"Found {len(archives)} archive(s) to process")
    print(f"Using {MAX_WORKERS} workers")
    print("-" * 40)
    with Pool(processes=MAX_WORKERS) as pool:
        results: list[bool] = pool.map(extract_archive, archives)
    successful: int = sum(1 for result in results if result)
    failed: int = sum(1 for result in results if not result)
    print("-" * 40)
    print(f"Summary: {successful} successful, {failed} failed/skipped")


if __name__ == "__main__":
    raise SystemExit(main())
