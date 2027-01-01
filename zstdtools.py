#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement zstd_toolkit.py, a Termux CLI built on the zstandard library that compresses files and directories, decompresses zst archives, streams the current directory into a parent-level tar.zst archive, and splits a tar.zst into N parts, with multiprocessing workers and an in-place progress bar.

## Goal

Four subcommands over one discovery/execution layer: compress (files and/or immediate subdirectories to .zst / .tar.zst), decompress (.zst and .tar.zst, auto-extracting the tar), archive-cwd (turn the current directory into ../NAME.tar.zst), and split (cut a .tar.zst into N roughly equal parts). Runs on Android/Termux; worker parallelism uses multiprocessing; all outputs are written atomically.

## Interface

Constants: DEFAULT_LEVEL = 20, DEFAULT_THREADS = 4, DEFAULT_ARCHIVE_LEVEL = 3, ZST_EXT = ".zst", TAR_ZST_EXT = ".tar.zst", and SKIP_EXT, a frozenset of already-compressed or binary extensions that must never be recompressed (.zst, .zstd, .gz, .bz2, .xz, .zip, .rar, .7z, .tar, .tgz, .tbz2, .txz, .lz, .lz4, .lzma, .jpg, .jpeg, .png, .gif, .webp, .avif, .heic, .mp4, .avi, .mkv, .mov, .webm, .wmv, .flv, .mp3, .flac, .aac, .ogg, .opus, .wma, .pdf, .docx, .xlsx, .pptx, .whl, .egg, .pyc, .pyo, .class, .o, .obj, .iso, .img, .dmg, .exe, .dll, .so), plus the shared heavy-directory set _RGLIB_SKIP_DIRS.

- `rglob(root, pattern="*", skip_dirs=None) -> list[Path]`: scandir-based recursive fnmatch walk; never follows symlinks, silently skips unreadable dirs and the skip set; slashed patterns delegate to Path.rglob.
- `parse_size(value: str) -> int`: human size parser; uppercase, spaces removed; suffixes B, K/KB, M/MB, G/GB, T/TB (1024-based, longest suffix matched first); a bare number parses as float; a missing numeric part defaults to zero.
- `_file_size(p: Path) -> int`: stat size or 0 on OSError.
- `_safe_extractall(tar, path)`: tar.extractall with filter="data".
- `TaskResult` slots dataclass: path: Path, original_size = 0, processed_size = 0, success = False, operation = "compress", duration = 0.0, error = None, output = None, original_deleted = False, tar_extracted = False; property savings_pct (compress: percent shrink; decompress: percent growth; zero when original_size <= 0).
- `run_parallel(tasks: Sequence[Path], worker, workers: int, operation: str, dry_run: bool = False) -> list[TaskResult]`: empty tasks -> empty list; dry-run prints "[dry-run] would {operation} {path}" per task and changes nothing; otherwise a multiprocessing.Pool of `workers` processes runs the worker over tasks with imap_unordered, accumulating results and redrawing a single progress line (operation padded to 10 chars, a 30-character bar of equals signs with a greater-than head and dot fill, percent, done/total files, cumulative percent saved, MB/s throughput, and the current filename truncated to 27 characters plus three dots), ending with a newline. KeyboardInterrupt prints "Interrupted." and returns the partial results.
- `compress_file(src: Path, level: int, threads: int, keep: bool, only_if_smaller: bool = False) -> TaskResult` and `tar_compress_dir(src_dir: Path, level: int, threads: int, keep: bool) -> TaskResult` and `decompress_file(src: Path, keep: bool = True, untar: bool = True) -> TaskResult` (see Behavior).
- Task wrappers `_compress_file_task(path, *, level, threads, keep, only_if_smaller)`, `_tar_compress_dir_task(path, *, level, threads, keep)`, `_decompress_task(path, *, keep, untar)` for pool pickling.
- `_should_skip_path(p: Path) -> bool`: any path component in SKIP_DIRS.
- `discover_targets(root: Path, args) -> tuple[list[Path], list[Path]]` (see Behavior).
- `print_summary(results, operation: str) -> None`: blank line, a 60-character rule, "{Operation} summary", rule, "Total: n   Success: n   Failed: n", original and processed sizes human-formatted, a space-saved line with percent and bytes for compress, a CPU-time line summing durations, and a warning per failure "FAIL {path}: {error}".
- `cmd_compress(args) -> int`, `cmd_decompress(args) -> int`, `_verify_archive(archive: Path) -> None`, `cmd_archive_cwd(args) -> int`, `cmd_split(args) -> int`, `build_parser() -> argparse.ArgumentParser`, `main(argv=None) -> int`.

CLI: prog "zstd_toolkit.py", subparsers dest "command", required. compress: optional positional `directory` (default "."); `-t/--targets` choices files, dirs, both (default files); `-l/--level` int default 20 (zstd level 1-22); `-T/--threads` int default 4 (intra-file threads); `-k/--keep` store_true; `-m/--min-size` type parse_size default 0; `-e/--ext` one-or-more extension whitelist; `-E/--exclude` one-or-more path substrings; `-r/--recursive` store_true; `-O/--only-if-smaller` store_true; `-n/--dry-run` store_true. decompress: optional positional `directory` (default "."); `-r/--recursive`, `-k/--keep`, `-N/--no-untar`, `-n/--dry-run` store_true. archive-cwd: `-l/--level` int default 3; `-T/--threads` int default 0 (single-threaded); `-v/--verify` store_true; `-R/--no-remove` store_true; `-f/--force` store_true. split: positionals `input` (.tar.zst path) and `parts` (int); `-o/--output-dir` default None; `-l/--level` int default 20. main dispatches and converts KeyboardInterrupt to exit 130 with "Interrupted by user."

## Behavior & Invariants

External dependency `dh` (device-side helper): MAX_WORKERS (the worker-process count used for all pool execution), SKIP_DIRS (directory names treated as uncompressible/never-traversed), atomic_write(path, data, format="bytes") (temp-file-plus-replace atomic write used for .zst outputs), fsz(size) (human-readable byte formatter), gsz(path) (recursive byte size of a directory tree). zstandard and loguru are imported lazily inside functions.

compress_file: output is the source path with ".zst" appended to its suffix; refuses when the output already exists ("output exists") or the source is empty ("empty file"). Compression streams through a temporary sibling with a .tmp suffix using ZstdCompressor(level, threads).stream_writer fed by 1 MiB copyfileobj chunks. With --only-if-smaller, a result at least as large as the original discards the temp file and reports "compressed not smaller". Success writes the archive atomically, removes the temp file, deletes the source unless keep, and reports sizes. Any exception removes the temp file and yields a failure result carrying the error text.

tar_compress_dir: output is "{dir name}.tar.zst" beside the directory (refuses when it exists); a hidden ".tmp_{name}.tar" staging tar is created with tar.add(arcname=dir name), compressed into the destination via stream_writer, then removed; the source tree is removed with rmtree unless keep. Failures clean up both temp tar and partial output.

decompress_file: a path ending ".tar.zst" strips both suffixes for its destination and is treated as a tar; a plain ".zst" strips one suffix; anything else fails with "not a .zst file". The archive streams through a .tmp sibling (ZstdDecompressor.stream_reader, 1 MiB chunks) and is atomically written. When untar is on and the source was a .tar.zst, the .tar is extracted (filter "data") into the destination's parent and then deleted, recording tar_extracted. The source archive is deleted unless keep.

Discovery (discover_targets): file targeting uses rglob when recursive, else a shallow iterdir; a candidate must be a real file, have no SKIP_DIRS component, contain none of the --exclude substrings anywhere in its full path string, pass the extension rule (--ext whitelist, dot-prefixed and case-insensitive, otherwise any suffix in SKIP_EXT is skipped), and meet --min-size. Directory targeting covers immediate subdirectories only, honoring SKIP_DIRS names, --exclude substrings, and --min-size via gsz.

Execution: compress runs directories first, then files, each batch through run_parallel with MAX_WORKERS processes and keyword-partial workers; decompress likewise. Exit code is 0 when every result succeeded or, for compress, carried no original payload (refusal cases like "output exists" and "empty file" do not fail the run), else 1.

archive-cwd: refuses to archive the filesystem root or the home directory (error, exit 1). The archive lands in the parent as "{cwd name}.tar.zst"; an existing archive prompts "Overwrite? (y/n)" unless --force (any non-yes answer prints "Cancelled." and exits 1). The archive streams member-by-member (tarfile in pipe mode over the zstd stream writer): every rglob entry is added with arcname relative to the parent, non-recursively; paths containing a ".git" component and files ending ".tar.zst" are skipped; unreadable entries log a warning. Interrupts and failures unlink the partial archive (exit 130 or 1 after an error log); a zero-byte archive is an error. On success it prints the archive path and size, optionally verifies by streaming the archive back through zstd into tarfile and listing the first five members (name, dir/file kind, size) plus a "+N more" line and an "OK — {count} entries" line (verification errors are logged, not fatal), then unless --no-remove prompts "Remove original directory '{cwd}'? (y/n)" and rmtree's it on yes, else reports it preserved. Exit 0.

split: validates the input file and that parts >= 1 ("N must be >= 1"); the output directory defaults to the input's parent and is created; the part base name is the input stem minus a trailing ".tar". The full decompressed tar is materialized in memory, member-counted, and members are distributed across n = min(parts, member count) parts (warning when fewer parts than requested), each part holding base_count members plus one extra for the first `extra` parts; file members stream their content, non-file members are metadata-only; each part is written as "{base}.part{NN}.tar.zst" (zero-padded two digits) compressed at the requested level, with a "wrote {name}" line per part and a final "Split into {n} parts."

## Constraints

Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`. Stdlib: argparse, contextlib, dataclasses, fnmatch, functools, io, os, pathlib, shutil, sys, tarfile, threading, time, typing, multiprocessing. Third-party: zstandard (ZstdCompressor/ZstdDecompressor with stream_writer/stream_reader), loguru (error/warning logs); `dh` as listed above. Keep: streaming compression through temp siblings plus atomic rename for outputs, the multiprocessing.Pool imap_unordered progress model with MAX_WORKERS, the SKIP_EXT refusal table, tarfile pipe-mode streaming for archive-cwd and verification, and the in-memory buffered splitting approach of cmd_split.
"""

from __future__ import annotations
import argparse
import contextlib
from dataclasses import dataclass
from fnmatch import fnmatchcase
from functools import partial
import io
import os
from pathlib import Path
import shutil
import sys
import tarfile
import threading
import time
from typing import TYPE_CHECKING, Any, Iterable, Optional, Sequence

from dh import MAX_WORKERS, SKIP_DIRS, atomic_write, fsz, gsz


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


DEFAULT_LEVEL: int = 20
DEFAULT_THREADS: int = 4
DEFAULT_ARCHIVE_LEVEL: int = 3
ZST_EXT: str = ".zst"
TAR_ZST_EXT: str = ".tar.zst"
SKIP_EXT: frozenset[str] = frozenset({
    ".zst",
    ".zstd",
    ".gz",
    ".bz2",
    ".xz",
    ".zip",
    ".rar",
    ".7z",
    ".tar",
    ".tgz",
    ".tbz2",
    ".txz",
    ".lz",
    ".lz4",
    ".lzma",
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".avif",
    ".heic",
    ".mp4",
    ".avi",
    ".mkv",
    ".mov",
    ".webm",
    ".wmv",
    ".flv",
    ".mp3",
    ".flac",
    ".aac",
    ".ogg",
    ".opus",
    ".wma",
    ".pdf",
    ".docx",
    ".xlsx",
    ".pptx",
    ".whl",
    ".egg",
    ".pyc",
    ".pyo",
    ".class",
    ".o",
    ".obj",
    ".iso",
    ".img",
    ".dmg",
    ".exe",
    ".dll",
    ".so",
})


def parse_size(value: str) -> int:
    s = value.strip().upper().replace(" ", "")
    units = {
        "B": 1,
        "K": 1024,
        "KB": 1024,
        "M": 1024**2,
        "MB": 1024**2,
        "G": 1024**3,
        "GB": 1024**3,
        "T": 1024**4,
        "TB": 1024**4,
    }
    for suffix, factor in sorted(units.items(), key=lambda kv: -len(kv[0])):
        if s.endswith(suffix):
            num = s[: -len(suffix)] or "0"
            return int(float(num) * factor)
    return int(float(s))


def _file_size(p: Path) -> int:
    try:
        return p.stat().st_size
    except OSError:
        return 0


def _safe_extractall(tar: tarfile.TarFile, path: Path) -> None:
    try:
        tar.extractall(path, filter="data")
    except TypeError:
        tar.extractall(path, filter="data")


@dataclass(slots=True)
class TaskResult:
    path: Path
    original_size: int = 0
    processed_size: int = 0
    success: bool = False
    operation: str = "compress"
    duration: float = 0.0
    error: Optional[str] = None
    output: Optional[Path] = None
    original_deleted: bool = False
    tar_extracted: bool = False

    @property
    def savings_pct(self) -> float:
        if self.original_size <= 0:
            return 0.0
        if self.operation == "compress":
            return (1 - self.processed_size / self.original_size) * 100
        return (self.processed_size / self.original_size - 1) * 100


def run_parallel(
    tasks: Sequence[Path], worker: Any, workers: int, operation: str, dry_run: bool = False
) -> list[TaskResult]:

    from multiprocessing import Pool

    if not tasks:
        return []
    if dry_run:
        for t in tasks:
            print(f"[dry-run] would {operation} {t}")
        return []
    total = len(tasks)
    lock = threading.Lock()
    state = {"done": 0, "orig": 0, "proc": 0, "start": time.time()}

    def render(last: Optional[TaskResult], final: bool = False) -> None:

        done = state["done"]
        pct = done / total * 100 if total else 0.0
        saved = (1 - state["proc"] / state["orig"]) * 100 if state["orig"] else 0.0
        elapsed = time.time() - state["start"]
        speed = state["orig"] / (1024 * 1024) / elapsed if elapsed else 0.0
        bar_len = 30
        filled = max(0, min(int(bar_len * pct / 100), bar_len - 1))
        bar = "=" * filled + ">" + "." * (bar_len - filled - 1)
        name = last.path.name if last else ""
        if len(name) > 30:
            name = name[:27] + "..."
        ending = "\n" if final else ""
        sys.stdout.write(
            f"\r{operation.upper():10} [{bar}] {pct:5.1f}% {done}/{total} files "
            f"({saved:5.1f}% saved, {speed:5.1f} MB/s) - {name:<30}{ending}"
        )
        sys.stdout.flush()

    results: list[TaskResult] = []
    try:
        with Pool(processes=workers) as pool:
            for res in pool.imap_unordered(worker, tasks):
                results.append(res)
                with lock:
                    state["done"] += 1
                    state["orig"] += res.original_size
                    state["proc"] += res.processed_size
                    render(res)
    except KeyboardInterrupt:
        print("\nInterrupted.")
        return results
    render(results[-1] if results else None, final=True)
    return results


def compress_file(src: Path, level: int, threads: int, keep: bool, only_if_smaller: bool = False) -> TaskResult:

    import zstandard as zstd

    t0 = time.perf_counter()
    dst = src.with_suffix(src.suffix + ZST_EXT)
    tmp = src.with_suffix(src.suffix + ZST_EXT + ".tmp")
    if dst.exists():
        return TaskResult(
            path=src, success=False, error="output exists", operation="compress", duration=time.perf_counter() - t0
        )
    try:
        original = _file_size(src)
        if original == 0:
            return TaskResult(
                path=src, success=False, error="empty file", operation="compress", duration=time.perf_counter() - t0
            )
        cctx = zstd.ZstdCompressor(level=level, threads=threads)
        with src.open("rb") as fin, tmp.open("wb") as fout, cctx.stream_writer(fout) as writer:
            shutil.copyfileobj(fin, writer, length=1024 * 1024)
        compressed = tmp.stat().st_size
        if only_if_smaller and compressed >= original:
            tmp.unlink(missing_ok=True)
            return TaskResult(
                path=src,
                original_size=original,
                processed_size=original,
                success=False,
                error="compressed not smaller",
                operation="compress",
                duration=time.perf_counter() - t0,
            )

        atomic_write(dst, tmp.read_bytes(), format="bytes")
        tmp.unlink(missing_ok=True)
        deleted = False
        if not keep:
            src.unlink()
            deleted = True
        return TaskResult(
            path=src,
            original_size=original,
            processed_size=compressed,
            success=True,
            operation="compress",
            output=dst,
            original_deleted=deleted,
            duration=time.perf_counter() - t0,
        )
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        return TaskResult(
            path=src, success=False, error=str(exc), operation="compress", duration=time.perf_counter() - t0
        )


def tar_compress_dir(src_dir: Path, level: int, threads: int, keep: bool) -> TaskResult:

    import zstandard as zstd

    t0 = time.perf_counter()
    dst = src_dir.with_name(src_dir.name + TAR_ZST_EXT)
    tmp_tar = src_dir.parent / f".tmp_{src_dir.name}.tar"
    if dst.exists():
        return TaskResult(
            path=src_dir, success=False, error="output exists", operation="compress", duration=time.perf_counter() - t0
        )
    try:
        original = gsz(src_dir)
        with tarfile.open(tmp_tar, "w") as tar:
            tar.add(src_dir, arcname=src_dir.name)
        cctx = zstd.ZstdCompressor(level=level, threads=threads)
        with tmp_tar.open("rb") as fin, dst.open("wb") as fout, cctx.stream_writer(fout) as writer:
            shutil.copyfileobj(fin, writer, length=1024 * 1024)
        tmp_tar.unlink(missing_ok=True)
        compressed = dst.stat().st_size
        deleted = False
        if not keep:
            shutil.rmtree(src_dir)
            deleted = True
        return TaskResult(
            path=src_dir,
            original_size=original,
            processed_size=compressed,
            success=True,
            operation="compress",
            output=dst,
            original_deleted=deleted,
            duration=time.perf_counter() - t0,
        )
    except Exception as exc:
        tmp_tar.unlink(missing_ok=True)
        dst.unlink(missing_ok=True)
        return TaskResult(
            path=src_dir, success=False, error=str(exc), operation="compress", duration=time.perf_counter() - t0
        )


def decompress_file(src: Path, keep: bool = True, untar: bool = True) -> TaskResult:

    import zstandard as zstd

    t0 = time.perf_counter()
    suffixes = src.suffixes
    if len(suffixes) >= 2 and suffixes[-2:] == [".tar", ".zst"]:
        dst = src.with_suffix("").with_suffix("")
        is_tar = True
    elif src.suffix == ZST_EXT:
        dst = src.with_suffix("")
        is_tar = False
    else:
        return TaskResult(
            path=src, success=False, error="not a .zst file", operation="decompress", duration=time.perf_counter() - t0
        )
    tmp = dst.with_name(dst.name + ".tmp")
    try:
        original = _file_size(src)
        dctx = zstd.ZstdDecompressor()
        with src.open("rb") as fin, tmp.open("wb") as fout, dctx.stream_reader(fin) as reader:
            shutil.copyfileobj(reader, fout, length=1024 * 1024)

        atomic_write(dst, tmp.read_bytes(), format="bytes")
        tmp.unlink(missing_ok=True)
        tar_extracted = False
        if untar and is_tar:
            with tarfile.open(dst, "r") as tar:
                _safe_extractall(tar, dst.parent)
            dst.unlink()
            tar_extracted = True
        processed = _file_size(dst) if dst.exists() else original
        deleted = False
        if not keep:
            src.unlink()
            deleted = True
        return TaskResult(
            path=src,
            original_size=original,
            processed_size=processed,
            success=True,
            operation="decompress",
            output=dst,
            original_deleted=deleted,
            tar_extracted=tar_extracted,
            duration=time.perf_counter() - t0,
        )
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        return TaskResult(
            path=src, success=False, error=str(exc), operation="decompress", duration=time.perf_counter() - t0
        )


def _compress_file_task(path: Path, *, level: int, threads: int, keep: bool, only_if_smaller: bool) -> TaskResult:
    return compress_file(path, level, threads, keep, only_if_smaller)


def _tar_compress_dir_task(path: Path, *, level: int, threads: int, keep: bool) -> TaskResult:
    return tar_compress_dir(path, level, threads, keep)


def _decompress_task(path: Path, *, keep: bool, untar: bool) -> TaskResult:
    return decompress_file(path, keep=keep, untar=untar)


def _should_skip_path(p: Path) -> bool:

    return any(part in SKIP_DIRS for part in p.parts)


def discover_targets(root: Path, args: argparse.Namespace) -> tuple[list[Path], list[Path]]:

    files: list[Path] = []
    dirs: list[Path] = []
    if args.targets in ("files", "both"):
        it: Iterable[Path] = rglob(root, "*") if args.recursive else root.iterdir()
        whitelist = None
        if args.ext:
            whitelist = {e if e.startswith(".") else f".{e}" for e in args.ext}
        for p in it:
            if not p.is_file():
                continue
            if _should_skip_path(p):
                continue
            if args.exclude and any(pat in str(p) for pat in args.exclude):
                continue
            if whitelist is not None:
                if p.suffix.lower() not in whitelist:
                    continue
            elif p.suffix.lower() in SKIP_EXT:
                continue
            if args.min_size and _file_size(p) < args.min_size:
                continue
            files.append(p)
    if args.targets in ("dirs", "both"):
        for d in root.iterdir():
            if not d.is_dir():
                continue
            if d.name in SKIP_DIRS:
                continue
            if args.exclude and any(pat in str(d) for pat in args.exclude):
                continue
            if args.min_size and gsz(d) < args.min_size:
                continue
            dirs.append(d)
    return files, dirs


def print_summary(results: Sequence[TaskResult], operation: str) -> None:

    from loguru import logger

    total = len(results)
    ok = [r for r in results if r.success]
    fail = [r for r in results if not r.success]
    orig = sum(r.original_size for r in ok)
    proc = sum(r.processed_size for r in ok)
    duration = sum(r.duration for r in results)
    print()
    print("=" * 60)
    print(f"{operation.capitalize()} summary")
    print("=" * 60)
    print(f"Total: {total}   Success: {len(ok)}   Failed: {len(fail)}")
    print(f"Original size : {fsz(orig)}")
    print(f"Processed size: {fsz(proc)}")
    if operation == "compress" and orig:
        print(f"Space saved   : {(1 - proc / orig) * 100:.1f}%  ({fsz(orig - proc)})")
    if duration:
        print(f"CPU time      : {duration:.2f}s")
    for r in fail:
        logger.warning(f"FAIL {r.path}: {r.error}")


def cmd_compress(args: argparse.Namespace) -> int:

    from loguru import logger

    root = Path(args.directory).resolve()
    if not root.is_dir():
        logger.error(f"{root} is not a directory")
        return 1
    files, dirs = discover_targets(root, args)
    if not files and not dirs:
        print("Nothing to compress.")
        return 0
    print(
        f"Targets: {len(files)} file(s), {len(dirs)} dir(s) "
        f"(level {args.level}, threads {args.threads}, workers {MAX_WORKERS})"
    )
    results: list[TaskResult] = []
    if dirs:
        worker = partial(_tar_compress_dir_task, level=args.level, threads=args.threads, keep=args.keep)
        results += run_parallel(dirs, worker, MAX_WORKERS, "compress", dry_run=args.dry_run)
    if files:
        worker = partial(
            _compress_file_task,
            level=args.level,
            threads=args.threads,
            keep=args.keep,
            only_if_smaller=args.only_if_smaller,
        )
        results += run_parallel(files, worker, MAX_WORKERS, "compress", dry_run=args.dry_run)
    print_summary(results, "compress")
    return 0 if all(r.success or not r.original_size for r in results) else 1


def cmd_decompress(args: argparse.Namespace) -> int:

    from loguru import logger

    root = Path(args.directory).resolve()
    if not root.is_dir():
        logger.error(f"{root} is not a directory")
        return 1
    it = rglob(root, "*") if args.recursive else root.iterdir()
    targets = [p for p in it if p.is_file() and p.suffix == ZST_EXT]
    if not targets:
        print("No .zst files found.")
        return 0
    print(f"Decompressing {len(targets)} file(s) (workers {MAX_WORKERS}, keep={args.keep})")
    worker = partial(_decompress_task, keep=args.keep, untar=not args.no_untar)
    results = run_parallel(targets, worker, MAX_WORKERS, "decompress", dry_run=args.dry_run)
    print_summary(results, "decompress")
    return 0 if all(r.success for r in results) else 1


def _verify_archive(archive: Path) -> None:

    from loguru import logger
    import zstandard as zstd

    print(f"\nVerifying {archive.name} …")
    try:
        dctx = zstd.ZstdDecompressor()
        with archive.open("rb") as f, dctx.stream_reader(f) as reader, tarfile.open(fileobj=reader, mode="r|") as tar:
            count = 0
            for member in tar:
                count += 1
                if count <= 5:
                    kind = "dir" if member.isdir() else "file"
                    print(f"  {member.name} ({kind}, {member.size} B)")
            if count > 5:
                print(f"  … (+{count - 5} more)")
        print(f"OK — {count} entries")
    except Exception as exc:
        logger.error(f"Verification failed: {exc}")


def cmd_archive_cwd(args: argparse.Namespace) -> int:

    from loguru import logger
    import zstandard as zstd

    cwd = Path.cwd().resolve()
    parent = cwd.parent
    if str(cwd) == "/" or cwd == Path.home():
        logger.error("Refusing to archive root or home directory")
        return 1
    archive = parent / f"{cwd.name}{TAR_ZST_EXT}"
    if archive.exists() and not args.force:
        ans = input(f"Archive '{archive}' exists. Overwrite? (y/n): ").strip().lower()
        if ans not in ("y", "yes"):
            print("Cancelled.")
            return 1
    try:
        cctx = zstd.ZstdCompressor(level=args.level, threads=args.threads or 0)
        print(f"Creating archive: {archive}")
        with archive.open("wb") as f, cctx.stream_writer(f) as sw, tarfile.open(fileobj=sw, mode="w|") as tar:
            for p in rglob(cwd, "*"):
                if ".git" in p.parts:
                    continue
                if p.name.endswith(TAR_ZST_EXT):
                    continue
                try:
                    arc = p.relative_to(parent)
                    tar.add(p, arcname=arc, recursive=False)
                except (OSError, ValueError) as exc:
                    logger.warning(f"Skip {p}: {exc}")
    except KeyboardInterrupt:
        archive.unlink(missing_ok=True)
        print("\nInterrupted.")
        return 130
    except Exception as exc:
        archive.unlink(missing_ok=True)
        logger.error(f"Archive failed: {exc}")
        return 1
    if not archive.exists() or archive.stat().st_size == 0:
        logger.error("Archive creation produced an empty file")
        archive.unlink(missing_ok=True)
        return 1
    print(f"Archive created: {archive} ({fsz(archive.stat().st_size)})")
    if args.verify:
        _verify_archive(archive)
    if not args.no_remove:
        ans = input(f"Remove original directory '{cwd}'? (y/n): ").strip().lower()
        if ans in ("y", "yes"):
            shutil.rmtree(cwd)
            print("Original directory removed.")
        else:
            print("Original directory preserved.")
    return 0


def cmd_split(args: argparse.Namespace) -> int:

    from loguru import logger
    import zstandard as zstd

    src = Path(args.input).resolve()
    if not src.is_file():
        logger.error(f"Input file not found: {src}")
        return 1
    if args.parts < 1:
        logger.error("N must be >= 1")
        return 1
    out_dir = Path(args.output_dir).resolve() if args.output_dir else src.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    base = src.stem
    base = base.removesuffix(".tar")
    print(f"Reading {src} …")
    dctx = zstd.ZstdDecompressor()
    with src.open("rb") as f:
        tar_bytes = dctx.stream_reader(f).read()
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r|") as tar:
        total_members = sum(1 for _ in tar)
    print(f"Total members: {total_members}")
    n = min(args.parts, total_members) or 1
    if n != args.parts:
        print(f"Warning: only {n} part(s) produced (fewer members than requested).")
    base_count, extra = divmod(total_members, n)
    part_num = 1
    current = 0
    target = base_count + (1 if part_num <= extra else 0)
    buf = io.BytesIO()
    writer = tarfile.open(fileobj=buf, mode="w|")
    cctx = zstd.ZstdCompressor(level=args.level)
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r|") as tar:
        for member in tar:
            if member.isfile():
                writer.addfile(member, tar.extractfile(member))
            else:
                writer.addfile(member)
            current += 1
            if current >= target and part_num < n:
                writer.close()
                buf.seek(0)
                out_path = out_dir / f"{base}.part{part_num:02d}{TAR_ZST_EXT}"
                with out_path.open("wb") as f:
                    f.write(cctx.compress(buf.read()))
                print(f"  wrote {out_path.name}")
                part_num += 1
                current = 0
                target = base_count + (1 if part_num <= extra else 0)
                buf = io.BytesIO()
                writer = tarfile.open(fileobj=buf, mode="w|")
    writer.close()
    buf.seek(0)
    out_path = out_dir / f"{base}.part{part_num:02d}{TAR_ZST_EXT}"
    with out_path.open("wb") as f:
        f.write(cctx.compress(buf.read()))
    print(f"  wrote {out_path.name}")
    print(f"\nSplit into {part_num} parts.")
    return 0


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        prog="zstd_toolkit.py",
        description="Unified zstandard compression / decompression toolkit.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p_c = sub.add_parser("compress", help="Compress files and/or directories")
    p_c.add_argument("directory", nargs="?", default=".", help="Root directory (default: current)")
    p_c.add_argument(
        "-t", "--targets", choices=("files", "dirs", "both"), default="files", help="What to compress (default: files)"
    )
    p_c.add_argument(
        "-l", "--level", type=int, default=DEFAULT_LEVEL, help=f"zstd level 1-22 (default: {DEFAULT_LEVEL})"
    )
    p_c.add_argument(
        "-T",
        "--threads",
        type=int,
        default=DEFAULT_THREADS,
        help=f"zstd intra-file threads (default: {DEFAULT_THREADS})",
    )
    p_c.add_argument("-k", "--keep", action="store_true", help="Keep original files/dirs after compression")
    p_c.add_argument(
        "-m", "--min-size", type=parse_size, default=0, help="Minimum size (bytes or '10MB'-style) to consider"
    )
    p_c.add_argument("-e", "--ext", nargs="+", default=None, help="Whitelist of file extensions (e.g. .txt .log)")
    p_c.add_argument("-E", "--exclude", nargs="+", default=[], help="Substrings of paths to exclude")
    p_c.add_argument("-r", "--recursive", action="store_true", help="Descend into subdirectories when targeting files")
    p_c.add_argument(
        "-O", "--only-if-smaller", action="store_true", help="Only keep the .zst if it is smaller than the original"
    )
    p_c.add_argument("-n", "--dry-run", action="store_true", help="Show what would be done, change nothing")
    p_c.set_defaults(func=cmd_compress)
    p_d = sub.add_parser("decompress", help="Decompress .zst / .tar.zst files")
    p_d.add_argument("directory", nargs="?", default=".", help="Root directory (default: current)")
    p_d.add_argument("-r", "--recursive", action="store_true", help="Recurse into subdirectories")
    p_d.add_argument("-k", "--keep", action="store_true", help="Keep the .zst archive after decompression")
    p_d.add_argument(
        "-N", "--no-untar", action="store_true", help="Do not extract .tar.zst archives, just leave the .tar"
    )
    p_d.add_argument("-n", "--dry-run", action="store_true", help="Show what would be done, change nothing")
    p_d.set_defaults(func=cmd_decompress)
    p_a = sub.add_parser("archive-cwd", help="Archive the current directory into its parent")
    p_a.add_argument(
        "-l", "--level", type=int, default=DEFAULT_ARCHIVE_LEVEL, help=f"zstd level (default: {DEFAULT_ARCHIVE_LEVEL})"
    )
    p_a.add_argument("-T", "--threads", type=int, default=0, help="zstd threads (0 = single-threaded, default)")
    p_a.add_argument("-v", "--verify", action="store_true", help="List the archive after creation")
    p_a.add_argument("-R", "--no-remove", action="store_true", help="Do not prompt to remove the original directory")
    p_a.add_argument("-f", "--force", action="store_true", help="Overwrite an existing archive without prompting")
    p_a.set_defaults(func=cmd_archive_cwd)
    p_s = sub.add_parser("split", help="Split a .tar.zst archive into N parts")
    p_s.add_argument("input", help="Path to a .tar.zst file")
    p_s.add_argument("parts", type=int, help="Number of parts to create")
    p_s.add_argument("-o", "--output-dir", default=None, help="Output directory (default: same as input)")
    p_s.add_argument("-l", "--level", type=int, default=DEFAULT_LEVEL, help=f"zstd level (default: {DEFAULT_LEVEL})")
    p_s.set_defaults(func=cmd_split)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        print("\nInterrupted by user.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
