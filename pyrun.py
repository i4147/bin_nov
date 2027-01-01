#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI batch runner that recursively finds all .py files in a directory, executes each in a subprocess with a per-file timeout through an 8-worker multiprocessing pool, classifies every failure by error type, and prints a summary plus failed-file report.

## Goal
Smoke-test a tree of Python scripts on device: run every discovered .py file (each in its own interpreter subprocess, with its own timeout and the file's directory as cwd), collect success/failure classifications, and report totals, elapsed time, and per-failure error types with truncated messages. Exit code 0 when all files pass (or none found), 1 when the directory is invalid or any file failed, 130 on Ctrl-C.

## Interface
Module constants: _RGLIB_SKIP_DIRS (standard skip set: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); NUM_WORKERS = 8; DEFAULT_TIMEOUT = 10; MAX_ERROR_MSG_LEN = 200.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path] - os.scandir-based recursive matcher replacing Path.rglob.
- run_python_file(path: Path, timeout: int = DEFAULT_TIMEOUT) -> tuple[Path, bool, str | None, str | None] - in-process execution helper: runs the file via runpy with run_name "__main__"; success yields (path, True, None, None); SystemExit with code 0 or None counts as success, any other exit yields error type "SystemExit (code: <n>)" with message "Process exited with code <n>"; any other exception yields the classified type and a "Type: text" message.
- _classify_exception(exc: BaseException) -> str - returns the exception class name when it is one of ModuleNotFoundError, SyntaxError, ImportError, AttributeError, TypeError, ValueError, KeyboardInterrupt, TimeoutError; otherwise "RuntimeError (<ClassName>)".
- _run_with_timeout(path: Path, timeout: int) -> tuple[Path, bool, str | None, str | None] - the subprocess runner (the real workhorse).
- _worker_entry(path: Path, timeout: int) -> tuple[Path, bool, str | None, str | None] - pool entry point delegating to _run_with_timeout.
- find_python_files(root_dir: Path, recursive: bool = True) -> list[Path] - sorted(rglob(root_dir, "*.py")) when recursive, else sorted(root_dir.glob("*.py")).
- run_files_parallel(files: list[Path], timeout: int = DEFAULT_TIMEOUT, verbose: bool = False) -> dict[str, list] - keys "success" (list of Path) and "failed" (list of (Path, error_type, message) tuples).
- _build_parser() -> argparse.ArgumentParser; main() -> int.
CLI (description "Recursively run Python files with timeout and parallel processing"): positional directory (type=str, nargs="?", default ".", help "Directory to scan for Python files (default: current directory)"); -r/--recursive (store_true, default True, "Recursively search subdirectories (default: True)"); -t/--timeout (type=int, default 10, "Timeout in seconds per file (default: 10)"); -v/--verbose (store_true, "Print detailed output"); --no-recursive (dest recursive, store_false, "Don't scan subdirectories").

## Behavior & Invariants
- Subprocess execution: each file runs as [sys.executable, <file>] with captured text output, cwd set to the file's parent directory, and the given timeout. TimeoutExpired yields error type "TimeoutError" with message "Execution exceeded <n> seconds"; subprocess-level failures yield "SubprocessError"; any other unexpected exception yields "UnexpectedError" with a "Type: text" message. A zero exit code is success.
- Failure classification for nonzero exits scans the lowercased stderr in priority order: a module-not-found marker ("modulenotfounderror" or the phrase no module named) maps to ModuleNotFoundError, then SyntaxError, ImportError, AttributeError, TypeError, ValueError, KeyboardInterrupt; anything else becomes "RuntimeError (exit code: <n>)". The reported message is the stripped stderr, falling back to stripped stdout when stderr is empty.
- Discovery: recursive scan uses the scandir walker (symlinks never followed, heavy/cache directories pruned, OSError branches skipped); non-recursive uses a plain glob of the root; both results are sorted.
- Parallel model: multiprocessing.Pool with exactly 8 workers; every file is submitted with apply_async before draining; results are consumed in file order via a strict zip of files and async results (get() per future); a future that itself raises is recorded as a failure with error type "FutureError" and the exception text, mapped to the corresponding input path. The pool is closed before draining and joined after; KeyboardInterrupt terminates and joins the pool, then re-raises.
- CLI flow: resolve the directory argument; nonexistent logs "Directory '<p>' does not exist" (exit 1); not a directory logs "'<p>' is not a directory" (exit 1). Print "Scanning recursively|non-recursively in: <root>"; no files logs "No Python files found." (exit 0). Otherwise print "Found <n> Python files", "Using 8 workers with <t>s timeout per file", and a 40-dash separator. After the run print a summary block (40 equals, SUMMARY, 40 dashes) with Total files, Successfully ran, Failed, and "Time elapsed: <x.xx> seconds". When failures exist print another section (FAILED FILES between 40-dash separators) listing each path with its error type and message via loguru error records; messages longer than 200 characters are truncated to 200 plus three dots. Return 1 when anything failed, 0 otherwise. Ctrl-C during the run logs "Interrupted by user." and returns 130.
- Verbose mode streams per-file results as they are collected: success logs the path via a success record; failure logs the path plus error type via error records and the raw message via a debug record.

## Constraints
- ; `from __future__ import annotations` required.
- Stdlib as used: argparse, fnmatch.fnmatchcase, os, pathlib.Path, runpy, subprocess, sys, time, typing. Third-party as used: loguru (lazy import; logger.success/error/warning/debug records). multiprocessing is imported lazily inside run_files_parallel, loguru inside main and run_files_parallel. No other third-party dependencies.
- Keep subprocess-based execution (not in-process runpy) as the actual runner used by the pool, the fixed 8-worker apply_async pool, the scandir walker, and the stderr-text failure classifier.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import runpy
import subprocess
import sys
import time
from typing import Any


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


NUM_WORKERS: int = 8
DEFAULT_TIMEOUT: int = 10
MAX_ERROR_MSG_LEN: int = 200


def run_python_file(path: Path, timeout: int = DEFAULT_TIMEOUT) -> tuple[Path, bool, str | None, str | None]:
    try:
        result = runpy.run_path(str(path), run_name="__main__")
        _ = result
        return (path, True, None, None)
    except SystemExit as e:
        code = e.code
        if code in (0, None):
            return (path, True, None, None)
        return (path, False, f"SystemExit (code: {code})", f"Process exited with code {code}")
    except Exception as e:
        error_msg = f"{type(e).__name__}: {e!s}"
        error_type = _classify_exception(e)
        return (path, False, error_type, error_msg)


def _classify_exception(exc: BaseException) -> str:
    name = type(exc).__name__
    known = {
        "ModuleNotFoundError",
        "SyntaxError",
        "ImportError",
        "AttributeError",
        "TypeError",
        "ValueError",
        "KeyboardInterrupt",
        "TimeoutError",
    }
    if name in known:
        return name
    if isinstance(exc, ModuleNotFoundError):
        return "ModuleNotFoundError"
    if isinstance(exc, SyntaxError):
        return "SyntaxError"
    if isinstance(exc, ImportError):
        return "ImportError"
    if isinstance(exc, TimeoutError):
        return "TimeoutError"
    if isinstance(exc, KeyboardInterrupt):
        return "KeyboardInterrupt"
    return f"RuntimeError ({name})"


def _run_with_timeout(path: Path, timeout: int) -> tuple[Path, bool, str | None, str | None]:
    try:
        proc = subprocess.run(
            [sys.executable, str(path)], capture_output=True, text=True, timeout=timeout, cwd=str(path.parent)
        )
    except subprocess.TimeoutExpired:
        return (path, False, "TimeoutError", f"Execution exceeded {timeout} seconds")
    except subprocess.SubprocessError as e:
        return (path, False, "SubprocessError", str(e))
    except Exception as e:  # noqa: BLE001
        return (path, False, "UnexpectedError", f"{type(e).__name__}: {e!s}")

    if proc.returncode == 0:
        return (path, True, None, None)

    stderr = (proc.stderr or "").lower()
    error_msg = (proc.stderr or proc.stdout or "").strip()
    if "modulenotfounderror" in stderr or "no module named" in stderr:
        error_type = "ModuleNotFoundError"
    elif "syntaxerror" in stderr:
        error_type = "SyntaxError"
    elif "importerror" in stderr:
        error_type = "ImportError"
    elif "attributeerror" in stderr:
        error_type = "AttributeError"
    elif "typeerror" in stderr:
        error_type = "TypeError"
    elif "valueerror" in stderr:
        error_type = "ValueError"
    elif "keyboardinterrupt" in stderr:
        error_type = "KeyboardInterrupt"
    else:
        error_type = f"RuntimeError (exit code: {proc.returncode})"
    return (path, False, error_type, error_msg)


def _worker_entry(path: Path, timeout: int) -> tuple[Path, bool, str | None, str | None]:
    return _run_with_timeout(path, timeout)


def find_python_files(root_dir: Path, recursive: bool = True) -> list[Path]:
    if recursive:
        return sorted(rglob(root_dir, "*.py"))
    return sorted(root_dir.glob("*.py"))


def run_files_parallel(
    files: list[Path], timeout: int = DEFAULT_TIMEOUT, verbose: bool = False
) -> dict[str, list[Any]]:
    import multiprocessing
    from loguru import logger

    results: dict[str, list[Any]] = {"success": [], "failed": []}
    if not files:
        return results

    pool = multiprocessing.Pool(processes=NUM_WORKERS)
    try:
        async_results = [pool.apply_async(_worker_entry, args=(path, timeout)) for path in files]
        pool.close()
        for path, async_result in zip(files, async_results, strict=True):
            try:
                result_path, success, error_type, error_msg = async_result.get()
                if success:
                    results["success"].append(result_path)
                    if verbose:
                        logger.success(f"{result_path}")
                else:
                    results["failed"].append((result_path, error_type, error_msg))
                    if verbose:
                        logger.error(f"{result_path}: {error_type}")
                        if error_msg:
                            logger.debug(f"   {error_msg}")
            except Exception as e:  # noqa: BLE001
                results["failed"].append((path, "FutureError", str(e)))
                if verbose:
                    logger.error(f"{path}: FutureError - {e}")
        pool.join()
    except KeyboardInterrupt:
        pool.terminate()
        pool.join()
        raise
    return results


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=("Recursively run Python files with timeout and parallel processing"))
    parser.add_argument(
        "directory",
        type=str,
        nargs="?",
        default=".",
        help="Directory to scan for Python files (default: current directory)",
    )
    parser.add_argument(
        "-r", "--recursive", action="store_true", default=True, help="Recursively search subdirectories (default: True)"
    )
    parser.add_argument(
        "-t",
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help=f"Timeout in seconds per file (default: {DEFAULT_TIMEOUT})",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Print detailed output")
    parser.add_argument("--no-recursive", action="store_false", dest="recursive", help="Don't scan subdirectories")
    return parser


def main() -> int:
    from loguru import logger

    parser = _build_parser()
    args = parser.parse_args()

    root_dir = Path(args.directory).resolve()
    if not root_dir.exists():
        logger.error(f"Directory '{root_dir}' does not exist")
        return 1
    if not root_dir.is_dir():
        logger.error(f"'{root_dir}' is not a directory")
        return 1

    mode = "recursively" if args.recursive else "non-recursively"
    print(f"Scanning {mode} in: {root_dir}")

    files = find_python_files(root_dir, args.recursive)
    if not files:
        logger.warning("No Python files found.")
        return 0

    print(f"Found {len(files)} Python files")
    print(f"Using {NUM_WORKERS} workers with {args.timeout}s timeout per file")
    print("-" * 40)

    start_time = time.time()
    try:
        results = run_files_parallel(files=files, timeout=args.timeout, verbose=args.verbose)
    except KeyboardInterrupt:
        logger.warning("Interrupted by user.")
        return 130
    elapsed_time = time.time() - start_time

    print("=" * 40)
    print("SUMMARY")
    print("-" * 40)
    print(f"Total files: {len(files)}")
    print(f"Successfully ran: {len(results['success'])}")
    print(f"Failed: {len(results['failed'])}")
    print(f"Time elapsed: {elapsed_time:.2f} seconds")

    failed = results["failed"]
    if failed:
        print("-" * 40)
        print("FAILED FILES:")
        print("-" * 40)
        for path, error_type, error_msg in failed:
            logger.error(f"{path}")
            logger.error(f"   Error: {error_type}")
            if error_msg:
                if len(error_msg) > MAX_ERROR_MSG_LEN:
                    error_msg = error_msg[:MAX_ERROR_MSG_LEN] + "..."
                logger.error(f"   Message: {error_msg}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
