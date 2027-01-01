#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Persian word extractor that scans a directory or single file with a process pool, filters Persian-script words by length and stopwords, and writes unique words ordered by frequency to an output file.

## Goal
Termux CLI: given a source path (directory or file), extract Persian words from text files into DEFAULT_OUTPUT "fa.txt" (one word per line, most frequent first) and optionally print statistics.

## Interface
Constants: DEFAULT_OUTPUT "fa.txt"; DEFAULT_MIN_LENGTH 0; NLTK_OK True; PERSIAN_UNICODE_RANGE (Arabic block plus supplementary marks and ZWNJ); STOPWORDS (a set of common Persian function words); persian_pattern (compiled regex matching strings made solely of characters in that range).

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive fnmatch walk; never follows symlinks; skips names in the module skip set (.git, __pycache__, venvs, node_modules, caches and similar); unreadable directories are skipped silently; patterns containing a slash delegate to Path.rglob.
- _is_persian_word(word: str) -> bool: full match against persian_pattern.
- setup_logger(verbose: bool) -> Any: removes existing loguru handlers and adds sys.stdout at DEBUG (verbose) or INFO; returns the logger.
- is_valid_text_file(path: Path) -> bool: regular file, lowercase suffix in TEXT_EXT (from dh: collection of text-file suffixes such as ".txt"), nonzero size (OSError means False).
- read_file_content(path: Path) -> Optional[str]: tries utf-8, windows-1256, latin-1 with errors ignored; the first non-empty content wins; None when all fail.
- process_file(path_str: str, min_length: int, remove_stopwords: bool = False) -> list[str]: prints "processing <name>"; invalid or unreadable gives []; builds PersianTokenizer(remove_stopwords=..., keep_punctuation=False) (from persian_tokenizer), preprocesses and tokenizes filtered, then keeps words that are Persian, meet min_length and, when requested, are not in STOPWORDS; prints the list or "no match"; any exception is logged at debug level with the traceback and yields [].
- collect_files(directory: Path) -> list[str]: string paths of all files under directory via rglob.
- print_statistics(counter: Counter, file_count: int) -> None: banner "Extraction Statistics"; files processed, raw tokens (Counter.total), unique words; when NLTK_OK, builds an nltk FreqDist (deferred import from nltk.probability) and prints its N, B and top 10 words with counts.

CLI: positional source (str); -m/--min-length int default DEFAULT_MIN_LENGTH; -M/--max-length int default 0 (0 means no limit); -o/--output default DEFAULT_OUTPUT; -v/--verbose store_true enables debug logging; -s/--stats store_true prints statistics; -r/--remove-stopwords store_true filters built-in and NLTK stopwords. Entry: raise SystemExit(main()).

## Behavior & Invariants
The input path is expanduser plus resolved; nonexistent logs an error and exits 1. A file source is processed alone; a directory is collected. No files or no valid text files warns and exits 0. Files are processed in a multiprocessing Pool (MAX_WORKERS from dh, falling back to cpu_count when falsy) with imap_unordered chunksize 8, aggregating into one Counter. KeyboardInterrupt warns and exits 130. An empty result warns and exits 0. -M drops words longer than the limit before writing. Output is written utf-8, one word per line in Counter.most_common order; write failures log an error. Statistics print after writing when -s.

## Known Issues
The original declared -v and -s with default=True on store_true actions, so they could never be disabled; the fixed behavior defaults both to False so the flags actually toggle debug logging and statistics.

## Constraints
; from __future__ import annotations. Stdlib: argparse, collections, fnmatch, functools, os, pathlib, re, sys, typing, multiprocessing. Third-party: dh (MAX_WORKERS int or None; TEXT_EXT suffix collection), loguru (logger.remove/add, opt(exception=True).debug), nltk (FreqDist), persian_tokenizer (PersianTokenizer with preprocess and tokenize_filtered).
"""

from __future__ import annotations
import argparse
from collections import Counter
from fnmatch import fnmatchcase
from functools import partial
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Any, Generator, Optional

from dh import MAX_WORKERS, TEXT_EXT
from loguru import logger
import nltk
from persian_tokenizer import PersianTokenizer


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


DEFAULT_OUTPUT: str = "fa.txt"
DEFAULT_MIN_LENGTH: int = 0
NLTK_OK = True

PERSIAN_UNICODE_RANGE: str = "\u0600-\u06ff\u0670\u064b-\u065f\u200c"
STOPWORDS: set[str] = {
    "و",
    "به",
    "از",
    "در",
    "با",
    "برای",
    "روی",
    "درباره",
    "این",
    "آن",
    "که",
    "شد",
    "بود",
    "است",
    "ندارند",
    "نشد",
    "نمود",
    "ی",
    "یک",
    "چه",
    "کدام",
    "کس",
    "کی",
    "کجا",
    "چرا",
    "چگونه",
    "هم",
    "همین",
    "همان",
    "همه",
    "ها",
    "های",
    "ان",
    "ین",
    "ار",
    "ای",
}
persian_pattern = re.compile(f"^[{PERSIAN_UNICODE_RANGE}]+$")


def _is_persian_word(word: str) -> bool:
    return bool(persian_pattern.match(word))


def setup_logger(verbose: bool) -> Any:
    logger.remove()
    logger.add(sys.stdout, level="DEBUG" if verbose else "INFO")
    return logger


def is_valid_text_file(path: Path) -> bool:
    if not path.is_file():
        return False
    if path.suffix.lower() not in TEXT_EXT:
        return False
    try:
        if path.stat().st_size == 0:
            return False
    except OSError:
        return False
    return True


def read_file_content(path: Path) -> Optional[str]:
    for enc in ("utf-8", "windows-1256", "latin-1"):
        try:
            content = path.read_text(encoding=enc, errors="ignore")
            if content:
                return content
        except (IOError, OSError, UnicodeDecodeError):
            continue
    return None


def process_file(path_str: str, min_length: int, remove_stopwords: bool = False) -> list[str]:
    path = Path(path_str)
    print(f"processing {path.name}")
    if not is_valid_text_file(path):
        return []
    try:
        content = read_file_content(path)
        if not content:
            return []
        tk = PersianTokenizer(remove_stopwords=remove_stopwords, keep_punctuation=False)
        prep = tk.preprocess(content)
        fresult = tk.tokenize_filtered(prep)

        # Filter with _is_persian_word and optional stopwords
        filtered = [
            w
            for w in fresult
            if _is_persian_word(w) and len(w) >= min_length and (not remove_stopwords or w not in STOPWORDS)
        ]

        if filtered:
            print(filtered)
        else:
            print("no match")
        return filtered
    except Exception as e:
        logger.opt(exception=True).debug(f"Error processing {path}: {e}")
        return []


def collect_files(directory: Path) -> list[str]:
    return [str(f) for f in rglob(directory, "*") if f.is_file()]


def print_statistics(counter: Counter, file_count: int) -> None:
    from nltk.probability import FreqDist

    total_tokens = counter.total()
    unique = len(counter)
    print("\n" + "=" * 40)
    print(" Extraction Statistics")
    print("=" * 40)
    print(f" Files processed : {file_count}")
    print(f" Raw tokens      : {total_tokens}")
    print(f" Unique words    : {unique}")
    if NLTK_OK and FreqDist is not None:
        fd = FreqDist(counter)
        print(f" NLTK FreqDist N : {fd.N()}")
        print(f" NLTK FreqDist B : {fd.B()}")
        print(" Top 10 words    :")
        for word, count in fd.most_common(10):
            print(f"   {word}  ({count})")
    print("=" * 35 + "\n")


def main() -> None:

    from multiprocessing import Pool, cpu_count

    parser = argparse.ArgumentParser(description="Extract unique Persian words from files.")
    parser.add_argument("source", type=str, help="Input directory or single file to scan")
    parser.add_argument(
        "-m", "--min-length", type=int, default=DEFAULT_MIN_LENGTH, help="Minimum word length to include (default: 0)"
    )
    parser.add_argument(
        "-M", "--max-length", type=int, default=0, help="Maximum word length to include (default: 0 = no limit)"
    )
    parser.add_argument(
        "-o", "--output", type=str, default=DEFAULT_OUTPUT, help=f"Output file path (default: {DEFAULT_OUTPUT})"
    )
    parser.add_argument("-v", "--verbose", default=True, action="store_true", help="Enable debug logging")
    parser.add_argument("-s", "--stats", default=True, action="store_true", help="Print statistics after extraction")
    parser.add_argument(
        "-r", "--remove-stopwords", action="store_true", help="Filter out common Persian/stopwords (built-in + NLTK)"
    )
    args = parser.parse_args()
    logger = setup_logger(args.verbose)
    input_path = Path(args.source).expanduser().resolve()
    if not input_path.exists():
        logger.error(f"Input path does not exist: {input_path}")
        sys.exit(1)
    files = [str(input_path)] if input_path.is_file() else collect_files(input_path)
    if not files:
        logger.warning("No files found to process.")
        sys.exit(0)
    valid_files = [f for f in files if is_valid_text_file(Path(f))]
    if not valid_files:
        logger.warning("No valid text files found.")
        sys.exit(0)
    worker_count = MAX_WORKERS or cpu_count()
    logger.info(f"Processing {len(valid_files)} file(s) with {worker_count} worker(s)...")
    counter: Counter = Counter()
    worker = partial(process_file, min_length=args.min_length, remove_stopwords=args.remove_stopwords)
    try:
        with Pool(processes=worker_count) as pool:
            for words in pool.imap_unordered(worker, valid_files, chunksize=8):
                counter.update(words)
    except KeyboardInterrupt:
        logger.warning("Interrupted by user.")
        sys.exit(130)
    if not counter:
        logger.warning("No Persian words extracted.")
        sys.exit(0)
    if args.max_length and args.max_length > 0:
        counter = Counter({w: c for w, c in counter.items() if len(w) <= args.max_length})
    output_path = Path(args.output)
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            f.writelines(f"{word}\n" for word, _ in counter.most_common())
        logger.info(f"Successfully extracted words to: {output_path}")
    except Exception as e:
        logger.error(f"Failed to write output file: {e}")
    if args.stats:
        print_statistics(counter, len(valid_files))


if __name__ == "__main__":
    raise SystemExit(main())
