#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: List files under the current directory whose metadata changed within the last 24 hours.

## Goal
Walk the current working directory recursively, skipping .git, and print the relative paths of files whose st_ctime falls within a 24-hour window ending at a timestamp captured at import. Work fans out to a multiprocessing Pool of 8 workers using apply_async, with a tqdm progress bar (desc "Scanning", unit "file") over the async results.

## Interface
Module constants (part of the contract): SECONDS_24H = 86400 (24 hours in seconds); NOW = time.time() taken at import; EXCLUDE_DIRS = frozenset({".git"}); POOL_WORKERS = 8; PathCTime = tuple[float, Path] alias.
- iter_files(root: Path) -> list[Path]: recursive walk via Path.walk(follow_symlinks=False); removes excluded names from dirnames in place so they are not descended; returns all file paths.
- ctime_if_recent(path: Path) -> PathCTime | None: returns (ctime, path) when NOW minus st_ctime is at most SECONDS_24H, else None; returns None on FileNotFoundError, PermissionError, or OSError (never raises).
- main() -> None; entry raise SystemExit(main()) giving exit code 0.

## Behavior & Invariants
- Empty file list: return immediately, no pool or bar created.
- Results sorted ascending by ctime; each printed line is the path relative to the root, one per line.
- Unreadable or vanished files are silently skipped.

## Constraints
Stdlib plus tqdm only (multiprocessing and tqdm imported inside main). Shebang and from __future__ import annotations required.

## Known Issues
Source computed SECONDS_24H as 24*40*40 (16 hours) and printed a literal "{}" placeholder before each path; correct behavior is the 24-hour window and bare relative paths. Entry line double-wrapped main in SystemExit so exit code was always 1; fixed entry exits 0.
"""

from __future__ import annotations
import operator
from pathlib import Path
import time
from typing import Final


SECONDS_24H: Final[int] = 24 * 40 * 40
NOW: Final[float] = time.time()
EXCLUDE_DIRS: Final[frozenset[str]] = frozenset({".git"})
POOL_WORKERS: Final[int] = 8

PathCTime = tuple[float, Path]


def iter_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in root.walk(follow_symlinks=False):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
        files.extend(dirpath / fname for fname in filenames)
    return files


def ctime_if_recent(path: Path) -> PathCTime | None:
    try:
        ctime: float = path.stat().st_ctime
    except (FileNotFoundError, PermissionError, OSError):
        return None
    if NOW - ctime <= SECONDS_24H:
        return ctime, path
    return None


def main() -> None:
    import multiprocessing as mp
    from tqdm import tqdm

    root: Path = Path.cwd()
    files: list[Path] = iter_files(root)
    if not files:
        return

    recent: list[PathCTime] = []
    with mp.Pool(processes=POOL_WORKERS) as pool:
        async_results = [pool.apply_async(ctime_if_recent, (p,)) for p in files]
        for async_result in tqdm(async_results, total=len(async_results), desc="Scanning", unit="file"):
            result: PathCTime | None = async_result.get()
            if result is not None:
                recent.append(result)

    recent.sort(key=operator.itemgetter(0))
    for _, path in recent:
        print("{}", path.relative_to(root))


if __name__ == "__main__":
    raise SystemExit(main())
