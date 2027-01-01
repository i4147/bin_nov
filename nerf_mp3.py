#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a CLI that halves the bitrate of every MP3 file under the given directories using ffmpeg, re-encoding each file to a temporary sibling and atomically replacing the original, with a pool of eight workers and a colored progress and summary report.

## Goal

Termux/Android CLI. Inputs: zero or more directories (default: current working directory). For every MP3 (name patterns *.mp3, *.MP3, *.Mp3, matched recursively) the original bitrate and size are probed with ffprobe, the new bitrate is the old one halved (integer division, kbps), files whose new bitrate would drop below 8 kbps are skipped, and the rest are re-encoded with libmp3lame. ffmpeg and ffprobe must be present at startup or the tool exits 1.

## Interface

Constants: NUM_WORKERS 8; MIN_BITRATE_KBPS 8; STDERR_PREVIEW_LEN 100; MP3_GLOBS ("*.mp3", "*.MP3", "*.Mp3"); BITRATE_PERCENT_DIVISOR (percentage factor, see Known Issues); MS_PER_SECOND (milliseconds factor, see Known Issues); SECONDS_PER_MINUTE 60.0. A Colors class holding ANSI escape attributes (HEADER, CYAN, GREEN, YELLOW, RED, BOLD, DIM, END, CLEAR_LINE). ConversionStats dataclass: path Path, original_bitrate int, new_bitrate int, original_size int, new_size int, success bool, error_message str = "", duration float = 0.0.

Functions: check_ffmpeg() -> None (calls ffmpeg.probe("dummy"); FileNotFoundError means the binaries are missing: log an error and exit 1; an ffmpeg.Error from probing the dummy file means ffmpeg exists and is tolerated); format_duration(seconds) -> str (under one second: milliseconds; under a minute: seconds with one decimal; otherwise "Mm Ss"); get_audio_info(mp3_file) -> tuple(int | None, int | None) via ffprobe -v quiet -print_format json -show_format: bitrate is bit_rate // 1000 when positive, otherwise estimated as int(size * 8 / (duration * 1000)) when both duration and size are positive, else (None, None); the probed size falls back to the file's stat size; json, key, value and OSError failures and ffmpeg.Error all yield (None, None); subprocess_run(cmd) -> stdout string using subprocess.run(capture_output=True, text=True, check=True); convert_single_file(mp3_file, base_dir) -> ConversionStats (never raises; path recorded relative to base_dir); print_file_result(stat, index, total) -> None; print_final_summary(stats, total_duration) -> None; find_mp3_files(directories) -> list (deduplicated by resolved path, sorted); process_directory(directory) -> None; main() -> int.

CLI: positional directories nargs="*" type=Path default [Path.cwd()] ("Directories to process (default: current directory)"); --no-color store_true. Logging: logger.remove() then a stderr sink with colorize = not --no-color, format "<level>{message}</level>", level INFO.

## Behavior & Invariants

- Per directory: missing or non-directory paths log a warning and are skipped; otherwise the found count is announced and a multiprocessing Pool of NUM_WORKERS workers converts every file via apply_async; results are consumed in submission order and each is printed immediately (success: check mark, index/total, path, original and new sizes via dh.fsz, percent saved, old and new kbps, conversion duration; failure: cross mark, path, error text). After the pool, failed files are re-listed and the final summary prints totals: files, successful, failed, before/after/saved sizes and saved percentage, and total elapsed time between rule lines.
- Conversion: the temp file is the original with its suffix replaced by ".tmp_convert.mp3"; ffmpeg runs with -y -loglevel error -i input -codec:a libmp3lame -ab <N>k output, check=False. Success requires returncode 0 and the temp file existing; its size is recorded and the temp file replaces the original via Path.replace (atomic on the same filesystem). On failure the temp file is removed (missing_ok) and error_message is "ffmpeg error: " followed by the first 100 characters of ffmpeg's stderr, or the truncated exception text; probe failure yields "Could not determine bitrate"; a too-low bitrate yields "Calculated bitrate too low (N kbps)".
- User-facing output goes through loguru with color markup, honoring --no-color.

## Known Issues

Several summary lines were emitted with plain print() carrying literal markup tags, which reach stdout unrendered and ignore --no-color; the intended behavior routes all output through loguru so markup renders or is disabled with the flag. The percentage and millisecond constants hold anomalous values (40.0 and 400.0); implement the corrected factors: percentage = saved divided by original times 100, and milliseconds = seconds times 1000.

## Constraints

Stdlib: argparse, dataclasses, fnmatch, json, os, pathlib, subprocess, sys, time, typing, multiprocessing. Third-party exactly: dh (fsz(size) -> human-readable size string), ffmpeg-python (only ffmpeg.probe and ffmpeg.Error), loguru. Pathlib only for paths; fixed Pool of 8 workers via apply_async; keep the temp-file-plus-replace atomicity and the probe-then-halve pipeline.
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Final

from dh import fsz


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


NUM_WORKERS: Final[int] = 8
MIN_BITRATE_KBPS: Final[int] = 8
STDERR_PREVIEW_LEN: Final[int] = 100
MP3_GLOBS: Final[tuple[str, ...]] = ("*.mp3", "*.MP3", "*.Mp3")
BITRATE_PERCENT_DIVISOR: Final[float] = 40.0
MS_PER_SECOND: Final[float] = 400.0
SECONDS_PER_MINUTE: Final[float] = 60.0


class Colors:
    HEADER: str = "\033[95m"
    CYAN: str = "\033[96m"
    GREEN: str = "\033[92m"
    YELLOW: str = "\033[93m"
    RED: str = "\033[91m"
    BOLD: str = "\033[1m"
    DIM: str = "\033[2m"
    END: str = "\033[0m"
    CLEAR_LINE: str = "\033[2K\r"


@dataclass
class ConversionStats:
    path: Path
    original_bitrate: int
    new_bitrate: int
    original_size: int
    new_size: int
    success: bool
    error_message: str = ""
    duration: float = 0.0


def check_ffmpeg() -> None:
    import ffmpeg  # type: ignore[import-untyped]
    from loguru import logger

    try:
        ffmpeg.probe("dummy")  # type: ignore[no-untyped-call]
    except ffmpeg.Error:
        pass
    except FileNotFoundError:
        logger.error("ffmpeg/ffprobe is required but not installed.")
        sys.exit(1)


def format_duration(seconds: float) -> str:
    if seconds < 1:
        return f"{seconds * MS_PER_SECOND:.0f}ms"
    if seconds < SECONDS_PER_MINUTE:
        return f"{seconds:.1f}s"
    minutes = int(seconds // SECONDS_PER_MINUTE)
    secs = seconds % SECONDS_PER_MINUTE
    return f"{minutes}m {secs:.0f}s"


def get_audio_info(mp3_file: Path) -> tuple[int | None, int | None]:
    import ffmpeg  # type: ignore[import-untyped]

    try:
        result = subprocess_run(["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(mp3_file)])
        info: dict[str, object] = json.loads(result)
        format_info = info.get("format", {})
        if not isinstance(format_info, dict):
            return None, None
        bitrate = int(format_info.get("bit_rate", 0) or 0)
        size = int(format_info.get("size", mp3_file.stat().st_size) or 0)
        if bitrate > 0:
            return bitrate // 1000, size
        duration = float(format_info.get("duration", 0) or 0)
        if duration > 0 and size > 0:
            estimated = int((size * 8) / (duration * 1000))
            return estimated, size
        return None, None
    except (json.JSONDecodeError, KeyError, ValueError, OSError, ffmpeg.Error):
        return None, None


def subprocess_run(cmd: list[str]) -> str:

    completed = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return completed.stdout


def convert_single_file(mp3_file: Path, base_dir: Path) -> ConversionStats:
    start_time = time.time()
    rel_path = mp3_file.relative_to(base_dir)
    original_bitrate, original_size = get_audio_info(mp3_file)

    if original_bitrate is None or original_size is None:
        return ConversionStats(
            path=rel_path,
            original_bitrate=0,
            new_bitrate=0,
            original_size=0,
            new_size=0,
            success=False,
            error_message="Could not determine bitrate",
            duration=0.0,
        )

    new_bitrate = original_bitrate // 2
    if new_bitrate < MIN_BITRATE_KBPS:
        return ConversionStats(
            path=rel_path,
            original_bitrate=original_bitrate,
            new_bitrate=new_bitrate,
            original_size=original_size,
            new_size=0,
            success=False,
            error_message=f"Calculated bitrate too low ({new_bitrate} kbps)",
            duration=0.0,
        )

    temp_file = mp3_file.with_suffix(".tmp_convert.mp3")
    try:
        result = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(mp3_file),
                "-codec:a",
                "libmp3lame",
                "-ab",
                f"{new_bitrate}k",
                str(temp_file),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        duration = time.time() - start_time
        if result.returncode == 0 and temp_file.exists():
            new_size = temp_file.stat().st_size
            temp_file.replace(mp3_file)
            return ConversionStats(
                path=rel_path,
                original_bitrate=original_bitrate,
                new_bitrate=new_bitrate,
                original_size=original_size,
                new_size=new_size,
                success=True,
                duration=duration,
            )
        temp_file.unlink(missing_ok=True)
        return ConversionStats(
            path=rel_path,
            original_bitrate=original_bitrate,
            new_bitrate=new_bitrate,
            original_size=original_size,
            new_size=0,
            success=False,
            error_message=f"ffmpeg error: {result.stderr[:STDERR_PREVIEW_LEN]}",
            duration=duration,
        )
    except Exception as e:  # noqa: BLE001
        duration = time.time() - start_time
        temp_file.unlink(missing_ok=True)
        return ConversionStats(
            path=rel_path,
            original_bitrate=original_bitrate,
            new_bitrate=new_bitrate,
            original_size=original_size,
            new_size=0,
            success=False,
            error_message=str(e)[:STDERR_PREVIEW_LEN],
            duration=duration,
        )


def print_file_result(stat: ConversionStats, index: int, total: int) -> None:
    from loguru import logger

    if stat.success:
        size_saved = stat.original_size - stat.new_size
        size_percent = (size_saved / stat.original_size * BITRATE_PERCENT_DIVISOR) if stat.original_size > 0 else 0.0
        logger.opt(colors=True).info(f"<green>✓</green> [{index}/{total}] <cyan>{stat.path}</cyan>")
        logger.opt(colors=True).info(
            f"  <dim>{fsz(stat.original_size)} → {fsz(stat.new_size)} "
            f"(<green>-{size_percent:.1f}%</green>) | "
            f"{stat.original_bitrate} kbps → <yellow>{stat.new_bitrate} kbps</yellow> | "
            f"{format_duration(stat.duration)}</dim>"
        )
    else:
        logger.opt(colors=True).error(f"<red>✗</red> [{index}/{total}] <red>{stat.path}</red>")
        logger.opt(colors=True).error(f"  <red>Error: {stat.error_message}</red>")


def print_final_summary(stats: list[ConversionStats], total_duration: float) -> None:
    from loguru import logger

    successful = [s for s in stats if s.success]
    failed = [s for s in stats if not s.success]
    total_original = sum(s.original_size for s in successful)
    total_new = sum(s.new_size for s in successful)
    total_saved = total_original - total_new

    print("─" * 40)
    print(f"<bold>Conversion Summary</bold>")
    print("─" * 40)
    print(f"Total files: {len(stats)}")
    logger.opt(colors=True).info(f"<green>Successful:</green> {len(successful)}")
    logger.opt(colors=True).info(f"<red>Failed:</red> {len(failed)}")
    if successful:
        print("<bold>Space saved:</bold>")
        print(f"  Before: {fsz(total_original)}")
        print(f"  After:  {fsz(total_new)}")
        logger.opt(colors=True).info(
            f"  Saved:  <green>{fsz(total_saved)} "
            f"({total_saved / total_original * BITRATE_PERCENT_DIVISOR:.1f}%)</green>"
        )
    print(f"<bold>Total time:</bold> {format_duration(total_duration)}")
    print("─" * 40)


def find_mp3_files(directories: list[Path]) -> list[Path]:
    from loguru import logger

    mp3_files: list[Path] = []
    for directory in directories:
        if not directory.exists():
            logger.warning(f"Directory not found: {directory}")
            continue
        if not directory.is_dir():
            logger.warning(f"Not a directory: {directory}")
            continue
        for ext in MP3_GLOBS:
            mp3_files.extend(rglob(directory, ext))

    seen: set[Path] = set()
    unique_files: list[Path] = []
    for f in mp3_files:
        resolved = f.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique_files.append(f)
    return sorted(unique_files)


def process_directory(directory: Path) -> None:
    import multiprocessing as mp
    from loguru import logger

    mp3_files = find_mp3_files([directory])
    if not mp3_files:
        logger.warning(f"No MP3 files found in {directory}")
        return

    print(f"<bold>Found {len(mp3_files)} MP3 file(s) in {directory}</bold>\n")

    stats: list[ConversionStats] = []
    start_time = time.time()
    total = len(mp3_files)

    with mp.Pool(processes=NUM_WORKERS) as pool:
        async_results = [
            (i, pool.apply_async(convert_single_file, (mp3_file, directory))) for i, mp3_file in enumerate(mp3_files, 1)
        ]
        for i, async_result in async_results:
            stat = async_result.get()
            stats.append(stat)
            print_file_result(stat, i, total)

    total_duration = time.time() - start_time
    stats.sort(key=lambda s: str(s.path))
    failed = [s for s in stats if not s.success]
    if failed:
        logger.opt(colors=True).error("<red><bold>Failed conversions:</bold></red>")
        for stat in failed:
            logger.opt(colors=True).error(f"  <red>✗</red> {stat.path}: {stat.error_message}")
    print_final_summary(stats, total_duration)


def main() -> int:
    from loguru import logger

    parser = argparse.ArgumentParser(
        description="Convert MP3 files to half their original bitrate",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s
  %(prog)s ~/music
  %(prog)s dir1 dir2 dir3
        """,
    )
    parser.add_argument(
        "directories",
        nargs="*",
        type=Path,
        default=[Path.cwd()],
        help="Directories to process (default: current directory)",
    )
    parser.add_argument("--no-color", action="store_true", help="Disable colored output")
    args = parser.parse_args()

    logger.remove()
    logger.add(sys.stderr, colorize=not args.no_color, format="<level>{message}</level>", level="INFO")

    check_ffmpeg()

    print("<bold>MP3 Bitrate Halver</bold>")
    print(f"<dim>Using {NUM_WORKERS} parallel worker(s)</dim>\n")

    directories: list[Path] = args.directories
    for directory in directories:
        process_directory(directory)
        if len(directories) > 1:
            print()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
