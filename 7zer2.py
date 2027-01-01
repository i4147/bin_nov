#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement 7zer2.py, which compresses each top-level entry of the current directory into a .tar archive (directories) or a .7z archive (files) in parallel, then deletes the originals.

## Goal
Turn every non-archive top-level directory of cwd into a sibling .tar and every top-level file into a sibling .7z, skipping the script itself, its log, and already-compressed formats; remove sources after success; log everything with loguru.

## Interface
Constants (bound at import time):
- BASE_DIR = Path.cwd(); LOG_FILE = BASE_DIR/"compress.log"; SCRIPT_NAME = this file's basename when __file__ exists, else None; MAX_WORKERS = max(1, cpu_count - 1); PREFERRED_METHODS = ["LZMA2", "LZMA", "PPMd"]; BEST_METHOD = choose_best_py7zr_method().
Functions:
- setup_logging() -> None: loguru removes all sinks; add a LOG_FILE sink at INFO with format "{time:YYYY-MM-DD HH:mm:ss,SSS} [{level}] {process} {message}" and UTF-8 encoding; add a stderr sink with the same format.
- choose_best_py7zr_method(): return the first name from PREFERRED_METHODS present as an attribute of py7zr.compressor, used as the filter id; when py7zr.compressor is missing or nothing matches, raise RuntimeError "No supported compression methods found. Tried: LZMA2, LZMA, PPMd".
- iter_top_level_entries(base_dir): iterdir minus entries named like LOG_FILE or SCRIPT_NAME and minus suffixes .tar, .7z, .br, .gz, .xz, .zip, .whl.
- dir_to_tar_path(src_dir) -> Path: sibling "{name}.tar"; file_to_7z_path(src_file) -> Path: sibling "{name}.7z".
- safe_remove_path(path: Path) -> None: unlink files and symlinks with missing_ok; directories are recursively emptied then rmdir'd.
- create_tar_from_dir(src_dir, tar_path): tarfile.open "w", tar.add(src_dir, arcname=src_dir.name).
- compress_file_to_7z(src_file, out_path): py7zr.SevenZipFile(out_path, mode="w", filters=[{"id": BEST_METHOD, "preset": 9}]); archive.write(src_file, arcname=src_file.name).
- TaskResult dataclass: src: str, dst: str, ok: bool, error: str | None = None.
- process_directory(src_dir: Path) -> TaskResult; process_file(src_file: Path) -> TaskResult.
- main() -> None; entry: multiprocessing.freeze_support() then raise SystemExit(main()).

## Behavior & Invariants
- An existing destination is a failure, not an overwrite: raise FileExistsError with a message naming the existing target; the worker catches it, logs via logger.exception, and returns TaskResult(ok=False, error=str(e)).
- Success path: compress, then safe_remove_path the source, and return ok=True with both paths as strings.
- main: setup_logging; log the base dir, workers, and best method; split entries into dirs and files; for each non-empty group run mp.Pool(min(MAX_WORKERS, group size)).map with the matching worker; log "Completed. success={n} fail={m}" and per failure "FAILED: {src} -> {dst} | {error}".

## Known Issues
- The source references an undefined name msg in choose_best_py7zr_method's missing-compressor branch and in both workers' exists checks, and process_file calls an undefined Path(path) before its try block; these would raise NameError. Fixed behavior: proper FileExistsError messages for existing destinations, the RuntimeError message above, and no stray calls.

## Constraints
 Stdlib: dataclasses, multiprocessing, pathlib, sys, tarfile. Third-party: loguru, py7zr. No dh, no argparse.
"""

from __future__ import annotations
from dataclasses import dataclass
import multiprocessing as mp
from pathlib import Path
import sys
import tarfile

from loguru import logger
import py7zr


BASE_DIR = Path.cwd()
LOG_FILE = BASE_DIR / "compress.log"
SCRIPT_NAME = Path(__file__).name if "__file__" in globals() else None
MAX_WORKERS = max(1, mp.cpu_count() - 1)
PREFERRED_METHODS = ["LZMA2", "LZMA", "PPMd"]


def setup_logging() -> None:
    logger.remove()
    logger.add(
        LOG_FILE, level="INFO", format="{time:YYYY-MM-DD HH:mm:ss,SSS} [{level}] {process} {message}", encoding="utf-8"
    )
    logger.add(sys.stderr, level="INFO", format="{time:YYYY-MM-DD HH:mm:ss,SSS} [{level}] {process} {message}")


def choose_best_py7zr_method():
    comp = getattr(py7zr, "compressor", None)
    if comp is None:
        raise RuntimeError("py7zr.compressor module not available in this py7zr version")
    for name in PREFERRED_METHODS:
        if hasattr(comp, name):
            return getattr(comp, name)
    msg = f"No supported compression methods found. Tried: {', '.join(PREFERRED_METHODS)}"
    raise RuntimeError(msg)


BEST_METHOD = choose_best_py7zr_method()


def iter_top_level_entries(base_dir: Path):
    for p in base_dir.iterdir():
        if p.name == LOG_FILE.name:
            continue
        if SCRIPT_NAME and p.name == SCRIPT_NAME:
            continue
        if p.suffix in {".tar", ".7z", ".br", ".gz", ".xz", ".zip", ".whl"}:
            continue
        yield p


def dir_to_tar_path(src_dir: Path) -> Path:
    return src_dir.parent / f"{src_dir.name}.tar"


def file_to_7z_path(src_file: Path) -> Path:
    return src_file.parent / f"{src_file.name}.7z"


def safe_remove_path(path: Path) -> None:
    if path.is_file() or path.is_symlink():
        path.unlink(missing_ok=True)
        return
    if path.is_dir():
        for child in path.iterdir():
            safe_remove_path(child)
        path.rmdir()


def create_tar_from_dir(src_dir: Path, tar_path: Path) -> None:
    logger.info("Tar directory: {} -> {}", src_dir, tar_path)
    with tarfile.open(tar_path, "w") as tar:
        tar.add(src_dir, arcname=src_dir.name)


def compress_file_to_7z(src_file: Path, out_path: Path) -> None:
    logger.info("Compress file: {} -> {}", src_file, out_path)
    with py7zr.SevenZipFile(out_path, mode="w", filters=[{"id": BEST_METHOD, "preset": 9}]) as archive:
        archive.write(src_file, arcname=src_file.name)


@dataclass
class TaskResult:
    src: str
    dst: str
    ok: bool
    error: str | None = None


def process_directory(src_dir: Path) -> TaskResult:
    tar_path = dir_to_tar_path(src_dir)
    try:
        if tar_path.exists():
            raise FileExistsError(f"destination already exists: {tar_path}")
        create_tar_from_dir(src_dir, tar_path)
        safe_remove_path(src_dir)
        return TaskResult(str(src_dir), str(tar_path), True)
    except Exception as e:
        logger.exception("Directory failed: {}", src_dir)
        return TaskResult(str(src_dir), str(tar_path), False, str(e))


def process_file(src_file: Path) -> TaskResult:
    out_path = file_to_7z_path(src_file)
    try:
        if out_path.exists():
            raise FileExistsError(f"destination already exists: {out_path}")
        compress_file_to_7z(src_file, out_path)
        safe_remove_path(src_file)
        return TaskResult(str(src_file), str(out_path), True)
    except Exception as e:
        logger.exception("File failed: {}", src_file)
        return TaskResult(str(src_file), str(out_path), False, str(e))


def main() -> None:
    setup_logging()
    logger.info("Base dir: {}", BASE_DIR)
    logger.info("Workers: {}", MAX_WORKERS)
    logger.info("Best py7zr method: {}", BEST_METHOD)
    entries = list(iter_top_level_entries(BASE_DIR))
    dirs = [p for p in entries if p.is_dir()]
    files = [p for p in entries if p.is_file()]
    logger.info("Found {} dirs and {} files", len(dirs), len(files))
    results: list[TaskResult] = []
    if dirs:
        with mp.Pool(processes=min(MAX_WORKERS, len(dirs))) as pool:
            results.extend(pool.map(process_directory, dirs))
    if files:
        with mp.Pool(processes=min(MAX_WORKERS, len(files))) as pool:
            results.extend(pool.map(process_file, files))
    success = sum(1 for r in results if r.ok)
    fail = len(results) - success
    logger.info("Completed. success={} fail={}", success, fail)
    for r in results:
        if not r.ok:
            logger.error("FAILED: {} -> {} | {}", r.src, r.dst, r.error)


if __name__ == "__main__":
    mp.freeze_support()
    raise SystemExit(main())
