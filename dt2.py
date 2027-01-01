#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI that batch-translates the lines of a text file through deep_translator GoogleTranslator using a multiprocessing pool, with chunking, Cyrillic pre-filtering, exponential-backoff retries, a periodic progress saver and three output formats.

## Goal
Translate one phrase per line from a source language (default Russian) to a target (default English), writing results next to the input file: stem_target plus the input suffix, a stem_target.json report and a stem_target_failed.txt list. Built for interrupted-friendly long runs on Android: progress is saved repeatedly and Ctrl+C or SIGTERM exits gracefully without losing completed work.

## Interface
Module constants (Final): MAX_WORKERS 8, RETRY_ATTEMPTS 4, RETRY_DELAY 0.6, MAX_CHUNK_SIZE 2000, SAVE_INTERVAL 10, and CYRILLIC_RE, a compiled regex matching Cyrillic Unicode blocks (0400 to 04FF, 0500 to 052F, 2DE0 to 2DFF, A640 to A69F, 1C80 to 1C8F). Module-global flag interrupted starts False.

Functions:
- signal_handler(signum: int, frame: Any) -> None. Sets interrupted True and logs a warning that progress will be saved and the process exits gracefully.
- contains_cyrillic(text: str) -> bool. True when CYRILLIC_RE finds a match.
- create_chunks(lines: list[str], max_chunk_size: int) -> list[list[str]]. Greedy packer that charges each line its length plus one for the joining newline; a line longer than the budget is flushed alone into its own chunk; preserves input order.
- translate_chunk(chunk: list[str], source_lang: str, target_lang: str) -> tuple[list[str], str | None]. Worker-side function; constructs a fresh GoogleTranslator per call, joins the chunk with newlines and retries up to RETRY_ATTEMPTS; on exception it logs a warning naming the attempt, the chunk head truncated to 60 characters and the error, then sleeps RETRY_DELAY times two to the power attempt minus one plus uniform jitter up to a quarter of that delay (no sleep after the final attempt); returns the chunk paired with the translated text, or None when interrupted or all attempts fail.
- save_progress(all_lines: list[str], results: dict[str, str], output_path: Path, json_path: Path, failed_path: Path, source_lang: str, target_lang: str, output_type: str = "json") -> None.
- main() -> None.

## Behavior & Invariants
CLI: description "Translate lines in a text file with progress saving."; -i/--input (no default; when absent parser.error with "the following arguments are required: -i/--input", exit 2); -s/--source default ru; -t/--target default en; -o/--output-type choices text, json, merged, default json; --max-workers int default MAX_WORKERS; --max-chunk-size int default MAX_CHUNK_SIZE; --save-interval int default SAVE_INTERVAL. SIGINT and SIGTERM both install the handler. A missing input file logs "Input file not found: path" and returns without writing anything; a read error logs "Error reading input file: reason"; an empty file prints "No non-empty lines found in name". Lines are read as UTF-8 with newline stripping and blank lines dropped.

When the source language lowercased starts with ru, only lines containing Cyrillic are queued and the rest are counted as skipped; any other source queues everything. A summary line reports loaded, flagged and skipped counts, then duplicate source lines are dropped preserving first occurrence order and a dedup count is printed. If nothing remains, print "No lines to translate for source_lang=..." and return. results maps each unique original line to its translation; duplicates therefore share one entry.

Output paths are siblings of the input: stem_target with the input suffix, stem_target.json, and stem_target_failed.txt. save_progress classifies lines: successful means present in results with a truthy translation different from the original; failed means present but empty or identical to the original; everything else is untranslated. In json mode it writes metadata (source and target languages, total, translated, failed, untranslated, interrupted flag, timestamp formatted year-month-day hour:minute:second) plus the successful translations, ensure_ascii False, indent 2, and separately writes each failed line to the failed file; the saved message appends the failed count and file. In text mode it writes one line per input line, the translation when known else the original. In merged mode it writes each original line followed by its translation, a blank line when untranslated or identity-translated. Unknown output type logs an error and returns. The whole save is wrapped so any exception is logged as "Error saving progress: reason" instead of crashing.

Execution: save once before translating, then chunk the unique lines. Worker count is max(1, --max-workers) capped at the chunk count. A daemon saver thread saves every save-interval seconds under a lock, and the result loop also saves whenever the interval has elapsed since the last save. Chunks are submitted with apply_async to a multiprocessing Pool and harvested in submission order; each success splits the returned text by newlines and, only if the line count matches the source chunk, maps line by line into results, printing a per-chunk progress line with truncated samples. A mismatch logs a warning and falls back to translating each line individually; a failed chunk logs an error and also retries per line, recording the original text whenever a single line fails or returns None. Interruption during harvesting prints "Interrupted. Waiting for running tasks to complete...", terminates the pool and breaks; a KeyboardInterrupt inside the loop sets the interrupted flag. After the loop, save progress one final time; when interrupted, warn that progress was saved and print "You can resume by running the command again."; otherwise print "Translation complete: X/Y lines translated successfully" counting lines whose translation differs from the original.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; no future import in this module. Third-party as used: loguru logger with brace-style formatted warnings and errors; deep_translator GoogleTranslator(source=..., target=...).translate(text) returning str or None, imported lazily inside the worker and main. multiprocessing is imported inside main. Stdlib: argparse, json, pathlib, random, re, signal, sys, threading, time, typing. Keep the pool-of-chunks design with per-chunk retries and the daemon saver thread protected by a lock. Guard: call main under SystemExit and turn a caught KeyboardInterrupt into sys.exit(1).

## Known Issues
The closing message claims the run can be resumed, but no prior output is ever read back: results start empty on every invocation, so rerunning repeats all translation work. The fixed behavior is to keep processing from scratch and not imply otherwise (or implement resume by loading the JSON report, which the original never does).
"""

import argparse
import json
from pathlib import Path
import random
import re
import signal
import sys
import threading
import time
from typing import Any, Final

from loguru import logger


MAX_WORKERS: Final[int] = 8
RETRY_ATTEMPTS: Final[int] = 4
RETRY_DELAY: Final[float] = 0.6
MAX_CHUNK_SIZE: Final[int] = 2000
SAVE_INTERVAL: Final[int] = 10
CYRILLIC_RE: Final[re.Pattern[str]] = re.compile(r"[\u0400-\u04FF\u0500-\u052F\u2DE0-\u2DFF\uA640-\uA69F\u1C80-\u1C8F]")

interrupted: bool = False


def signal_handler(signum: int, frame: Any) -> None:
    global interrupted
    interrupted = True
    logger.warning("Received interrupt signal (Ctrl+C). Saving progress and exiting gracefully...")


def contains_cyrillic(text: str) -> bool:
    return bool(CYRILLIC_RE.search(text))


def create_chunks(lines: list[str], max_chunk_size: int) -> list[list[str]]:
    chunks: list[list[str]] = []
    current_chunk: list[str] = []
    current_size: int = 0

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


def translate_chunk(chunk: list[str], source_lang: str, target_lang: str) -> tuple[list[str], str | None]:
    from deep_translator import GoogleTranslator

    if interrupted:
        return (chunk, None)
    chunk_text = "\n".join(chunk)
    translator = GoogleTranslator(source=source_lang, target=target_lang)
    for attempt in range(1, RETRY_ATTEMPTS + 1):
        if interrupted:
            return (chunk, None)
        try:
            translated = translator.translate(chunk_text)
            if translated is not None:
                return (chunk, translated)
        except Exception as e:
            if interrupted:
                return (chunk, None)
            delay = RETRY_DELAY * (2 ** (attempt - 1))
            jitter = random.uniform(0, delay * 0.25)
            sleep_time = delay + jitter
            logger.warning(
                "Translate attempt {}/{} failed for chunk starting '{}...': {}. Retrying in {:.2f}s",
                attempt,
                RETRY_ATTEMPTS,
                (chunk[0][:60] + "...") if chunk else "",
                e,
                sleep_time,
            )
            if attempt < RETRY_ATTEMPTS:
                time.sleep(sleep_time)
    return (chunk, None)


def save_progress(
    all_lines: list[str],
    results: dict[str, str],
    output_path: Path,
    json_path: Path,
    failed_path: Path,
    source_lang: str,
    target_lang: str,
    output_type: str = "json",
) -> None:
    try:
        successful = {
            line: results[line] for line in all_lines if line in results and results[line] and results[line] != line
        }

        failed = [line for line in all_lines if line in results and (not results[line] or results[line] == line)]

        if output_type == "text":
            with output_path.open("w", encoding="utf-8") as f:
                for line in all_lines:
                    if line in results:
                        f.write(f"{results[line]}\n")
                    else:
                        f.write(f"{line}\n")
            saved_name = output_path.name
            shown_translated = sum(1 for line in all_lines if line in results)

        elif output_type == "json":
            json_data = {
                "metadata": {
                    "source_lang": source_lang,
                    "target_lang": target_lang,
                    "total_lines": len(all_lines),
                    "translated_lines": len(successful),
                    "failed_lines": len(failed),
                    "untranslated_lines": len(all_lines) - len(successful) - len(failed),
                    "interrupted": interrupted,
                    "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                },
                "translations": successful,
            }
            with json_path.open("w", encoding="utf-8") as f:
                json.dump(json_data, f, ensure_ascii=False, indent=2)

            with failed_path.open("w", encoding="utf-8") as f:
                for line in failed:
                    f.write(f"{line}\n")

            saved_name = json_path.name
            shown_translated = len(successful)

        elif output_type == "merged":
            shown_translated = 0
            with output_path.open("w", encoding="utf-8") as f:
                for line in all_lines:
                    f.write(f"{line}\n")
                    if line in results:
                        tgt = results[line]
                        if not tgt or tgt == line:
                            f.write("\n")
                        else:
                            f.write(f"{tgt}\n")
                            shown_translated += 1
                    else:
                        f.write("\n")
            saved_name = output_path.name

        else:
            logger.error("Unknown output type: {}", output_type)
            return

        msg = f"Progress saved: {shown_translated}/{len(all_lines)} lines translated (Output: {saved_name})"
        if output_type == "json":
            msg += f" | failed: {len(failed)} (see {failed_path.name})"
        print(msg)
    except Exception as e:
        logger.error("Error saving progress: {}", e)


def main() -> None:
    import multiprocessing as mp
    from deep_translator import GoogleTranslator

    global interrupted
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    parser = argparse.ArgumentParser(description="Translate lines in a text file with progress saving.")
    parser.add_argument("-i", "--input", help="Input text file (one phrase per line)")
    parser.add_argument("-s", "--source", default="ru", help="Source language code (default: ru)")
    parser.add_argument("-t", "--target", default="en", help="Target language code (default: en)")
    parser.add_argument(
        "-o",
        "--output-type",
        choices=["text", "json", "merged"],
        default="json",
        help=(
            "Output type: "
            "'text' (translated lines only), "
            "'json' (structured JSON; failed lines go to a separate file), "
            "'merged' (source line + translation line pairs). "
            "Default: json"
        ),
    )
    parser.add_argument(
        "--max-workers", type=int, default=MAX_WORKERS, help=f"Max worker processes (default: {MAX_WORKERS})"
    )
    parser.add_argument(
        "--max-chunk-size",
        type=int,
        default=MAX_CHUNK_SIZE,
        help=f"Max characters per chunk (default: {MAX_CHUNK_SIZE})",
    )
    parser.add_argument(
        "--save-interval",
        type=int,
        default=SAVE_INTERVAL,
        help=f"Save progress interval in seconds (default: {SAVE_INTERVAL})",
    )
    args = parser.parse_args()

    if not args.input:
        parser.error("the following arguments are required: -i/--input")

    input_path = Path(args.input)
    if not input_path.exists():
        logger.error("Input file not found: {}", input_path)
        return

    try:
        with input_path.open(encoding="utf-8") as f:
            all_lines = [w.rstrip("\n") for w in f if w.strip() != ""]
    except Exception as e:
        logger.error("Error reading input file: {}", e)
        return

    if not all_lines:
        print(f"No non-empty lines found in {input_path.name}")
        return

    source_lang = args.source
    target_lang = args.target

    if source_lang.lower() == "ru" or source_lang.lower().startswith("ru"):
        to_translate_raw = [line for line in all_lines if contains_cyrillic(line)]
        skipped_lines = [line for line in all_lines if not contains_cyrillic(line)]
    else:
        to_translate_raw = list(all_lines)
        skipped_lines = []

    print(
        f"Loaded {len(all_lines)} lines: {len(to_translate_raw)} flagged for translation, {len(skipped_lines)} skipped"
    )

    if not to_translate_raw:
        print(f"No lines to translate for source_lang={source_lang}")
        return

    seen: set[str] = set()
    to_translate_unique: list[str] = []
    for line in to_translate_raw:
        if line not in seen:
            seen.add(line)
            to_translate_unique.append(line)

    print(
        f"Deduplicated: {len(to_translate_unique)} unique lines to translate "
        f"(from {len(to_translate_raw)} total flagged)"
    )

    results: dict[str, str] = {}
    remaining_to_translate = list(to_translate_unique)

    output_path = input_path.with_name(f"{input_path.stem}_{target_lang}{input_path.suffix}")
    json_path = input_path.with_name(f"{input_path.stem}_{target_lang}.json")
    failed_path = input_path.with_name(f"{input_path.stem}_{target_lang}_failed.txt")

    save_progress(all_lines, results, output_path, json_path, failed_path, source_lang, target_lang, args.output_type)

    if remaining_to_translate and not interrupted:
        chunks = create_chunks(remaining_to_translate, args.max_chunk_size)
        num_workers = min(max(1, args.max_workers), len(chunks))
        print(
            f"Created {len(chunks)} chunk(s) from {len(remaining_to_translate)} "
            f"remaining lines (max {args.max_chunk_size} chars per chunk), "
            f"using {num_workers} worker(s)"
        )

        last_save_time = time.time()
        save_lock = threading.Lock()

        def periodic_save() -> None:
            nonlocal last_save_time
            while not interrupted:
                time.sleep(args.save_interval)
                if not interrupted:
                    with save_lock:
                        save_progress(
                            all_lines,
                            results,
                            output_path,
                            json_path,
                            failed_path,
                            source_lang,
                            target_lang,
                            args.output_type,
                        )
                        last_save_time = time.time()

        save_thread = threading.Thread(target=periodic_save, daemon=True)
        save_thread.start()

        try:
            with mp.Pool(processes=num_workers) as pool:
                async_results = [
                    (pool.apply_async(translate_chunk, (chunk, source_lang, target_lang)), chunk) for chunk in chunks
                ]

                completed = 0
                total = len(async_results)

                for async_result, chunk in async_results:
                    if interrupted:
                        print("Interrupted. Waiting for running tasks to complete...")
                        pool.terminate()
                        break

                    completed += 1
                    try:
                        original_lines, translated_text = async_result.get()
                        if translated_text and not interrupted:
                            translated_lines = translated_text.splitlines()
                            if len(translated_lines) == len(original_lines):
                                for i, original_line in enumerate(original_lines):
                                    results[original_line] = translated_lines[i]
                            else:
                                logger.warning(
                                    "Line-count mismatch in chunk ({} original vs {} translated). "
                                    "Falling back to per-line translation for this chunk.",
                                    len(original_lines),
                                    len(translated_lines),
                                )
                                for line in original_lines:
                                    if interrupted:
                                        break
                                    try:
                                        per_line_translator = GoogleTranslator(source=source_lang, target=target_lang)
                                        t = per_line_translator.translate(line)
                                        if t is None:
                                            t = line
                                        results[line] = t
                                    except Exception as e:
                                        logger.error("Per-line fallback failed for '{}': {}", line[:50], e)
                                        results[line] = line
                            sample_src = (
                                original_lines[0][:40] + ("..." if len(original_lines[0]) > 40 else "")
                                if original_lines
                                else ""
                            )
                            sample_tgt = results.get(original_lines[0] if original_lines else "", "")[:60]
                            print(f"Translated chunk {completed}/{total} (sample: '{sample_src}' → '{sample_tgt}')")
                        else:
                            if not interrupted:
                                logger.error(
                                    "Failed to translate chunk starting with: {}",
                                    (chunk[0][:60] + "...") if chunk else "",
                                )
                                for line in chunk:
                                    try:
                                        t = GoogleTranslator(source=source_lang, target=target_lang).translate(line)
                                        if t is None:
                                            t = line
                                        results[line] = t
                                    except Exception as e:
                                        logger.error("Per-line retry failed for '{}': {}", line[:50], e)
                                        results[line] = line
                    except Exception as e:
                        if not interrupted:
                            logger.error(
                                "Unexpected error processing chunk starting with '{}': {}",
                                (chunk[0][:60] + "...") if chunk else "",
                                e,
                            )

                    if time.time() - last_save_time >= args.save_interval:
                        with save_lock:
                            save_progress(
                                all_lines,
                                results,
                                output_path,
                                json_path,
                                failed_path,
                                source_lang,
                                target_lang,
                                args.output_type,
                            )
                            last_save_time = time.time()

        except KeyboardInterrupt:
            logger.warning("Keyboard interrupt detected. Saving progress...")
            interrupted = True
        except Exception as e:
            logger.error("Unexpected error: {}", e)

    save_progress(all_lines, results, output_path, json_path, failed_path, source_lang, target_lang, args.output_type)

    if interrupted:
        logger.warning("Process was interrupted. Progress has been saved.")
        print("You can resume by running the command again.")
    else:
        translated_count = sum(1 for line in all_lines if line in results and results[line] != line)
        print(f"Translation complete: {translated_count}/{len(all_lines)} lines translated successfully")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        logger.warning("Interrupted by user. Exiting...")
        sys.exit(1)
