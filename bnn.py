#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a streaming tool that replaces literal backslash-n two-character sequences with real newline characters in files across directory trees, running in parallel with chunked reads and temp-file-plus-move atomicity.

## Goal
Given files and/or directories (default: the current directory), replace every occurrence of the two-character sequence backslash followed by n with an actual newline character, preserving everything else. Binary files are excluded by default. Parallel workers process files concurrently; each file is rewritten through a temp file that inherits the original mode and is moved over the original only on success.

## Interface
- rglob(root, pattern="*", skip_dirs=None): os.scandir-based recursive matcher; never follows or matches symlinks; prunes skip_dirs names (default _RGLIB_SKIP_DIRS: .git .hg .svn __pycache__ .mypy_cache .pytest_cache .ruff_cache .tox .nox .venv venv env .env node_modules site-packages dist build target .idea .vscode .cache __pypackages__ .gradle); patterns containing a slash delegate to Path.rglob; OSError silently ends a branch.
- loguru is configured at import: handlers cleared, stderr sink at INFO with format "{level:<8} {message}".
- @dataclass FileStats: path: Path; success: bool; replacements: int = 0; original_size: int = 0; new_size: int = 0; error_msg: str | None = None; __str__ renders a check mark, the cwd-relative path, "{n} replacements", and "({delta:+d} bytes)" or "(no size change)" on success, or a cross mark plus the error message on failure.
- is_text_file(path: Path, max_sample: int = 8192) -> bool: True when the first sample contains no NUL byte; OSError -> False.
- should_process_file(path: Path, text_only: bool = True) -> bool: rejects directories and symlinks, then applies the text sniff unless text_only is off.
- collect_files(inputs: list[str | Path]) -> Generator[Path, None, None]: files are yielded when processable; directories contribute rglob("*") hits that pass the filter; missing paths log "Path not found: {p}".
- process_file_chunked(path: Path, chunk_size: int = 1048576) -> FileStats; main() -> int.
- CLI (description "Replace literal backslash-n with actual newlines in files", RawDescriptionHelpFormatter with example invocations): positional inputs (nargs "*", "Files or directories to process (default: current directory)"); -w/--workers (int, default 4); -c/--chunk-size (default "1M", forms like 512K or 2M); --include-binary (store_true, "Process binary files (not recommended)"); -v/--verbose (store_true, show detailed logging).

## Behavior & Invariants
- Chunked rewrite: read the source as utf-8 text with undecodable bytes replaced; maintain a carry buffer so a trailing lone backslash at a chunk edge is never split from the character that follows; in each processed span, replace every backslash-n pair with a newline and accumulate the count; the buffer remainder is handled at end of file. Output goes to a NamedTemporaryFile (delete=False, utf-8, newline translation disabled), chmodded to the source file's mode, then moved over the source with shutil.move; sizes are recorded before and after.
- Failure handling: UnicodeDecodeError -> "Encoding error: {e}"; PermissionError -> "Permission denied: {e}"; anything else -> "Error: {type name}: {e}"; in all cases the temp file is removed, success is False, and the original file is untouched.
- main: the chunk size parses an optional trailing K/M/G multiplier (case-insensitive) or a plain integer; invalid input logs "Invalid chunk size: {s}" and exits 1. With no inputs the current directory is used after printing "No inputs provided, processing current directory recursively". --include-binary disables the text sniff; -v switches loguru to DEBUG. Files are collected; an empty set logs a warning and exits 0; otherwise print "Found {n} files to process" and "Starting parallel processing with {w} workers", run joblib Parallel(n_jobs=workers, verbose=0) with delayed(process_file_chunked) per file, print a 40-dash banner around "PROCESSING RESULTS" with one stats line per file, then a summary: "{ok} succeeded, {bad} failed out of {total} files", "Total replacements: {n}", "Total size change: {delta:+d} bytes". Exit 0 only when nothing failed.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Stdlib: argparse, collections.abc, dataclasses, fnmatch, os, pathlib, shutil, sys, tempfile.
- Third-party: loguru imported at module level; joblib (Parallel, delayed) imported lazily in main.

## Known Issues
Two defects in the original must be fixed: the source was opened with universal-newline translation active, silently converting Windows CRLF endings to LF during rewrite (read with newline translation disabled so the file's line endings are preserved); and the error handlers touched the temp-file path even when it had never been created, which can raise NameError (initialize the temp path to None and guard cleanup).
"""

from __future__ import annotations
import argparse
from collections.abc import Generator
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import sys
import tempfile

from loguru import logger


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


logger.remove()
logger.add(sys.stderr, level="INFO", format="{level:<8} {message}")


@dataclass
class FileStats:
    path: Path
    success: bool
    replacements: int = 0
    original_size: int = 0
    new_size: int = 0
    error_msg: str | None = None

    def __str__(self) -> str:
        relpath = self.path.relative_to(Path.cwd())
        if not self.success:
            return f"✗ {relpath}: {self.error_msg}"
        size_delta = self.new_size - self.original_size
        size_change = f"({size_delta:+d} bytes)" if size_delta != 0 else "(no size change)"
        return f"✓ {relpath}: {self.replacements} replacements {size_change}"


def is_text_file(path: Path, max_sample: int = 8192) -> bool:
    try:
        with open(path, "rb") as f:
            chunk = f.read(max_sample)
            return b"\x00" not in chunk
    except OSError:
        return False


def should_process_file(path: Path, text_only: bool = True) -> bool:
    if path.is_dir() or path.is_symlink():
        return False
    return not (text_only and not is_text_file(path))


def collect_files(inputs: list[str | Path]) -> Generator[Path, None, None]:
    for input_path in inputs:
        path = Path(input_path).resolve()
        if path.is_file():
            if should_process_file(path):
                yield path
        elif path.is_dir():
            for path in rglob(path, "*"):
                if should_process_file(path):
                    yield path
        else:
            logger.warning(f"Path not found: {path}")


def process_file_chunked(path: Path, chunk_size: int = 1024 * 1024) -> FileStats:
    stats = FileStats(path=path, success=True)
    try:
        stats.original_size = path.stat().st_size
        with tempfile.NamedTemporaryFile(mode="w", delete=False, encoding="utf-8", newline="") as temp_file:
            temp_path = Path(temp_file.name)
            try:
                total_replacements = 0
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    buffer = ""
                    while True:
                        chunk = f.read(chunk_size)
                        if not chunk:
                            if buffer:
                                new_buffer, count = (buffer.replace("\\n", "\n"), buffer.count("\\n"))
                                temp_file.write(new_buffer)
                                total_replacements += count
                            break
                        buffer += chunk
                        last_safe_pos = len(buffer)
                        if buffer.endswith("\\"):
                            last_safe_pos -= 1
                        processable = buffer[:last_safe_pos]
                        buffer = buffer[last_safe_pos:]
                        new_content, count = (processable.replace("\\n", "\n"), processable.count("\\n"))
                        temp_file.write(new_content)
                        total_replacements += count
                stats.replacements = total_replacements
            except Exception as e:
                temp_path.unlink()
                raise
            temp_path.chmod(path.stat().st_mode)
        stats.new_size = temp_path.stat().st_size
        shutil.move(str(temp_path), str(path))
    except UnicodeDecodeError as e:
        stats.success = False
        stats.error_msg = f"Encoding error: {e}"
        if temp_path.exists():
            temp_path.unlink()
    except PermissionError as e:
        stats.success = False
        stats.error_msg = f"Permission denied: {e}"
        if temp_path.exists():
            temp_path.unlink()
    except Exception as e:
        stats.success = False
        stats.error_msg = f"Error: {type(e).__name__}: {e}"
        if temp_path.exists():
            temp_path.unlink()
    return stats


def main() -> int:
    from joblib import Parallel, delayed

    parser = argparse.ArgumentParser(
        description="Replace literal \\n with actual newlines in files",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s
  %(prog)s file.txt
  %(prog)s dir1 dir2 file.txt
  %(prog)s --workers 8 --chunk-size 2M dir/
        """,
    )
    parser.add_argument("inputs", nargs="*", help="Files or directories to process (default: current directory)")
    parser.add_argument("-w", "--workers", type=int, default=4, help="Number of parallel workers (default: 4)")
    parser.add_argument(
        "-c", "--chunk-size", default="1M", help="Chunk size for streaming (default: 1M, e.g., 512K, 2M)"
    )
    parser.add_argument("--include-binary", action="store_true", help="Process binary files (not recommended)")
    parser.add_argument("-v", "--verbose", action="store_true", help="Show detailed logging")
    args = parser.parse_args()
    if args.verbose:
        logger.remove()
        logger.add(sys.stderr, level="DEBUG", format="{level:<8} {message}")
    chunk_size_str = args.chunk_size.upper()
    multipliers = {"K": 1024, "M": 1024**2, "G": 1024**3}
    try:
        if chunk_size_str[-1] in multipliers:
            chunk_size = int(chunk_size_str[:-1]) * multipliers[chunk_size_str[-1]]
        else:
            chunk_size = int(chunk_size_str)
    except ValueError:
        logger.error(f"Invalid chunk size: {args.chunk_size}")
        return 1
    if not args.inputs:
        inputs = [Path.cwd()]
        print("No inputs provided, processing current directory recursively")
    else:
        inputs = args.inputs
    files = list(collect_files(inputs))
    if not files:
        logger.warning("No files found to process")
        return 0
    print(f"Found {len(files)} files to process")
    print(f"Starting parallel processing with {args.workers} workers")
    results = Parallel(n_jobs=args.workers, verbose=0)(
        delayed(process_file_chunked)(path, chunk_size) for path in files
    )
    print("\n" + "=" * 40)
    print("PROCESSING RESULTS")
    print("=" * 40)
    successful = 0
    total_replacements = 0
    total_size_change = 0
    for stats in results:
        print(stats)
        if stats.success:
            successful += 1
            total_replacements += stats.replacements
            total_size_change += stats.new_size - stats.original_size
    failed = len(results) - successful
    print("=" * 40)
    print(f"Summary: {successful} succeeded, {failed} failed out of {len(results)} files")
    print(f"Total replacements: {total_replacements}")
    print(f"Total size change: {total_size_change:+d} bytes")
    print("=" * 40 + "\n")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
