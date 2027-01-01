#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Split a list of movie URLs into one text file per movie, keyed by the series segment of each URL.

## Goal
Read a text file of URLs (one per line), group them by movie name extracted from the path segment following the "series" segment, and write each group to split_movies/{movie_name}.txt next to the input file.

## Interface
- safe_filename(name: str) -> str: URL-unquote, strip; replace every character forbidden in filenames (colon, double quote, slash, backslash, pipe, question mark, asterisk, angle brackets) and every control character (chr 0 through 31) with "_"; strip leading and trailing spaces and dots; empty result becomes "unknown_movie".
- extract_movie_name(url: str) -> str | None: split the URL on "/"; locate the segment exactly equal to "series"; the next segment is the movie name, returned URL-unquoted. No "series" segment or nothing after it returns None.
- main() -> None. Entry: raise SystemExit(main()), exit code 0 on success.

## Behavior & Invariants
- CLI: one positional input file. Missing argument prints "Usage: python {script basename} movies.txt" and exits 1; non-file path prints "Error: file not found: {path}" and exits 1.
- Lines are stripped; blank lines skipped. A URL with no extractable name prints "Skipping invalid URL on line {n}: {url}" and is dropped.
- Grouping preserves first-appearance order of movie names (dict) and the original URL order within each group.
- Output directory {input parent}/split_movies created with exist_ok; each output file is UTF-8 containing the group URLs joined by newlines plus one trailing newline. Per group prints "Saved {n} URL(s) to {path}"; afterwards prints a blank line and "Finished: {count} movie(s) processed."

## Constraints
Stdlib only: __future__ annotations, pathlib, re, sys, urllib.parse.unquote. Termux shebang.
"""

from __future__ import annotations
from pathlib import Path
import re
import sys
from urllib.parse import unquote


def safe_filename(name: str) -> str:
    name = unquote(name).strip()
    name = re.sub(r'[<>:"/\\|?*\x00-\x1F]', "_", name)
    return name.strip(" .") or "unknown_movie"


def extract_movie_name(url: str) -> str | None:
    parts = url.split("/")
    try:
        series_index = parts.index("series")
        movie_name = parts[series_index + 1]
    except (ValueError, IndexError):
        return None
    return unquote(movie_name)


def main() -> None:
    if len(sys.argv) < 2:
        print(f"Usage: python {Path(sys.argv[0]).name} movies.txt")
        sys.exit(1)
    input_file = Path(sys.argv[1])
    if not input_file.is_file():
        print(f"Error: file not found: {input_file}")
        sys.exit(1)
    movies: dict[str, list[str]] = {}
    with input_file.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            url = line.strip()
            if not url:
                continue
            movie_name = extract_movie_name(url)
            if movie_name is None:
                print(f"Skipping invalid URL on line {line_number}: {url}")
                continue
            movies.setdefault(movie_name, []).append(url)
    output_directory = input_file.parent / "split_movies"
    output_directory.mkdir(exist_ok=True)
    for movie_name, urls in movies.items():
        output_file = output_directory / f"{safe_filename(movie_name)}.txt"
        with output_file.open("w", encoding="utf-8") as file:
            file.write("\n".join(urls))
            file.write("\n")
        print(f"Saved {len(urls)} URL(s) to {output_file}")
    print(f"\nFinished: {len(movies)} movie(s) processed.")


if __name__ == "__main__":
    raise SystemExit(main())
