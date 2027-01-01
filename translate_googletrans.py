#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a cached, concurrent file translator that reads one phrase per line, translates via googletrans, and continuously saves a JSON translation map so interrupted runs resume cleanly.

## Goal
A Termux CLI that translates the non-blank lines of an input file (source language default ru, target default en) using the googletrans package, backed by a persistent SQLite cache. Output is a JSON object mapping every original line to its translation (untranslated lines map to themselves), written next to the input as <stem>_<target>.json and rewritten periodically so a killed run can simply be rerun.

## Interface
Constants: MAX_WORKERS = 4; RETRY_ATTEMPTS = 4; RETRY_DELAY = 0.6 (seconds); MAX_CHUNK_SIZE = 2000 (characters); SAVE_INTERVAL = 10 (seconds); module-level stop_event = threading.Event(). TARGET_SCRIPTS is a compiled regex covering Cyrillic, CJK, kana, Hangul, and Arabic blocks; contains_asian(text: str) -> bool reports whether any such character occurs.

Functions:
- signal_handler(signum, frame): sets stop_event (registered for SIGINT and SIGTERM).
- create_chunks(lines: list[str], max_chunk_size: int) -> list[list[str]]: greedy packing where a line costs its length plus one; a line larger than max_chunk_size is flushed as its own single-line chunk; a chunk closes when the next line would overflow; the trailing chunk is emitted.
- save_json(all_lines: list[str], results: dict[str, str], json_path: Path) -> None: writes the mapping {line: results.get(line, line)} as JSON with ensure_ascii False and indent 2 plus a trailing newline; all exceptions are logged and swallowed.
- main() -> int | None.

Translation helpers:
- _close_translator_sync(translator): closes translator.client via close() when present; failures logged at debug level.
- _close_translator_async(translator) (coroutine): awaits client.aclose() when present, else falls back to close(); failures logged at debug level.
- _await_translate(coro, translator) (coroutine): awaits the translation coroutine and always closes the async client in a finally block.
- _translate_once(text, source_lang, target_lang) -> str: builds a fresh googletrans Translator per call and calls translate(text, src=..., dest=...). When the result is a coroutine (googletrans 4.x) it is executed with asyncio.run wrapped by _await_translate, so the coroutine and client close share one event loop; otherwise the sync result (googletrans 3.x) is used and the sync client closed. The result's .text must be a non-empty string, else ValueError("Translator returned an empty result") is raised.
- translate_text(text, source_lang, target_lang) -> str | None: up to RETRY_ATTEMPTS tries; returns None immediately when stop_event is set (checked before each try and after each failure). Failures back off exponentially: RETRY_DELAY times 2 to the power (attempt - 1), plus a random uniform 0 to 25 percent of that delay; the wait uses stop_event.wait so an interrupt cancels it. The final failure logs an error and returns None.
- translate_chunk_factory(source_lang, target_lang) -> Callable[[list[str]], tuple[list[str], str | None]]: the returned callable joins the chunk with newlines, translates the joined text once, and returns (chunk, translation or None).

TranslationCache(db_path: Path): expands the user path, creates parent directories, opens sqlite3 with check_same_thread=False, and ensures a table translations(id INTEGER PRIMARY KEY, source_text TEXT NOT NULL, source_lang TEXT NOT NULL, target_lang TEXT NOT NULL, translated_text TEXT NOT NULL, updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, UNIQUE over the triple). A threading.Lock serializes every operation.
- get_many(texts, source_lang, target_lang) -> dict[str, str]: SELECT of source_text and translated_text in placeholder batches of 900.
- set_many(translations, source_lang, target_lang): no-op when empty; executemany an upsert (ON CONFLICT over the unique triple updates translated_text and stamps updated_at), then commit.
- stats() -> dict: total_entries (row count), last_updated (max updated_at), pairs (top 100 language pairs by count as dicts with source, target, count).
- close(): commit and close under the lock.

CLI flags: -i/--input; -s/--source default "ru"; -t/--target default "en"; -d/--db default "~/.translate/translate.db"; -w/--max-workers int default MAX_WORKERS; -m/--max-chunk-size int default MAX_CHUNK_SIZE; -S/--save-interval int default SAVE_INTERVAL; -c/--cache-stats store_true. parser.error fires when -i is missing without -c, or when any of workers, chunk size, or save interval is below 1.

Exit codes: 0 on success, empty input, or nothing to translate; 1 when the input file is missing or unreadable; 130 when interrupted; argparse misuse exits 2; the top-level guard turns KeyboardInterrupt into a warning and exit 1.

## Behavior & Invariants
- Interruption is cooperative: handlers only set stop_event; every phase polls it and progress is always saved before returning.
- Cache-stats mode prints the DB path, total entries, last update time, and the top language pairs (the line "(no entries)" when empty), then exits 0 without requiring -i.
- Input is read as UTF-8 with per-line trailing newlines stripped and blank lines dropped; an empty selection logs and returns 0.
- Language gate: when the lowercased source language starts with ru, ja, fa, ko, or zh, only lines containing a TARGET_SCRIPTS character are translated; otherwise all lines are. The selection is then deduplicated preserving order.
- Cache hits are fetched first; only the remaining lines are chunked and translated by a ThreadPoolExecutor sized min(max_workers, chunk count).
- The JSON map is written once immediately (with cache hits filled in) and then rewritten by a daemon saver thread every save-interval seconds until told to stop; both writers share a results lock.
- A chunk result is accepted only when its splitlines count equals the chunk's line count; otherwise (or when the chunk failed) the code falls back to translating each chunk line individually, stopping early on interruption and logging per-line failures as errors.
- Cache writes are batched: flushed when at least 50 pending translations accumulate or after the final chunk; a final flush runs in a finally block, and the saver thread is stopped and joined there.
- A final save always runs; an interrupted run warns that progress was saved and returns 130. Completion logs how many lines changed (translation differing from the original). The cache closes in a finally block.

## Constraints
- Third-party: googletrans (Translator; translate(text, src=, dest=) returning an object with .text, sync in 3.x and a coroutine in 4.x) and loguru (logger.debug/info/warning/error with brace placeholders).
- Stdlib: argparse, asyncio, json, pathlib, random, re, signal, sqlite3, sys, threading, typing; inspect and concurrent.futures imported lazily.
-  and from __future__ import annotations are required.
- Keep the fresh-Translator-per-attempt model (no client reuse) and the chunk-join strategy with per-line fallback.

## Spec Gaps
- No explicit loguru sink configuration exists; the default stderr sink is acceptable.
"""

from __future__ import annotations
import argparse
import asyncio
import json
from pathlib import Path
import random
import re
import signal
import sqlite3
import sys
import threading
from typing import Any, Callable, Sequence

from googletrans import Translator
from loguru import logger


MAX_WORKERS = 4

RETRY_ATTEMPTS: int = 4
RETRY_DELAY: float = 0.6
MAX_CHUNK_SIZE: int = 2000
SAVE_INTERVAL: int = 10

stop_event: threading.Event = threading.Event()


TARGET_SCRIPTS = re.compile(
    "[\\u0400-\\u052F\\u2DE0-\\u2DFF\\uA640-\\uA69F\\u1C80-\\u1C8F\\u3400-\\u4DBF\\u4E00-\\u9FFF\\uF900-\\uFAFF\\u3040-\\u30FF\\u31F0-\\u31FF\\uAC00-\\uD7AF\\u1100-\\u11FF\\u3130-\\u318F\\u0600-\\u06FF\\u0750-\\u077F\\u08A0-\\u08FF]"
)


def contains_asian(text: str) -> bool:
    return bool(TARGET_SCRIPTS.search(text))


def signal_handler(signum: int, frame: Any) -> None:
    stop_event.set()


def create_chunks(lines: list[str], max_chunk_size: int) -> list[list[str]]:
    chunks: list[list[str]] = []
    current_chunk: list[str] = []
    current_size: int = 0

    for line in lines:
        line_size: int = len(line) + 1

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
    def __init__(self, db_path: Path) -> None:
        self.db_path: Path = db_path.expanduser()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn: sqlite3.Connection = sqlite3.connect(str(self.db_path), check_same_thread=False)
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
        self.lock: threading.Lock = threading.Lock()

    def get_many(self, texts: Sequence[str], source_lang: str, target_lang: str) -> dict[str, str]:
        found: dict[str, str] = {}

        with self.lock:
            for start in range(0, len(texts), 900):
                batch: list[str] = list(texts[start : start + 900])
                placeholders: str = ",".join(["?"] * len(batch))
                query: str = f"""
                    SELECT source_text, translated_text FROM translations
                    WHERE source_lang = ? AND target_lang = ?
                    AND source_text IN ({placeholders})
                """
                rows = self.conn.execute(query, [source_lang, target_lang, *batch])
                found.update(rows.fetchall())

        return found

    def set_many(self, translations: dict[str, str], source_lang: str, target_lang: str) -> None:
        if not translations:
            return

        with self.lock:
            data: list[tuple[str, str, str, str]] = [
                (source, source_lang, target_lang, target) for source, target in translations.items()
            ]
            self.conn.executemany(
                """
                INSERT INTO translations
                    (source_text, source_lang, target_lang, translated_text, updated_at)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(source_text, source_lang, target_lang) DO UPDATE SET
                    translated_text=excluded.translated_text,
                    updated_at=CURRENT_TIMESTAMP
                """,
                data,
            )
            self.conn.commit()

    def stats(self) -> dict[str, Any]:
        with self.lock:
            total: int = int(self.conn.execute("SELECT COUNT(*) FROM translations").fetchone()[0] or 0)
            last: str | None = self.conn.execute("SELECT MAX(updated_at) FROM translations").fetchone()[0]
            pairs: list[tuple[str, str, int]] = self.conn.execute("""
                SELECT source_lang, target_lang, COUNT(*) AS cnt
                FROM translations
                GROUP BY source_lang, target_lang
                ORDER BY cnt DESC
                LIMIT 100
                """).fetchall()

            return {
                "total_entries": total,
                "last_updated": last,
                "pairs": [{"source": source, "target": target, "count": count} for source, target, count in pairs],
            }

    def close(self) -> None:
        with self.lock:
            self.conn.commit()
            self.conn.close()


def _close_translator_sync(translator: Translator) -> None:
    """Close the underlying httpx client for googletrans 3.x (sync API)."""
    client = getattr(translator, "client", None)
    if client is None:
        return
    close = getattr(client, "close", None)
    if close is not None:
        try:
            close()
        except Exception as exc:
            logger.debug("Could not close translator client (sync): {}", exc)


async def _close_translator_async(translator: Translator) -> None:
    """Close the underlying httpx.AsyncClient for googletrans 4.x (async API)."""
    client = getattr(translator, "client", None)
    if client is None:
        return
    aclose = getattr(client, "aclose", None)
    if aclose is not None:
        try:
            await aclose()
            return
        except Exception as exc:
            logger.debug("Could not close translator client (async): {}", exc)
            return
    close = getattr(client, "close", None)
    if close is not None:
        try:
            close()
        except Exception as exc:
            logger.debug("Could not close translator client (fallback): {}", exc)


async def _await_translate(coro: Any, translator: Translator) -> Any:
    try:
        return await coro
    finally:
        await _close_translator_async(translator)


def _translate_once(text: str, source_lang: str, target_lang: str) -> str:
    """Perform a single translation, auto-detecting sync vs async googletrans API."""
    import inspect

    translator = Translator()
    try:
        result = translator.translate(text, src=source_lang, dest=target_lang)
    except BaseException:
        _close_translator_sync(translator)
        raise

    if inspect.iscoroutine(result):
        # googletrans 4.x — async API. The coroutine and the client must be
        # awaited/closed inside the same event loop, so use asyncio.run() once.
        translated = asyncio.run(_await_translate(result, translator))
    else:
        # googletrans 3.x — sync API.
        try:
            translated = result
        finally:
            _close_translator_sync(translator)

    text_out = getattr(translated, "text", None)
    if not isinstance(text_out, str) or not text_out:
        raise ValueError("Translator returned an empty result")
    return text_out


def translate_text(text: str, source_lang: str, target_lang: str) -> str | None:
    for attempt in range(1, RETRY_ATTEMPTS + 1):
        if stop_event.is_set():
            return None

        try:
            translated_text = _translate_once(text, source_lang, target_lang)
            logger.debug("{} -> {}", text[:60], translated_text[:60])
            return translated_text

        except Exception as exc:
            if stop_event.is_set():
                return None

            if attempt == RETRY_ATTEMPTS:
                logger.error("Translation failed after {} attempts for '{}': {}", attempt, text[:60], exc)
                break

            delay: float = RETRY_DELAY * (2 ** (attempt - 1))
            delay += random.uniform(0, delay * 0.25)
            logger.warning(
                "Translate attempt {}/{} failed for '{}': {}; retrying in {:.2f}s",
                attempt,
                RETRY_ATTEMPTS,
                text[:60],
                exc,
                delay,
            )

            if stop_event.wait(delay):
                return None

    return None


def translate_chunk_factory(source_lang: str, target_lang: str) -> Callable[[list[str]], tuple[list[str], str | None]]:

    def translate_chunk(chunk: list[str]) -> tuple[list[str], str | None]:
        return chunk, translate_text("\n".join(chunk), source_lang, target_lang)

    return translate_chunk


def save_json(all_lines: list[str], results: dict[str, str], json_path: Path) -> None:
    try:
        translations: dict[str, str] = {line: results.get(line, line) for line in all_lines}
        with json_path.open("w", encoding="utf-8") as file:
            json.dump(translations, file, ensure_ascii=False, indent=2)
            file.write("\n")
        logger.info("JSON saved: {}", json_path.name)
    except Exception as exc:
        logger.error("Error saving JSON: {}", exc)


def main() -> int | None:
    from concurrent.futures import ThreadPoolExecutor, as_completed

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Translate lines in a text file with persistent caching and save a headerless JSON translation map."
    )
    parser.add_argument("-i", "--input", help="Input text file (one phrase per line)")
    parser.add_argument("-s", "--source", default="ru", help="Source language code (default: ru)")
    parser.add_argument("-t", "--target", default="en", help="Target language code (default: en)")
    parser.add_argument(
        "-d",
        "--db",
        default="~/.translate/translate.db",
        help="SQLite DB path for cache (default: ~/.translate/translate.db)",
    )
    parser.add_argument(
        "-w",
        "--max-workers",
        type=int,
        default=MAX_WORKERS,
        help=f"Max concurrent translation workers (default: {MAX_WORKERS})",
    )
    parser.add_argument(
        "-m",
        "--max-chunk-size",
        type=int,
        default=MAX_CHUNK_SIZE,
        help=f"Max characters per chunk (default: {MAX_CHUNK_SIZE})",
    )
    parser.add_argument(
        "-S",
        "--save-interval",
        type=int,
        default=SAVE_INTERVAL,
        help=f"Save progress interval in seconds (default: {SAVE_INTERVAL})",
    )
    parser.add_argument("-c", "--cache-stats", action="store_true", help="Show cache statistics and exit")
    args: argparse.Namespace = parser.parse_args()

    if not args.input and not args.cache_stats:
        parser.error("-i/--input is required unless --cache-stats is used")

    if args.max_workers < 1 or args.max_chunk_size < 1 or args.save_interval < 1:
        parser.error("--max-workers, --max-chunk-size, and --save-interval must be positive")

    db_path: Path = Path(args.db).expanduser()
    cache: TranslationCache = TranslationCache(db_path)

    try:
        if args.cache_stats:
            stats: dict[str, Any] = cache.stats()
            print("Translation cache stats")
            print("-----------------------")
            print(f"DB path: {db_path}")
            print(f"Total entries: {stats['total_entries']}")
            print(f"Last updated: {stats['last_updated']}")
            print("Top language pairs:")
            if stats["pairs"]:
                for pair in stats["pairs"]:
                    print(f"  {pair['source']} -> {pair['target']}: {pair['count']}")
            else:
                print("  (no entries)")
            return 0

        input_path: Path = Path(args.input)
        if not input_path.exists():
            logger.error("Input file not found: {}", input_path)
            return 1

        try:
            with input_path.open(encoding="utf-8") as file:
                all_lines: list[str] = [line.rstrip("\n") for line in file if line.strip()]
        except OSError as exc:
            logger.error("Error reading input file: {}", exc)
            return 1

        if not all_lines:
            logger.info("No non-empty lines found in {}", input_path.name)
            return 0

        source_lang: str = args.source
        target_lang: str = args.target

        if source_lang.lower().startswith(("ru", "ja", "fa", "ko", "zh")):
            to_translate_raw: list[str] = [line for line in all_lines if contains_asian(line)]
        else:
            to_translate_raw = list(all_lines)

        logger.info(
            "Loaded {} lines: {} flagged for translation, {} skipped",
            len(all_lines),
            len(to_translate_raw),
            len(all_lines) - len(to_translate_raw),
        )

        if not to_translate_raw:
            logger.info("No lines to translate for source_lang={}", source_lang)
            return 0

        to_translate_unique: list[str] = list(dict.fromkeys(to_translate_raw))
        logger.info(
            "Deduplicated: {} unique lines to translate (from {} total flagged)",
            len(to_translate_unique),
            len(to_translate_raw),
        )

        results: dict[str, str] = cache.get_many(to_translate_unique, source_lang, target_lang)
        logger.info("Cache hit: {}/{}", len(results), len(to_translate_unique))

        remaining: list[str] = [line for line in to_translate_unique if line not in results]
        json_path: Path = input_path.with_name(f"{input_path.stem}_{target_lang}.json")

        results_lock: threading.Lock = threading.Lock()
        stop_saving: threading.Event = threading.Event()
        to_cache: dict[str, str] = {}

        def save() -> None:
            with results_lock:
                save_json(all_lines, results, json_path)

        save()

        if remaining and not stop_event.is_set():
            chunks: list[list[str]] = create_chunks(remaining, args.max_chunk_size)
            num_workers: int = min(args.max_workers, len(chunks))
            logger.info(
                "Created {} chunk(s) from {} remaining lines (max {} chars per chunk), using {} worker(s)",
                len(chunks),
                len(remaining),
                args.max_chunk_size,
                num_workers,
            )

            def periodic_save() -> None:
                while not stop_saving.wait(args.save_interval):
                    save()

            save_thread: threading.Thread = threading.Thread(target=periodic_save, daemon=True)
            save_thread.start()

            try:
                translate_chunk: Callable[[list[str]], tuple[list[str], str | None]] = translate_chunk_factory(
                    source_lang, target_lang
                )

                with ThreadPoolExecutor(max_workers=num_workers) as executor:
                    future_to_chunk: dict[Any, list[str]] = {
                        executor.submit(translate_chunk, chunk): chunk for chunk in chunks
                    }
                    total: int = len(future_to_chunk)

                    for completed, future in enumerate(as_completed(future_to_chunk.keys()), 1):
                        if stop_event.is_set():
                            logger.info("Interrupted. Cancelling pending tasks and waiting for running ones...")
                            for pending_future in future_to_chunk:
                                pending_future.cancel()
                            break

                        chunk: list[str] = future_to_chunk[future]

                        try:
                            original_lines: list[str]
                            translated_text: str | None
                            original_lines, translated_text = future.result()

                            translated_lines: list[str] = translated_text.splitlines() if translated_text else []
                            translations: dict[str, str] = {}

                            if translated_text and len(translated_lines) == len(original_lines):
                                translations = dict(zip(original_lines, translated_lines))
                            else:
                                if translated_text:
                                    logger.warning(
                                        "Line-count mismatch ({} original vs {} translated); "
                                        "falling back to per-line translation",
                                        len(original_lines),
                                        len(translated_lines),
                                    )
                                else:
                                    logger.warning("Chunk translation failed; falling back to per-line translation")

                                for line in original_lines:
                                    if stop_event.is_set():
                                        break
                                    text: str | None = translate_text(line, source_lang, target_lang)
                                    if text is not None:
                                        translations[line] = text
                                    else:
                                        logger.error("Per-line translation failed for '{}'", line[:50])

                            with results_lock:
                                results.update(translations)

                            to_cache.update(translations)
                            logger.info(
                                "Processed chunk {}/{} ({}/{} lines translated)",
                                completed,
                                total,
                                len(translations),
                                len(chunk),
                            )

                            if len(to_cache) >= 50 or completed == total:
                                cache.set_many(to_cache, source_lang, target_lang)
                                to_cache.clear()

                        except Exception as exc:
                            logger.error("Unexpected error processing chunk starting with '{}': {}", chunk[0][:60], exc)

            finally:
                stop_saving.set()
                save_thread.join()
                if to_cache:
                    cache.set_many(to_cache, source_lang, target_lang)
                    logger.info("Saved {} new translations to cache", len(to_cache))

        save()

        if stop_event.is_set():
            logger.warning("Process was interrupted. Progress has been saved; rerun to resume.")
            return 130

        translated_count: int = sum(1 for line in all_lines if line in results and results[line] != line)
        logger.info("Translation complete: {}/{} lines changed", translated_count, len(all_lines))
        return 0

    finally:
        cache.close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        logger.warning("Interrupted by user. Exiting...")
        sys.exit(1)
