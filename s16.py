#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement s16.py, a Termux CLI that splits large text files into numbered chunks below a size limit.

## Goal
Split text files into parts of at most CHUNKSIZE characters, breaking at newlines or whitespace when possible, writing sibling files named "<stem>_<zero-padded index><suffix>". Previously generated parts are never re-split.

## Interface
Constants: CHUNKSIZE = 15850.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips the fixed set of VCS/cache/venv/node_modules/build dirs; slashed patterns delegate to Path.rglob.
- split_at_boundary(text: str, max_size: int) -> tuple[str, str]: the whole text and an empty remainder when it fits; else split just after the last newline found within the first max_size plus one characters (when that position is positive); else after the last whitespace character within max_size (scanning backwards); else a hard cut at exactly max_size.
- process_file(path: Path) -> None; get_files(path: Path) -> list[Path]; main() -> int; entry under the main guard via raise SystemExit(main()).

## Behavior & Invariants
- process_file reads the file as UTF-8; an empty file is left alone. It first counts the chunks to compute the zero-pad width (the digit count of the last index, at least 3), then writes each chunk via with_stem to "<stem>_<index><suffix>" with UTF-8 text. Any exception prints "An error occurred during file splitting: <error>" once for the file.
- get_files returns walked files whose stem does not end with an underscore plus three digits (parts _000 through _999), so outputs are excluded on re-runs.
- main(): argv paths are used as given (files appended directly, directories expanded through get_files); with no arguments the current directory is expanded; a single file is processed directly then the process exits 0; multiple files are processed through dh.mpf_map(process_file, files) (multiprocessing map); the function returns 0.

## Constraints
Termux shebang; from __future__ import annotations; stdlib (fnmatch, os, pathlib, sys) plus dh.mpf_map (applies a function over an iterable in parallel worker processes).
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys

from dh import mpf_map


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


CHUNKSIZE = 15_850


def split_at_boundary(text: str, max_size: int) -> tuple[str, str]:
    if len(text) <= max_size:
        return text, ""
    newline_pos = text.rfind("\n", 0, max_size + 1)
    if newline_pos > 0:
        split_pos = newline_pos + 1
        return text[:split_pos], text[split_pos:]
    whitespace_pos = -1
    for index in range(max_size, 0, -1):
        if text[index - 1].isspace():
            whitespace_pos = index
            break
    if whitespace_pos > 0:
        return text[:whitespace_pos], text[whitespace_pos:]
    return text[:max_size], text[max_size:]


def process_file(path: Path) -> None:
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
        if not text:
            return
        remaining = text
        chunk_count = 0
        while remaining:
            chunk, remaining = split_at_boundary(remaining, CHUNKSIZE)
            chunk_count += 1
        padding_width = max(3, len(str(chunk_count - 1)))
        remaining = text
        part_num = 0
        while remaining:
            chunk, remaining = split_at_boundary(remaining, CHUNKSIZE)
            suffix = str(part_num).zfill(padding_width)
            outpath = path.with_stem(f"{path.stem}_{suffix}")
            outpath.write_text(chunk, encoding="utf-8")
            part_num += 1
    except Exception as error:
        print(f"An error occurred during file splitting: {error}")


def get_files(path: Path) -> list[Path]:
    return [
        file
        for file in rglob(path, "*")
        if file.is_file() and not file.stem.endswith(tuple(f"_{number:03d}" for number in range(1000)))
    ]


def main() -> int:
    cwd = Path.cwd()
    args = sys.argv[1:]
    files: list[Path] = []
    if args:
        for argument in args:
            path = Path(argument)
            if path.is_file():
                files.append(path)
            elif path.is_dir():
                files.extend(get_files(path))
    else:
        files = get_files(cwd)
    if len(files) == 1:
        process_file(files[0])
        sys.exit(0)
    elif files:
        mpf_map(process_file, files)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
