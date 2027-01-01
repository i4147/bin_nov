#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a batch translator that splits a Persian text file into size-bounded chunks, translates them to English concurrently via deep-translator's GoogleTranslator, and serializes successful results sorted by starting line.

## Goal

Read words.txt (Persian text), split it into chunks of at most CHUNK_SIZE characters along line boundaries, translate each chunk Persian to English in a fixed multiprocessing pool, and write all successful translations to fa_en.json as JSON sorted by the chunk's starting line. Logging via loguru. Termux/Android offline-ish batch tool; runs as a script.

## Interface

Constants: CHUNK_SIZE = 4500; MAX_WORKERS = 8; INPUT_FILE = Path("words.txt"); OUTPUT_FILE = Path("fa_en.json").

Type aliases: TranslationResult, a TypedDict with keys chunk_id (str), start_line (int), end_line (int), original (str), translated (str). Chunk = tuple[int, int, str] (start line, end line, text).

- chunk_file(file_path: Path, chunk_size: int = CHUNK_SIZE) -> list[Chunk]: stream the file as UTF-8 lines (keeping newline terminators) and accumulate lines until adding the next line would push the running size past chunk_size while the current chunk is non-empty; then flush a Chunk whose end line is the previous line's index and start accumulating anew. The final flush covers through the last line index. On any read error, log an error "Error reading file {file_path}: {exc}" and return whatever chunks were completed so far. An empty file yields no chunks. Chunk text is the exact concatenation of its source lines.
- translate_chunk(chunk_data: Chunk, chunk_index: int, total_chunks: int) -> TranslationResult | None: imports GoogleTranslator and loguru inside the function (multiprocessing-safe). All chunks except the first sleep 2 seconds before translating (client-side rate limiting). Translate with GoogleTranslator(source="fa", target="en").translate(text); a falsy translation returns None. Success returns the TranslationResult with chunk_id "{start_line}_{end_line}", the original chunk text, and the translated text. Any exception logs "Error translating chunk {start_line}_{end_line}: {exc}" and returns None; never raises.
- main() -> None: if INPUT_FILE is missing, log error "Input file {INPUT_FILE} not found." and return. Print "Extracting chunks...", chunk the file, print "Total chunks: {n}"; zero chunks logs warning "No text found to translate." and returns. Print "Translating chunks...", then run a multiprocessing Pool of MAX_WORKERS processes; submit every chunk with apply_async(translate_chunk, (chunk, index, total)); collect results in submission order via get(), keeping non-None results, and print "Progress: {i}/{total}" after each. If nothing succeeded, log warning "No translations were successful." and return. Print "Writing results to {OUTPUT_FILE}..." and write OUTPUT_FILE as UTF-8 JSON: {"translations": [results sorted by start_line]}, serialized with ensure_ascii=False and indent=2. Write errors log "Error writing output file: {exc}"; success prints "Done!". Entry point: raise SystemExit(main()) under the main guard.

## Behavior & Invariants

- Chunk boundaries never split a line; a chunk is the smallest run of whole lines whose accumulated size would otherwise exceed chunk_size (a single line longer than chunk_size forms its own oversized chunk).
- Workers are independent processes; the translator client is constructed per chunk inside the worker.
- Output JSON preserves the original text alongside its translation and is ordered by document position regardless of completion order.
- All failure paths log via loguru (logger.error / logger.warning) and return normally; the process never crashes on IO or translation errors.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python. This module does NOT use `from __future__ import annotations`.
- Stdlib: json, pathlib, time, typing (Final, TypedDict), multiprocessing (Pool; AsyncResult from multiprocessing.pool), all imported lazily where multiprocessing safety requires.
- Third-party, imported inside functions: loguru (logger.error, logger.warning), deep_translator (GoogleTranslator with source/target constructor strings and .translate(text) returning str or None).
"""

import json
from pathlib import Path
import time
from typing import Final, TypedDict


CHUNK_SIZE: Final[int] = 4500
MAX_WORKERS: Final[int] = 8
INPUT_FILE: Final[Path] = Path("words.txt")
OUTPUT_FILE: Final[Path] = Path("fa_en.json")


class TranslationResult(TypedDict):
    chunk_id: str
    start_line: int
    end_line: int
    original: str
    translated: str


Chunk = tuple[int, int, str]


def chunk_file(file_path: Path, chunk_size: int = CHUNK_SIZE) -> list[Chunk]:
    from loguru import logger

    chunks: list[Chunk] = []
    current_chunk: list[str] = []
    current_size: int = 0
    start_line: int = 0
    line_num: int = 0

    try:
        with file_path.open("r", encoding="utf-8") as f:
            for line_num, line in enumerate(f):
                if current_size + len(line) > chunk_size and current_chunk:
                    chunks.append((start_line, line_num - 1, "".join(current_chunk)))
                    current_chunk = [line]
                    current_size = len(line)
                    start_line = line_num
                else:
                    current_chunk.append(line)
                    current_size += len(line)
            if current_chunk:
                chunks.append((start_line, line_num, "".join(current_chunk)))
    except Exception as exc:
        logger.error(f"Error reading file {file_path}: {exc}")

    return chunks


def translate_chunk(chunk_data: Chunk, chunk_index: int, total_chunks: int) -> TranslationResult | None:
    from deep_translator import GoogleTranslator  # type: ignore[import-untyped]
    from loguru import logger

    start_line, end_line, text = chunk_data

    if chunk_index > 0:
        time.sleep(2)

    try:
        translator: GoogleTranslator = GoogleTranslator(source="fa", target="en")
        translated: str | None = translator.translate(text)
        if not translated:
            return None
        return {
            "chunk_id": f"{start_line}_{end_line}",
            "start_line": start_line,
            "end_line": end_line,
            "original": text,
            "translated": translated,
        }
    except Exception as exc:
        logger.error(f"Error translating chunk {start_line}_{end_line}: {exc}")
        return None


def main() -> None:
    from multiprocessing import Pool
    from multiprocessing.pool import AsyncResult
    from loguru import logger

    if not INPUT_FILE.exists():
        logger.error(f"Input file {INPUT_FILE} not found.")
        return

    print("Extracting chunks...")
    chunks: list[Chunk] = chunk_file(INPUT_FILE)
    print(f"Total chunks: {len(chunks)}")

    if not chunks:
        logger.warning("No text found to translate.")
        return

    print("Translating chunks...")
    translations: list[TranslationResult] = []
    total_chunks: int = len(chunks)

    with Pool(processes=MAX_WORKERS) as pool:
        async_results: list[AsyncResult[TranslationResult | None]] = [
            pool.apply_async(translate_chunk, (chunk, idx, total_chunks)) for idx, chunk in enumerate(chunks)
        ]

        for i, async_res in enumerate(async_results, 1):
            result: TranslationResult | None = async_res.get()
            if result is not None:
                translations.append(result)
            print(f"Progress: {i}/{total_chunks}")

    if not translations:
        logger.warning("No translations were successful.")
        return

    print(f"Writing results to {OUTPUT_FILE}...")
    try:
        final_data: dict[str, list[TranslationResult]] = {
            "translations": sorted(translations, key=lambda item: item["start_line"])
        }
        OUTPUT_FILE.write_text(json.dumps(final_data, ensure_ascii=False, indent=2), encoding="utf-8")
        print("Done!")
    except Exception as exc:
        logger.error(f"Error writing output file: {exc}")


if __name__ == "__main__":
    raise SystemExit(main())
