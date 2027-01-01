#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement move_tests_dirs.py, which relocates every tests directory from the user's site-packages tree into a backup tree, preserving relative structure, with parallel workers and a dry-run flag.

## Goal
Find directories named tests under SRC, move each to the same relative path under DEST, skipping excluded package trees, using a starmap pool of 8 workers and loguru logging. The flag -d in argv enables dry-run.

## Interface
Constants:
- _RGLIB_SKIP_DIRS and rglob(root, pattern="*", skip_dirs=None): the shared helper contract.
- MAX_WORKERS: Final[int] = 8.
- SRC: Final[Path] = the user's .local/lib/python3.12/site-packages under Path.home().
- DEST: Final[Path] = tmp/tests_dirs under Path.home().
- EXCLUDED: Final tuple ("numpy", "pandas", "scipy", "numba").
- DRY_RUN: Final[bool] evaluated at import time as "-d" in sys.argv.
- MoveResult(NamedTuple) fields: path: Path, success: bool, message: str.
Functions:
- _is_excluded(path: Path) -> bool: True when any EXCLUDED name appears in path.parts.
- move_tests_folder(tests_path: Path, base_src: Path, base_dst: Path, dry_run: bool = DRY_RUN) -> MoveResult.
- move_tests_recursive(source_dir: Path = SRC, destination_dir: Path = DEST, dry_run: bool = DRY_RUN) -> int.
- main() -> None: just calls move_tests_recursive(). Entry raise SystemExit(main()).
loguru and multiprocessing.pool.Pool are imported inside move_tests_recursive.

## Behavior & Invariants
- Discovery: rglob(source.resolve(), "tests") filtered to directories that are not excluded.
- Nothing found: log info "No 'tests' folders found." and return 0.
- Otherwise log the found count, the source, and the destination; create DEST (parents, exist_ok) unless dry-run; build (tests_path, source, destination, dry_run) jobs and run them through Pool(8).starmap.
- Per job: excluded or failing paths produce success False with messages "excluded path: {path}" and "error moving {path}: {e}"; dry-run produces success True "will move: {src} -> {dst}"; real moves mkdir the destination parent (parents, exist_ok) then shutil.move, message "moved: {src} -> {dst}". The destination is base_dst joined with the path relative to base_src (parent directories plus the tests folder name).
- Results: log info per success, warning per failure; finish with info "✓ Successfully moved {moved}/{found} directories"; return the moved count.

## Constraints
- ; no from __future__ import. Stdlib: fnmatch.fnmatchcase, os, pathlib, shutil, sys, typing (Final, NamedTuple), multiprocessing.pool. Third-party: loguru (logger.info and logger.warning with brace-style formatting). No dh; no argparse (a bare -d scan of sys.argv).
"""

from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import sys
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
SRC: Final[Path] = Path.home() / ".local" / "lib" / "python3.12" / "site-packages"
DEST: Final[Path] = Path.home() / "tmp" / "tests_dirs"
EXCLUDED: Final[tuple[str, ...]] = ("numpy", "pandas", "scipy", "numba")
DRY_RUN: Final[bool] = "-d" in sys.argv


class MoveResult(NamedTuple):
    path: Path
    success: bool
    message: str


def _is_excluded(path: Path) -> bool:
    parts: tuple[str, ...] = path.parts
    return any(name in parts for name in EXCLUDED)


def move_tests_folder(tests_path: Path, base_src: Path, base_dst: Path, dry_run: bool = DRY_RUN) -> MoveResult:
    if _is_excluded(tests_path):
        return MoveResult(tests_path, False, f"excluded path: {tests_path}")

    try:
        relative_path: Path = tests_path.relative_to(base_src)
        dst_path: Path = base_dst / relative_path.parent / tests_path.name

        if dry_run:
            return MoveResult(tests_path, True, f"will move: {tests_path} -> {dst_path}")

        dst_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(tests_path), str(dst_path))
        return MoveResult(tests_path, True, f"moved: {tests_path} -> {dst_path}")
    except Exception as e:
        return MoveResult(tests_path, False, f"error moving {tests_path}: {e}")


def move_tests_recursive(source_dir: Path = SRC, destination_dir: Path = DEST, dry_run: bool = DRY_RUN) -> int:
    from multiprocessing.pool import Pool
    from loguru import logger

    source: Path = source_dir.resolve()
    destination: Path = destination_dir

    tests_folders: list[Path] = [p for p in rglob(source, "tests") if p.is_dir() and not _is_excluded(p)]

    if not tests_folders:
        logger.info("No 'tests' folders found.")
        return 0

    logger.info("Found {} 'tests' folder(s) to move", len(tests_folders))
    logger.info("Source: {}", source)
    logger.info("Destination: {}", destination)

    if not dry_run:
        destination.mkdir(parents=True, exist_ok=True)

    jobs: list[tuple[Path, Path, Path, bool]] = [
        (tests_path, source, destination, dry_run) for tests_path in tests_folders
    ]

    moved_count: int = 0
    with Pool(processes=MAX_WORKERS) as pool:
        for result in pool.starmap(move_tests_folder, jobs):
            if result.success:
                logger.info("{}", result.message)
                moved_count += 1
            else:
                logger.warning("{}", result.message)

    logger.info("✓ Successfully moved {}/{} directories", moved_count, len(tests_folders))
    return moved_count


def main() -> None:
    move_tests_recursive()


if __name__ == "__main__":
    raise SystemExit(main())
