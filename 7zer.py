#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a batch compressor that turns every top-level directory into a .tar.7z archive and every top-level file into a .7z archive, deleting the originals on success.

## Goal
Run in a working directory: log to compress.log plus stderr, compress each top-level non-symlink directory to name.tar.7z (tar wrapper then LZMA2 preset 9) and each eligible top-level file to name.7z, then remove the source. Directories and files are compressed by separate multiprocessing pools.

## Interface
Constants: ROOT = Path.cwd() captured at import, LOG_FILE = ROOT / "compress.log", PY7ZR_PRESET = 9.
- setup_logging() -> None: loguru; remove the default handler; add LOG_FILE (INFO, UTF-8) and stderr (INFO), both with format "{time:YYYY-MM-DD HH:mm:ss,SSS} [{level}] {process} {message}".
- is_top_level_entry(path: Path) -> bool: the parent resolves to ROOT, falling back to a direct comparison on error.
- iter_top_level_dirs(root) -> Iterable[Path]: iterdir entries that are directories and not symlinks.
- iter_top_level_files(root) -> Iterable[Path]: non-symlink regular files whose suffix is not one of .7z, .xz, .br, .zst, .gz, .zip, .whl, .log (so compress.log itself is never compressed).
- safe_remove(path: Path) -> None: shutil.rmtree for directories, unlink otherwise; failures logged with logger.exception("Failed to remove {}") (utility; not invoked by the main flow).
- compress_dir_to_tar_then_7z(dir_path: str) -> tuple[str, bool, str]: remove an existing intermediate .tar, create it with tarfile mode "w" and arcname equal to the directory name, remove an existing output, pack the tar into name.tar.7z with py7zr.SevenZipFile using filters [{"id": py7zr.FILTER_LZMA2, "preset": PY7ZR_PRESET}]; on success rmtree the source directory, unlink the tar, and return (source_path, True, "Compressed directory -> name.tar.7z"). On failure log with logger.exception("Error compressing directory {src}"), best-effort tar cleanup, and return (source_path, False, "{ExceptionType}: {message}").
- compress_file_to_7z(path: str) -> tuple[str, bool, str]: output name is suffix plus .7z when the file has a suffix, otherwise name plus .7z; overwrite any existing archive, write with the same filters, then unlink the source and return (source_path, True, "Compressed file -> name.7z"); failure mirrors the directory variant, cleaning up the partial archive.
- main() -> None: setup_logging; log "Starting compression in {ROOT}"; directories first with mp.Pool(processes=4) and imap_unordered over the str paths, logging "{src}: {msg}" at info or error (with counts logged); then files with mp.Pool(processes=max(1, cpu_count() - 1)); finish logging "Done.".

## CLI contract
No arguments. Entry guard: capture dh.gsz(cwd) (total bytes of a directory tree), call mp.freeze_support(), then raise SystemExit(main()); main returns None so the exit code is 0. The entry is intended to report reclaimed space afterwards using dh.fsz (human-readable size), but see Known Issues.

## Known Issues
The entry calls raise SystemExit(main()) before computing the after-size, so the trailing "no change" / "space freed : {fsz(diff)}" report is unreachable dead code. Fixed behavior: capture the size after main() returns and print "no change" when the difference is zero, otherwise "space freed : {human-readable size}".

## Constraints
; from __future__ import annotations. Stdlib: multiprocessing, pathlib, shutil, sys, typing (TYPE_CHECKING-only import of collections.abc.Iterable), tarfile (lazy). Third-party exactly: dh (fsz, gsz), loguru (lazy imports), py7zr (SevenZipFile, FILTER_LZMA2; lazy import).
"""

from __future__ import annotations
import multiprocessing as mp
from pathlib import Path
import shutil
import sys
from typing import TYPE_CHECKING

from dh import fsz, gsz


if TYPE_CHECKING:
    from collections.abc import Iterable
ROOT = Path.cwd()
LOG_FILE = ROOT / "compress.log"
PY7ZR_PRESET = 9


def setup_logging() -> None:
    from loguru import logger

    logger.remove()
    logger.add(
        LOG_FILE, level="INFO", format="{time:YYYY-MM-DD HH:mm:ss,SSS} [{level}] {process} {message}", encoding="utf-8"
    )
    logger.add(sys.stderr, level="INFO", format="{time:YYYY-MM-DD HH:mm:ss,SSS} [{level}] {process} {message}")


def is_top_level_entry(path: Path) -> bool:
    try:
        return path.parent.resolve() == ROOT.resolve()
    except Exception:
        return path.parent == ROOT


def iter_top_level_dirs(root: Path) -> Iterable[Path]:
    for p in root.iterdir():
        if p.is_dir() and not p.is_symlink():
            yield p


def iter_top_level_files(root: Path) -> Iterable[Path]:
    for p in root.iterdir():
        if (
            p.is_file()
            and not p.is_symlink()
            and p.suffix not in {".7z", ".xz", ".br", ".zst", ".gz", ".zip", ".whl", ".log"}
        ):
            yield p


def safe_remove(path: Path) -> None:
    from loguru import logger

    try:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    except Exception:
        logger.exception("Failed to remove {}", path)


def compress_dir_to_tar_then_7z(dir_path: str) -> tuple[str, bool, str]:
    import tarfile
    from loguru import logger
    import py7zr

    src = Path(dir_path)
    tar_path = src.with_suffix(".tar")
    out_path = src.with_suffix(".tar.7z")
    try:
        if tar_path.exists():
            tar_path.unlink()
        with tarfile.open(tar_path, mode="w") as tar:
            tar.add(src, arcname=src.name)
        if out_path.exists():
            out_path.unlink()
        with py7zr.SevenZipFile(
            out_path, mode="w", filters=[{"id": py7zr.FILTER_LZMA2, "preset": PY7ZR_PRESET}]
        ) as archive:
            archive.write(tar_path, arcname=tar_path.name)
        shutil.rmtree(src)
        tar_path.unlink(missing_ok=True)
        return str(src), True, f"Compressed directory -> {out_path.name}"
    except Exception as e:
        logger.exception("Error compressing directory {}", src)
        try:
            if tar_path.exists():
                tar_path.unlink()
        except Exception:
            logger.exception("Failed to cleanup tar {}", tar_path)
        return str(src), False, f"{type(e).__name__}: {e}"


def compress_file_to_7z(path: str) -> tuple[str, bool, str]:
    from loguru import logger
    import py7zr

    src = Path(path)
    out_path = src.with_suffix(src.suffix + ".7z") if src.suffix else src.with_name(src.name + ".7z")
    try:
        if out_path.exists():
            out_path.unlink()
        with py7zr.SevenZipFile(
            out_path, mode="w", filters=[{"id": py7zr.FILTER_LZMA2, "preset": PY7ZR_PRESET}]
        ) as archive:
            archive.write(src, arcname=src.name)
        src.unlink()
        return str(src), True, f"Compressed file -> {out_path.name}"
    except Exception as e:
        logger.exception("Error compressing file {}", src)
        try:
            if out_path.exists():
                out_path.unlink()
        except Exception:
            logger.exception("Failed to cleanup archive {}", out_path)
        return str(src), False, f"{type(e).__name__}: {e}"


def main() -> None:
    from loguru import logger

    setup_logging()
    logger.info("Starting compression in {}", ROOT)
    dirs = list(iter_top_level_dirs(ROOT))
    if dirs:
        logger.info("Found {} top-level directories", len(dirs))
        with mp.Pool(processes=4) as pool:
            for src, ok, msg in pool.imap_unordered(compress_dir_to_tar_then_7z, map(str, dirs)):
                if ok:
                    logger.info("{}: {}", src, msg)
                else:
                    logger.error("{}: {}", src, msg)
    else:
        logger.info("No top-level directories found")
    files = list(iter_top_level_files(ROOT))
    if files:
        logger.info("Found {} top-level files", len(files))
        with mp.Pool(processes=max(1, mp.cpu_count() - 1)) as pool:
            for src, ok, msg in pool.imap_unordered(compress_file_to_7z, map(str, files)):
                if ok:
                    logger.info("{}: {}", src, msg)
                else:
                    logger.error("{}: {}", src, msg)
    else:
        logger.info("No top-level files found")
    logger.info("Done.")


if __name__ == "__main__":
    cwd = Path.cwd()
    before = gsz(cwd)
    mp.freeze_support()
    raise SystemExit(main())
    after = gsz(cwd)
    diff_size = before - after
    if not diff_size:
        print("no change")
    print(f"space freed : {fsz(diff_size)}")
