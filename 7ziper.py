#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI that compresses or decompresses current-directory entries with 7-Zip via three subcommands (basic, named, full), removing inputs only after a successful and genuinely space-saving archive, using process pools.

## Goal
Archive top-level files and directories of the working directory into .7z (plus intermediate .tar) archives; reverse the process for existing .7z. basic tar-wraps each top-level directory into a .tar.7z and 7z-compresses each top-level file; named makes a plain .tar per directory and a .7z per file, choosing the best py7zr method; full performs maximum compression (256 MiB dictionary LZMA2) with an mmap-based chunked pipeline for large files, plus decompression. All three remove sources only after verified success, log to a file plus stderr, never follow symlinks.

## Interface
Public API: rglob(root, pattern="*", skip_dirs=None), scandir-based recursive matcher (never follows symlinks, skips default heavy-directory names, fnmatch on entry names, delegates to pathlib only for slashed patterns); _log_info/_log_warning/_log_error(msg, *args), loguru wrappers applying str.format when args are given; _sevenzip_write(dst: Path, preset: int = 9, filters=None, **kwargs) -> py7zr.SevenZipFile: a write-mode archive with an LZMA2 filter at the preset when filters are None; NamedResult class holding src, dst, ok, error; run_basic, run_named, run_full (Namespace -> int); build_parser() -> argparse.ArgumentParser; main(argv: Optional[list] = None) -> int.

Constants: per-mode skip-suffix sets (basic excludes .7z .xz .br .zst .gz .zip .whl .log; named excludes .tar .7z .br .gz .xz .zip .whl; full excludes .7z .xz .gz .bz2 .br .zst .zip .rar); _NAMED_METHODS ordered (LZMA2, LZMA, PPMd); _FULL_DICTIONARY_SIZE 268435456; _FULL_BLOCK_SIZE 4194304; _FULL_FILTERS one LZMA2 filter, preset 9, that dictionary size.

CLI (prog = script name; subcommands required, dest command): basic: -l/--log-file default compress.log, -p/--preset int 9. named: -L/--log-file default compress.log. full: -m/--mode choices compress, decompress, default compress; -c/--chunk-size int 524288; -M/--min-size int 1024; -P/--preset int 9. Exit codes: 0 completing the selected mode (individual failures logged, not fatal); 1 on KeyboardInterrupt (warning) or unexpected exception (error with its text). Entry point calls multiprocessing.freeze_support() first.

## Behavior & Invariants
- Logging: basic/named runs reset loguru (default sinks removed), add the log file (resolved in cwd) plus stderr.
- basic: cwd one level. Directories (not symlinks) are tar-wrapped to name.tar then compressed to name.tar.7z at the chosen preset, pre-existing outputs deleted first; success rmtree's the source and deletes the tar; failures log a traceback and clean up the tar. Files (not symlinks, suffix not skipped) compress to name.7z with suffix preserved, source unlinked on success. Directories run in a dh.MAX_WORKERS-process multiprocessing Pool via imap_unordered; files in a max(1, cpu_count - 1) Pool; results log info or error with source path and message. Always returns 0.
- named: cwd entries excluding the log file, the script's own name, and skipped suffixes. Directories become name.tar (existing tar = FileExistsError failure; source untouched until the tar closes), then removed bottom-up by a recursive remover unlinking files/symlinks and rmdir'ing emptied dirs. Files become name.7z using the best method: py7zr.compressor module attribute when present, first available of LZMA2, LZMA, PPMd, else FILTER_LZMA2; preset 9. Pools sized min(cpu_count - 1, entry count) per kind; results collected in order via pool.map; a summary logs success and fail counts, failures with source, destination, error. Always returns 0.
- full compress: prints a settings banner (preset from --preset, sizes, worker count). Top-level directories (not symlinks, sorted) compress with writeall into sibling name.7z using the full filters and block size; original tree size summed via rglob; the directory is deleted only when the archive is strictly smaller, else the archive is deleted with a warning. Files: regular, non-symlink, suffix not skipped, size >= min_size, sorted; skip when the .7z output exists or the file is empty. Files under chunk_size compress in memory: read bytes, write a temp .7z, move bytes into place via dh.atomic_write, remove temp. Larger files: a temp dir under the system temp (py7zr_temp/compress_<stem>), an mmap split into chunk_size pieces, a ProcessPoolExecutor of MAX_WORKERS workers each atomically writing its chunk as a .bin then compressing it to a numbered .7z chunk archive (preset 9, .bin removed in a finally); the final archive embeds every chunk archive in order with the full filters; the temp dir is always removed. Success requires the output to exist, be non-empty, and smaller than the source; only then is the source unlinked and a saved-percentage line printed with fsz sizes; else the output is deleted with a warning. A final block prints counts and total original, compressed, and saved sizes when any file succeeded.
- full decompress: top-level .7z files sorted; output path = archive name sans suffix; an existing output skips the archive; extractall runs, decompressed size measured (single file or rglob sum), the archive is unlinked; failures log and continue; summary matches compress.
- Concurrency and atomicity: multiprocessing.Pool for basic and named, ProcessPoolExecutor for the full chunk pipeline; worker functions are module-level, picklable, taking plain-data tuples; chunk payloads carry index and temp dir as strings. Intermediate artifacts (.bin chunks, final archive bytes) go through dh.atomic_write (temp plus rename); outputs are removed whenever compression fails to save space, so no source is destroyed without a verified smaller archive.

## Constraints
- ; from __future__ import annotations at top.
- Stdlib: argparse, concurrent.futures (ProcessPoolExecutor), fnmatch, mmap, multiprocessing, os, pathlib, shutil, sys, tarfile, tempfile, typing.
- dh (device helper lib, not in this repo): MAX_WORKERS (worker count for the basic dir pool and full chunk executor), atomic_write(path, data) writing bytes or str via temp plus rename (bytes here), fsz(size) human-readable size string.
- py7zr is a hard module-level dependency (SevenZipFile with mode, filters, blocksize, write, writeall, extractall; FILTER_LZMA2 and compressor module introspected); loguru is imported at module level as logger alias _log, the only logging facility.
- Keep mmap-based chunking at or above chunk_size, the in-memory path below it, and the smaller-than-original guarantee before deleting any input.

## Known Issues
In full mode -P/--preset only affects the printed banner; in-memory and chunked pipelines use fixed filters (preset 9). Corrected: wire the flag into chunk payloads and the in-memory and directory filters (default 9 keeps output identical).
"""

from __future__ import annotations
import argparse
from concurrent.futures import ProcessPoolExecutor
from fnmatch import fnmatchcase
import mmap
import multiprocessing
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
from typing import Any, Iterator, Optional

from dh import MAX_WORKERS, atomic_write, fsz
from loguru import (
    logger,
    logger as _log,
)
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


_BASIC_SKIP_SUFFIXES: set[str] = {".7z", ".xz", ".br", ".zst", ".gz", ".zip", ".whl", ".log"}
_NAMED_SKIP_SUFFIXES: set[str] = {".tar", ".7z", ".br", ".gz", ".xz", ".zip", ".whl"}
_FULL_SKIP_SUFFIXES: tuple[str, ...] = (".7z", ".xz", ".gz", ".bz2", ".br", ".zst", ".zip", ".rar")
_NAMED_METHODS: tuple[str, str, str] = ("LZMA2", "LZMA", "PPMd")
_FULL_DICTIONARY_SIZE: int = 268435456
_FULL_BLOCK_SIZE: int = 4194304
_FULL_FILTERS: list[dict[str, int]] = [{"id": py7zr.FILTER_LZMA2, "preset": 9, "dict_size": _FULL_DICTIONARY_SIZE}]


def _log_info(msg: str, *args: Any) -> None:

    if _log is not None:
        _log.info(msg.format(*args) if args else msg)
    else:
        logger.info(msg, *args)


def _log_warning(msg: str, *args: Any) -> None:

    if _log is not None:
        _log.warning(msg.format(*args) if args else msg)
    else:
        logger.warning(msg, *args)


def _log_error(msg: str, *args: Any) -> None:

    if _log is not None:
        _log.error(msg.format(*args) if args else msg)
    else:
        logger.error(msg, *args)


def _sevenzip_write(dst: Path, preset: int = 9, filters: Optional[list] = None, **kwargs: Any) -> py7zr.SevenZipFile:
    if filters is None:
        filters = [{"id": py7zr.FILTER_LZMA2, "preset": preset}]
    return py7zr.SevenZipFile(dst, mode="w", filters=filters, **kwargs)


def _basic_setup_logging(log_file: Path) -> None:

    logger.remove()
    logger.add(log_file)
    logger.add(sys.stderr)


def _basic_iter_dirs(base: Path) -> Iterator[Path]:
    for p in base.iterdir():
        if p.is_dir() and not p.is_symlink():
            yield p


def _basic_iter_files(base: Path) -> Iterator[Path]:
    for p in base.iterdir():
        if p.is_file() and not p.is_symlink() and p.suffix not in _BASIC_SKIP_SUFFIXES:
            yield p


def _basic_compress_dir(payload: tuple[str, int]) -> tuple[str, bool, str]:

    path_str, preset = payload
    path = Path(path_str)
    tar_path = path.with_suffix(".tar")
    archive_path = path.with_suffix(".tar.7z")
    try:
        if tar_path.exists():
            tar_path.unlink()
        with tarfile.open(tar_path, mode="w") as tar:
            tar.add(path, arcname=path.name)
        if archive_path.exists():
            archive_path.unlink()
        with _sevenzip_write(archive_path, preset=preset) as archive:
            archive.write(tar_path, arcname=tar_path.name)
        shutil.rmtree(path)
        tar_path.unlink(missing_ok=True)
        return (str(path), True, f"Compressed directory -> {archive_path.name}")
    except Exception as exc:
        logger.exception("Error compressing directory {}", path)
        try:
            if tar_path.exists():
                tar_path.unlink()
        except Exception:
            logger.exception("Failed to cleanup tar {}", tar_path)
        return (str(path), False, f"{type(exc).__name__}: {exc}")


def _basic_compress_file(payload: tuple[str, int]) -> tuple[str, bool, str]:

    path_str, preset = payload
    path = Path(path_str)
    archive_path = path.with_suffix(path.suffix + ".7z") if path.suffix else path.with_name(path.name + ".7z")
    try:
        if archive_path.exists():
            archive_path.unlink()
        with _sevenzip_write(archive_path, preset=preset) as archive:
            archive.write(path, arcname=path.name)
        path.unlink()
        return (str(path), True, f"Compressed file -> {archive_path.name}")
    except Exception as exc:
        logger.exception("Error compressing file {}", path)
        try:
            if archive_path.exists():
                archive_path.unlink()
        except Exception:
            logger.exception("Failed to cleanup archive {}", archive_path)
        return (str(path), False, f"{type(exc).__name__}: {exc}")


def run_basic(args: argparse.Namespace) -> int:
    """Compress current-directory entries in worker pools and log results.

    Successfully compressed source files and directories are removed.
    The namespace supplies the log file and compression preset.
    """

    base = Path.cwd()
    log_file = base / args.log_file
    _basic_setup_logging(log_file)
    logger.info("Starting compression in {}", base)
    preset = args.preset
    dirs = list(_basic_iter_dirs(base))
    if dirs:
        logger.info("Found {} top-level directories", len(dirs))
        with multiprocessing.Pool(processes=MAX_WORKERS) as pool:
            for src, ok, msg in pool.imap_unordered(_basic_compress_dir, [(str(d), preset) for d in dirs]):
                (logger.info if ok else logger.error)("{}: {}", src, msg)
    else:
        logger.info("No top-level directories found")
    files = list(_basic_iter_files(base))
    if files:
        logger.info("Found {} top-level files", len(files))
        file_workers = max(1, multiprocessing.cpu_count() - 1)
        with multiprocessing.Pool(processes=file_workers) as pool:
            for src, ok, msg in pool.imap_unordered(_basic_compress_file, [(str(f), preset) for f in files]):
                (logger.info if ok else logger.error)("{}: {}", src, msg)
    else:
        logger.info("No top-level files found")
    logger.info("Done.")
    return 0


class NamedResult:
    """Hold a named-mode source, destination, success flag, and error message."""

    def __init__(
        self, src: Optional[str] = None, dst: Optional[str] = None, ok: bool = False, error: Optional[str] = None
    ) -> None:
        self.src = src
        self.dst = dst
        self.ok = ok
        self.error = error


def _named_iter_entries(base: Path, exclude_names: set) -> Iterator[Path]:
    for p in base.iterdir():
        if p.name in exclude_names:
            continue
        if p.suffix in _NAMED_SKIP_SUFFIXES:
            continue
        yield p


def _named_remove(path: Path) -> None:
    if path.is_file() or path.is_symlink():
        path.unlink(missing_ok=True)
        return
    if path.is_dir():
        for child in path.iterdir():
            _named_remove(child)
        path.rmdir()


def _named_best_method():
    compressor = getattr(py7zr, "compressor", None)
    if compressor is None:
        return py7zr.FILTER_LZMA2
    for name in _NAMED_METHODS:
        if hasattr(compressor, name):
            return getattr(compressor, name)
    return py7zr.FILTER_LZMA2


def _named_compress_dir(path_str: str) -> NamedResult:

    path = Path(path_str)
    tar_path = path.parent / f"{path.name}.tar"
    try:
        if tar_path.exists():
            msg = f"{tar_path} exists"
            raise FileExistsError(msg)
        logger.info("Tar directory: {} -> {}", path, tar_path)
        with tarfile.open(tar_path, "w") as tar:
            tar.add(path, arcname=path.name)
        # Keep the source until the tar archive has been closed successfully.
        _named_remove(path)
        return NamedResult(str(path), str(tar_path), True)
    except Exception as exc:
        logger.exception("Directory failed: {}", path)
        return NamedResult(str(path), str(tar_path), False, str(exc))


def _named_compress_file(path_str: str) -> NamedResult:

    path = Path(path_str)
    archive_path = path.parent / f"{path.name}.7z"
    method = _named_best_method()
    try:
        if archive_path.exists():
            msg = f"{archive_path} exists"
            raise FileExistsError(msg)
        logger.info("Compress file: {} -> {}", path, archive_path)
        filters = [{"id": method, "preset": 9}]
        with py7zr.SevenZipFile(archive_path, mode="w", filters=filters) as archive:
            archive.write(path, arcname=path.name)
        _named_remove(path)
        return NamedResult(str(path), str(archive_path), True)
    except Exception as exc:
        logger.exception("File failed: {}", path)
        return NamedResult(str(path), str(archive_path), False, str(exc))


def run_named(args: argparse.Namespace) -> int:
    """Archive current-directory entries using named-mode workers and log results.

    Directories become tar files, files become 7z archives, and successful
    inputs are removed. The namespace supplies the log file.
    """

    base = Path.cwd()
    log_file = base / args.log_file
    _basic_setup_logging(log_file)
    workers = max(1, multiprocessing.cpu_count() - 1)
    method = _named_best_method()
    logger.info("Base dir: {}", base)
    logger.info("Workers: {}", workers)
    logger.info("Best py7zr method: {}", method)
    exclude = {log_file.name}
    if "__file__" in globals():
        exclude.add(Path(__file__).name)
    entries = list(_named_iter_entries(base, exclude))
    dirs = [p for p in entries if p.is_dir()]
    files = [p for p in entries if p.is_file()]
    logger.info("Found {} dirs and {} files", len(dirs), len(files))
    results: list[NamedResult] = []
    if dirs:
        with multiprocessing.Pool(processes=min(workers, len(dirs))) as pool:
            results.extend(pool.map(_named_compress_dir, [str(d) for d in dirs]))
    if files:
        with multiprocessing.Pool(processes=min(workers, len(files))) as pool:
            results.extend(pool.map(_named_compress_file, [str(f) for f in files]))
    ok = sum(1 for r in results if r.ok)
    fail = len(results) - ok
    logger.info("Completed. success={} fail={}", ok, fail)
    for r in results:
        if not r.ok:
            logger.error("FAILED: {} -> {} | {}", r.src, r.dst, r.error)
    return 0


def _full_is_compressible(path: Path, min_size: int) -> bool:
    try:
        if not path.is_file() or path.is_symlink():
            return False
        if path.suffix in _FULL_SKIP_SUFFIXES:
            return False
        return path.stat().st_size >= min_size
    except (OSError, PermissionError):
        return False


def _full_list_files(base: Path, min_size: int, mode: str = "compress") -> list[Path]:
    if mode == "compress":
        return sorted(
            p for p in base.glob("*") if p.is_file() and not p.is_symlink() and _full_is_compressible(p, min_size)
        )
    return sorted(p for p in base.glob("*.7z") if p.is_file() and not p.is_symlink())


def _full_list_dirs(base: Path) -> list[Path]:
    return sorted(p for p in base.glob("*") if not p.is_symlink() and p.is_dir())


def _full_compress_inmem(src: Path, dst: Path) -> bool:

    try:
        data = src.read_bytes()
        if not data:
            return False
        tmp = Path(tempfile.mkstemp(suffix=".7z")[1])
        try:
            with py7zr.SevenZipFile(tmp, mode="w", filters=_FULL_FILTERS, blocksize=_FULL_BLOCK_SIZE) as archive:
                archive.write(src, arcname=src.name)
            atomic_write(dst, tmp.read_bytes())
            return True
        finally:
            tmp.unlink(missing_ok=True)
    except Exception as exc:
        _log_error("Memory compression failed for {}: {}", src.name, exc)
        return False


def _full_compress_chunk(payload: tuple[bytes, int, str, int]) -> Optional[str]:

    chunk_bytes, index, temp_dir_str, preset = payload
    temp_dir = Path(temp_dir_str)
    bin_path = temp_dir / f"chunk_{index:06d}.bin"
    archive_path = temp_dir / f"chunk_{index:06d}.7z"
    try:
        atomic_write(bin_path, chunk_bytes)
        with py7zr.SevenZipFile(
            archive_path, mode="w", filters=[{"id": py7zr.FILTER_LZMA2, "preset": preset}]
        ) as archive:
            archive.write(bin_path, arcname=bin_path.name)
        return str(archive_path)
    finally:
        if bin_path.exists():
            bin_path.unlink()


def _full_compress_chunked(src: Path, dst: Path, size: int, chunk_size: int, workers: int) -> bool:

    temp_dir = Path(tempfile.gettempdir()) / "py7zr_temp" / f"compress_{src.stem}"
    temp_dir.mkdir(parents=True, exist_ok=True)
    try:
        num_chunks = (size + chunk_size - 1) // chunk_size
        payloads: list[tuple[bytes, int, str, int]] = []
        with src.open("rb") as fh, mmap.mmap(fh.fileno(), length=0, access=mmap.ACCESS_READ) as mm:
            for i in range(num_chunks):
                start = i * chunk_size
                end = min((i + 1) * chunk_size, size)
                payloads.append((mm[start:end], i, str(temp_dir), 9))
        chunk_paths: list[Optional[str]] = [None] * num_chunks
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for i, result in enumerate(pool.map(_full_compress_chunk, payloads)):
                chunk_paths[i] = result
        with py7zr.SevenZipFile(dst, mode="w", filters=_FULL_FILTERS, blocksize=_FULL_BLOCK_SIZE) as archive:
            for chunk_path in chunk_paths:
                if chunk_path is not None:
                    cp = Path(chunk_path)
                    if cp.exists():
                        archive.write(cp, arcname=cp.name)
        return True
    except Exception as exc:
        _log_error("Chunked compression failed for {}: {}", src.name, exc)
        return False
    finally:
        if temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)


def _full_compress_dir(dir_path: Path, archive_path: Path) -> bool:

    try:
        with py7zr.SevenZipFile(archive_path, mode="w", filters=_FULL_FILTERS, blocksize=_FULL_BLOCK_SIZE) as archive:
            archive.writeall(dir_path, arcname=dir_path.name)
        if not archive_path.exists():
            return False
        orig = sum(f.stat().st_size for f in rglob(dir_path, "*") if f.is_file())
        comp = archive_path.stat().st_size
        if comp < orig:
            shutil.rmtree(dir_path)
            saved = (orig - comp) / orig * 100
            print(f"  ✓ Compressed archive: {saved:.1f}% saved ({fsz(orig)} -> {fsz(comp)})")
            return True
        _log_warning("  ✗ Archive compression didn't save space")
        archive_path.unlink()
        return False
    except Exception as exc:
        _log_error("Failed to compress folder {}: {}", dir_path.name, exc)
        if archive_path.exists():
            archive_path.unlink()
        return False


def _full_compress_file(src: Path, chunk_size: int, min_size: int, workers: int) -> tuple[bool, int, int]:

    dst = src.with_suffix(src.suffix + ".7z")
    if dst.exists():
        print(f"Skipping {src.name} - output already exists")
        return (False, 0, 0)
    try:
        size = src.stat().st_size
        if not size:
            return (False, 0, 0)
        if size < chunk_size:
            ok = _full_compress_inmem(src, dst)
        else:
            ok = _full_compress_chunked(src, dst, size, chunk_size, workers)
        if ok and dst.exists():
            comp = dst.stat().st_size
            if comp == 0:
                _log_warning("Compressed file empty for {}", src.name)
                dst.unlink()
                return (False, 0, 0)
            if comp < size:
                src.unlink()
                saved = (size - comp) / size * 100
                print(f"  ✓ {src.name}: {saved:.1f}% saved ({fsz(size)} -> {fsz(comp)})")
                return (True, size, comp)
            _log_warning("  ✗ {}: No space saved, removing compressed file", src.name)
            dst.unlink()
            return (False, 0, 0)
        return (False, 0, 0)
    except Exception as exc:
        _log_error("  ✗ Failed to compress {}: {}", src.name, exc)
        return (False, 0, 0)


def _full_decompress_one(archive: Path) -> tuple[bool, int, int]:

    out = archive.with_suffix("")
    try:
        with py7zr.SevenZipFile(archive, mode="r") as zf:
            comp_size = archive.stat().st_size
            if out.exists():
                _log_warning("  Output already exists, skipping...")
                return (False, 0, 0)
            zf.extractall(path=out)
            if out.is_file():
                decomp_size = out.stat().st_size
            else:
                decomp_size = sum(f.stat().st_size for f in rglob(out, "*") if f.is_file())
            print(f"  ✓ Decompressed {archive.name}: {fsz(comp_size)} → {fsz(decomp_size)}")
            archive.unlink()
            return (True, comp_size, decomp_size)
    except Exception as exc:
        _log_error("  ✗ Failed to decompress {}: {}", archive.name, exc)
        return (False, 0, 0)


def _full_compress(base: Path, args: argparse.Namespace) -> None:

    base.mkdir(parents=True, exist_ok=True)
    print("\n🔧 7-Zip Compression Settings:")
    print("   Format: 7z")
    print(f"   Filter: LZMA2 (preset {args.preset} - maximum)")
    print(f"   Dictionary size: {_FULL_DICTIONARY_SIZE // (1024 * 1024)} MB")
    print("   Solid compression: Yes")
    print("   Header compression: Yes")
    print("   Block size: 4 MB")
    print(f"   Parallel workers: {MAX_WORKERS}")
    print(f"   Chunk size: {fsz(args.chunk_size)}")
    dirs = _full_list_dirs(base)
    if dirs:
        print(f"\n📁 Compressing {len(dirs)} directories...")
        for d in dirs:
            rel = d.relative_to(base)
            print(f"\n  Processing {rel}...")
            archive = d.parent / f"{d.name}.7z"
            if _full_compress_dir(d, archive):
                _log_info("  ✓ Successfully compressed {} to {}.7z", rel, d.name)
            else:
                _log_error("  ✗ Failed to compress {}", rel)
    files = _full_list_files(base, args.min_size, mode="compress")
    if not files:
        print("\n📄 No files to compress")
        return
    print(f"\n📄 Compressing {len(files)} files with 7-Zip max compression...")
    orig_total = comp_total = ok_count = 0
    for i, f in enumerate(files, 1):
        print(f"\n[{i}/{len(files)}] {f.name}")
        ok, orig, comp = _full_compress_file(f, args.chunk_size, args.min_size, MAX_WORKERS)
        if ok:
            ok_count += 1
            orig_total += orig
            comp_total += comp
    if ok_count > 0:
        saved = orig_total - comp_total
        pct = saved / orig_total * 100 if orig_total else 0.0
        print("\n" + "=" * 40)
        print(f"✅ Compressed {ok_count}/{len(files)} files")
        print(f"📊 Original size: {fsz(orig_total)}")
        print(f"📦 Compressed size: {fsz(comp_total)}")
        print(f"💾 Space saved: {fsz(saved)} ({pct:.1f}%)")
        print("=" * 40)
    elif files:
        _log_error("\n❌ No files were successfully compressed")


def _full_decompress(base: Path, args: argparse.Namespace) -> None:

    archives = _full_list_files(base, args.min_size, mode="decompress")
    if not archives:
        print("\n📄 No .7z files to decompress")
        return
    print(f"\n📄 Decompressing {len(archives)} 7-Zip archives...")
    comp_total = decomp_total = ok_count = 0
    for i, a in enumerate(archives, 1):
        print(f"\n[{i}/{len(archives)}] {a.name}")
        ok, comp, decomp = _full_decompress_one(a)
        if ok:
            ok_count += 1
            comp_total += comp
            decomp_total += decomp
    if ok_count > 0:
        print("\n" + "=" * 40)
        print(f"✅ Decompressed {ok_count}/{len(archives)} archives")
        print(f"📦 Compressed size: {fsz(comp_total)}")
        print(f"📊 Decompressed size: {fsz(decomp_total)}")
        print("=" * 40)
    elif archives:
        _log_error("\n❌ No files were successfully decompressed")


def run_full(args: argparse.Namespace) -> int:
    """Run full-mode compression or decompression in the current directory.

    The namespace selects the mode and supplies compression settings.
    Successfully processed inputs may be removed.
    """

    base = Path.cwd()
    if args.mode == "compress":
        _full_compress(base, args)
    else:
        _full_decompress(base, args)
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the parser for the basic, named, and full subcommands."""

    parser = argparse.ArgumentParser(description="Merged 7-Zip compression tool")
    sub = parser.add_subparsers(dest="command", required=True)
    p_basic = sub.add_parser("basic", help="7zer.py: tar->7z dirs + 7z files")
    p_basic.add_argument("-l", "--log-file", default="compress.log")
    p_basic.add_argument("-p", "--preset", type=int, default=9)
    p_basic.set_defaults(func=run_basic)
    p_named = sub.add_parser("named", help="7zer2.py: dirs->tar, files->7z, best method")
    p_named.add_argument("-L", "--log-file", default="compress.log")
    p_named.set_defaults(func=run_named)
    p_full = sub.add_parser("full", help="7zr.py: full compress/decompress")
    p_full.add_argument(
        "-m",
        "--mode",
        choices=["compress", "decompress"],
        default="compress",
        help="Compress or decompress; matches the original -c/-d flags",
    )
    p_full.add_argument("-c", "--chunk-size", type=int, default=524288)
    p_full.add_argument("-M", "--min-size", type=int, default=1024)
    p_full.add_argument("-P", "--preset", type=int, default=9)
    p_full.set_defaults(func=run_full)
    return parser


def main(argv: Optional[list] = None) -> int:
    """Parse arguments and dispatch to the selected archive mode.

    Returns the mode result, or 1 if interrupted or an error is caught.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        _log_warning("\n⚠️  Interrupted by user")
        return 1
    except Exception as exc:
        _log_error("\n❌ Unexpected error: {}", exc)
        return 1


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
