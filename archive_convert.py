#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement archive_convert, a Termux CLI that repacks tar-family and zip archives found under given paths as Brotli-compressed tars (.tar.br), deleting the originals on success, and that decompresses .tar.br files back to .tar with -d.

## Goal
Walk the given files/directories (default: current directory), find every archive with a known suffix, convert it to a single .tar.br file streamed in 1 MB chunks (Brotli quality 11, or quality 3 for sources over 10 MB), and log per-file and total size savings. With -d, decompress each given .tar.br back to a plain .tar. Runs on Android/Termux; heavy work is spread over parallel worker processes/threads via dh.MAX_WORKERS.

## Interface
CLI (argparse): positional `paths` (nargs "*", type Path, default empty meaning current directory); `-d` / `--decompress` (store_true) switches to decompress mode. Exit code 0 when no failures occurred, 1 otherwise; SystemExit with a message when a given root path does not exist or -d is given no paths.

Module-level constants (part of the contract):
- `ARCHIVE_SUFFIXES`: tuple of ".tar.gz", ".tar.xz", ".tar.zst", ".tar.7z", ".tar.lz4", ".tar.bz2", ".tgz", ".tbz2", ".txz", ".zip" (suffix match is case-insensitive).
- `SUFFIXES_BY_LENGTH`: same tuple sorted by length, longest first.
- `CHUNK` = 1 MiB; `BIG_TAR_THRESHOLD` = 10 MiB; `BROTLI_QUALITY_DEFAULT` = 11; `BROTLI_QUALITY_BIG` = 3; `DEFAULT_JOBS` = 8.
- `ProcResult` = tuple[Path, Path or None, int, int, str or None] = (source, destination, source size, destination size, error string or None).
- `_RGLIB_SKIP_DIRS`: set of common heavy directories (.git, __pycache__, node_modules, venvs, caches, build/dist/target, editor dirs) used by rglob's default.

Functions:
- `rglob(root, pattern="*", skip_dirs=None) -> list[Path]`: recursive fnmatch matcher built on os.scandir; never follows symlinks; prunes skip_dirs (default _RGLIB_SKIP_DIRS); delegates to pathlib's rglob when the pattern contains a slash.
- `relpath(p: Path, base: Path) -> Path`: p.relative_to(base), falling back to p unchanged when not under base.
- `find_archives(root: Path) -> Iterator[Path]`: os.walk with followlinks=False, pruning SKIP_DIRS directory names (dh), yielding case-insensitive archive-suffix files that are not symlinks.
- `target_path(src: Path) -> Path`: replace the longest matching suffix with ".tar.br"; raise ValueError "no known archive suffix: <name>" otherwise.
- `process(src: Path) -> ProcResult`: full convert of one archive (see Behavior).
- `decompress_one(src: Path) -> tuple[Path, int, int]`: one .tar.br back to .tar; returns (dest, source size, dest size).
- `parse_args(argv: list[str] | None) -> argparse.Namespace`, `collect_targets(paths: list[Path]) -> list[Path]`, `run_decompress(paths: list[Path], cwd: Path) -> int`, `main(argv: list[str] | None = None) -> int`.

Imports: argparse, bz2, collections.abc.Iterator, contextlib, fnmatch.fnmatchcase, gzip, lzma, os, pathlib, shutil, subprocess, tempfile, dh (MAX_WORKERS, SKIP_DIRS, fsz). Lazy imports inside functions: brotli (Compressor/Decompressor with .process(bytes) and Compressor.finish()), tarfile/zipfile in the zip path, multiprocessing.Pool and loguru.logger in main, loguru.logger in run_decompress. Third-party: brotli, loguru.

## Behavior and Invariants
- Target collection: resolve each root strictly; a missing root raises SystemExit "path not found: <root>". A resolved file is included only if it is not a symlink and its lowercase name ends with a known suffix; a resolved directory is scanned with find_archives. Results are deduplicated preserving first-seen order.
- Conversion pipeline per archive: refuse symlink/non-regular files and missing targets with error results (never raise). Skip with "target exists: <name>" when the .tar.br destination already exists. In a TemporaryDirectory (prefix "tobr-"), produce an uncompressed stream.tar: zip inputs are extracted to a subdirectory then re-tarred (tarfile PAX format, entries added non-recursively in sorted rglob order, symlinks skipped, arcnames relative to the extraction dir); .tar.gz/.tgz, .tar.xz/.txz, .tar.bz2/.tbz2 are decompressed with the matching stdlib module via copyfileobj in CHUNK-sized reads; .tar.zst, .tar.7z and .tar.lz4 are decompressed by streaming through the external `zstd -dc`, `7z x -so -y -bd` and `lz4 -dc` commands with check=True. Anything else is a ValueError "unsupported archive".
- Brotli compression: pick quality 3 when the source tar exceeds BIG_TAR_THRESHOLD, else 11; stream through brotli.Compressor in CHUNK reads, writing only non-empty outputs plus the finish() tail. Write to a "<dest>.partial" temp file and os.replace onto the final name; on any exception remove the partial file and re-raise. On success the caller deletes the original archive and reports (src, dst, sizes, None).
- Failure containment in process: any exception becomes an error result "ExceptionType: message" with the partial/failed destination cleaned up (missing_ok); the original file is deleted only after a fully successful conversion.
- Decompress mode: refusing to overwrite an existing .tar raises FileExistsError; non-.tar.br names and symlinks raise ValueError; output is streamed through brotli.Decompressor into a ".partial" file then atomically renamed; partial files are removed on failure.
- Logging (loguru, level-style info/error lines, relative to cwd): "targets: N"; per file "ok <src> -> <dst>: <in> -> <out> (<signed pct>%, saved <amount>)" or "fail <src>: <reason>"; decompress mode logs "(<fsz of negative saving>)" style size lines; a final totals line with ok/fail counts and aggregate in/out/saved figures (totals line always printed; "ok=0 fail=N" form when nothing succeeded).
- Parallelism: conversion runs in a multiprocessing.Pool of MAX_WORKERS workers using imap_unordered with chunksize 1, so logs appear as results complete; decompress mode is sequential. Return 0 when there were no failures, else 1.
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, stdlib + dh + brotli + loguru only, main-guard entry raising SystemExit(main()).
"""

from __future__ import annotations
import argparse
import bz2
from collections.abc import Iterator
import contextlib
from fnmatch import fnmatchcase
import gzip
import lzma
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from dh import MAX_WORKERS, SKIP_DIRS, fsz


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


ARCHIVE_SUFFIXES: tuple[str, ...] = (
    ".tar.gz",
    ".tar.xz",
    ".tar.zst",
    ".tar.7z",
    ".tar.lz4",
    ".tar.bz2",
    ".tgz",
    ".tbz2",
    ".txz",
    ".zip",
)
SUFFIXES_BY_LENGTH: tuple[str, ...] = tuple(sorted(ARCHIVE_SUFFIXES, key=len, reverse=True))
CHUNK: int = 1 << 20
BIG_TAR_THRESHOLD: int = 10 * 1024 * 1024
BROTLI_QUALITY_DEFAULT: int = 11
BROTLI_QUALITY_BIG: int = 3
DEFAULT_JOBS: int = 8
ProcResult = tuple[Path, Path | None, int, int, str | None]


def relpath(p: Path, base: Path) -> Path:
    try:
        return Path(p).relative_to(base)
    except ValueError:
        return Path(p)


def find_archives(root: Path) -> Iterator[Path]:

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        base = Path(dirpath)
        for name in filenames:
            if not name.lower().endswith(ARCHIVE_SUFFIXES):
                continue
            p = base / name
            if p.is_symlink():
                continue
            yield p


def target_path(src: Path) -> Path:
    low = src.name.lower()
    for sfx in SUFFIXES_BY_LENGTH:
        if low.endswith(sfx):
            return src.with_name(src.name[: -len(sfx)] + ".tar.br")
    msg = f"no known archive suffix: {src.name}"
    raise ValueError(msg)


def _zip_to_tar(src: Path, workdir: Path, tar_path: Path) -> None:

    import tarfile
    import zipfile

    extract_dir = workdir / "extracted"
    extract_dir.mkdir()
    with zipfile.ZipFile(src) as zf:
        zf.extractall(extract_dir)
    with tarfile.open(tar_path, "w", format=tarfile.PAX_FORMAT) as tf:
        for entry in sorted(rglob(extract_dir, "*")):
            if entry.is_symlink():
                continue
            tf.add(entry, arcname=str(entry.relative_to(extract_dir)), recursive=False)
    shutil.rmtree(extract_dir)


def _to_tar(src: Path, workdir: Path) -> Path:

    low = src.name.lower()
    tar_path = workdir / "stream.tar"
    if low.endswith(".zip"):
        _zip_to_tar(src, workdir, tar_path)
        return tar_path
    with tar_path.open("wb") as fout:
        if low.endswith((".tar.gz", ".tgz")):
            with gzip.open(src, "rb") as fin:
                shutil.copyfileobj(fin, fout, CHUNK)
        elif low.endswith((".tar.xz", ".txz")):
            with lzma.open(src, "rb") as fin:
                shutil.copyfileobj(fin, fout, CHUNK)
        elif low.endswith((".tar.bz2", ".tbz2")):
            with bz2.open(src, "rb") as fin:
                shutil.copyfileobj(fin, fout, CHUNK)
        elif low.endswith(".tar.zst"):
            subprocess.run(["zstd", "-dc", str(src)], stdout=fout, check=True)
        elif low.endswith(".tar.7z"):
            subprocess.run(["7z", "x", "-so", "-y", "-bd", str(src)], stdout=fout, check=True)
        elif low.endswith(".tar.lz4"):
            subprocess.run(["lz4", "-dc", str(src)], stdout=fout, check=True)
        else:
            msg = f"unsupported archive: {src.name}"
            raise ValueError(msg)
    return tar_path


def _brotli_stream(src: Path, dst: Path) -> None:

    import brotli

    size = src.stat().st_size
    quality = BROTLI_QUALITY_BIG if size > BIG_TAR_THRESHOLD else BROTLI_QUALITY_DEFAULT
    tmp = dst.with_name(dst.name + ".partial")
    try:
        with src.open("rb") as fin, tmp.open("wb") as fout:
            comp = brotli.Compressor(quality=quality)
            while True:
                chunk = fin.read(CHUNK)
                if not chunk:
                    break
                out = comp.process(chunk)
                if out:
                    fout.write(out)
            tail = comp.finish()
            if tail:
                fout.write(tail)
        os.replace(tmp, dst)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def process(src: Path) -> ProcResult:

    try:
        src_size = src.stat().st_size
    except OSError as exc:
        return src, None, 0, 0, f"stat failed: {exc}"
    if src.is_symlink() or not src.is_file():
        return src, None, 0, 0, "not a regular file"
    try:
        dst = target_path(src)
    except ValueError as exc:
        return src, None, src_size, 0, str(exc)
    if dst.exists():
        return src, dst, src_size, 0, f"target exists: {dst.name}"
    try:
        with tempfile.TemporaryDirectory(prefix="tobr-") as td:
            tar_path = _to_tar(src, Path(td))
            _brotli_stream(tar_path, dst)
        dst_size = dst.stat().st_size
        src.unlink()
        return src, dst, src_size, dst_size, None
    except Exception as exc:
        with contextlib.suppress(OSError):
            dst.unlink(missing_ok=True)
        return src, dst, src_size, 0, f"{type(exc).__name__}: {exc}"


def decompress_one(src: Path) -> tuple[Path, int, int]:

    import brotli

    if not src.name.endswith(".tar.br"):
        msg = f"not a .tar.br file: {src.name}"
        raise ValueError(msg)
    if src.is_symlink() or not src.is_file():
        msg = f"not a regular file: {src.name}"
        raise ValueError(msg)
    dst = src.with_name(src.name[: -len(".br")])
    if dst.exists():
        msg = f"refusing to overwrite: {dst.name}"
        raise FileExistsError(msg)
    src_size = src.stat().st_size
    tmp = dst.with_name(dst.name + ".partial")
    try:
        with src.open("rb") as fin, tmp.open("wb") as fout:
            dec = brotli.Decompressor()
            while True:
                chunk = fin.read(CHUNK)
                if not chunk:
                    break
                out = dec.process(chunk)
                if out:
                    fout.write(out)
        os.replace(tmp, dst)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return dst, src_size, dst.stat().st_size


def parse_args(argv: list[str] | None) -> argparse.Namespace:

    parser = argparse.ArgumentParser(
        description="Convert tar/zip archives to .tar.br recursively, or decompress .tar.br with -d."
    )
    parser.add_argument(
        "paths", nargs="*", type=Path, help="Files or directories to process (default: current directory)."
    )
    parser.add_argument(
        "-d", "--decompress", action="store_true", help="Decompress the given .tar.br file(s) back to .tar."
    )
    return parser.parse_args(argv)


def collect_targets(paths: list[Path]) -> list[Path]:
    roots = paths or [Path.cwd()]
    found: list[Path] = []
    for root in roots:
        try:
            rp = root.resolve(strict=True)
        except FileNotFoundError:
            msg = f"path not found: {root}"
            raise SystemExit(msg)
        if rp.is_file():
            if not rp.is_symlink() and rp.name.lower().endswith(ARCHIVE_SUFFIXES):
                found.append(rp)
        elif rp.is_dir():
            found.extend(find_archives(rp))
    seen: set[Path] = set()
    unique: list[Path] = []
    for f in found:
        if f not in seen:
            seen.add(f)
            unique.append(f)
    return unique


def run_decompress(paths: list[Path], cwd: Path) -> int:

    from loguru import logger

    if not paths:
        msg = "no archive given for -d"
        raise SystemExit(msg)
    failures = 0
    for raw in paths:
        try:
            rp = raw.resolve(strict=True)
        except FileNotFoundError:
            logger.error(f"fail {relpath(raw, cwd)}: not found")
            failures += 1
            continue
        try:
            dst, src_size, dst_size = decompress_one(rp)
        except Exception as exc:
            logger.error(f"fail {relpath(rp, cwd)}: {type(exc).__name__}: {exc}")
            failures += 1
            continue
        saved = src_size - dst_size
        logger.info(f"ok {relpath(rp, cwd)} -> {relpath(dst, cwd)}: {fsz(src_size)} -> {fsz(dst_size)} ({fsz(-saved)})")
    return 0 if not failures else 1


def main(argv: list[str] | None = None) -> int:

    import multiprocessing as mp
    from loguru import logger

    args = parse_args(argv)
    cwd = Path.cwd()
    if args.decompress:
        return run_decompress(args.paths, cwd)
    targets = collect_targets(args.paths)
    logger.info(f"targets: {len(targets)}")
    if not targets:
        return 0
    ok = 0
    failures = 0
    total_in = 0
    total_out = 0
    with mp.Pool(MAX_WORKERS) as pool:
        for src, dst, ssize, dsize, err in pool.imap_unordered(process, targets, chunksize=1):
            rp = relpath(src, cwd)
            if err is None and dst is not None:
                saved = ssize - dsize
                total_in += ssize
                total_out += dsize
                ok += 1
                pct = (saved / ssize * 100.0) if ssize else 0.0
                logger.info(
                    f"ok {rp} -> {relpath(dst, cwd)}: {fsz(ssize)} -> {fsz(dsize)} ({pct:+.1f}%, saved {fsz(saved)})"
                )
            else:
                failures += 1
                logger.error(f"fail {rp}: {err}")
    if ok:
        total_saved = total_in - total_out
        total_pct = (total_saved / total_in * 100.0) if total_in else 0.0
        logger.info(
            f"totals: ok={ok} fail={failures} "
            f"in={fsz(total_in)} out={fsz(total_out)} "
            f"saved={fsz(total_saved)} ({total_pct:+.1f}%)"
        )
    else:
        logger.info(f"totals: ok=0 fail={failures}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
