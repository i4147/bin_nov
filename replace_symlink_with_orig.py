#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a tool that finds symlinks under the current directory and replaces each one with a real copy of its target, logging replacements and errors to text files.

## Goal
Scan the cwd recursively for symlinks; for each, delete the link and copy its target in place (copy2 for files, copytree for directories). Skips links inside a "bin" directory that point within the same bin directory, and targets ending in .so. Results are logged to replaced.txt and errors.txt in the cwd via loguru.

## Interface
- _RGLIB_SKIP_DIRS: the standard prune set: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive fnmatch walker that never follows symlinks and does not descend into symlinked directories, but must report symlink entries themselves as matches; prunes skip dirs; unreadable directories contribute nothing; patterns containing a slash delegate to Path.rglob.
- MAX_WORKERS: Final int = 8; REPLACED_LOG_NAME = "replaced.txt"; ERRORS_LOG_NAME = "errors.txt".
- ProcessResult: NamedTuple(status: str, msg: str) with status "replaced" or "error".
- process_symlink(symlink_path: Path) -> ProcessResult | None.
- main() -> None, exit 0.

## Behavior & Invariants
process_symlink:
- The target comes from readlink(); relative targets resolve against the link's parent; absolute targets are used as given.
- Silent skip (None) when the link's parent directory is named "bin" and the target resolves into that same directory, or when the target's suffix is ".so".
- A missing target returns ("error", "Target does not exist: {link} -> {target}").
- Otherwise unlink the link, then shutil.copytree for directory targets or shutil.copy2 otherwise; return ("replaced", "Replaced: {link} -> {target}"). Any exception returns ("error", "Failed to process {link}: {exc}").
Main flow:
- A Pool of MAX_WORKERS with imap_unordered; None results ignored; messages collected per status.
- No symlinks found: log "No symlinks found." and return.
- replaced.txt and errors.txt are each written (lines joined with newlines plus a trailing newline) only when their lists are nonempty; counts and file names are logged (info for replacements, error for failures).

## Known Issues
- The bundled rglob skipped every symlink entry before matching, so the scan could never find any symlink and the tool always reported none. Fixed behavior: symlink entries must appear in rglob results (symlinked directories still are not descended into).

## Constraints
- ; no __future__ import. stdlib: fnmatch.fnmatchcase, os, pathlib, shutil, typing (Final, NamedTuple); multiprocessing.pool.Pool and loguru imported lazily in main.
- Entry: raise SystemExit(main()).
"""

from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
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
REPLACED_LOG_NAME: Final[str] = "replaced.txt"
ERRORS_LOG_NAME: Final[str] = "errors.txt"


class ProcessResult(NamedTuple):
    status: str
    msg: str


def process_symlink(symlink_path: Path) -> ProcessResult | None:
    try:
        raw_target: Path = symlink_path.readlink()
        target_path: Path = raw_target if raw_target.is_absolute() else (symlink_path.parent / raw_target).resolve()

        if symlink_path.parent.name == "bin" and target_path.parent == symlink_path.parent:
            return None

        if target_path.suffix == ".so":
            return None

        if not target_path.exists():
            return ProcessResult("error", f"Target does not exist: {symlink_path} -> {target_path}")

        symlink_path.unlink()
        if target_path.is_dir():
            shutil.copytree(target_path, symlink_path)
        else:
            shutil.copy2(target_path, symlink_path)

        return ProcessResult("replaced", f"Replaced: {symlink_path} -> {target_path}")
    except Exception as e:
        return ProcessResult("error", f"Failed to process {symlink_path}: {e!s}")


def main() -> None:
    from multiprocessing.pool import Pool
    from loguru import logger

    current_dir: Path = Path.cwd()
    replaced_log: Path = current_dir / REPLACED_LOG_NAME
    errors_log: Path = current_dir / ERRORS_LOG_NAME

    logger.info("Scanning for symlinks...")
    symlinks: list[Path] = [p for p in rglob(current_dir, "*") if p.is_symlink()]

    if not symlinks:
        logger.info("No symlinks found.")
        return

    logger.info("Found {} symlinks. Processing in parallel...", len(symlinks))

    replaced_list: list[str] = []
    errors_list: list[str] = []

    with Pool(processes=MAX_WORKERS) as pool:
        for result in pool.imap_unordered(process_symlink, symlinks):
            if result is None:
                continue
            if result.status == "replaced":
                replaced_list.append(result.msg)
            elif result.status == "error":
                errors_list.append(result.msg)

    if replaced_list:
        replaced_log.write_text("\n".join(replaced_list) + "\n", encoding="utf-8")
        logger.info("Successfully replaced {} symlinks. Logged to {}", len(replaced_list), REPLACED_LOG_NAME)

    if errors_list:
        errors_log.write_text("\n".join(errors_list) + "\n", encoding="utf-8")
        logger.error("Encountered {} errors. Logged to {}", len(errors_list), ERRORS_LOG_NAME)


if __name__ == "__main__":
    raise SystemExit(main())
