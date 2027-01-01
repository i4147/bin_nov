#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux command-line tool that recursively swaps the "import re" line for "import regex as re" (or the reverse) in every Python file under the current working directory.

## Goal
A bulk source-refactoring utility for Termux/Android. It scans the current working directory recursively for *.py files and rewrites the first matching import line in each: forward mode turns a line starting with "import re" (followed by a word boundary) into "import regex as re"; reverse mode (via -r) does the opposite. Work is distributed over a fixed pool of 8 processes, and progress plus per-file results are logged with loguru. The process always exits 0.

## Interface
Constants (part of the contract):
- POOL_WORKERS = 8.
- POOL_METHODS = ("map", "starmap", "imap_unordered", "apply_async").
- NORMAL_IMPORT and REGEX_IMPORT: anchored regex patterns matching "import re" and "import regex as re" respectively at the start of a line with a trailing word boundary.
- Type aliases: FileResult (a message string, or None when nothing changed) and UpdateTask (a (Path, reverse_bool) pair).

Functions:
- rglob(root, pattern="*", skip_dirs=None): scandir-based recursive fnmatch glob. Never follows symlinks; skips a fixed set of heavy directories (version-control dirs, __pycache__, tool caches, virtualenvs, node_modules, site-packages, dist, build, target, IDE dirs, __pypackages__, .gradle); an OSError while listing a directory silently drops that subtree; a pattern containing a slash delegates to pathlib rglob.
- get_pyfiles(root: Path) -> list[Path]: every *.py below root that is a regular file.
- update_file(file_path: Path, reverse: bool = False) -> FileResult.
- _update_file_tuple(task: UpdateTask) -> FileResult: unpacks the pair and calls update_file.
- _run_pool(tasks: Sequence[UpdateTask], method: str) -> list[FileResult].
- parse_args() -> argparse.Namespace.
- main() -> int.

CLI (argparse): -r/--reverse (store_true): reverse the replacement (regex-as-re back to re). --pool-method: choices POOL_METHODS, default "map": which multiprocessing Pool dispatch method to use.

## Behavior & Invariants
- update_file reads the file as UTF-8 preserving original line endings; only the FIRST line matching the active pattern is substituted; every other line passes through unchanged.
- Read or write failure (OSError) yields the message "Error processing <path>: <exc>" instead of raising; a file with no match yields None.
- _run_pool creates multiprocessing.pool.Pool(processes=8) and supports all four methods with identical results (map over tuple tasks, starmap of update_file, imap_unordered collected into a list, or one apply_async per task with all get() results collected); an unknown method raises ValueError.
- main: logs "Scanning <N> files..."; with no files it logs "Task complete. Files modified: 0" and returns 0; otherwise it runs the pool, logs every non-None result, and logs "Task complete. Files modified: <N>". The return value is always 0.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; start with from __future__ import annotations.
- Stdlib plus loguru only: argparse, collections.abc (Sequence), fnmatch (fnmatchcase), os, pathlib, re, typing (Final, TypeAlias). multiprocessing.pool (Pool, AsyncResult) imported inside _run_pool; loguru imported inside main.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
from typing import Final, TypeAlias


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


POOL_WORKERS: Final[int] = 8
POOL_METHODS: Final[tuple[str, ...]] = ("map", "starmap", "imap_unordered", "apply_async")

NORMAL_IMPORT: Final[str] = r"^import re\b"
REGEX_IMPORT: Final[str] = r"^import regex as re\b"

FileResult: TypeAlias = str | None
UpdateTask: TypeAlias = tuple[Path, bool]


def get_pyfiles(root: Path) -> list[Path]:
    return [p for p in rglob(root, "*.py") if p.is_file()]


def update_file(file_path: Path, reverse: bool = False) -> FileResult:
    try:
        lines = file_path.read_text(encoding="utf-8").splitlines(keepends=True)
    except OSError as exc:
        return f"Error processing {file_path}: {exc}"

    new_lines: list[str] = []
    changed = False
    search_pat = REGEX_IMPORT if reverse else NORMAL_IMPORT
    replacement = "import re" if reverse else "import regex as re"

    for line in lines:
        if not changed and re.match(search_pat, line):
            new_lines.append(re.sub(search_pat, replacement, line))
            changed = True
        else:
            new_lines.append(line)

    if not changed:
        return None

    try:
        file_path.write_text("".join(new_lines), encoding="utf-8")
    except OSError as exc:
        return f"Error processing {file_path}: {exc}"

    return f"Updated: {file_path}"


def _update_file_tuple(task: UpdateTask) -> FileResult:
    path, reverse = task
    return update_file(path, reverse)


def _run_pool(tasks: Sequence[UpdateTask], method: str) -> list[FileResult]:
    from multiprocessing.pool import AsyncResult, Pool

    with Pool(processes=POOL_WORKERS) as pool:
        if method == "map":
            return pool.map(_update_file_tuple, tasks)

        if method == "starmap":
            return pool.starmap(update_file, tasks)

        if method == "imap_unordered":
            return list(pool.imap_unordered(_update_file_tuple, tasks))

        if method == "apply_async":
            async_results: list[AsyncResult[FileResult]] = [
                pool.apply_async(_update_file_tuple, (task,)) for task in tasks
            ]
            return [result.get() for result in async_results]

    raise ValueError(f"Unsupported pool method: {method}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Recursively swap 'import re' with 'import regex as re'")
    parser.add_argument("-r", "--reverse", action="store_true", help="Reverse the replacement (regex as re -> re)")
    parser.add_argument(
        "--pool-method", choices=POOL_METHODS, default="map", help="Multiprocessing pool method to use for updates."
    )
    return parser.parse_args()


def main() -> int:
    from loguru import logger

    args: argparse.Namespace = parse_args()
    reverse: bool = bool(args.reverse)
    pool_method: str = args.pool_method

    cwd = Path.cwd()
    py_files = get_pyfiles(cwd)
    logger.info(f"Scanning {len(py_files)} files...")

    tasks: list[UpdateTask] = [(path, reverse) for path in py_files]
    if not tasks:
        logger.info("Task complete. Files modified: 0")
        return 0

    results = _run_pool(tasks, pool_method)
    updates: list[str] = [r for r in results if r is not None]
    for msg in updates:
        logger.info(msg)

    logger.info(f"Task complete. Files modified: {len(updates)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
