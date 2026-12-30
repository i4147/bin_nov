#!/data/data/com.termux/files/usr/bin/env python
"""
Replace symlinks under the current directory with copies of their
targets: scan for symlinks, resolve each in a multiprocessing pool of
8 workers, skip `bin/` siblings and `.so` targets, and log replaced
and errored symlinks to `replaced.txt` and `errors.txt` via loguru.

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
