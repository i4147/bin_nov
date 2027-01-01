#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a CLI with lines and words subcommands that translate Persian text files or word lists through deep-translator's GoogleTranslator, chunking and parallelizing the work, retrying failures, and writing JSON dictionaries of translations.

## Goal

Termux CLI. The lines subcommand translates the Persian lines of a text file, writes an original-to-translation JSON dictionary, and rewrites the input file in place with translations substituted. The words subcommand translates each line of a word list individually into a JSON dictionary. Third-party dependencies: deep-translator and loguru.

## Interface

PERSIAN_RE: a single-character class covering the Arabic block, Arabic Supplement, Arabic Extended-A and the Arabic Presentation Forms A and B ranges. Functions: contains_persian(text) -> bool; read_nonempty_lines(path) -> list of stripped, non-empty utf-8 lines; write_json(path, data) writes json.dump with ensure_ascii=False and indent=2; rewrite_lines(path, original_lines, translations) writes one line per input line using translations.get(line, line) plus a newline; chunk_lines(lines, max_chars) groups lines so the summed length (len(line) + 1 per line) never exceeds max_chars, an oversized line forming its own chunk; translate_with_retry(text, source, target, retries, retry_delay, context="text") -> str | None creates a fresh GoogleTranslator(source, target) per call, tries up to retries times, logs a warning per failure showing the context and the first 50 characters with newlines replaced, sleeps retry_delay between attempts, and returns None when everything fails; _translate_chunk_worker(args tuple of (lines, source, target, retries, retry_delay)) -> (lines, joined translation or None); _translate_word_worker(args tuple) -> (word, translation or None); translate_chunks(chunks, source, target, processes, retries, retry_delay) -> dict; translate_words(words, ...) -> dict; cmd_lines(args) -> int; cmd_words(args) -> int; build_parser() -> argparse.ArgumentParser; main(argv=None) -> int.

CLI: top-level description "Translate Persian text/word lists to English. Merged from fa_trans.py, tfa.py, and trans_fa_mp.py."; subparsers dest "command". lines: positional input_file type Path (required); --source default "fa"; --target default "en"; -p/--processes int default 8; -r/--retries int default 3; --retry-delay float default 0.5; --max-chars int default 2000; --json-out Path default None; --no-update store_false into dest update with default True; --log-level default "INFO". words: positional input_file nargs="?" type Path default Path("words.txt"); -o/--output Path default None; --source default "auto"; --target default "en"; -p/--processes int default 8 ("use 1 for sequential behavior"); -r/--retries int default 3; --retry-delay float default 0.5; --log-level default "INFO". Each subcommand sets func to its handler. With no subcommand main prints help and returns 1; otherwise loguru handlers are reset (remove, then a stderr sink at the requested level) and the handler's return code is returned.

## Behavior & Invariants

- lines flow: the input must exist (error + exit 1); lines are read and filtered to those containing Persian characters, with counts logged (total, with Persian, skipped); if none remain the run logs and exits 0. Persian lines are chunked and translated through a multiprocessing.pool.Pool of exactly processes workers using apply_async, with close and join in a finally block; each chunk is translated as a newline-joined block and the result is split on newlines and paired with the original lines by index — a shorter result logs a line-count-mismatch error and leaves those lines untranslated. The JSON dictionary (default: the input with a .json suffix) is written; a write failure is logged but is not fatal. Unless --no-update was given, the input file is rewritten from the stripped non-empty original lines with substitutions applied; a rewrite failure logs and returns 1.
- words flow: with processes <= 1 words are translated sequentially in a loop, otherwise through Pool.imap_unordered; failures are logged as "Could not translate" and omitted from the dictionary; the JSON file (default: input with .json suffix) is written, and a write failure returns 1.
- Every successful pair logs an info line "original → translation" (unicode arrow).

## Constraints

Stdlib: argparse, json, pathlib, re, sys, time, typing. Third-party exactly: deep_translator (GoogleTranslator(source=..., target=...) with .translate(text) -> str | None, network-backed) and loguru (logger). Keep the chunk-size arithmetic, the retry/backoff model, and worker functions as module-level picklables for multiprocessing.
"""

from __future__ import annotations
import argparse
import json
from pathlib import Path
import re
import sys
import time
from typing import Final, Sequence


PERSIAN_RE: Final = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")


def contains_persian(text: str) -> bool:
    return bool(PERSIAN_RE.search(text))


def read_nonempty_lines(path: Path) -> list[str]:
    with path.open(encoding="utf-8") as file:
        return [line.strip() for line in file if line.strip()]


def write_json(path: Path, data: dict[str, str]) -> None:
    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def rewrite_lines(path: Path, original_lines: Sequence[str], translations: dict[str, str]) -> None:
    with path.open("w", encoding="utf-8") as file:
        for line in original_lines:
            file.write(f"{translations.get(line, line)}\n")


def chunk_lines(lines: Sequence[str], max_chars: int) -> list[list[str]]:
    chunks: list[list[str]] = []
    current_chunk: list[str] = []
    current_length = 0

    for line in lines:
        line_length = len(line) + 1

        if current_length + line_length > max_chars and current_chunk:
            chunks.append(current_chunk)
            current_chunk = []
            current_length = 0

        if line_length > max_chars:
            if current_chunk:
                chunks.append(current_chunk)
                current_chunk = []
                current_length = 0
            chunks.append([line])
        else:
            current_chunk.append(line)
            current_length += line_length

    if current_chunk:
        chunks.append(current_chunk)

    return chunks


def translate_with_retry(
    text: str, source: str, target: str, retries: int, retry_delay: float, context: str = "text"
) -> str | None:
    from deep_translator import GoogleTranslator
    from loguru import logger

    translator = GoogleTranslator(source=source, target=target)

    for attempt in range(retries):
        try:
            result = translator.translate(text)
            if result:
                return result
        except Exception as exc:
            logger.warning(
                "Failed {} '{}' (attempt {}/{}): {}", context, text[:50].replace("\n", " "), attempt + 1, retries, exc
            )
            if attempt < retries - 1:
                time.sleep(retry_delay)

    return None


def _translate_chunk_worker(args: tuple[list[str], str, str, int, float]) -> tuple[list[str], str | None]:
    lines, source, target, retries, retry_delay = args
    text = "\n".join(lines)
    translated = translate_with_retry(
        text, source=source, target=target, retries=retries, retry_delay=retry_delay, context="chunk starting with"
    )
    return lines, translated


def _translate_word_worker(args: tuple[str, str, str, int, float]) -> tuple[str, str | None]:
    word, source, target, retries, retry_delay = args
    translated = translate_with_retry(
        word, source=source, target=target, retries=retries, retry_delay=retry_delay, context="word"
    )
    return word, translated


def translate_chunks(
    chunks: Sequence[Sequence[str]], source: str, target: str, processes: int, retries: int, retry_delay: float
) -> dict[str, str]:
    from multiprocessing.pool import Pool
    from loguru import logger

    translations: dict[str, str] = {}

    pool = Pool(processes=processes)
    try:
        async_results = [
            pool.apply_async(_translate_chunk_worker, ((list(chunk), source, target, retries, retry_delay),))
            for chunk in chunks
        ]

        for async_result in async_results:
            try:
                original_lines, translated = async_result.get()
            except Exception as exc:
                logger.error("Unexpected error while translating chunk: {}", exc)
                continue

            if not translated:
                logger.error("Failed to translate chunk starting with: {}", original_lines[0][:50])
                continue

            translated_lines = translated.split("\n")

            for index, original_line in enumerate(original_lines):
                if index < len(translated_lines):
                    translations[original_line] = translated_lines[index]
                    logger.info("{} → {}", original_line, translated_lines[index])
                else:
                    logger.error("Line count mismatch in chunk, missing translation for: {}", original_line)
    finally:
        pool.close()
        pool.join()

    return translations


def translate_words(
    words: Sequence[str], source: str, target: str, processes: int, retries: int, retry_delay: float
) -> dict[str, str]:
    from multiprocessing.pool import Pool
    from loguru import logger

    translations: dict[str, str] = {}

    if processes <= 1:
        for word in words:
            _, translated = _translate_word_worker((word, source, target, retries, retry_delay))
            if translated:
                translations[word] = translated
                logger.info("{} → {}", word, translated)
            else:
                logger.error("Could not translate: {}", word)
        return translations

    with Pool(processes=processes) as pool:
        args_iter = ((word, source, target, retries, retry_delay) for word in words)
        for word, translated in pool.imap_unordered(_translate_word_worker, args_iter):
            if translated:
                translations[word] = translated
                logger.info("{} → {}", word, translated)
            else:
                logger.error("Could not translate: {}", word)

    return translations


def cmd_lines(args: argparse.Namespace) -> int:
    from loguru import logger

    input_path: Path = args.input_file

    if not input_path.exists():
        logger.error("Input file not found: {}", input_path)
        return 1

    try:
        all_lines = read_nonempty_lines(input_path)
    except Exception as exc:
        logger.error("Error reading input file: {}", exc)
        return 1

    if not all_lines:
        logger.info("No lines found in {}", input_path.name)
        return 0

    persian_lines = [line for line in all_lines if contains_persian(line)]
    skipped_count = len(all_lines) - len(persian_lines)

    logger.info(
        "Loaded {} lines: {} with Persian, {} already English/skipped",
        len(all_lines),
        len(persian_lines),
        skipped_count,
    )

    if not persian_lines:
        logger.info("No Persian lines to translate in {}", input_path.name)
        return 0

    chunks = chunk_lines(persian_lines, args.max_chars)
    logger.info(
        "Created {} chunks from {} Persian lines (max {} chars per chunk)",
        len(chunks),
        len(persian_lines),
        args.max_chars,
    )

    translations = translate_chunks(
        chunks=chunks,
        source=args.source,
        target=args.target,
        processes=args.processes,
        retries=args.retries,
        retry_delay=args.retry_delay,
    )

    json_path: Path = args.json_out if args.json_out is not None else input_path.with_suffix(".json")

    try:
        write_json(json_path, translations)
        logger.info("Saved {} translations to {}", len(translations), json_path.name)
    except Exception as exc:
        logger.error("Error saving JSON file: {}", exc)

    if args.update:
        try:
            rewrite_lines(input_path, all_lines, translations)
            logger.info(
                "Updated {}: translated {} lines, kept {} lines unchanged",
                input_path.name,
                len(translations),
                skipped_count,
            )
        except Exception as exc:
            logger.error("Error updating input file: {}", exc)
            return 1

    return 0


def cmd_words(args: argparse.Namespace) -> int:
    from loguru import logger

    input_path: Path = args.input_file

    if not input_path.exists():
        logger.error("Input file not found: {}", input_path)
        return 1

    try:
        words = read_nonempty_lines(input_path)
    except Exception as exc:
        logger.error("Error reading input file: {}", exc)
        return 1

    if not words:
        logger.info("No words found in {}", input_path.name)
        return 0

    logger.info("Loaded {} Persian words. Starting translation with {} workers...", len(words), args.processes)

    translations = translate_words(
        words=words,
        source=args.source,
        target=args.target,
        processes=args.processes,
        retries=args.retries,
        retry_delay=args.retry_delay,
    )

    output_path: Path = args.output if args.output is not None else input_path.with_suffix(".json")

    try:
        write_json(output_path, translations)
        logger.info("Translation dictionary saved to {} ({} entries)", output_path.name, len(translations))
    except Exception as exc:
        logger.error("Error saving results: {}", exc)
        return 1

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Translate Persian text/word lists to English. Merged from fa_trans.py, tfa.py, and trans_fa_mp.py."
        )
    )
    subparsers = parser.add_subparsers(dest="command")

    lines_parser = subparsers.add_parser(
        "lines", help=("Translate Persian lines in a text file, update the file in place, and write a JSON dictionary.")
    )
    lines_parser.add_argument("input_file", type=Path, help="Input text file.")
    lines_parser.add_argument("--source", default="fa", help="Source language (default: fa).")
    lines_parser.add_argument("--target", default="en", help="Target language (default: en).")
    lines_parser.add_argument("-p", "--processes", type=int, default=8, help="Worker processes (default: 8).")
    lines_parser.add_argument(
        "-r", "--retries", type=int, default=3, help="Translation retries per chunk (default: 3)."
    )
    lines_parser.add_argument("--retry-delay", type=float, default=0.5, help="Seconds between retries (default: 0.5).")
    lines_parser.add_argument("--max-chars", type=int, default=2000, help="Max characters per chunk (default: 2000).")
    lines_parser.add_argument("--json-out", type=Path, default=None, help="JSON output path (default: <input>.json).")
    lines_parser.add_argument(
        "--no-update",
        action="store_false",
        dest="update",
        default=True,
        help="Do not rewrite the input file; only write the JSON dictionary.",
    )
    lines_parser.add_argument("--log-level", default="INFO", help="Log level (default: INFO).")
    lines_parser.set_defaults(func=cmd_lines)

    words_parser = subparsers.add_parser("words", help="Translate a word list to English and write a JSON dictionary.")
    words_parser.add_argument(
        "input_file", nargs="?", type=Path, default=Path("words.txt"), help="Input word list (default: words.txt)."
    )
    words_parser.add_argument(
        "-o", "--output", type=Path, default=None, help="JSON output path (default: <input>.json)."
    )
    words_parser.add_argument("--source", default="auto", help="Source language (default: auto).")
    words_parser.add_argument("--target", default="en", help="Target language (default: en).")
    words_parser.add_argument(
        "-p", "--processes", type=int, default=8, help="Worker processes; use 1 for sequential behavior (default: 8)."
    )
    words_parser.add_argument("-r", "--retries", type=int, default=3, help="Translation retries per word (default: 3).")
    words_parser.add_argument("--retry-delay", type=float, default=0.5, help="Seconds between retries (default: 0.5).")
    words_parser.add_argument("--log-level", default="INFO", help="Log level (default: INFO).")
    words_parser.set_defaults(func=cmd_words)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    from loguru import logger

    parser = build_parser()
    args = parser.parse_args(argv)

    if not getattr(args, "command", None):
        parser.print_help()
        return 1

    logger.remove()
    logger.add(sys.stderr, level=getattr(args, "log_level", "INFO"))

    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
