#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement compression_benchmark, a Termux CLI that compares every installed compression codec at several levels on one file (or a folder converted to a tar), prints a size/ratio/time table, then copies the smallest successful result next to the input.

## Goal
Given a file or folder, run each available compressor (optional third-party codecs are used only when importable) over a fixed grid of levels, measure compressed size and wall-clock time per combination, print a ranked report with the best three methods, and place the winning archive in the current working directory. All work happens inside a temporary directory that is always cleaned up.

## Interface
CLI: no argparse; sys.argv is read directly. Exactly one argument is required: with any other argument count print "Usage: <script name> <file_or_folder>" and return 1. The path is expanduser+resolve'd; a missing path prints "Error: path does not exist: <path>" and returns 1. Exit codes: 0 success, 1 usage/path error, 2 when no compressor succeeded.

Type alias: `Compressor` = Callable[[Path, Path, Optional[int]], None] — every compressor takes the source path, destination path and an optional level (None meaning the codec's default) and writes the archive.

Compressor functions, all with signature `(src: Path, dst: Path, level: Optional[int]) -> None`, each raising RuntimeError "<package> not installed" when its library is missing:
- compress_gzip / compress_bz2: stdlib gzip/bz2 open with compresslevel (default 9), streamed via copyfileobj in 1 MiB reads.
- compress_lzma: lzma.open with preset (default 6), streamed the same way.
- compress_zip: zipfile.ZipFile ZIP_DEFLATED with compresslevel (default 9), arcname = file name.
- compress_brotli: brotli.Compressor(quality=q) streamed in 1 MiB chunks using process() then finish() (default quality 11).
- compress_zstd: zstandard ZstdCompressor(level=lv) with copy_stream (default 9).
- compress_lz4: lz4.frame.open with compression_level (default 9), streamed.
- compress_7z: py7zr.SevenZipFile with filters [{"id": py7zr.FILTER_LZMA2, "preset": preset}] (default preset 7), arcname = file name.
- compress_pylzma: read all bytes, pylzma.compress with filters [{"id": pylzma.FILTER_LZMA1, "preset": lv}] (default 9), write bytes.
- compress_snappy: cramjam.snappy.compress on the full bytes (level ignored), write bytes(out).
- compress_zopfli_gzip: zopfli gzip compress with numiterations (default 15; grid tests 5, 15, 30) on the full bytes.
- compress_ppmd: pyppmd.compress with max_order (default 6) and mem_size 64 MiB.
- compress_pyzstd: pyzstd.compress with level_or_option (default 9).
- compress_zip_deflate64: zipfile_deflate64.ZipFile write (level ignored).
- compress_zip_lzma / compress_zip_bzip2: pyzipper.AESZipFile with compression pyzipper.ZIP_LZMA or pyzipper.ZIP_BZIP2 (level ignored).
Helpers: make_tar(src_dir, tar_path) builds an uncompressed tar (arcname = folder name); _read_all/_write_all are plain whole-file byte readers/writers.

Imports: bz2, gzip, lzma, pathlib, shutil, sys, tempfile, time, typing (Any, Callable, Optional), dh (fsz(size) human-readable formatter), tarfile and zipfile imported lazily. Optional third-party imports, each wrapped so a missing package becomes a module-level None instead of an error: brotli, zstandard (as zstd), lz4.frame (as lz4frame), py7zr, pylzma, cramjam, zopfli.gzip (as zopfli_gzip), pyppmd, pyzstd, zipfile_deflate64, pyzipper. Gzip/bz2/xz/zip and their helpers must work with stdlib alone.

## Behavior and Invariants
- Input handling: a folder input is first tarred into the temp directory as "<folder name>.tar" and that tar becomes the benchmark source, with progress lines printed; a file input is used directly. The original size and source path print before the runs.
- Job grid: stdlib codecs always run — gzip .gz levels 1, 6, 9; bz2 .bz2 levels 1, 5, 9; xz .xz levels 0, 3, 6, 9; zip .zip levels 1, 6, 9. Each optional codec is appended only when its package imported: brotli .br levels 1, 4, 7, 9, 11; zstandard .zst levels 1, 3, 9, 15, 19, 22; lz4 .lz4 levels 0, 3, 9, 16; 7z .7z levels 1, 5, 9; pylzma .lzma levels 1, 5, 9; snappy .snappy default; zopfli.gz .gz levels 5, 15, 30; ppmd .ppmd levels 4, 6, 8, 16; pyzstd .zst levels 1, 3, 9, 15, 19, 22; zip-deflate64, zip-lzma, zip-bzip2 .zip default.
- Temp directory: tempfile.mkdtemp with prefix "compress_bench_"; its path prints as "Working dir: <dir>". Output files are named "<codec>_<level or 'default'><ext>" inside it. The temp directory is removed with rmtree(ignore_errors=True) in a finally block on every exit path.
- Per-run reporting: time with perf_counter around the compressor call; on success print a line "  <name padded to 14><level tag padded to 12> -> <fsz(size) right-aligned 12>  ratio=<size/original to 4 decimals>  time=<seconds to 2 decimals>"; ratio is 0.0 when the original is empty. Any exception prints "  <name padded><tag padded> -> FAILED (<ExceptionClass>: <message>)" and continues.
- Results: sorted by compressed size ascending. With zero successes print an empty line plus "No compressor succeeded." and return 2. Otherwise print a "BEST 3 METHODS (smallest first)" block bounded by 72-character equals rules, and for the top three print rank ("#1:" etc. with " (level=N)" tag when set), size in both fsz and raw bytes, ratio with the saved percentage (100 * (1 - ratio), two decimals), and time.
- Best-file delivery: copy the smallest result (shutil.copy2) into the current working directory keeping its filename, de-duplicating with "<stem>_1<suffix>", "<stem>_2<suffix>", ... if the name is taken; print "Best compressed file copied to: <dest>" and "Temp directory will now be removed.".
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, main-guard entry raising SystemExit(main()); third-party codecs are strictly optional with graceful None fallback.
"""

from __future__ import annotations
import bz2
import gzip
import lzma
from pathlib import Path
import shutil
import sys
import tempfile
import time
from typing import Any, Callable, Optional

from dh import fsz


try:
    import brotli
except ImportError:
    brotli: Any = None
try:
    import zstandard as zstd
except ImportError:
    zstd: Any = None
try:
    import lz4.frame as lz4frame
except ImportError:
    lz4frame: Any = None
try:
    import py7zr
except ImportError:
    py7zr: Any = None
try:
    import pylzma
except ImportError:
    pylzma: Any = None
try:
    import cramjam
except ImportError:
    cramjam: Any = None
try:
    import zopfli.gzip as zopfli_gzip
except ImportError:
    zopfli_gzip: Any = None
try:
    import pyppmd
except ImportError:
    pyppmd: Any = None
try:
    import pyzstd
except ImportError:
    pyzstd: Any = None
try:
    import zipfile_deflate64
except ImportError:
    zipfile_deflate64: Any = None
try:
    import pyzipper
except ImportError:
    pyzipper: Any = None
Compressor = Callable[[Path, Path, Optional[int]], None]


def make_tar(src_dir: Path, tar_path: Path) -> None:

    import tarfile

    with tarfile.open(tar_path, "w") as tar:
        tar.add(src_dir, arcname=src_dir.name)


def _read_all(src: Path) -> bytes:
    with open(src, "rb") as f:
        return f.read()


def _write_all(dst: Path, data: bytes) -> None:
    with open(dst, "wb") as f:
        f.write(data)


def compress_gzip(src: Path, dst: Path, level: Optional[int]) -> None:

    lv = 9 if level is None else level
    with open(src, "rb") as fin, gzip.open(dst, "wb", compresslevel=lv) as fout:
        shutil.copyfileobj(fin, fout, 1024 * 1024)


def compress_bz2(src: Path, dst: Path, level: Optional[int]) -> None:

    lv = 9 if level is None else level
    with open(src, "rb") as fin, bz2.open(dst, "wb", compresslevel=lv) as fout:
        shutil.copyfileobj(fin, fout, 1024 * 1024)


def compress_lzma(src: Path, dst: Path, level: Optional[int]) -> None:

    preset = 6 if level is None else level
    with open(src, "rb") as fin, lzma.open(dst, "wb", preset=preset) as fout:
        shutil.copyfileobj(fin, fout, 1024 * 1024)


def compress_zip(src: Path, dst: Path, level: Optional[int]) -> None:

    import zipfile

    lv = 9 if level is None else level
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=lv) as zf:
        zf.write(src, arcname=src.name)


def compress_brotli(src: Path, dst: Path, level: Optional[int]) -> None:
    if brotli is None:
        msg = "brotli not installed"
        raise RuntimeError(msg)
    q = 11 if level is None else level
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        comp = brotli.Compressor(quality=q)
        while True:
            chunk = fin.read(1024 * 1024)
            if not chunk:
                break
            fout.write(comp.process(chunk))
        fout.write(comp.finish())


def compress_zstd(src: Path, dst: Path, level: Optional[int]) -> None:
    if zstd is None:
        msg = "zstandard not installed"
        raise RuntimeError(msg)
    lv = 9 if level is None else level
    cctx = zstd.ZstdCompressor(level=lv)
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        cctx.copy_stream(fin, fout)


def compress_lz4(src: Path, dst: Path, level: Optional[int]) -> None:

    if lz4frame is None:
        msg = "lz4 not installed"
        raise RuntimeError(msg)
    lv = 9 if level is None else level
    with open(src, "rb") as fin, lz4frame.open(dst, "wb", compression_level=lv) as fout:
        shutil.copyfileobj(fin, fout, 1024 * 1024)


def compress_7z(src: Path, dst: Path, level: Optional[int]) -> None:
    if py7zr is None:
        msg = "py7zr not installed"
        raise RuntimeError(msg)
    preset = 7 if level is None else level
    filters = [{"id": py7zr.FILTER_LZMA2, "preset": preset}]
    with py7zr.SevenZipFile(dst, "w", filters=filters) as zf:
        zf.write(src, arcname=src.name)


def compress_pylzma(src: Path, dst: Path, level: Optional[int]) -> None:
    if pylzma is None:
        msg = "pylzma not installed"
        raise RuntimeError(msg)
    lv = 9 if level is None else level
    data = _read_all(src)
    out = pylzma.compress(data, filters=[{"id": pylzma.FILTER_LZMA1, "preset": lv}])
    _write_all(dst, out)


def compress_snappy(src: Path, dst: Path, _level: Optional[int]) -> None:
    if cramjam is None:
        msg = "cramjam not installed"
        raise RuntimeError(msg)
    data = _read_all(src)
    out = cramjam.snappy.compress(data)
    _write_all(dst, bytes(out))


def compress_zopfli_gzip(src: Path, dst: Path, level: Optional[int]) -> None:
    if zopfli_gzip is None:
        msg = "zopfli not installed"
        raise RuntimeError(msg)
    iters = 15 if level is None else level
    data = _read_all(src)
    out = zopfli_gzip.compress(data, numiterations=iters)
    _write_all(dst, out)


def compress_ppmd(src: Path, dst: Path, level: Optional[int]) -> None:
    if pyppmd is None:
        msg = "pyppmd not installed"
        raise RuntimeError(msg)
    order = 6 if level is None else level
    data = _read_all(src)
    out = pyppmd.compress(data, max_order=order, mem_size=64 * 1024 * 1024)
    _write_all(dst, out)


def compress_pyzstd(src: Path, dst: Path, level: Optional[int]) -> None:
    if pyzstd is None:
        msg = "pyzstd not installed"
        raise RuntimeError(msg)
    lv = 9 if level is None else level
    data = _read_all(src)
    out = pyzstd.compress(data, level_or_option=lv)
    _write_all(dst, out)


def compress_zip_deflate64(src: Path, dst: Path, _level: Optional[int]) -> None:
    if zipfile_deflate64 is None:
        msg = "zipfile-deflate64 not installed"
        raise RuntimeError(msg)
    with zipfile_deflate64.ZipFile(dst, "w") as zf:
        zf.write(src, arcname=src.name)


def compress_zip_lzma(src: Path, dst: Path, _level: Optional[int]) -> None:
    if pyzipper is None:
        msg = "pyzipper not installed"
        raise RuntimeError(msg)
    with pyzipper.AESZipFile(dst, "w", compression=pyzipper.ZIP_LZMA) as zf:
        zf.write(src, arcname=src.name)


def compress_zip_bzip2(src: Path, dst: Path, _level: Optional[int]) -> None:
    if pyzipper is None:
        msg = "pyzipper not installed"
        raise RuntimeError(msg)
    with pyzipper.AESZipFile(dst, "w", compression=pyzipper.ZIP_BZIP2) as zf:
        zf.write(src, arcname=src.name)


def main() -> int:

    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <file_or_folder>")
        return 1
    input_path = Path(sys.argv[1]).expanduser().resolve()
    if not input_path.exists():
        print(f"Error: path does not exist: {input_path}")
        return 1
    tmpdir = Path(tempfile.mkdtemp(prefix="compress_bench_"))
    print(f"Working dir: {tmpdir}\n")
    try:
        if input_path.is_dir():
            print(f"Input is a folder -> creating tar of {input_path.name} ...")
            src_file = tmpdir / f"{input_path.name}.tar"
            make_tar(input_path, src_file)
            print(f"Tar created: {src_file} ({fsz(src_file.stat().st_size)})\n")
        else:
            src_file = input_path
        original_size = src_file.stat().st_size
        print(f"Source file  : {src_file}")
        print(f"Original size: {fsz(original_size)} ({original_size} bytes)\n")
        print("Testing compressors...")
        print("-" * 72)
        jobs: list[tuple[str, str, Compressor, list[Optional[int]]]] = [
            ("gzip", ".gz", compress_gzip, [1, 6, 9]),
            ("bz2", ".bz2", compress_bz2, [1, 5, 9]),
            ("xz", ".xz", compress_lzma, [0, 3, 6, 9]),
            ("zip", ".zip", compress_zip, [1, 6, 9]),
        ]
        if brotli is not None:
            jobs.append(("brotli", ".br", compress_brotli, [1, 4, 7, 9, 11]))
        if zstd is not None:
            jobs.append(("zstandard", ".zst", compress_zstd, [1, 3, 9, 15, 19, 22]))
        if lz4frame is not None:
            jobs.append(("lz4", ".lz4", compress_lz4, [0, 3, 9, 16]))
        if py7zr is not None:
            jobs.append(("7z", ".7z", compress_7z, [1, 5, 9]))
        if pylzma is not None:
            jobs.append(("pylzma", ".lzma", compress_pylzma, [1, 5, 9]))
        if cramjam is not None:
            jobs.append(("snappy", ".snappy", compress_snappy, [None]))
        if zopfli_gzip is not None:
            jobs.append(("zopfli.gz", ".gz", compress_zopfli_gzip, [5, 15, 30]))
        if pyppmd is not None:
            jobs.append(("ppmd", ".ppmd", compress_ppmd, [4, 6, 8, 16]))
        if pyzstd is not None:
            jobs.append(("pyzstd", ".zst", compress_pyzstd, [1, 3, 9, 15, 19, 22]))
        if zipfile_deflate64 is not None:
            jobs.append(("zip-deflate64", ".zip", compress_zip_deflate64, [None]))
        if pyzipper is not None:
            jobs.append(("zip-lzma", ".zip", compress_zip_lzma, [None]))
            jobs.append(("zip-bzip2", ".zip", compress_zip_bzip2, [None]))
        results: list[tuple[str, Optional[int], int, float, float, Path]] = []
        for name, ext, func, levels in jobs:
            for level in levels:
                tag = "" if level is None else f" level={level}"
                dst = tmpdir / f"{name}_{level if level is not None else 'default'}{ext}"
                try:
                    t0 = time.perf_counter()
                    func(src_file, dst, level)
                    dt = time.perf_counter() - t0
                    size = dst.stat().st_size
                    ratio = size / original_size if original_size else 0.0
                    results.append((name, level, size, ratio, dt, dst))
                    print(f"  {name:<14}{tag:<12} -> {fsz(size):>12}  ratio={ratio:.4f}  time={dt:.2f}s")
                except Exception as e:
                    print(f"  {name:<14}{tag:<12} -> FAILED ({e.__class__.__name__}: {e})")
        if not results:
            print("\nNo compressor succeeded.")
            return 2
        results.sort(key=lambda r: r[2])
        print("\n" + "=" * 72)
        print("BEST 3 METHODS (smallest first)")
        print("=" * 72)
        for rank, (name, level, size, ratio, dt, _) in enumerate(results[:3], 1):
            tag = "" if level is None else f" (level={level})"
            saved = 100 * (1 - ratio)
            print(f"  #{rank}: {name}{tag}")
            print(f"       size  : {fsz(size)} ({size} bytes)")
            print(f"       ratio : {ratio:.4f}  (saved {saved:.2f}%)")
            print(f"       time  : {dt:.2f}s")
        best = results[0]
        best_path = best[5]
        dest = Path.cwd() / best_path.name
        i = 1
        while dest.exists():
            dest = Path.cwd() / f"{best_path.stem}_{i}{best_path.suffix}"
            i += 1
        shutil.copy2(best_path, dest)
        print(f"\nBest compressed file copied to: {dest}")
        print("Temp directory will now be removed.")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
