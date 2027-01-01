#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Sort a fuzzy-hash similarity JSON report by score, in place, descending.

## Goal
Load a JSON document containing a "pairs" array of similarity entries (algorithm, file1, file2, similarity_score), sort the pairs by score from highest to lowest, and rewrite the same file.

## Interface
- Pair: dataclass with slots=True and fields in order: algorithm: str, file1: str, file2: str, similarity_score: int.
- load_pairs(path: Path) -> list[Pair]: json.loads of the utf-8 text; builds Pair(**item) for each entry of data["pairs"].
- sort_pairs(pairs: list[Pair], reverse: bool = False) -> list[Pair]: sorted by similarity_score; callers pass reverse=True for descending.
- write_output(pairs: list[Pair], path: Path) -> None: writes a document with "errors": [], "files": len(pairs), and "pairs" as a list of dicts with the four fields each; json.dumps with indent=2 plus one trailing newline, utf-8, overwriting the input path.
- main() -> None. Entry: raise SystemExit(main()).

## Behavior & Invariants
- CLI: exactly one positional argument, the report path. Wrong argument count logs "Usage: python sort_json.py <input.json>" via loguru and exits 1; nonexistent path logs "File not found: {path}" and exits 1.
- Sorting is stable for equal scores; the original file is replaced in place (same path), not copied.
- On success logs info "Sorted {n} pairs in-place"; exit code 0.

## Constraints
Stdlib: __future__ annotations, dataclasses, json, pathlib, sys, typing.TYPE_CHECKING. Third-party: loguru (logger.error/info), imported inside main. Termux shebang.

## Known Issues
The rewritten "files" field holds the pair count rather than a distinct-file count (kept as specified). Entry line double-wrapped main in SystemExit so success exited 1; fixed entry exits 0.
"""

from __future__ import annotations
from dataclasses import dataclass
import json
from pathlib import Path
import sys
from typing import TYPE_CHECKING


@dataclass(slots=True)
class Pair:
    algorithm: str
    file1: str
    file2: str
    similarity_score: int


def load_pairs(path: Path) -> list[Pair]:

    data = json.loads(path.read_text(encoding="utf-8"))
    return [Pair(**item) for item in data["pairs"]]


def sort_pairs(pairs: list[Pair], reverse: bool = False) -> list[Pair]:
    return sorted(pairs, key=lambda p: p.similarity_score, reverse=reverse)


def write_output(pairs: list[Pair], path: Path) -> None:

    output = {
        "errors": [],
        "files": len(pairs),
        "pairs": [
            {"algorithm": p.algorithm, "file1": p.file1, "file2": p.file2, "similarity_score": p.similarity_score}
            for p in pairs
        ],
    }
    text = json.dumps(output, indent=2)
    path.write_text(text + "\n", encoding="utf-8")


def main() -> None:

    import loguru

    if len(sys.argv) != 2:
        loguru.logger.error("Usage: python sort_json.py <input.json>")
        sys.exit(1)
    input_path = Path(sys.argv[1])
    if not input_path.exists():
        loguru.logger.error(f"File not found: {input_path}")
        sys.exit(1)
    pairs = load_pairs(input_path)
    sorted_pairs = sort_pairs(pairs, reverse=True)
    write_output(sorted_pairs, input_path)
    loguru.logger.info(f"Sorted {len(sorted_pairs)} pairs in-place")


if __name__ == "__main__":
    raise SystemExit(main())
