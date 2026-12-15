#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations

import argparse
import re
import sys
from functools import partial
from multiprocessing import Pool, cpu_count

from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING
from typing import Any, Generator, Optional
from loguru import logger
from persian_tokenizer import PersianTokenizer
from dh import TEXT_EXT
from nltk.probability import FreqDist
import nltk
DEFAULT_OUTPUT: str = "fa.txt"
DEFAULT_MIN_LENGTH: int = 0
NLTK_OK=True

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


def process_file(
    path_str: str,
    min_length: int,
    remove_stopwords: bool = False,
) -> list[str]:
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
            w for w in fresult
            if _is_persian_word(w)
            and len(w) >= min_length
            and (not remove_stopwords or w not in STOPWORDS)
        ]

        if filtered:
            print(filtered)
        else:
            print("no match")
        return filtered
    except Exception as e:
        logger.opt(exception=True).debug(
            f"Error processing {path}: {e}",
        )
        return []


def collect_files(directory: Path) -> list[str]:
    return [str(f) for f in directory.rglob("*") if f.is_file()]


def print_statistics(counter: Counter, file_count: int) -> None:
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

    from dh import MAX_WORKERS

    parser = argparse.ArgumentParser(description="Extract unique Persian words from files.")
    parser.add_argument("source", type=str, help="Input directory or single file to scan")
    parser.add_argument(
        "-m",
        "--min-length",
        type=int,
        default=DEFAULT_MIN_LENGTH,
        help="Minimum word length to include (default: 0)",
    )
    parser.add_argument(
        "-M",
        "--max-length",
        type=int,
        default=0,
        help="Maximum word length to include (default: 0 = no limit)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=str,
        default=DEFAULT_OUTPUT,
        help=f"Output file path (default: {DEFAULT_OUTPUT})",
    )
    parser.add_argument("-v", "--verbose", default=True, action="store_true", help="Enable debug logging")
    parser.add_argument("-s", "--stats", default=True, action="store_true", help="Print statistics after extraction")
    parser.add_argument(
        "-r",
        "--remove-stopwords",
        action="store_true",
        help="Filter out common Persian/stopwords (built-in + NLTK)",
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
    worker = partial(
        process_file,
        min_length=args.min_length,
        remove_stopwords=args.remove_stopwords,
    )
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
