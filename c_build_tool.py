#!/data/data/com.termux/files/usr/bin/env python

"""
Build the C, C++ and Cython sources of a directory in parallel. Compiles each .c/.cpp/.cc/.cxx file with clang/clang++ (--cflags passes extra flags, --strip strips the binaries), the cythonize subcommand builds the .pyx modules and the jobs run in a thread pool with a 60-second timeout.

Usage:
    c_build_tool [build] [--strip] [--cflags FLAGS] [paths ...] | c_build_tool cythonize

Positional arguments:
    paths ... Files or dirs (default: current dir)

Options:
    --strip Strip each binary after compiling --cflags Extra compiler flags, e.g. --cflags="-O2 -Wall"

Examples:
    $ c_build_tool --cflags '-O2 -Wall' src/

Command-line script:
    run python c_build_tool.py or the c_build_tool command.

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
