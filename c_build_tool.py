#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a parallel C/C++/Cython build tool with a build subcommand (clang or clang++ per extension, optional strip and extra flags) and a cythonize subcommand for .pyx files, both with a 60-second per-job timeout.

## Goal
Sources are collected from positional paths (default: current directory) recursively. build compiles each .c/.cpp/.cc/.cxx file to a same-named extensionless binary beside it; cythonize runs the cythonize command on each .pyx inside its parent directory. Result lines "OK  {msg}" and "FAIL {msg}" stream as jobs complete, followed by "Summary: {ok} ok, {failed} failed". Exit 1 when any job failed, else 0; with no sources print "No .c/.cpp files found." (or "No .pyx files found.") and exit 0.

## Interface
- Constants: TIMEOUT_SECONDS = 60; COMPILERS maps .c to clang and .cpp, .cc, .cxx to clang++.
- @dataclass(slots=True) JobResult: source: Path; ok: bool; message: str.
- _RGLIB_SKIP_DIRS standard skip set; rglob(root, pattern="*", skip_dirs=None) scandir-based recursive matcher (no symlink following, prune skip_dirs, swallow OSError, delegate slashed patterns to Path.rglob).
- dh.MAX_WORKERS supplies the worker count; dh.SKIP_DIRS prunes directory names.
- collect_sources(inputs: Sequence[Path], suffixes: frozenset[str]) -> list[Path]: inputs or [cwd]; a file is kept when its lowercased suffix is in suffixes; a directory is scanned via rglob("*") keeping matching files whose path contains no SKIP_DIRS member; sorted and deduplicated.
- compile_one(job: tuple[Path, str, tuple[str, ...], bool]) -> JobResult: compiler chosen by suffix; output is the source without its suffix; run [compiler, source, -o, output, *flags] captured with the 60 s timeout; TimeoutExpired -> "timeout: {name}"; FileNotFoundError -> "compiler not found: {compiler}"; non-zero exit -> "failed: {name}" plus captured stderr; the strip flag runs strip on the output with its result ignored; success "compiled: {src} -> {out}".
- cythonize_one(source: Path) -> JobResult: run ["cythonize", source.name] in the source's parent directory; FileNotFoundError -> "cythonize not found (pip install Cython)"; timeout and failure messages as above; success "cythonized: {name}".
- run_parallel(jobs, worker: str, workers: int) -> int: ProcessPoolExecutor with max(1, workers); worker "compile" submits compile_one on tuple jobs, anything else cythonize_one on Path jobs; as_completed prints "OK  " or "FAIL " plus the message; returns the failure count.
- cmd_build(args) -> int; cmd_cythonize(args) -> int; build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int dispatching to args.handler.

Parser: description "Parallel C/C++/Cython builder (clang by default)."; required subparsers dest "command"; build and cythonize each take positional paths (nargs "*", type Path); build adds -s/--strip store_true and -c/--cflags default "".

## Behavior & Invariants
- cflags are split with shlex before use; the second slot of a compile job tuple is an unused placeholder.
- The worker count always comes from dh.MAX_WORKERS.

## Constraints
Stdlib argparse, collections.abc, dataclasses, fnmatch, os, pathlib, shlex, subprocess, typing, plus concurrent.futures imported lazily. External dh.MAX_WORKERS and dh.SKIP_DIRS. Shebang and from __future__ import annotations required. Entrypoint raises SystemExit(main()).
"""

from __future__ import annotations
import argparse
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shlex
import subprocess
from typing import TYPE_CHECKING, Any

from dh import MAX_WORKERS, SKIP_DIRS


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


TIMEOUT_SECONDS: int = 60
COMPILERS: dict[str, str] = {".c": "clang", ".cpp": "clang++", ".cc": "clang++", ".cxx": "clang++"}


@dataclass(slots=True)
class JobResult:
    source: Path
    ok: bool
    message: str


def collect_sources(inputs: Sequence[Path], suffixes: frozenset[str]) -> list[Path]:

    roots: list[Path] = list(inputs) or [Path.cwd()]
    found: set[Path] = set()
    for root in roots:
        if root.is_file():
            if root.suffix.lower() in suffixes:
                found.add(root)
        elif root.is_dir():
            for path in rglob(root, "*"):
                if path.is_file() and path.suffix.lower() in suffixes and not SKIP_DIRS.intersection(path.parts):
                    found.add(path)
    return sorted(found)


def compile_one(job: tuple[Path, str, tuple[str, ...], bool]) -> JobResult:

    source, _unused, flags, strip = job
    compiler: str = COMPILERS[source.suffix.lower()]
    output: Path = source.with_suffix("")
    try:
        proc = subprocess.run(
            [compiler, str(source), "-o", str(output), *flags], capture_output=True, text=True, timeout=TIMEOUT_SECONDS
        )
    except subprocess.TimeoutExpired:
        return JobResult(source, False, f"timeout: {source.name}")
    except FileNotFoundError:
        return JobResult(source, False, f"compiler not found: {compiler}")
    if proc.returncode != 0:
        return JobResult(source, False, f"failed: {source.name}\n{proc.stderr}")
    if strip:
        subprocess.run(["strip", str(output)], capture_output=True)
    return JobResult(source, True, f"compiled: {source.name} -> {output.name}")


def cythonize_one(source: Path) -> JobResult:

    try:
        proc = subprocess.run(
            ["cythonize", source.name], cwd=source.parent, capture_output=True, text=True, timeout=TIMEOUT_SECONDS
        )
    except FileNotFoundError:
        return JobResult(source, False, "cythonize not found (pip install Cython)")
    except subprocess.TimeoutExpired:
        return JobResult(source, False, f"timeout: {source.name}")
    if proc.returncode != 0:
        return JobResult(source, False, f"failed: {source.name}\n{proc.stderr}")
    return JobResult(source, True, f"cythonized: {source.name}")


def run_parallel(
    jobs: Sequence[tuple[Path, str, tuple[str, ...], bool]] | Sequence[Path], worker: str, workers: int
) -> int:

    from concurrent.futures import ProcessPoolExecutor, as_completed

    failed: int = 0
    with ProcessPoolExecutor(max_workers=max(1, workers)) as pool:
        futures: list[Any] = []
        if worker == "compile":
            for job in jobs:
                assert isinstance(job, tuple)
                futures.append(pool.submit(compile_one, job))
        else:
            for job in jobs:
                assert isinstance(job, Path)
                futures.append(pool.submit(cythonize_one, job))
        for future in as_completed(futures):
            result: JobResult = future.result()
            print(("OK  " if result.ok else "FAIL") + f" {result.message}")
            failed += 0 if result.ok else 1
    return failed


def cmd_build(args: argparse.Namespace) -> int:

    sources = collect_sources(args.paths, frozenset(COMPILERS))
    if not sources:
        print("No .c/.cpp files found.")
        return 0
    flags: tuple[str, ...] = tuple(shlex.split(args.cflags))
    jobs: list[tuple[Path, str, tuple[str, ...], bool]] = [(s, "", flags, args.strip) for s in sources]
    print(f"Compiling {len(sources)} file(s) with {MAX_WORKERS} worker(s)...")
    failed: int = run_parallel(jobs, "compile", MAX_WORKERS)
    print(f"Summary: {len(sources) - failed} ok, {failed} failed")
    return 1 if failed else 0


def cmd_cythonize(args: argparse.Namespace) -> int:

    sources = collect_sources(args.paths, frozenset({".pyx"}))
    if not sources:
        print("No .pyx files found.")
        return 0
    failed: int = run_parallel(sources, "cython", MAX_WORKERS)
    print(f"Summary: {len(sources) - failed} ok, {failed} failed")
    return 1 if failed else 0


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(description="Parallel C/C++/Cython builder (clang by default).")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (("build", "Compile .c/.cpp files"), ("cythonize", "Cythonize .pyx files")):
        child = sub.add_parser(name, help=help_text)
        child.add_argument("paths", nargs="*", type=Path, help="Files or dirs (default: current dir)")
    build = sub.choices["build"]
    build.add_argument("-s", "--strip", action="store_true", help="Strip each binary after compiling")
    build.add_argument("-c", "--cflags", default="", help='Extra compiler flags, e.g. --cflags="-O2 -Wall"')
    sub.choices["build"].set_defaults(handler=cmd_build)
    sub.choices["cythonize"].set_defaults(handler=cmd_cythonize)
    return parser


def main(argv: Sequence[str] | None = None) -> int:

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
