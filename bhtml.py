#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a parallel HTML beautifier that rewrites files through html-beautify with atomic replacement.

## Goal
Find .html, .htm and .xhtml files (plus caller-supplied suffixes) under the given paths or the current directory, run each through the html-beautify executable (js-beautify), and rewrite the file in place from a temporary file. ProcessPoolExecutor parallelism, loguru logging, and informative exit codes.

## Interface
Constants: BEAUTIFIER: tuple[str, ...] = ("html-beautify", "--quiet"); DEFAULT_SUFFIXES: tuple[str, ...] = (".html", ".htm", ".xhtml"); SKIP_DIR_NAMES: frozenset[str] = frozenset({".git"}); DEFAULT_JOBS: int = 8; TMP_SUFFIX: str = ".beautify.tmp".

- _is_html(path: Path, suffixes: frozenset[str]) -> bool: lowercased suffix membership.
- iter_html_files(root: Path, suffixes: frozenset[str]) -> Iterator[Path]: a symlink root logs debug and yields nothing; a file root yields it when matching; anything else logs a warning; directories are walked with an explicit os.scandir stack (symlinks skipped, SKIP_DIR_NAMES pruned, scandir and stat errors logged then skipped) yielding matching files.
- collect_targets(raw_paths: Iterable[str], suffixes: frozenset[str]) -> list[Path]: expanduser each raw path, gather matching files, deduplicate by resolved path (falling back to the unresolved path when resolution fails), first-occurrence order.
- beautify(path: Path) -> Path: run BEAUTIFIER with stdin from the original file and stdout redirected to {name}{TMP_SUFFIX}; a nonzero exit raises RuntimeError "{tool} exited with {rc}: {stderr decoded with replacement, stripped}"; success does os.replace of the temp file onto the original; any exception removes the temp file (missing_ok, suppressing OSError) and re-raises.
- build_parser() -> argparse.ArgumentParser: prog "beautify-html", description "Parallel HTML beautifier via html-beautify (js-beautify)."; positional paths nargs="*" default ["."], help "Files or directories to process (default: current directory)."; -j/--jobs int default DEFAULT_JOBS, help "Worker processes (default: 8)."; --ext action append, metavar SUFFIX, default None, help "Extra file suffix to include (repeatable), e.g. --ext .vue"; -q/--quiet store_true, help "Only log warnings and errors."
- main() -> int.

## Behavior & Invariants
- Logging: remove all loguru handlers and add stderr at level WARNING when quiet else INFO, with a format rendering the level name left-padded to 8 followed by the message.
- html-beautify missing from PATH: logger.critical "'{}' not found. Install it with: npm install -g js-beautify" and exit 127. Jobs below 1: logger.critical "--jobs must be >= 1 (got {n})" and exit 2.
- Suffix set: --ext values normalized to lowercase with a leading dot when missing; otherwise DEFAULT_SUFFIXES.
- No targets: logger.warning "No HTML files found for: {paths joined}" and exit 0. Otherwise log info "Beautifying {n} file(s) with {w} workers"; per file success logs "beautified: {path}", failure logs "failed: {path} -> {exc}" and collects it. Any failures: logger.critical "{n} file(s) failed to beautify" and exit 1, else exit 0.

## Constraints
; from __future__ import annotations. Stdlib: argparse, os, pathlib, shutil, subprocess, sys, typing, with concurrent.futures and loguru imported lazily in main. Third-party: loguru. External executable: html-beautify from the npm js-beautify package, invoked with the --quiet flag and file content piped via stdin/stdout redirection.
"""

from __future__ import annotations
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Iterable, Iterator


BEAUTIFIER: tuple[str, ...] = ("html-beautify", "--quiet")
DEFAULT_SUFFIXES: tuple[str, ...] = (".html", ".htm", ".xhtml")
SKIP_DIR_NAMES: frozenset[str] = frozenset({".git"})
DEFAULT_JOBS: int = 8
TMP_SUFFIX: str = ".beautify.tmp"


def _is_html(path: Path, suffixes: frozenset[str]) -> bool:
    return path.suffix.lower() in suffixes


def iter_html_files(root: Path, suffixes: frozenset[str]) -> Iterator[Path]:
    from loguru import logger

    if root.is_symlink():
        logger.debug("skip symlink: {}", root)
        return
    if root.is_file():
        if _is_html(root, suffixes):
            yield root
        return
    if not root.is_dir():
        logger.warning("not a file or directory: {}", root)
        return

    stack: list[Path] = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                entries = list(it)
        except OSError as exc:
            logger.error("cannot scan {}: {}", current, exc)
            continue
        for entry in entries:
            if entry.is_symlink():
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    if entry.name in SKIP_DIR_NAMES:
                        continue
                    stack.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    candidate = Path(entry.path)
                    if _is_html(candidate, suffixes):
                        yield candidate
            except OSError as exc:
                logger.error("stat failed for {}: {}", entry.path, exc)


def collect_targets(raw_paths: Iterable[str], suffixes: frozenset[str]) -> list[Path]:
    seen: set[Path] = set()
    targets: list[Path] = []
    for raw in raw_paths:
        for path in iter_html_files(Path(raw).expanduser(), suffixes):
            try:
                key = path.resolve(strict=False)
            except OSError:
                key = path
            if key in seen:
                continue
            seen.add(key)
            targets.append(path)
    return targets


def beautify(path: Path) -> Path:
    tmp = path.with_name(path.name + TMP_SUFFIX)
    try:
        with path.open("rb") as fin, tmp.open("wb") as fout:
            proc = subprocess.run(BEAUTIFIER, stdin=fin, stdout=fout, stderr=subprocess.PIPE, check=False)
        if proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", "replace").strip()
            raise RuntimeError(f"{BEAUTIFIER[0]} exited with {proc.returncode}: {stderr}")
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="beautify-html", description="Parallel HTML beautifier via html-beautify (js-beautify)."
    )
    parser.add_argument(
        "paths", nargs="*", default=["."], help="Files or directories to process (default: current directory)."
    )
    parser.add_argument(
        "-j", "--jobs", type=int, default=DEFAULT_JOBS, help=f"Worker processes (default: {DEFAULT_JOBS})."
    )
    parser.add_argument(
        "--ext",
        action="append",
        default=None,
        metavar="SUFFIX",
        help="Extra file suffix to include (repeatable), e.g. --ext .vue",
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="Only log warnings and errors.")
    return parser


def main() -> int:
    from concurrent.futures import ProcessPoolExecutor, as_completed
    from loguru import logger

    args = build_parser().parse_args()

    logger.remove()
    logger.add(
        sys.stderr,
        level="WARNING" if args.quiet else "INFO",
        format="<level>{level: <8}</level> | <level>{message}</level>",
    )

    if shutil.which(BEAUTIFIER[0]) is None:
        logger.critical("'{}' not found. Install it with: npm install -g js-beautify", BEAUTIFIER[0])
        return 127

    if args.jobs < 1:
        logger.critical("--jobs must be >= 1 (got {})", args.jobs)
        return 2

    suffixes: frozenset[str] = (
        frozenset(s.lower() if s.startswith(".") else f".{s.lower()}" for s in (args.ext or DEFAULT_SUFFIXES))
        if args.ext
        else frozenset(DEFAULT_SUFFIXES)
    )

    targets = collect_targets(args.paths or ["."], suffixes)
    if not targets:
        logger.warning("No HTML files found for: {}", ", ".join(args.paths or ["."]))
        return 0

    logger.info("Beautifying {} file(s) with {} workers", len(targets), args.jobs)

    failures: list[tuple[Path, BaseException]] = []
    with ProcessPoolExecutor(max_workers=args.jobs) as executor:
        futures = {executor.submit(beautify, p): p for p in targets}
        for future in as_completed(futures):
            path = futures[future]
            try:
                future.result()
                logger.success("beautified: {}", path)
            except BaseException as exc:
                failures.append((path, exc))
                logger.error("failed: {} -> {}", path, exc)

    if failures:
        logger.critical("{} file(s) failed to beautify", len(failures))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
