#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement word_freq_counter.py, a Termux script that counts lowercase word frequencies across text files in parallel and saves sorted results to counter.json.

## Goal
Scan the current directory's non-binary files, count words matching lowercase letter runs, merge counts from worker processes, and write a JSON report with metadata, word counts, a console summary, and a top-10 table.

## Interface
Constants: MAX_WORKERS = 8; WORD_PATTERN matches runs of lowercase ASCII letters at word boundaries; OUTPUT_FILE = Path("counter.json").
- process_file(path: Path) -> Counter[str]: reads UTF-8 ignoring errors, lowercases, finds WORD_PATTERN tokens, and updates a Counter; any exception logs a warning via loguru and returns an empty Counter; success logs a debug line with the word count.
- collect_text_files(directory: Path | None = None) -> list[Path]: defaults to Path.cwd(), returns dh.get_nobinary(directory) after printing "Found <n> text files to process".
- process_files_parallel(paths: list[Path]) -> Counter[str]: multiprocessing Pool of MAX_WORKERS with one apply_async per path; results are collected in input order, merged into a total Counter, and per-file exceptions are logged as errors.
- _now_isoformat() -> str: datetime.now().isoformat().
- save_results_json(counter: Counter[str], output_file: Path) -> None
- main() -> int; entry under the main guard via raise SystemExit(main()).

## Behavior & Invariants
- The JSON structure: {"metadata": {"total_words", "unique_words", "timestamp"}, "word_counts": {...}} where word_counts is sorted by descending count then ascending word, dumped with indent=2 and ensure_ascii=False, printing "Results saved to <path>".
- With no text files: log a warning, save an empty result file, and return 0.
- On success print "Analysis complete!", total and unique word counts, and a top-10 "most common" table between separator lines; the last line shows the absolute output path. Always returns 0.

## Constraints
Termux shebang; no __future__ import; stdlib (collections.Counter, datetime, json, pathlib, re, typing; multiprocessing.Pool and loguru imported where used) plus dh.get_nobinary (returns the non-binary, i.e. text, files under a directory) and loguru.
"""

from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any

from dh import get_nobinary


MAX_WORKERS: int = 8
WORD_PATTERN: re.Pattern[str] = re.compile(r"\b[a-z]+\b")
OUTPUT_FILE: Path = Path("counter.json")


def process_file(path: Path) -> Counter[str]:
    from loguru import logger

    word_counter: Counter[str] = Counter()
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            content: str = f.read()
        words: list[str] = WORD_PATTERN.findall(content.lower())
        word_counter.update(words)
        logger.debug(f"Processed {path.name}: {len(words)} words found")
    except Exception as e:
        logger.warning(f"Failed to process {path}: {e}")
    return word_counter


def collect_text_files(directory: Path | None = None) -> list[Path]:
    if directory is None:
        directory = Path.cwd()
    text_files: list[Path] = get_nobinary(directory)
    print(f"Found {len(text_files)} text files to process")
    return text_files


def process_files_parallel(paths: list[Path]) -> Counter[str]:
    from multiprocessing import Pool
    from loguru import logger

    total_counter: Counter[str] = Counter()
    with Pool(processes=MAX_WORKERS) as pool:
        async_results: list[Any] = [pool.apply_async(process_file, (path,)) for path in paths]
        for path, async_result in zip(paths, async_results):
            try:
                file_counter: Counter[str] = async_result.get()
                total_counter.update(file_counter)
                logger.debug(f"Completed processing {path.name}")
            except Exception as e:
                logger.error(f"Error processing {path}: {e}")
    return total_counter


def _now_isoformat() -> str:

    return datetime.now().isoformat()


def save_results_json(counter: Counter[str], output_file: Path) -> None:
    sorted_words: dict[str, int] = dict(sorted(counter.items(), key=lambda x: (-x[1], x[0])))
    results: dict[str, Any] = {
        "metadata": {"total_words": sum(counter.values()), "unique_words": len(counter), "timestamp": _now_isoformat()},
        "word_counts": sorted_words,
    }
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"Results saved to {output_file}")


def main() -> int:
    from loguru import logger

    directory: Path = Path.cwd()
    print(f"Starting word frequency analysis in {directory}")

    text_files: list[Path] = collect_text_files(directory)
    if not text_files:
        logger.warning("No text files found in the current directory!")
        save_results_json(Counter(), OUTPUT_FILE)
        return 0

    print(f"Processing {len(text_files)} files using parallel processing...")
    total_counter: Counter[str] = process_files_parallel(text_files)

    unique_words: int = len(total_counter)
    total_words: int = sum(total_counter.values())

    save_results_json(total_counter, OUTPUT_FILE)

    print("Analysis complete!")
    print(f"Total words found: {total_words}")
    print(f"Unique words found: {unique_words}")

    print("=" * 40)
    print("Top 10 Most Common Words:")
    print("-" * 40)
    for word, count in total_counter.most_common(10):
        print(f"{word:<20} {count:>8}")
    print("-" * 40)
    print(f"Full results saved to: {OUTPUT_FILE.absolute()}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
