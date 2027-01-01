#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI batch translator that reads UTF-8 phrases from a text file, translates them to a target language via Google Translate with a persistent SQLite cache, multi-threaded chunked requests, and writes a sibling output file.

## Goal
Translate a plain-text file of phrases (one per line) into a target language, reusing a persistent translation cache so repeated runs never re-translate known lines. Runs on Termux/Android; typical invocation is `translate0.py -i phrases.txt -s ru -t en`. Output is a new file next to the input named `<stem>_<target><suffix>` (e.g. `phrases_en.txt`). All work is driven by `main()` returning None, launched under `if __name__ == "__main__": raise SystemExit(main())`.

## Interface
Module constants (part of the contract):
- MAX_WORKERS = 16 (int), RETRY_ATTEMPTS = 4 (int), RETRY_DELAY = 0.6 (float), MAX_CHUNK_SIZE = 2000 (int).
- Logging: loguru is configured at import time: remove the default handler, then add a stderr sink, level INFO, format "{time:HH:mm:SS} [{level}] {message}".

Functions:
- `contains_cyrillic(text: str) -> bool` — True if text matches any Cyrillic codepoint block: U+0400-U+04FF, U+0500-U+052F, U+2DE0-U+2DFF, U+A640-U+A69F, U+1C80-U+1C8F (expressed as one regex character class; no backslash escapes needed beyond the ranges).
- `create_chunks(lines: list[str], max_chunk_size: int) -> list[list[str]]` — greedy packer: cost of a line is len(line) + 1 (newline). Accumulate lines into the current chunk until adding the next would exceed max_chunk_size, then start a new chunk. A single line whose cost alone exceeds max_chunk_size becomes a one-line chunk and never merges with neighbors. Empty input yields an empty list; trailing partial chunk is kept.
- `TranslationCache(db_path: Path)` — thread-safe SQLite-backed cache.
  - `__init__(db_path: Path) -> None` — expanduser the path, mkdir parents of the DB, connect with check_same_thread=False, create table `translations(id INTEGER PRIMARY KEY, source_text TEXT NOT NULL, source_lang TEXT NOT NULL, target_lang TEXT NOT NULL, translated_text TEXT NOT NULL, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)` with UNIQUE(source_text, source_lang, target_lang), then commit. Holds a threading.Lock used by all methods.
  - `get_many(texts: list[str], source_lang: str, target_lang: str) -> dict[str, str]` — empty input returns empty dict. Under lock, SELECT source_text, translated_text WHERE source_lang and target_lang match and source_text IN (one placeholder per text); returns mapping of found source to translation (missing keys absent).
  - `set_many(translations: dict[str, str], source_lang: str, target_lang: str) -> None` — empty dict is a no-op. Under lock, executemany an upsert (INSERT ... ON CONFLICT(source_text, source_lang, target_lang) DO UPDATE SET translated_text=excluded.translated_text, updated_at=CURRENT_TIMESTAMP), then commit.
  - `stats() -> dict` — under lock returns {"total_entries": int, "last_updated": MAX(updated_at) or None, "pairs": list of {"source", "target", "count"} dicts for up to 100 language pairs ordered by count descending}.
  - `close() -> None` — under lock, commit and close the connection.
- `translate_chunk_factory(source_lang: str, target_lang: str)` — returns a closure `translate_chunk(chunk: list[str]) -> tuple[list[str], str | None]` that joins the chunk with newlines, translates it with deep_translator's GoogleTranslator(source=source_lang, target=target_lang), retries up to RETRY_ATTEMPTS times with exponential backoff (sleep RETRY_DELAY * 2**(attempt-1) plus uniform jitter in [0, 25 percent of that delay]) logging a WARNING per failure; returns (chunk, translation) on success or (chunk, None) after exhausting attempts. A None translation result counts as a failed attempt.
- `main() -> None` — full pipeline described below.

CLI contract (argparse, default prog name):
- `-i/--input`: input text file, one phrase per line (no default).
- `-s/--source`: source language code, default "ru".
- `-t/--target`: target language code, default "en".
- `--db`: SQLite cache path, default "~/.translate/translate.db" (expanduser applied).
- `--max-workers`: int, default MAX_WORKERS.
- `--max-chunk-size`: int, default MAX_CHUNK_SIZE.
- `--cache-stats`: store_true; print cache statistics and exit without translating.

## Behavior and Invariants
- With `--cache-stats`, print DB path, total entries, last-updated timestamp, and each language pair as "source -> target: count" ("(no entries)" if none), then close the cache and return.
- Without `--cache-stats`, `-i/--input` is mandatory: missing input triggers parser.error (exit code 2). If the input file does not exist or cannot be read, log an ERROR, close the cache, and return normally (exit 0). Lines are read as UTF-8, newlines stripped, blank lines dropped.
- If no non-empty lines or no lines flagged for translation exist, print a message, close the cache, and return.
- Source-language filter: if the source code lowercased starts with "ru", only lines containing Cyrillic are translated (others are kept verbatim in output); otherwise every line is a candidate.
- Deduplicate candidate lines preserving first-occurrence order before cache lookup.
- Cache lookup with get_many; only cache misses are chunked and translated. Worker count = min(max(1, --max-workers), number of chunks).
- Each chunk is translated as one joined block. If the returned translation splits into exactly the same number of lines as the chunk, map original line i to translated line i. On a line-count mismatch, log a WARNING and fall back to translating each line individually (GoogleTranslator per line). If the chunk-level translation fails entirely (None) or a per-line attempt raises, fall back to the original text for that line; log ERROR for each failure. Every produced translation (including identity fallbacks) is collected and persisted with set_many after all futures complete.
- Output: for every input line, write the translation if present in results, else the original line, each followed by a newline. Report how many lines were translated vs kept. Write errors are logged, not raised. Close the cache at the end of every path.
- Progress: print cache-hit ratio, chunk count, worker count, and per-chunk completion with a short sample of source and translation.

## Constraints
- Stdlib required: argparse, os, pathlib, random, re, sqlite3, sys, threading, time, typing (Final), concurrent.futures (ThreadPoolExecutor, as_completed imported inside functions).
- Third-party (pinned): loguru (logger.remove/logger.add as above) and deep_translator (GoogleTranslator(source=..., target=...).translate(text) returning str or None; constructor and translate calls may raise network exceptions that must be caught).
- Threads share one SQLite connection guarded by a lock; do not open per-thread connections. The closure factory avoids re-parsing arguments per worker.
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`; no `from __future__ import annotations` (source has none).

## Known Issues
- Several progress messages in the original used print with printf-style placeholders and extra arguments (e.g. print("Loaded %d lines: %d ...", a, b)); print does not perform percent formatting, so such calls printed the raw template plus space-separated values. The intended behavior — and what this spec requires — is that all progress messages are fully formatted strings with the actual numbers/names interpolated.
"""

import argparse
import os
from pathlib import Path
import random
import re
import sqlite3
import sys
import threading
import time
from typing import Final

from loguru import logger


MAX_WORKERS: Final[int] = 16
RETRY_ATTEMPTS: Final[int] = 4
RETRY_DELAY: Final[float] = 0.6
MAX_CHUNK_SIZE: Final[int] = 2000
logger.remove()
logger.add(sys.stderr, level="INFO", format="{time:HH:mm:SS} [{level}] {message}")


def contains_cyrillic(text: str) -> bool:
    return bool(re.search(r"[\u0400-\u04FF\u0500-\u052F\u2DE0-\u2DFF\uA640-\uA69F\u1C80-\u1C8F]", text))


def create_chunks(lines: list[str], max_chunk_size: int) -> list[list[str]]:
    chunks: list[list[str]] = []
    current_chunk: list[str] = []
    current_size = 0

    for line in lines:
        line_size = len(line) + 1

        if line_size > max_chunk_size:
            if current_chunk:
                chunks.append(current_chunk)
                current_chunk = []
                current_size = 0
            chunks.append([line])
            continue

        if current_size + line_size > max_chunk_size and current_chunk:
            chunks.append(current_chunk)
            current_chunk = []
            current_size = 0

        current_chunk.append(line)
        current_size += line_size

    if current_chunk:
        chunks.append(current_chunk)

    return chunks


class TranslationCache:
    def __init__(self, db_path: Path):
        self.db_path = db_path.expanduser()

        parent = Path(self.db_path).parent
        parent.mkdir(parents=True, exist_ok=True)

        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS translations (
                id INTEGER PRIMARY KEY,
                source_text TEXT NOT NULL,
                source_lang TEXT NOT NULL,
                target_lang TEXT NOT NULL,
                translated_text TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(source_text, source_lang, target_lang)
            )
            """)
        self.conn.commit()
        self.lock = threading.Lock()

    def get_many(self, texts: list[str], source_lang: str, target_lang: str) -> dict[str, str]:
        if not texts:
            return {}
        with self.lock:
            placeholders = ",".join(["?"] * len(texts))
            query = f"""
                SELECT source_text, translated_text FROM translations
                WHERE source_lang = ? AND target_lang = ? AND source_text IN ({placeholders})
            """
            params = [source_lang, target_lang] + texts
            cur = self.conn.execute(query, params)
            rows = cur.fetchall()
            return {row[0]: row[1] for row in rows}

    def set_many(self, translations: dict[str, str], source_lang: str, target_lang: str) -> None:
        if not translations:
            return
        with self.lock:
            data = [(src, source_lang, target_lang, tgt) for src, tgt in translations.items()]
            self.conn.executemany(
                """
                INSERT INTO translations (source_text, source_lang, target_lang, translated_text, updated_at)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(source_text, source_lang, target_lang) DO UPDATE SET
                    translated_text=excluded.translated_text,
                    updated_at=CURRENT_TIMESTAMP
                """,
                data,
            )
            self.conn.commit()

    def stats(self) -> dict:
        with self.lock:
            cur = self.conn.execute("SELECT COUNT(*) FROM translations")
            total = cur.fetchone()[0] or 0

            cur = self.conn.execute("SELECT MAX(updated_at) FROM translations")
            last = cur.fetchone()[0]

            cur = self.conn.execute("""
                SELECT source_lang, target_lang, COUNT(*) as cnt
                FROM translations
                GROUP BY source_lang, target_lang
                ORDER BY cnt DESC
                LIMIT 100
                """)
            pairs = cur.fetchall()
            pairs_list = [{"source": r[0], "target": r[1], "count": r[2]} for r in pairs]

            return {"total_entries": total, "last_updated": last, "pairs": pairs_list}

    def close(self) -> None:
        with self.lock:
            self.conn.commit()
            self.conn.close()


def translate_chunk_factory(source_lang: str, target_lang: str):

    from deep_translator import GoogleTranslator

    def translate_chunk(chunk: list[str]) -> tuple[list[str], str | None]:
        chunk_text = "\n".join(chunk)
        translator = GoogleTranslator(source=source_lang, target=target_lang)

        for attempt in range(1, RETRY_ATTEMPTS + 1):
            try:
                translated = translator.translate(chunk_text)
                if translated is not None:
                    return (chunk, translated)
            except Exception as e:
                delay = RETRY_DELAY * (2 ** (attempt - 1))
                jitter = random.uniform(0, delay * 0.25)
                sleep_time = delay + jitter
                logger.warning(
                    "Translate attempt {}/{} failed for chunk starting '{}...': {}. Retrying in {}s",
                    attempt,
                    RETRY_ATTEMPTS,
                    (chunk[0][:60] + "...") if chunk else "",
                    e,
                    sleep_time,
                )
                if attempt < RETRY_ATTEMPTS:
                    time.sleep(sleep_time)

        return (chunk, None)

    return translate_chunk


def main() -> None:
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from deep_translator import GoogleTranslator

    parser = argparse.ArgumentParser(description="Translate lines in a text file with persistent caching.")
    parser.add_argument("-i", "--input", help="Input text file (one phrase per line)")
    parser.add_argument("-s", "--source", default="ru", help="Source language code (default: ru)")
    parser.add_argument("-t", "--target", default="en", help="Target language code (default: en)")
    parser.add_argument(
        "--db",
        default="~/.translate/translate.db",
        help="SQLite DB path for cache (default: ~/.translate/translate.db)",
    )
    parser.add_argument(
        "--max-workers", type=int, default=MAX_WORKERS, help=f"Max worker threads (default: {MAX_WORKERS})"
    )
    parser.add_argument(
        "--max-chunk-size",
        type=int,
        default=MAX_CHUNK_SIZE,
        help=f"Max characters per chunk (default: {MAX_CHUNK_SIZE})",
    )
    parser.add_argument("--cache-stats", action="store_true", help="Show cache statistics and exit")
    args = parser.parse_args()

    db_path = Path(os.path.expanduser(args.db))
    cache = TranslationCache(db_path)

    if args.cache_stats:
        stats = cache.stats()
        print("Translation cache stats")
        print("-----------------------")
        print(f"DB path: {db_path}")
        print(f"Total entries: {stats['total_entries']}")
        print(f"Last updated: {stats['last_updated']}")
        print("Top language pairs:")
        if stats["pairs"]:
            for p in stats["pairs"]:
                print(f"  {p['source']} -> {p['target']}: {p['count']}")
        else:
            print("  (no entries)")
        cache.close()
        return

    if not args.input:
        parser.error("the following arguments are required: -i/--input (unless --cache-stats is used)")

    input_path = Path(args.input)
    if not input_path.exists():
        logger.error("Input file not found: {}", input_path)
        cache.close()
        return

    try:
        with input_path.open(encoding="utf-8") as f:
            all_lines = [w.rstrip("\n") for w in f if w.strip() != ""]
    except Exception as e:
        logger.error("Error reading input file: {}", e)
        cache.close()
        return

    if not all_lines:
        print("No non-empty lines found in %s", input_path.name)
        cache.close()
        return

    source_lang = args.source
    target_lang = args.target

    if source_lang.lower() == "ru" or source_lang.lower().startswith("ru"):
        to_translate_raw = [line for line in all_lines if contains_cyrillic(line)]
        skipped_lines = [line for line in all_lines if not contains_cyrillic(line)]
    else:
        to_translate_raw = [line for line in all_lines]
        skipped_lines = []

    print(
        "Loaded %d lines: %d flagged for translation, %d skipped",
        len(all_lines),
        len(to_translate_raw),
        len(skipped_lines),
    )

    if not to_translate_raw:
        print("No lines to translate for source_lang=%s", source_lang)
        cache.close()
        return

    seen: set[str] = set()
    to_translate_unique: list[str] = []
    for l in to_translate_raw:
        if l not in seen:
            seen.add(l)
            to_translate_unique.append(l)

    print(
        "Deduplicated: %d unique lines to translate (from %d total flagged)",
        len(to_translate_unique),
        len(to_translate_raw),
    )

    cached = cache.get_many(to_translate_unique, source_lang, target_lang)
    print("Cache hit: %d/%d", len(cached), len(to_translate_unique))

    results: dict[str, str] = dict(cached)

    remaining_to_translate = [l for l in to_translate_unique if l not in results]

    if remaining_to_translate:
        chunks = create_chunks(remaining_to_translate, args.max_chunk_size)
        num_workers = min(max(1, args.max_workers), len(chunks))
        print(
            "Created %d chunk(s) from %d remaining lines (max %d chars per chunk), using %d worker(s)",
            len(chunks),
            len(remaining_to_translate),
            args.max_chunk_size,
            num_workers,
        )

        translate_chunk = translate_chunk_factory(source_lang, target_lang)

        with ThreadPoolExecutor(max_workers=num_workers) as executor:
            future_to_chunk = {executor.submit(translate_chunk, chunk): chunk for chunk in chunks}

            completed = 0
            total = len(future_to_chunk)
            to_cache: dict[str, str] = {}
            for future in as_completed(future_to_chunk):
                chunk = future_to_chunk[future]
                completed += 1
                try:
                    original_lines, translated_text = future.result()
                    if translated_text:
                        translated_lines = translated_text.splitlines()

                        if len(translated_lines) == len(original_lines):
                            for i, original_line in enumerate(original_lines):
                                tgt = translated_lines[i]
                                results[original_line] = tgt
                                to_cache[original_line] = tgt
                        else:
                            logger.warning(
                                "Line-count mismatch in chunk ({} original vs {} translated). Falling back to per-line translation for this chunk.",
                                len(original_lines),
                                len(translated_lines),
                            )
                            for line in original_lines:
                                try:
                                    per_line_translator = GoogleTranslator(source=source_lang, target=target_lang)
                                    t = per_line_translator.translate(line)
                                    if t is None:
                                        t = line
                                    results[line] = t
                                    to_cache[line] = t
                                except Exception as e:
                                    logger.error("Per-line fallback failed for '{}': {}", line[:50], e)
                                    results[line] = line
                                    to_cache[line] = line
                        print(
                            "Translated chunk %d/%d (sample: '%s' → '%s')",
                            completed,
                            total,
                            original_lines[0][:40] + ("..." if len(original_lines[0]) > 40 else ""),
                            results.get(original_lines[0], "")[:60],
                        )
                    else:
                        logger.error(
                            "Failed to translate chunk starting with: {}", (chunk[0][:60] + "...") if chunk else ""
                        )

                        for line in chunk:
                            try:
                                t = GoogleTranslator(source=source_lang, target=target_lang).translate(line)
                                if t is None:
                                    t = line
                                results[line] = t
                                to_cache[line] = t
                            except Exception as e:
                                logger.error("Per-line retry failed for '{}': {}", line[:50], e)
                                results[line] = line
                                to_cache[line] = line
                except Exception as e:
                    logger.error(
                        "Unexpected error processing chunk starting with '{}': {}",
                        (chunk[0][:60] + "...") if chunk else "",
                        e,
                    )

            if to_cache:
                cache.set_many(to_cache, source_lang, target_lang)
                print("Saved %d new translations to cache", len(to_cache))
    else:
        print("Nothing left to translate after cache lookup.")

    output_path = input_path.with_name(f"{input_path.stem}_{target_lang}{input_path.suffix}")

    try:
        with output_path.open("w", encoding="utf-8") as f:
            translated_count = 0
            for line in all_lines:
                if line in results:
                    f.write(f"{results[line]}\n")
                    translated_count += 1
                else:
                    f.write(f"{line}\n")
        print(
            "Wrote %s: translated %d lines, kept %d lines unchanged",
            output_path.name,
            translated_count,
            len(all_lines) - translated_count,
        )
    except Exception as e:
        logger.error("Error writing output file: {}", e)

    cache.close()


if __name__ == "__main__":
    raise SystemExit(main())
