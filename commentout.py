#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a CLI that comments out a 1-based inclusive line range of a source file in place, choosing a per-language comment prefix and streaming work through a multiprocessing pool.

## Goal
Given a file, a start line, and an optional end line (1-based, inclusive), prepend the language's comment prefix to exactly that range and atomically replace the file. Blank lines and lines already starting with the comment prefix are preserved as-is. Large files are handled by streaming 10,000-line chunks through a fixed worker pool. Every function carries a docstring and complete type hints.

## Interface
Constants: POOL_SIZE = 8, CHUNK_SIZE = 10_000, DEFAULT_COMMENT = "#", and COMMENT_MAP keyed by lowercased extension: .vim to a double quote, .lua and .sql to --, .py/.sh/.toml/.yml/.yaml/.rb to #, .js/.ts/.cpp/.c/.cs/.java to //.
- process_chunk(lines: Sequence[str], comment_char: str) -> list[str]: keep a line unchanged when its left-stripped form is empty or already starts with comment_char; otherwise prepend comment_char to the original line, preserving indentation.
- _parse_args(argv: Sequence[str]) -> tuple[Path, int, int | None]: argv is sys.argv-style with the program name first; length must be 3 or 4, else loguru error "Usage: python commentout.py <filename> <start_line> [end_line]" and SystemExit(1); argv[1] must exist, else "File {} not found." and exit 1; argv[2] and the optional argv[3] must parse as ints, else "Line numbers must be integers." and exit 1.
- _resolve_comment_char(file_path: Path) -> str: suffix lowercased and looked up in COMMENT_MAP; unknown extensions log a warning naming the extension and the default, then use DEFAULT_COMMENT.
- main(argv: Iterable[str] | None = None) -> int. Entry: raise SystemExit(main()).

## Behavior & Invariants
- The target end defaults to sys.maxsize when no end line is given.
- Open the input as UTF-8 with errors=ignore; write to a NamedTemporaryFile(delete=False) created in the file's own directory with UTF-8 encoding.
- Read CHUNK_SIZE lines per round with a readline loop, dropping the empty EOF markers. A chunk whose 1-based first-to-last indices intersect the target range is split into a prefix (lines before start), the target block, and a suffix; the block is commented by pool.apply_async(process_chunk, ...) whose result is fetched immediately, and prefix, commented block, and suffix are written in order. Non-intersecting chunks pass through unchanged.
- After the loop, os-replace the temp file onto the original, log info "Successfully processed {file} using '{comment}'", and return 0.
- Invariants: line count and order are preserved; only target-range lines gain a prefix; blank and already-commented lines inside the range stay untouched; a second run on the same range changes nothing.

## Constraints
; from __future__ import annotations. Stdlib: collections.abc, pathlib, sys, tempfile (NamedTemporaryFile), typing (Optional), multiprocessing (Pool with processes=POOL_SIZE, imported inside main). Third-party: loguru for all logging (imported inside the functions that use it).
"""

from __future__ import annotations
from collections.abc import Iterable, Sequence
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from typing import Optional


POOL_SIZE: int = 8
CHUNK_SIZE: int = 10_000
DEFAULT_COMMENT: str = "#"

COMMENT_MAP: dict[str, str] = {
    ".vim": '"',
    ".lua": "--",
    ".py": "#",
    ".sh": "#",
    ".toml": "#",
    ".yml": "#",
    ".yaml": "#",
    ".js": "//",
    ".ts": "//",
    ".cpp": "//",
    ".c": "//",
    ".cs": "//",
    ".java": "//",
    ".sql": "--",
    ".rb": "#",
}


def process_chunk(lines: Sequence[str], comment_char: str) -> list[str]:
    processed: list[str] = []
    line: str
    for line in lines:
        stripped: str = line.lstrip()
        if not stripped or stripped.startswith(comment_char):
            processed.append(line)
        else:
            processed.append(f"{comment_char}{line}")
    return processed


def _parse_args(argv: Sequence[str]) -> tuple[Path, int, int | None]:
    from loguru import logger

    if not 3 <= len(argv) <= 4:
        logger.error("Usage: python commentout.py <filename> <start_line> [end_line]")
        raise SystemExit(1)

    file_path: Path = Path(argv[1])
    if not file_path.exists():
        logger.error("File {} not found.", file_path)
        raise SystemExit(1)

    try:
        start_line: int = int(argv[2])
        end_line: int | None = int(argv[3]) if len(argv) == 4 else None
    except ValueError:
        logger.error("Line numbers must be integers.")
        raise SystemExit(1)

    return file_path, start_line, end_line


def _resolve_comment_char(file_path: Path) -> str:
    from loguru import logger

    ext: str = file_path.suffix.lower()
    comment_char: str | None = COMMENT_MAP.get(ext)
    if comment_char is None:
        logger.warning("Unknown extension {}. Using default '{}' as comment char.", ext, DEFAULT_COMMENT)
        return DEFAULT_COMMENT
    return comment_char


def main(argv: Iterable[str] | None = None) -> int:
    from multiprocessing import Pool
    from loguru import logger

    args: list[str] = list(argv) if argv is not None else sys.argv
    file_path: Path
    start_line: int
    end_line: int | None
    file_path, start_line, end_line = _parse_args(args)
    comment_char: str = _resolve_comment_char(file_path)

    target_end: int = end_line if end_line is not None else sys.maxsize

    temp_path: Path
    with (
        file_path.open("r", encoding="utf-8", errors="ignore") as infile,
        NamedTemporaryFile("w", delete=False, dir=file_path.parent, encoding="utf-8") as temp_file,
    ):
        temp_path = Path(temp_file.name)
        current_line_idx: int = 1

        with Pool(processes=POOL_SIZE) as pool:
            while True:
                raw: list[str] = [infile.readline() for _ in range(CHUNK_SIZE)]
                lines: list[str] = [line for line in raw if line]
                if not lines:
                    break

                chunk_start: int = current_line_idx
                chunk_end: int = current_line_idx + len(lines) - 1

                if chunk_start <= target_end and chunk_end >= start_line:
                    prefix_count: int = max(0, start_line - chunk_start)
                    suffix_start: int = max(0, target_end - chunk_start + 1) if end_line is not None else len(lines)
                    prefix: list[str] = lines[:prefix_count]
                    target_block: list[str] = lines[prefix_count:suffix_start]
                    suffix: list[str] = lines[suffix_start:]

                    async_result = pool.apply_async(process_chunk, (target_block, comment_char))
                    temp_file.writelines(prefix)
                    temp_file.writelines(async_result.get())
                    temp_file.writelines(suffix)
                else:
                    temp_file.writelines(lines)

                current_line_idx += len(lines)

    temp_path.replace(file_path)
    logger.info("Successfully processed {} using '{}'", file_path, comment_char)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
