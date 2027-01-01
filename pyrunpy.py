#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a parallel Python-script runner that discovers every .py file under a directory, executes each in a separate process with a per-file timeout, classifies failures by error type, and prints a summary.

## Goal
Given a directory, find Python files (recursively by default), run them concurrently on a fixed pool of 8 worker processes, log per-file outcomes via loguru, and finish with a histogram of outcomes. Exit status reflects whether any run failed.

## Interface
- rglob(root, pattern="*", skip_dirs=None): os.scandir-based recursive matcher replacing Path.rglob; never follows or matches symlinks; prunes skip_dirs names (default _RGLIB_SKIP_DIRS: .git .hg .svn __pycache__ .mypy_cache .pytest_cache .ruff_cache .tox .nox .venv venv env .env node_modules site-packages dist build target .idea .vscode .cache __pypackages__ .gradle); patterns containing a slash delegate to Path.rglob; OSError silently ends a branch; returns a list of matching entries (files or directories), unsorted.
- Constants: WORKER_COUNT = 8; DEFAULT_TIMEOUT = 30.0; FILE_PATTERN = "*.py".
- class Outcome(str, Enum): members SUCCESS, MODULE_NOT_FOUND, IMPORT_ERROR, SYNTAX_ERROR, ATTRIBUTE_ERROR, TYPE_ERROR, VALUE_ERROR, KEYBOARD_INTERRUPT, TIMEOUT, OTHER_ERROR with values "success", "ModuleNotFoundError", "ImportError", "SyntaxError", "AttributeError", "TypeError", "ValueError", "KeyboardInterrupt", "TimeoutError", "OtherError".
- @dataclass(slots=True) FileResult: path: Path; outcome: Outcome; returncode: int | None = None; stderr: str = ""; duration: float = 0.0.
- @dataclass(slots=True) Summary: results: list[FileResult] = field(default_factory=list); properties total -> int, succeeded -> int, failed -> int; method counts_by_outcome() -> dict[Outcome, int].
- discover_python_files(directory: Path, recursive: bool) -> list[Path]: sorted regular files matching FILE_PATTERN, via rglob when recursive else directory.glob.
- _classify_failure(stderr: str, returncode: int) -> Outcome; run_file(path: Path, timeout: float) -> FileResult; _log_result(result: FileResult, verbose: bool) -> None; report_summary(summary: Summary) -> None; _build_parser() -> argparse.ArgumentParser; main(argv: list[str] | None = None) -> int.
- CLI (prog "pyrunner", description "Recursively find and execute all .py files in a directory with a per-file timeout, in parallel."): positional directory (Path); --no-recursive (store_true); --timeout (float, default 30.0); --verbose (argparse.BooleanOptionalAction, default True).

## Behavior & Invariants
- run_file executes [sys.executable, str(path)] with capture_output, text mode, timeout, check=False, timing via time.monotonic. TimeoutExpired -> TIMEOUT result; KeyboardInterrupt -> KEYBOARD_INTERRUPT result; return code 0 -> SUCCESS; otherwise _classify_failure scans stderr for the needles ModuleNotFoundError, ImportError, SyntaxError, AttributeError, TypeError, ValueError in that order, then treats "KeyboardInterrupt" in stderr or return code in (-2, 130) as KEYBOARD_INTERRUPT, defaulting to OTHER_ERROR; stderr is stored stripped.
- main: directory missing -> loguru error "Not a directory: {d}", exit 2; no files -> warning "No Python files found in {d}", exit 0; otherwise print "Found {n} Python file(s) in {directory} (recursive={bool}, timeout={t}s, workers={8})".
- Concurrency: multiprocessing.Pool(processes=8); one apply_async(run_file, (path, timeout)) per file; results are consumed in submission order with async_result.get(timeout=timeout + 5.0); any exception surfacing from the pool becomes an OTHER_ERROR FileResult carrying str(exc). Ctrl-C in main -> warning "Interrupted by user; shutting down workers." and exit 130.
- Logging: successes only when verbose (logger.success "OK   {path} ({d:.2f}s)"); failures always (logger.error "FAIL {path} -> {outcome.value} (rc={rc}, {d:.2f}s)") plus, when verbose and stderr is present, a logger.debug dump of the stderr.
- report_summary prints "=" * 60, "Summary: {total} file(s), {ok} succeeded, {bad} failed", one "  {value:<22} {count}" line per outcome with a nonzero count in enum declaration order, then "=" * 60.
- Exit code: 0 when no failures, else 1.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Stdlib: argparse, dataclasses, enum, fnmatch (fnmatchcase), os, pathlib, subprocess, sys, time, typing.Final; multiprocessing and multiprocessing.pool.AsyncResult are imported inside main.
- Third-party: loguru only, imported lazily inside main and _log_result.
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass, field
from enum import Enum
from fnmatch import fnmatchcase
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Final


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


WORKER_COUNT: Final[int] = 8
DEFAULT_TIMEOUT: Final[float] = 30.0
FILE_PATTERN: Final[str] = "*.py"


class Outcome(str, Enum):
    SUCCESS = "success"
    MODULE_NOT_FOUND = "ModuleNotFoundError"
    IMPORT_ERROR = "ImportError"
    SYNTAX_ERROR = "SyntaxError"
    ATTRIBUTE_ERROR = "AttributeError"
    TYPE_ERROR = "TypeError"
    VALUE_ERROR = "ValueError"
    KEYBOARD_INTERRUPT = "KeyboardInterrupt"
    TIMEOUT = "TimeoutError"
    OTHER_ERROR = "OtherError"


@dataclass(slots=True)
class FileResult:
    path: Path
    outcome: Outcome
    returncode: int | None = None
    stderr: str = ""
    duration: float = 0.0


@dataclass(slots=True)
class Summary:
    results: list[FileResult] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def succeeded(self) -> int:
        return sum(1 for r in self.results if r.outcome is Outcome.SUCCESS)

    @property
    def failed(self) -> int:
        return self.total - self.succeeded

    def counts_by_outcome(self) -> dict[Outcome, int]:
        counts: dict[Outcome, int] = {}
        for result in self.results:
            counts[result.outcome] = counts.get(result.outcome, 0) + 1
        return counts


def discover_python_files(directory: Path, recursive: bool) -> list[Path]:
    if recursive:
        return sorted(p for p in rglob(directory, FILE_PATTERN) if p.is_file())
    return sorted(p for p in directory.glob(FILE_PATTERN) if p.is_file())


def _classify_failure(stderr: str, returncode: int) -> Outcome:

    checks: tuple[tuple[str, Outcome], ...] = (
        ("ModuleNotFoundError", Outcome.MODULE_NOT_FOUND),
        ("ImportError", Outcome.IMPORT_ERROR),
        ("SyntaxError", Outcome.SYNTAX_ERROR),
        ("AttributeError", Outcome.ATTRIBUTE_ERROR),
        ("TypeError", Outcome.TYPE_ERROR),
        ("ValueError", Outcome.VALUE_ERROR),
    )
    for needle, outcome in checks:
        if needle in stderr:
            return outcome
    if "KeyboardInterrupt" in stderr or returncode in (-2, 130):
        return Outcome.KEYBOARD_INTERRUPT
    return Outcome.OTHER_ERROR


def run_file(path: Path, timeout: float) -> FileResult:

    start = time.monotonic()
    try:
        completed = subprocess.run(
            [sys.executable, str(path)], capture_output=True, text=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired:
        return FileResult(path=path, outcome=Outcome.TIMEOUT, duration=time.monotonic() - start)
    except KeyboardInterrupt:
        return FileResult(path=path, outcome=Outcome.KEYBOARD_INTERRUPT, duration=time.monotonic() - start)

    duration = time.monotonic() - start
    if completed.returncode == 0:
        return FileResult(path=path, outcome=Outcome.SUCCESS, returncode=0, duration=duration)

    outcome = _classify_failure(completed.stderr, completed.returncode)
    return FileResult(
        path=path, outcome=outcome, returncode=completed.returncode, stderr=completed.stderr.strip(), duration=duration
    )


def _log_result(result: FileResult, verbose: bool) -> None:
    from loguru import logger

    if result.outcome is Outcome.SUCCESS:
        if verbose:
            logger.success(f"OK   {result.path} ({result.duration:.2f}s)")
    else:
        logger.error(f"FAIL {result.path} -> {result.outcome.value} (rc={result.returncode}, {result.duration:.2f}s)")
        if verbose and result.stderr:
            logger.debug(f"{result.path} stderr:\n{result.stderr}")


def report_summary(summary: Summary) -> None:
    print("=" * 60)
    print(f"Summary: {summary.total} file(s), {summary.succeeded} succeeded, {summary.failed} failed")
    counts = summary.counts_by_outcome()
    for outcome in Outcome:
        count = counts.get(outcome)
        if count:
            print(f"  {outcome.value:<22} {count}")
    print("=" * 60)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pyrunner",
        description=("Recursively find and execute all .py files in a directory with a per-file timeout, in parallel."),
    )
    parser.add_argument("directory", type=Path, help="Directory to search for Python files.")
    parser.add_argument("--no-recursive", action="store_true", help="Do not descend into subdirectories.")
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"Per-file timeout in seconds (default: {DEFAULT_TIMEOUT}).",
    )
    parser.add_argument(
        "--verbose",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Enable verbose logging (default: enabled).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    from multiprocessing import Pool
    from multiprocessing.pool import AsyncResult
    from loguru import logger

    parser = _build_parser()
    args = parser.parse_args(argv)

    directory: Path = args.directory
    recursive: bool = not args.no_recursive
    timeout: float = args.timeout
    verbose: bool = args.verbose

    if not directory.is_dir():
        logger.error(f"Not a directory: {directory}")
        return 2

    files = discover_python_files(directory, recursive)
    if not files:
        logger.warning(f"No Python files found in {directory}")
        return 0

    print(
        f"Found {len(files)} Python file(s) in {directory} "
        f"(recursive={recursive}, timeout={timeout}s, workers={WORKER_COUNT})"
    )

    summary = Summary()
    try:
        with Pool(processes=WORKER_COUNT) as pool:
            pending: list[tuple[Path, AsyncResult[FileResult]]] = [
                (path, pool.apply_async(run_file, (path, timeout))) for path in files
            ]

            for path, async_result in pending:
                try:
                    result = async_result.get(timeout=timeout + 5.0)
                except Exception as exc:  # noqa: BLE001 - classify pool failures
                    result = FileResult(path=path, outcome=Outcome.OTHER_ERROR, stderr=str(exc))
                summary.results.append(result)
                _log_result(result, verbose)
    except KeyboardInterrupt:
        logger.warning("Interrupted by user; shutting down workers.")
        return 130

    report_summary(summary)
    return 0 if summary.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
