#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Prettier batch formatter that discovers web-source files under the current directory, formats them in an 8-process pool, and moves failures into a sibling error folder.

## Interface
Constants:
- MAX_WORKERS = 8; PRETTIER_TIMEOUT_SECONDS = 900; ERROR_DIR_NAME = "error".
- EXTENSIONS = (".js", ".css", ".html", ".json", ".mjs", ".cjs", ".ts", ".jsx", ".tsx", ".tsm", ".jsm").
- EXCLUDE_PATTERNS = (".min.js", ".min.css", ".d.ts") — file-name suffix exclusions.
- FormatResult(NamedTuple): path: Path; success: bool; error_msg: str | None.

Functions:
- should_format(path: Path) -> bool: the suffix is in EXTENSIONS and the file name does not end with any exclusion pattern.
- get_files_to_format(cwd: Path) -> list[Path]: rglob(cwd, "*") restricted to files; any path containing an "error" directory component is skipped; then the should_format filter.
- unique_path(path: Path) -> Path: returns the path when it does not exist, else the first unused "<stem>_<n><suffix>" with n starting at 1.
- move_to_error_folder(path: Path) -> Path | None: creates "<parent>/error" (exist_ok), picks a unique destination, moves the file with shutil.move; any failure logs via loguru ("Failed to move {} to {}: {}") and returns None.
- format_file(path: Path) -> FormatResult: runs prettier --write on the path with captured text output, a 900-second timeout, and check disabled; returncode 0 means success; a nonzero code yields failure with the stderr text, else the stdout text, else "Unknown error"; any exception (timeout, missing executable) yields failure with str(e).
- process_file_wrapper(path: Path) -> FormatResult: formats the file, and on failure moves it into the error folder before returning; the result still names the ORIGINAL path.
- main() -> None.

## Behavior & Invariants
- Scanning uses the corpus-standard rglob (scandir-based recursive fnmatch, no symlink following, heavy-directory skip list, per-subtree OSError tolerance).
- main: scan Path.cwd(); when nothing is found, log "No files found to format." (info) and return; otherwise log "<N> files found"; a multiprocessing.pool.Pool with exactly 8 processes iterates process_file_wrapper via imap_unordered; each success logs "✅ Formatted: <file name>"; each failure logs "❌ Error: <file name> | Reason: <message>"; the run ends with "Summary: <x> success, <y> errors."
- loguru and multiprocessing.pool.Pool are imported lazily inside functions/main.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python. NOTE: this module has NO from __future__ import annotations; keep it absent.
- Stdlib: fnmatch, os, pathlib, shutil, subprocess, typing (Final, NamedTuple). Third-party: loguru (imported lazily). External executable: prettier must be available on PATH.
"""

from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import subprocess
from typing import Final, NamedTuple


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


MAX_WORKERS: Final[int] = 8
PRETTIER_TIMEOUT_SECONDS: Final[int] = 900
ERROR_DIR_NAME: Final[str] = "error"

EXTENSIONS: Final[tuple[str, ...]] = (
    ".js",
    ".css",
    ".html",
    ".json",
    ".mjs",
    ".cjs",
    ".ts",
    ".jsx",
    ".tsx",
    ".tsm",
    ".jsm",
)

EXCLUDE_PATTERNS: Final[tuple[str, ...]] = (".min.js", ".min.css", ".d.ts")


class FormatResult(NamedTuple):
    path: Path
    success: bool
    error_msg: str | None


def should_format(path: Path) -> bool:
    if path.suffix not in EXTENSIONS:
        return False
    return all(not path.name.endswith(p) for p in EXCLUDE_PATTERNS)


def get_files_to_format(cwd: Path) -> list[Path]:
    files: list[Path] = []
    for path in rglob(cwd, "*"):
        if path.is_dir():
            continue
        if ERROR_DIR_NAME in path.parts:
            continue
        if should_format(path):
            files.append(path)
    return files


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem: str = path.stem
    suffix: str = path.suffix
    parent: Path = path.parent
    counter: int = 1
    while True:
        candidate: Path = parent / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def move_to_error_folder(path: Path) -> Path | None:
    from loguru import logger

    error_dir: Path = path.parent / ERROR_DIR_NAME
    error_dir.mkdir(exist_ok=True)
    dest: Path = unique_path(error_dir / path.name)
    try:
        shutil.move(str(path), str(dest))
        return dest
    except Exception as e:
        logger.error("Failed to move {} to {}: {}", path, dest, e)
        return None


def format_file(path: Path) -> FormatResult:
    try:
        result: subprocess.CompletedProcess[str] = subprocess.run(
            ["prettier", "--write", str(path)],
            capture_output=True,
            text=True,
            timeout=PRETTIER_TIMEOUT_SECONDS,
            check=False,
        )
        if result.returncode == 0:
            return FormatResult(path, True, None)
        return FormatResult(path, False, result.stderr or result.stdout or "Unknown error")
    except Exception as e:
        return FormatResult(path, False, str(e))


def process_file_wrapper(path: Path) -> FormatResult:
    result: FormatResult = format_file(path)
    if not result.success:
        move_to_error_folder(result.path)
    return result


def main() -> None:
    from multiprocessing.pool import Pool
    from loguru import logger

    cwd: Path = Path.cwd()
    files: list[Path] = get_files_to_format(cwd)

    if not files:
        logger.info("No files found to format.")
        return

    logger.info("{} files found", len(files))

    success_count: int = 0
    error_count: int = 0

    with Pool(processes=MAX_WORKERS) as pool:
        for result in pool.imap_unordered(process_file_wrapper, files):
            if result.success:
                logger.info("✅ Formatted: {}", result.path.name)
                success_count += 1
            else:
                logger.error("❌ Error: {} | Reason: {}", result.path.name, result.error_msg)
                error_count += 1

    logger.info("Summary: {} success, {} errors.", success_count, error_count)


if __name__ == "__main__":
    raise SystemExit(main())
