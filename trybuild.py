#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a batch project builder that finds every Python package under the current directory and runs the build frontend on each in a multiprocessing pool, with per-project timeouts, optional artifact retention, and an OK/SKIP/FAIL report.

## Goal
Discover projects by marker files (setup.py or pyproject.toml), build each in an isolated environment by default, print status lines as projects finish (unordered), then a grouped summary. Exit 0 when nothing failed, 1 when at least one build failed (also when no projects were found or the build package is missing), 130 on Ctrl-C.

## Interface
- Uses dh.MAX_WORKERS as the pool size and dh.SKIP_DIRS as the pruned directory-name set. tomllib is optional: set to None when unavailable.
- MARKERS = ("setup.py", "pyproject.toml"); TAIL_LINES = 40.
- @dataclass(frozen=True, slots=True) Result: rel: str; status: str; seconds: float = 0.0; reason: str = ""; output: str = "".
- relpath(path: Path, base: Path) -> str.
- find_projects(root: Path) -> list[Path]: iterative scan; a directory counts when it directly contains either marker; recursion descends into real non-symlink directories whose names are not in SKIP_DIRS and do not end with ".egg-info"; unreadable dirs log a warning; result sorted.
- is_buildable(directory: Path) -> bool: True when setup.py exists; True when tomllib is missing; an unparseable pyproject counts as buildable; an unreadable one returns False; otherwise requires a "project" or "build-system" top-level table.
- kill_tree(process) -> None: SIGKILL the process group on POSIX, taskkill /F /T plus kill() elsewhere; errors suppressed.
- build_one(task: tuple[str, str], *, out_root: str | None, no_isolation: bool, timeout: int) -> Result.
- tail(text: str | None) -> str: the last 40 lines of stripped text.
- parse_args() -> argparse.Namespace; main() -> int.

CLI: -o/--out (metavar DIR) keeps artifacts; -n/--no-isolation builds in the current environment; -t/--timeout int default 900, must be at least 1 else parser.error "--timeout must be at least 1"; -l/--log-file (metavar FILE) adds a loguru ERROR-level file sink.

## Behavior & Invariants
- build_one: non-buildable -> status "skipped", reason "pyproject.toml has no [project] or [build-system]". Output location: -o given -> resolved out_root joined with the project relative path having separators replaced by double underscores (root project becomes "root"), created on demand; otherwise a temporary "pkgbuild_" directory discarded afterward. Command: sys.executable -m build --outdir {dir} plus --no-isolation when asked, then "."; stdin DEVNULL, stdout and stderr merged, text with replacement, new session on POSIX. TimeoutExpired -> kill the tree, drain output, Result failed "timed out after {t}s" with the tail; non-zero exit -> failed "exit code {rc}" with the tail; success -> "ok" with elapsed seconds; unexpected exceptions (KeyboardInterrupt propagates) -> failed "{TypeName}: {msg}".
- main: loguru stderr sink at INFO with format "<level>{level: <8}</level> {message}"; missing build package -> logged error and exit 1; no projects -> print "No setup.py or pyproject.toml found." exit 1; announce "Found {n} project(s); building with {w} workers."; pool.imap_unordered prints "[ OK ] {rel}  ({s:.1f}s)", "[SKIP] {rel}  ({reason})", or "[FAIL] {rel}  ({reason})" plus a logged failure block with the output tail or "<no output>"; Ctrl-C prints "interrupted" to stderr and exits 130; summary under 60 equals signs lists sorted ok, failed, and (when present) skipped relative paths; return 1 if any failed else 0. The main guard calls mp.freeze_support() first.

## Constraints
Stdlib argparse, contextlib, dataclasses, functools, importlib.util, multiprocessing, os, pathlib, signal, subprocess, sys, tempfile, time, typing, tomllib. Third-party loguru. dh.MAX_WORKERS and dh.SKIP_DIRS as used. Shebang and from __future__ import annotations required.
"""

from __future__ import annotations
import argparse
import contextlib
from dataclasses import dataclass
import functools
import importlib.util
import multiprocessing as mp
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
from typing import TYPE_CHECKING, Any

from dh import MAX_WORKERS, SKIP_DIRS


try:
    import tomllib
except ImportError:
    tomllib: Any = None
MARKERS: tuple[str, str] = ("setup.py", "pyproject.toml")
TAIL_LINES: int = 40


@dataclass(frozen=True, slots=True)
class Result:
    rel: str
    status: str
    seconds: float = 0.0
    reason: str = ""
    output: str = ""


def relpath(path: Path, base: Path) -> str:

    return str(Path(path).relative_to(base))


def find_projects(root: Path) -> list[Path]:

    from loguru import logger

    found: list[Path] = []
    stack = [root]
    while stack:
        directory = stack.pop()
        try:
            entries = list(directory.iterdir())
        except OSError as exc:
            logger.warning("cannot scan {}: {}", directory, exc)
            continue
        if any(entry.name in MARKERS for entry in entries):
            found.append(directory)
        for entry in entries:
            try:
                if (
                    entry.is_dir()
                    and not entry.is_symlink()
                    and entry.name not in SKIP_DIRS
                    and not entry.name.endswith(".egg-info")
                ):
                    stack.append(entry)
            except OSError:
                continue
    return sorted(found)


def is_buildable(directory: Path) -> bool:
    if (directory / "setup.py").is_file():
        return True
    if tomllib is None:
        return True
    try:
        with open(directory / "pyproject.toml", "rb") as stream:
            data = tomllib.load(stream)
    except tomllib.TOMLDecodeError:
        return True
    except OSError:
        return False
    return "project" in data or "build-system" in data


def kill_tree(process: subprocess.Popen) -> None:

    with contextlib.suppress(OSError, ProcessLookupError):
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, check=False)
            process.kill()


def build_one(task: tuple[str, str], *, out_root: str | None, no_isolation: bool, timeout: int) -> Result:

    path_str, rel = task
    directory = Path(path_str)
    started = time.perf_counter()

    def elapsed() -> float:

        return time.perf_counter() - started

    try:
        if not is_buildable(directory):
            return Result(rel, "skipped", reason="pyproject.toml has no [project] or [build-system]")
        with tempfile.TemporaryDirectory(prefix="pkgbuild_") as scratch:
            if out_root:
                flat = "root" if rel == "." else rel.replace(os.sep, "__")
                outdir = Path(out_root) / flat
                outdir.mkdir(parents=True, exist_ok=True)
            else:
                outdir = Path(scratch)
            command = [sys.executable, "-m", "build", "--outdir", str(outdir)]
            if no_isolation:
                command.append("--no-isolation")
            command.append(".")
            process = subprocess.Popen(
                command,
                cwd=directory,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                errors="replace",
                start_new_session=(os.name == "posix"),
            )
            try:
                output, _ = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                kill_tree(process)
                output, _ = process.communicate()
                return Result(rel, "failed", elapsed(), f"timed out after {timeout}s", tail(output))
            except BaseException:
                kill_tree(process)
                raise
            if process.returncode != 0:
                return Result(rel, "failed", elapsed(), f"exit code {process.returncode}", tail(output))
            return Result(rel, "ok", elapsed())
    except KeyboardInterrupt:
        raise
    except Exception as exc:
        return Result(rel, "failed", elapsed(), f"{type(exc).__name__}: {exc}")


def tail(text: str | None) -> str:
    lines = (text or "").strip().splitlines()
    return "\n".join(lines[-TAIL_LINES:])


def parse_args() -> argparse.Namespace:

    parser = argparse.ArgumentParser(description="Build every Python project under the current directory.")
    parser.add_argument("-o", "--out", metavar="DIR", help="keep built artifacts here (default: discard)")
    parser.add_argument("-n", "--no-isolation", action="store_true", help="build in the current environment")
    parser.add_argument(
        "-t", "--timeout", type=int, default=900, metavar="SEC", help="per-project timeout (default: 900)"
    )
    parser.add_argument("-l", "--log-file", metavar="FILE", help="also write errors to this file")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("--timeout must be at least 1")
    return args


def main() -> int:

    from loguru import logger

    args = parse_args()
    logger.remove()
    logger.add(sys.stderr, level="INFO", format="<level>{level: <8}</level> {message}")
    if args.log_file:
        logger.add(args.log_file, level="ERROR", encoding="utf-8")
    if importlib.util.find_spec("build") is None:
        logger.error("the 'build' package is not installed (pip install build)")
        return 1
    root = Path.cwd()
    out_root = str(Path(args.out).resolve()) if args.out else None
    projects = find_projects(root)
    if not projects:
        print("No setup.py or pyproject.toml found.")
        return 1
    tasks = [(str(project), relpath(project, root)) for project in projects]
    print(f"Found {len(tasks)} project(s); building with {MAX_WORKERS} workers.\n")
    worker = functools.partial(build_one, out_root=out_root, no_isolation=args.no_isolation, timeout=args.timeout)
    ok: list[str] = []
    failed: list[str] = []
    skipped: list[str] = []
    try:
        with mp.Pool(processes=MAX_WORKERS) as pool:
            for result in pool.imap_unordered(worker, tasks):
                if result.status == "ok":
                    ok.append(result.rel)
                    print(f"[ OK ] {result.rel}  ({result.seconds:.1f}s)")
                elif result.status == "skipped":
                    skipped.append(result.rel)
                    print(f"[SKIP] {result.rel}  ({result.reason})")
                else:
                    failed.append(result.rel)
                    print(f"[FAIL] {result.rel}  ({result.reason})")
                    logger.error("build failed: {} ({})\n{}", result.rel, result.reason, result.output or "<no output>")
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130
    print("\n" + "=" * 60)
    print(f"Built successfully ({len(ok)}):")
    for rel in sorted(ok):
        print(f"  {rel}")
    print(f"\nFailed ({len(failed)}):")
    for rel in sorted(failed):
        print(f"  {rel}")
    if skipped:
        print(f"\nSkipped, not a package ({len(skipped)}):")
        for rel in sorted(skipped):
            print(f"  {rel}")
    return 1 if failed else 0


if __name__ == "__main__":
    mp.freeze_support()
    raise SystemExit(main())
