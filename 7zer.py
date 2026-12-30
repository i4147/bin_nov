#!/data/data/com.termux/files/usr/bin/env python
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
