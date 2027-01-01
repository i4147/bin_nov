#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: List every regular file under the current directory larger than a size threshold, default 1 MiB.

## Interface
- Module constants: THRESHOLD = 1024 * 1024 (bytes); cwd = Path.cwd().
- def get_filez(root_dir: str | Path): generator of Paths. If root is a directory, walk it top-down with os.walk; prune subdirectories that dh.should_skip rejects and any whose resolved path was already visited (symlink-loop guard); yield each file path not skipped. If root is not a directory, yield root itself.
- def process_file(path: Path, threshold: int = THRESHOLD) -> None: stat the file; when its size exceeds the threshold print "{path relative to cwd} : {fsz(size)}".
- def main() -> None: optional sys.argv[1] is the threshold in MiB (int multiplied out); iterate get_filez(cwd), skip symlinks, process the rest. Entry is a plain raise SystemExit(main()) with main returning None, so exit status 0.

## Behavior
Symlinks are never reported. Skipped/ignored paths follow the dh.should_skip conventions. Relative paths in the output are relative to the starting directory.

## Constraints
; from __future__ import annotations; stdlib os.walk, pathlib, sys; dh.fsz for human-readable sizes and dh.should_skip for ignore rules.

## Known Issues
The source calls should_skip without importing it, so any walk dies with NameError. The fixed module must import should_skip from dh; the filtering behavior above is the intended one.
"""

from __future__ import annotations
from os import walk as os_walk
from pathlib import Path
import sys

from dh import fsz, should_skip


def get_filez(root_dir: str | Path):

    visited_dirs: set[Path] = set()
    root_dir = Path(root_dir)
    if root_dir.is_dir():
        for dirpath, dirnames, filenames in os_walk(root_dir, topdown=True):
            base_path = Path(dirpath)
            for dirname in list(dirnames):
                full_path = base_path / dirname
                resolved_path = full_path.resolve()
                if should_skip(full_path) or resolved_path in visited_dirs:
                    dirnames.remove(dirname)
                visited_dirs.add(resolved_path)
            for filename in filenames:
                path = Path(dirpath) / filename
                if not should_skip(path):
                    yield path
    else:
        yield root_dir


THRESHOLD = 1024 * 1024
cwd = Path.cwd()


def process_file(path: Path, threshold: int = THRESHOLD) -> None:
    sz = path.stat().st_size
    path = Path(path)
    if sz > threshold:
        print(f"{path.relative_to(cwd)} : {fsz(sz)}")


def main() -> None:
    threshold = int(sys.argv[1]) * 1024 * 1024 if len(sys.argv) > 1 else THRESHOLD
    for path in get_filez(cwd):
        if not path.is_symlink():
            process_file(path, threshold)


if __name__ == "__main__":
    raise SystemExit(main())
