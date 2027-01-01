#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a parallel text-file converter that rewrites DOS/Windows CRLF line endings as Unix LF, with quiet and verbose reporting modes.

## Goal
Given files or folders (default: current directory), find non-binary text files, convert their line endings in place with the dos2unix library, and report converted, already-Unix and error counts. Built for Termux bulk cleanup sweeps.

## Interface
- Constants: _RGLIB_SKIP_DIRS, a heavy-directory prune set (VCS dirs, __pycache__, caches, venvs, node_modules, dist, build, target, IDE dirs, __pypackages__, .gradle); MAX_WORKERS = 8; CHUNK_SIZE = 32768; SKIP_DIRS = {.git, __pycache__, .pytest_cache, .mypy_cache, .coverage, .egg-info, .idea}.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: the shared scandir-based recursive fnmatch walk; never follows symlinks; prunes skip_dirs (default _RGLIB_SKIP_DIRS); slash patterns delegate to Path.rglob; unreadable directories are skipped.
- should_skip_dir(directory: Path) -> bool: name membership in SKIP_DIRS.
- convert_file(path: Path) -> tuple[str, bool, str]: (path string, success, status message). Non-file: "Not a file"; binary per dh.is_binary: "Binary file (skipped)"; otherwise read the bytes, apply dos2unix(data) (the dos2unix package converter returning the content with CRLF and CR endings normalized to LF), write back only when changed ("Converted"), else "Already Unix format"; OSError yields "Read/Write error: {e}"; any other exception yields "Error: {e}".
- find_text_files(paths: list[Path]) -> list[Path]: files kept when not binary; directories walked with rglob "*", dropping entries under any parent directory whose name is in SKIP_DIRS and dropping binaries.
- get_input_paths(input_args: list[str] | None) -> list[Path]: empty input yields [cwd]; otherwise existing resolved paths, with a loguru warning for each missing argument.
- main(): argparse, description "Convert DOS/Windows line endings (CRLF) to Unix (LF)", RawDescriptionHelpFormatter with an epilog of examples and the skip-directory list; positional paths (nargs *, default the current directory); -q/--quiet store_true; -v/--verbose store_true. Entry raises SystemExit(main()).

## Behavior & Invariants
- No valid input paths logs "No valid paths provided" and returns 1; no text files prints "No text files found to process" (unless quiet) and returns 0.
- Unless quiet, print a processing line announcing the file count and the worker count before running (verbose mode skips it).
- Conversion runs in a multiprocessing Pool of MAX_WORKERS via pool.map; verbose mode prints one status line per file with a check or cross symbol, the path and the message.
- Counting: a successful "Converted" increments converted; other successes increment the already-Unix count; failures increment errors. Unless quiet, print a blank line, "Converted: N file(s)", "Already Unix format: M file(s)", and log "Errors: K file(s)" as a warning when K is above zero. Return 0 when there are no errors, else 1.
- KeyboardInterrupt logs an interruption line and returns 130; unexpected exceptions log "Fatal error: {e}" and return 1.
- loguru, dos2unix and multiprocessing.Pool are imported lazily where used.

## Known Issues
Two defects in the source must be fixed: convert_file reads the bytes through an undefined name f (it must call path.read_bytes(); as written every conversion fails); main reports args.jobs although no --jobs flag is defined (it must report the fixed worker count, MAX_WORKERS = 8).

## Constraints
Shebang line: #!/data/data/com.termux/files/usr/bin/env python. Must include from __future__ import annotations. Stdlib: argparse, fnmatch, os, pathlib. Third-party: dh (is_binary(path) -> bool), dos2unix (dos2unix(data: bytes) -> bytes), loguru.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path

from dh import is_binary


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


MAX_WORKERS = 8
CHUNK_SIZE = 32768
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".mypy_cache", ".coverage", ".egg-info", ".idea"}


def should_skip_dir(directory: Path) -> bool:
    return directory.name in SKIP_DIRS


def convert_file(path: Path) -> tuple[str, bool, str]:
    from dos2unix import dos2unix

    path = Path(path)
    try:
        if not path.is_file():
            return (str(path), False, "Not a file")
        if is_binary(path):
            return (str(path), False, "Binary file (skipped)")
        try:
            data = path.read_bytes()
            new_data = dos2unix(data)
            if new_data != data:
                path.write_bytes(new_data)
                return (str(path), True, "Converted")
            else:
                return (str(path), True, "Already Unix format")
        except OSError as e:
            return (str(path), False, f"Read/Write error: {e}")
    except Exception as e:
        return (str(path), False, f"Error: {e}")


def find_text_files(paths: list[Path]) -> list[Path]:
    files = []
    for path in paths:
        if path.is_file():
            if not is_binary(path):
                files.append(path)
        elif path.is_dir():
            for text_file in rglob(path, "*"):
                if any(should_skip_dir(parent) for parent in text_file.parents):
                    continue
                if text_file.is_file() and not is_binary(text_file):
                    files.append(text_file)
    return files


def get_input_paths(input_args: list[str] | None) -> list[Path]:
    from loguru import logger

    if not input_args:
        return [Path.cwd()]
    paths = []
    for arg in input_args:
        path = Path(arg).resolve()
        if path.exists():
            paths.append(path)
        else:
            logger.warning(f"Path does not exist: {arg}")
    return paths


def main():
    from multiprocessing import Pool
    from loguru import logger

    parser = argparse.ArgumentParser(
        description="Convert DOS/Windows line endings (CRLF) to Unix (LF)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="\nExamples:\n  %(prog)s file.txt\n  %(prog)s file1.txt file2.txt file3.txt\n  %(prog)s /path/to/folder\n  %(prog)s /path/to/folder file.txt\n  %(prog)s                    # Process current directory recursively\n\nSkip Directories: .git, __pycache__, .venv, venv, node_modules, .env, \n                  .pytest_cache, .tox, .mypy_cache, .coverage, dist, build\n        ",
    )
    parser.add_argument("paths", nargs="*", help="Files or folders to process (default: current directory)")
    parser.add_argument("-q", "--quiet", action="store_true", help="Suppress output messages")
    parser.add_argument("-v", "--verbose", action="store_true", help="Show detailed output for each file")
    args = parser.parse_args()
    input_paths = get_input_paths(args.paths if args.paths else None)
    if not input_paths:
        logger.error("No valid paths provided")
        return 1
    files_to_process = find_text_files(input_paths)
    if not files_to_process:
        if not args.quiet:
            print("No text files found to process")
        return 0
    if not args.quiet and (not args.verbose):
        print(f"Processing {len(files_to_process)} file(s) with {args.jobs} worker(s)...")
    converted_count = 0
    skipped_count = 0
    error_count = 0
    try:
        with Pool(processes=MAX_WORKERS) as pool:
            results = pool.map(convert_file, files_to_process)
        for path, success, message in results:
            if args.verbose:
                status = "✓" if success else "✗"
                print(f"{status} {path}: {message}")
            if success:
                if "Converted" in message:
                    converted_count += 1
                else:
                    skipped_count += 1
            else:
                error_count += 1
        if not args.quiet:
            print()
            print(f"Converted: {converted_count} file(s)")
            print(f"Already Unix format: {skipped_count} file(s)")
            if error_count > 0:
                logger.warning(f"Errors: {error_count} file(s)")
        return 0 if error_count == 0 else 1
    except KeyboardInterrupt:
        logger.error("\nInterrupted by user")
        return 130
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
