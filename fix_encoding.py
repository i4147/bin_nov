#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an encoding-normalization tool that detects text file encodings, converts whole trees to UTF-8 with LF line endings, and reports every action in a rich table.

## Goal
fix_encoding [root] walks a tree on Termux/Android, detects text file encodings, rewrites non-UTF-8 or CRLF files in place as UTF-8 with LF endings; options cover dry-run, backup, mtime preservation, include/exclude globs, a size cap, parallel workers.

## Interface
prog "fix_encoding". Positional root nargs "?" type Path default Path(). Flags: -n/--dry-run, -b/--backup, -N/--no-dos2unix, -s/--strip-bom, -p/--preserve-mtime, -q/--quiet, all store_true; -a/--assume-encoding type codec_name metavar ENC; -c/--candidates type codec_list default () metavar ENC,ENC; -x/--exclude-dir, -i/--include, -e/--exclude: action append, default None, metavar NAME/GLOB/GLOB; -m/--max-size float default 64.0 metavar MB; -l/--log-file type Path default None.
Argument types: codec_name canonicalizes via codecs.lookup (unknown: argparse.ArgumentTypeError "unknown encoding: {value}"); codec_list comma-splits, strips, canonicalizes.
Dataclasses: Options frozen slots (dos2unix, strip_bom, backup, dry_run, preserve_mtime: bool; assume_encoding: str | None; candidates: tuple[str, ...]); Result frozen slots (path: Path, encoding: str, action: Action, error: str | None = None). Action is a str Enum with values converted, dos2unix, unchanged, dry-run, error; ACTION_STYLES maps them to rich styles yellow, cyan, dim, magenta, bold red. UTF8_NAMES = frozenset({"utf-8", "utf-8-sig"}).
Functions: walk(root: Path, skip_dirs: frozenset[str]) -> Iterator[Path]; is_selected(name: str, include: Sequence[str], exclude: Sequence[str]) -> bool; iter_text_files(root, skip_dirs, include, exclude, max_size: int) -> Iterator[Path]; detect_encoding(data: bytes, assume: str | None, candidates: Sequence[str] = ()) -> str; convert(data: bytes, encoding: str, opts: Options) -> bytes; process_file(path: Path, opts: Options) -> Result; compute_chunksize(total: int, jobs: int) -> int; run(files: Sequence[Path], opts: Options, jobs: int) -> Iterator[Result]; make_row(counter, path, encoding, action, counter_width, encoding_width, action_width) -> Table; configure_logging(log_file: Path | None) -> None; parse_args(argv: Sequence[str] | None) -> argparse.Namespace; main(argv=None) -> int.
dh imports: MAX_WORKERS (worker count, no CLI flag), SKIP_DIRS, atomic_write(path, payload, backup=..., preserve_times=...).

## Behavior and Invariants
walk yields sorted recursive entries, skipping symlinks and skip-set directories, logging stat/list failures instead of raising. Selection: the name must match an include glob when any exist, and no exclude glob (fnmatch); "*.bak" is always excluded beyond user -e globs; -x names extend the skip set. Empty files, files over the byte cap (MB to bytes; zero or less means unlimited) and anything binaryornot calls binary are skipped; inspection failures logged and skipped.
detect_encoding: an assumed encoding wins outright (utf-8 family validates by decoding first); UTF-8 BOM gives utf-8-sig, UTF-32 BOMs utf-32, UTF-16 BOMs utf-16; valid UTF-8 gives utf-8; else charset_normalizer from_bytes with cp_isolation = candidates (None when empty); no best match raises ValueError "encoding could not be detected"; canonicalized via codecs.lookup(...).name.
convert: utf-8 family passes bytes through except optional BOM stripping (utf-8-sig with -s) and byte-level CRLF to LF when dos2unix; other codecs decode, optionally replace CRLF with LF in text, and re-encode UTF-8.
process_file reads all bytes; identical payload means UNCHANGED; else CONVERTED when the encoding left the utf-8 family or a BOM was stripped, DOS2UNIX for line-endings-only changes; dry-run reports DRY_RUN without writing; writes via atomic_write honoring backup and preserve_mtime; any exception becomes Result(action=ERROR, error="{ExceptionType}: {message}") with the encoding so far or "-".
Parallelism: when min(jobs, len(files)) exceeds 1, ProcessPoolExecutor with that many workers over a process_file partial, chunksize = max(1, min(64, ceil(total / (jobs times 4)))); else serial map, results in input order.
Reporting: loguru only, stderr at ERROR level (format: level colon message), optional log file with 5 MB rotation, UTF-8. Rich grid rows: counter "[i/total]" (width from total), path relative to root in a ratio column with ellipsis overflow, encoding green, action styled by ACTION_STYLES; encoding column width max(10, min(20, console width / 6)), action width 10. -q hides only UNCHANGED rows. Summary bold line "{total} files | {action counts joined by ' | '} | {seconds:.2f}s". Exits: 0 clean, 1 on any ERROR result, 2 when root is not a directory or MAX_WORKERS below 1, 130 on Ctrl-C after printing "interrupted". No files found prints "no text files found", exit 0.

## Constraints
Stdlib: argparse, codecs, collections, collections.abc, dataclasses, enum, fnmatch, functools, math, os, pathlib, sys, time, typing, concurrent.futures. Third-party contracts: binaryornot.check.is_binary(str(path)) -> bool; charset_normalizer.from_bytes(data, cp_isolation=list) -> object with .best() or None; loguru logger.error with brace placeholders; rich Table.grid with padding (0, 2) and Text cells; dh MAX_WORKERS, SKIP_DIRS, atomic_write. Shebang and annotations future import required.
"""

from __future__ import annotations
import argparse
import codecs
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from enum import Enum
import fnmatch
from functools import partial
import math
import os
from pathlib import Path
import sys
import time
from typing import TYPE_CHECKING

from dh import MAX_WORKERS, SKIP_DIRS, atomic_write
from rich.table import Table


UTF8_NAMES: frozenset[str] = frozenset({"utf-8", "utf-8-sig"})


class Action(str, Enum):
    CONVERTED = "converted"
    DOS2UNIX = "dos2unix"
    UNCHANGED = "unchanged"
    DRY_RUN = "dry-run"
    ERROR = "error"


ACTION_STYLES: dict[Action, str] = {
    Action.CONVERTED: "yellow",
    Action.DOS2UNIX: "cyan",
    Action.UNCHANGED: "dim",
    Action.DRY_RUN: "magenta",
    Action.ERROR: "bold red",
}


@dataclass(frozen=True, slots=True)
class Options:
    dos2unix: bool
    strip_bom: bool
    backup: bool
    dry_run: bool
    preserve_mtime: bool
    assume_encoding: str | None
    candidates: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Result:
    path: Path
    encoding: str
    action: Action
    error: str | None = None


def walk(root: Path, skip_dirs: frozenset[str]) -> Iterator[Path]:

    from loguru import logger

    try:
        entries = sorted(root.iterdir())
    except OSError as exc:
        logger.error("{}: cannot list directory: {}", root, exc)
        return
    for entry in entries:
        try:
            if entry.is_symlink():
                continue
            is_dir = entry.is_dir()
            is_file = entry.is_file()
        except OSError as exc:
            logger.error("{}: cannot stat: {}", entry, exc)
            continue
        if is_dir:
            if entry.name not in skip_dirs:
                yield from walk(entry, skip_dirs)
        elif is_file:
            yield entry


def is_selected(name: str, include: Sequence[str], exclude: Sequence[str]) -> bool:

    if include and not any(fnmatch.fnmatch(name, pattern) for pattern in include):
        return False
    return not any(fnmatch.fnmatch(name, pattern) for pattern in exclude)


def iter_text_files(
    root: Path, skip_dirs: frozenset[str], include: Sequence[str], exclude: Sequence[str], max_size: int
) -> Iterator[Path]:

    from binaryornot.check import is_binary
    from loguru import logger

    for path in walk(root, skip_dirs):
        if not is_selected(path.name, include, exclude):
            continue
        try:
            size = path.stat().st_size
            if size == 0 or (max_size > 0 and size > max_size):
                continue
            if is_binary(str(path)):
                continue
        except Exception as exc:
            logger.error("{}: cannot inspect: {}", path, exc)
            continue
        yield path


def detect_encoding(data: bytes, assume: str | None, candidates: Sequence[str] = ()) -> str:

    from charset_normalizer import from_bytes

    if assume is not None:
        if assume in UTF8_NAMES:
            data.decode(assume)
        return assume
    if data.startswith(codecs.BOM_UTF8):
        return "utf-8-sig"
    if data.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return "utf-32"
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return "utf-16"
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    else:
        return "utf-8"
    match = from_bytes(data, cp_isolation=list(candidates) or None).best()
    if match is None:
        msg = "encoding could not be detected"
        raise ValueError(msg)
    return codecs.lookup(match.encoding).name


def convert(data: bytes, encoding: str, opts: Options) -> bytes:

    if encoding in UTF8_NAMES:
        payload = data
        if encoding == "utf-8-sig" and opts.strip_bom:
            payload = payload[len(codecs.BOM_UTF8) :]
        if opts.dos2unix:
            payload = payload.replace(b"\r\n", b"\n")
        return payload
    text = data.decode(encoding)
    if opts.dos2unix:
        text = text.replace("\r\n", "\n")
    return text.encode("utf-8")


def process_file(path: Path, opts: Options) -> Result:

    encoding = "-"
    try:
        with path.open("rb") as handle:
            data = handle.read()
        encoding = detect_encoding(data, opts.assume_encoding, opts.candidates)
        payload = convert(data, encoding, opts)
        if payload == data:
            return Result(path, encoding, Action.UNCHANGED)
        encoding_changed = encoding not in UTF8_NAMES or (encoding == "utf-8-sig" and opts.strip_bom)
        action = Action.CONVERTED if encoding_changed else Action.DOS2UNIX
        if opts.dry_run:
            return Result(path, encoding, Action.DRY_RUN)
        atomic_write(path, payload, backup=opts.backup, preserve_times=opts.preserve_mtime)
        return Result(path, encoding, action)
    except Exception as exc:
        return Result(path, encoding, Action.ERROR, f"{type(exc).__name__}: {exc}")


def compute_chunksize(total: int, jobs: int) -> int:

    return max(1, min(64, math.ceil(total / (jobs * 4))))


def run(files: Sequence[Path], opts: Options, jobs: int) -> Iterator[Result]:

    from concurrent.futures import ProcessPoolExecutor

    worker = partial(process_file, opts=opts)
    workers = min(jobs, len(files))
    if workers <= 1:
        yield from map(worker, files)
        return
    with ProcessPoolExecutor(max_workers=workers) as pool:
        yield from pool.map(worker, files, chunksize=compute_chunksize(len(files), workers))


def make_row(
    counter: str, path: str, encoding: str, action: Action, counter_width: int, encoding_width: int, action_width: int
) -> Table:

    from rich.text import Text

    grid = Table.grid(expand=True, padding=(0, 2))
    grid.add_column(width=counter_width, no_wrap=True)
    grid.add_column(ratio=1, min_width=10, no_wrap=True, overflow="ellipsis")
    grid.add_column(width=encoding_width, no_wrap=True, overflow="ellipsis")
    grid.add_column(width=action_width, no_wrap=True)
    grid.add_row(
        Text(counter), Text(path), Text(encoding, style="green"), Text(action.value, style=ACTION_STYLES[action])
    )
    return grid


def configure_logging(log_file: Path | None) -> None:

    from loguru import logger

    logger.remove()
    logger.add(sys.stderr, level="ERROR", format="<red>{level}</red>: {message}")
    if log_file is not None:
        logger.add(log_file, level="ERROR", rotation="5 MB", encoding="utf-8")


def codec_name(value: str) -> str:

    try:
        return codecs.lookup(value).name
    except LookupError as exc:
        msg = f"unknown encoding: {value}"
        raise argparse.ArgumentTypeError(msg) from exc


def codec_list(value: str) -> tuple[str, ...]:
    return tuple(codec_name(item.strip()) for item in value.split(",") if item.strip())


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:

    parser = argparse.ArgumentParser(
        prog="fix_encoding",
        description="Report text file encodings, convert to UTF-8 and normalize CRLF to LF in place.",
    )
    parser.add_argument("root", nargs="?", type=Path, default=Path())
    parser.add_argument("-n", "--dry-run", action="store_true")
    parser.add_argument("-b", "--backup", action="store_true")
    parser.add_argument("-N", "--no-dos2unix", action="store_true")
    parser.add_argument("-s", "--strip-bom", action="store_true")
    parser.add_argument("-a", "--assume-encoding", type=codec_name, metavar="ENC")
    parser.add_argument("-c", "--candidates", type=codec_list, default=(), metavar="ENC,ENC")
    parser.add_argument("-x", "--exclude-dir", action="append", default=None, metavar="NAME")
    parser.add_argument("-i", "--include", action="append", default=None, metavar="GLOB")
    parser.add_argument("-e", "--exclude", action="append", default=None, metavar="GLOB")
    parser.add_argument("-m", "--max-size", type=float, default=64.0, metavar="MB")
    parser.add_argument("-p", "--preserve-mtime", action="store_true")
    parser.add_argument("-q", "--quiet", action="store_true")
    parser.add_argument("-l", "--log-file", type=Path, default=None)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:

    from loguru import logger
    from rich.console import Console
    from rich.text import Text

    args = parse_args(argv)
    configure_logging(args.log_file)
    console = Console()
    root: Path = args.root.resolve()
    if not root.is_dir():
        logger.error("{}: not a directory", root)
        return 2
    if MAX_WORKERS < 1:
        logger.error("--jobs must be >= 1")
        return 2
    opts = Options(
        dos2unix=not args.no_dos2unix,
        strip_bom=args.strip_bom,
        backup=args.backup,
        dry_run=args.dry_run,
        preserve_mtime=args.preserve_mtime,
        assume_encoding=args.assume_encoding,
        candidates=args.candidates,
    )
    skip_dirs = SKIP_DIRS | frozenset(args.exclude_dir or [])
    exclude: list[str] = [*(args.exclude or []), "*.bak"]
    max_size = int(args.max_size * 1024 * 1024)
    start = time.perf_counter()
    files = list(iter_text_files(root, skip_dirs, args.include or [], exclude, max_size))
    total = len(files)
    if total == 0:
        console.print("no text files found")
        return 0
    counter_width = len(f"[{total}/{total}]")
    action_width = 10
    encoding_width = max(10, min(20, console.width // 6))
    counts: Counter[Action] = Counter()
    try:
        for index, result in enumerate(run(files, opts, MAX_WORKERS), 1):
            counts[result.action] += 1
            if result.error is not None:
                logger.error("{}: {}", result.path, result.error)
            if args.quiet and result.action is Action.UNCHANGED:
                continue
            console.print(
                make_row(
                    f"[{index}/{total}]",
                    str(result.path.relative_to(root)),
                    result.encoding,
                    result.action,
                    counter_width,
                    encoding_width,
                    action_width,
                )
            )
    except KeyboardInterrupt:
        console.print("[bold red]interrupted[/bold red]")
        return 130
    elapsed = time.perf_counter() - start
    parts = [f"{action.value} {counts[action]}" for action in Action if counts[action]]
    console.print(Text(f"{total} files | {' | '.join(parts)} | {elapsed:.2f}s", style="bold"))
    return 1 if counts[Action.ERROR] else 0


if __name__ == "__main__":
    raise SystemExit(main())
