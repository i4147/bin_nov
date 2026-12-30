#!/data/data/com.termux/files/usr/bin/env python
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
