#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI that translates a large text file in resumable chunks through a selectable translation backend (six Python translation libraries with automatic fallback), running a small thread pool with retries, backoff, identity detection, atomic JSON saves and a failed-index log.

## Goal
Translate input.txt (default) into a JSON map from chunk index to translated text (chunks.json default), skipping chunks already present in the output on reruns, so interrupted sessions resume. Six backends are supported in priority order deepl, deep_translator, translate, translators_bing, googletrans, pygoogletranslation, with per-request delay and exponential retry backoff to survive rate limiting on mobile networks.

## Interface
Constants: DEFAULT_INPUT input.txt, DEFAULT_OUTPUT chunks.json, DEFAULT_FAILED failed.txt, DEFAULT_SOURCE en, DEFAULT_TARGET fr, DEFAULT_WORKERS 2, DEFAULT_DELAY 0.5, DEFAULT_CHUNK_SIZE 2500, DEFAULT_SAVE_EVERY 10, MAX_RETRIES 3, BACKOFF_BASE 2. LANG_MAPPING translates the ten common ISO codes (en, fr, es, de, it, pt, ru, zh, ja, ar) per backend: deep_translator wants full names (english, french, ...), deepl uppercase (EN, FR, ...), the others lowercase with zh rendered zh-CHS for translators_bing and zh-cn for googletrans; unmapped codes pass through unchanged. Module-global shutdown_flag starts False.

Functions:
- setup_logging(log_file: str = "translate_chunks.log") -> None. Removes default loguru sinks, adds a stderr sink at ERROR level and a file sink at DEBUG with 10 MB rotation.
- signal_handler(sig, frame) -> None. Sets shutdown_flag True and logs that current tasks will finish.
- split_into_chunks(text: str, chunk_size: int) -> list[str]. Empty text yields nothing; walks forward chunk_size characters at a time, backtracking the cut to the last space inside the window when the boundary does not fall on whitespace, stripping each piece, dropping empties, and always advancing (forced one-character advance when no progress) so it terminates.
- load_existing_output(output_path: Path) -> dict[str, str]. JSON map from the output file; a decode failure logs an error and returns an empty dict.
- save_json_atomic(data: dict[str, str], output_path: Path) -> None. Writes JSON (ensure_ascii False, indent 2) to a sibling temporary file with a .tmp suffix, then replaces the output; on failure the temp file is unlinked and the exception re-raised.
- is_identity_translation(text: str, translated: str) -> bool. Lowercased, stripped equality.
- Backend factories, each returning a Callable[[str], str] closing over mapped language codes: make_deep_translator creates a fresh deep_translator GoogleTranslator per call, logging and re-raising NotValidPayload and TranslationNotFound distinctly from unexpected errors; make_deepl_translator requires the DEEPL_API_KEY environment variable at call time (ValueError when unset) and uses deepl.Translator(auth_key).translate_text(text, target_lang=..., source_lang=...), returning result.text; make_translate_translator uses translate.Translator(from_lang=..., to_lang=...).translate(text); make_translators_bing_translator uses translators ts.translate_text(text, translator="bing", from_language=..., to_language=...); make_googletrans_translator and make_pygoogletranslation_translator serialize every call through a threading.Lock, the former via googletrans Translator().translate(text, src=..., dest=...) returning result.text, the latter via pygoogletranslation Translator().translate(text, source=..., target=...). Every factory's package import must happen inside the factory so that a missing library raises ImportError which the caller can catch.
- select_backend(source: str, target: str, backend: Optional[str] = None) -> Callable[[str], str]. Tries the priority list in order, skipping unavailable packages with a debug log, raising RuntimeError "No translation backend available" when none work. An explicit backend name must match the list (unknown or unavailable logs a warning and raises ValueError "Specified backend X not available").
- translate_chunk(chunk: str, index: int, translator: Callable[[str], str], delay: float, max_retries: int = MAX_RETRIES, backoff_base: int = BACKOFF_BASE) -> tuple[int, Optional[str]]. Returns immediately with None when shutdown_flag is set. Each attempt sleeps backoff_base raised to the attempt number before retrying (logged), calls the translator, then sleeps delay seconds to pace requests; a translation equal to the source (identity) raises ValueError and counts as a failure; the last attempt returns the index paired with None.
- process_chunks(chunks: list[str], translator, workers: int, delay: float, save_every: int, output_path: Path, failed_path: Path, existing_output: dict[str, str]) -> None. Results start as a copy of existing_output; submits every chunk to a ThreadPoolExecutor sized to workers and consumes futures as they complete: successes store the translation under the string index and, whenever the result count hits a multiple of save_every, save atomically with a log line; failures (including unexpected future errors) collect chunk indices. After the loop a final atomic save runs when there are results, and failed indices are appended sorted, one per line, to failed_path in append mode with an error log.
- main() -> None.

## Behavior & Invariants
CLI: description "Translate text file in chunks"; -i/--input default input.txt; -o/--output default chunks.json; --failed default failed.txt; -s/--source default en; -t/--target default fr; -b/--backend optional name; -w/--workers int default 2, validated to be 1 or 2 (parser.error "Workers must be between 1 and 2", exit 2); -d/--delay float default 0.5; --chunk-size int default 2500; --save-every int default 10; --no-continue store_true. SIGINT and SIGTERM install the handler. Flow: missing input logs and exits 1; unless --no-continue the existing output JSON loads and already-translated chunk indices are filtered out of the work list; no remaining chunks logs "No new chunks to process" and returns 0; backend selection failure exits 1; processing failure exits 1. Chunk keys in the JSON are stringified indices. Exit codes: 0 success including a fully skipped run, 1 for input, backend or processing errors, 2 for bad arguments.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python". Third-party (all six are direct dependencies): deep_translator (GoogleTranslator plus NotValidPayload and TranslationNotFound exceptions), deepl, googletrans, pygoogletranslation, translate, translators, and loguru for logging. Stdlib: argparse, concurrent.futures, json, os, pathlib, signal, sys, threading.Lock, time, typing. Keep the atomic temp-plus-replace JSON saves, the append-mode failed log, the locked single-flight google-style backends and the worker cap.

## Known Issues
Three defects in the original to fix. First, the three imports named Translator collide and the last one wins, so the googletrans and pygoogletranslation backends invoke the wrong package and always fail; alias each import and use the correct class per factory. Second, the factories wrapped empty try/except ImportError blocks (dead code) because imports happen at module level, so the fallback chain never skips missing libraries; perform each import inside its factory so ImportError propagates as intended, with the documented not-installed messages. Third, the final save is skipped when a shutdown signal arrives, discarding results collected after the last periodic save; the fixed behavior saves the accumulated results even while shutting down.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import signal
import sys
import tempfile
from threading import Lock
import time
from typing import Callable, Dict, List, Optional, Tuple

from deep_translator import GoogleTranslator
from deep_translator.exceptions import NotValidPayload, TranslationNotFound
import deepl
from googletrans import Translator
import loguru
from loguru import logger
from pygoogletranslation import Translator
from translate import Translator
import translators as ts


# Constants
DEFAULT_INPUT = "input.txt"
DEFAULT_OUTPUT = "chunks.json"
DEFAULT_FAILED = "failed.txt"
DEFAULT_SOURCE = "en"
DEFAULT_TARGET = "fr"
DEFAULT_WORKERS = 2
DEFAULT_DELAY = 0.5
DEFAULT_CHUNK_SIZE = 2500
DEFAULT_SAVE_EVERY = 10
MAX_RETRIES = 3
BACKOFF_BASE = 2

LANG_MAPPING = {
    "deep_translator": {
        "en": "english",
        "fr": "french",
        "es": "spanish",
        "de": "german",
        "it": "italian",
        "pt": "portuguese",
        "ru": "russian",
        "zh": "chinese",
        "ja": "japanese",
        "ar": "arabic",
    },
    "deepl": {
        "en": "EN",
        "fr": "FR",
        "es": "ES",
        "de": "DE",
        "it": "IT",
        "pt": "PT",
        "ru": "RU",
        "zh": "ZH",
        "ja": "JA",
        "ar": "AR",
    },
    "translate": {
        "en": "en",
        "fr": "fr",
        "es": "es",
        "de": "de",
        "it": "it",
        "pt": "pt",
        "ru": "ru",
        "zh": "zh",
        "ja": "ja",
        "ar": "ar",
    },
    "translators_bing": {
        "en": "en",
        "fr": "fr",
        "es": "es",
        "de": "de",
        "it": "it",
        "pt": "pt",
        "ru": "ru",
        "zh": "zh-CHS",
        "ja": "ja",
        "ar": "ar",
    },
    "googletrans": {
        "en": "en",
        "fr": "fr",
        "es": "es",
        "de": "de",
        "it": "it",
        "pt": "pt",
        "ru": "ru",
        "zh": "zh-cn",
        "ja": "ja",
        "ar": "ar",
    },
    "pygoogletranslation": {
        "en": "en",
        "fr": "fr",
        "es": "es",
        "de": "de",
        "it": "it",
        "pt": "pt",
        "ru": "ru",
        "zh": "zh",
        "ja": "ja",
        "ar": "ar",
    },
}

shutdown_flag = False


def setup_logging(log_file: str = "translate_chunks.log") -> None:
    logger.remove()
    logger.add(sys.stderr, level="ERROR")
    logger.add(log_file, level="DEBUG", rotation="10 MB")


def signal_handler(sig, frame) -> None:
    global shutdown_flag
    shutdown_flag = True
    logger.info("Shutdown signal received. Waiting for current tasks to complete...")


def split_into_chunks(text: str, chunk_size: int) -> list[str]:
    if not text:
        return []

    chunks = []
    start = 0
    length = len(text)

    while start < length:
        end = min(start + chunk_size, length)

        if end < length and not text[end].isspace():
            last_space = text.rfind(" ", start, end)
            if last_space > start:
                end = last_space

        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        start = end if end != start else end + 1

    return chunks


def load_existing_output(output_path: Path) -> dict[str, str]:
    if output_path.exists():
        try:
            with output_path.open("r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            logger.error(f"Failed to load existing output: {e}")
    return {}


def save_json_atomic(data: dict[str, str], output_path: Path) -> None:
    temp_path = output_path.with_suffix(".tmp")
    try:
        with temp_path.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        temp_path.replace(output_path)
    except Exception as e:
        if temp_path.exists():
            temp_path.unlink()
        raise e


def is_identity_translation(text: str, translated: str) -> bool:

    norm_orig = text.lower().strip()
    norm_trans = translated.lower().strip()
    return norm_orig == norm_trans


def make_deep_translator(source: str, target: str) -> Callable[[str], str]:
    source_lang = LANG_MAPPING["deep_translator"].get(source, source)
    target_lang = LANG_MAPPING["deep_translator"].get(target, target)

    def translate(text: str) -> str:
        try:
            translator = GoogleTranslator(source=source_lang, target=target_lang)
            return translator.translate(text)
        except (TranslationNotFound, NotValidPayload) as e:
            logger.error(f"Translation failed for deep_translator: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error in deep_translator: {e}")
            raise

    return translate


def make_deepl_translator(source: str, target: str) -> Callable[[str], str]:
    try:
        pass
    except ImportError:
        raise ImportError("deepl package not installed")

    source_lang = LANG_MAPPING["deepl"].get(source, source)
    target_lang = LANG_MAPPING["deepl"].get(target, target)

    def translate(text: str) -> str:
        try:
            auth_key = os.getenv("DEEPL_API_KEY")
            if not auth_key:
                raise ValueError("DEEPL_API_KEY environment variable not set")
            translator = deepl.Translator(auth_key)
            result = translator.translate_text(text, target_lang=target_lang, source_lang=source_lang)
            return result.text
        except Exception as e:
            logger.error(f"Translation failed for deepl: {e}")
            raise

    return translate


def make_translate_translator(source: str, target: str) -> Callable[[str], str]:
    try:
        pass
    except ImportError:
        raise ImportError("translate package not installed")

    source_lang = LANG_MAPPING["translate"].get(source, source)
    target_lang = LANG_MAPPING["translate"].get(target, target)

    def translate(text: str) -> str:
        try:
            translator = Translator(from_lang=source_lang, to_lang=target_lang)
            return translator.translate(text)
        except Exception as e:
            logger.error(f"Translation failed for translate: {e}")
            raise

    return translate


def make_translators_bing_translator(source: str, target: str) -> Callable[[str], str]:
    try:
        pass
    except ImportError:
        raise ImportError("translators package not installed")

    source_lang = LANG_MAPPING["translators_bing"].get(source, source)
    target_lang = LANG_MAPPING["translators_bing"].get(target, target)

    def translate(text: str) -> str:
        try:
            return ts.translate_text(text, translator="bing", from_language=source_lang, to_language=target_lang)
        except Exception as e:
            logger.error(f"Translation failed for translators_bing: {e}")
            raise

    return translate


def make_googletrans_translator(source: str, target: str) -> Callable[[str], str]:
    try:
        pass
    except ImportError:
        raise ImportError("googletrans package not installed")

    source_lang = LANG_MAPPING["googletrans"].get(source, source)
    target_lang = LANG_MAPPING["googletrans"].get(target, target)

    lock = Lock()

    def translate(text: str) -> str:
        try:
            with lock:
                translator = Translator()
                result = translator.translate(text, src=source_lang, dest=target_lang)
                return result.text
        except Exception as e:
            logger.error(f"Translation failed for googletrans: {e}")
            raise

    return translate


def make_pygoogletranslation_translator(source: str, target: str) -> Callable[[str], str]:
    try:
        pass
    except ImportError:
        raise ImportError("pygoogletranslation package not installed")

    source_lang = LANG_MAPPING["pygoogletranslation"].get(source, source)
    target_lang = LANG_MAPPING["pygoogletranslation"].get(target, target)

    lock = Lock()

    def translate(text: str) -> str:
        try:
            with lock:
                translator = Translator()
                return translator.translate(text, source=source_lang, target=target_lang)
        except Exception as e:
            logger.error(f"Translation failed for pygoogletranslation: {e}")
            raise

    return translate


def select_backend(source: str, target: str, backend: Optional[str] = None) -> Callable[[str], str]:
    backends = [
        ("deepl", make_deepl_translator),
        ("deep_translator", make_deep_translator),
        ("translate", make_translate_translator),
        ("translators_bing", make_translators_bing_translator),
        ("googletrans", make_googletrans_translator),
        ("pygoogletranslation", make_pygoogletranslation_translator),
    ]

    if backend:
        for name, factory in backends:
            if name == backend:
                try:
                    return factory(source, target)
                except ImportError:
                    logger.warning(f"Backend {backend} not available")
                    break
        raise ValueError(f"Specified backend {backend} not available")

    for name, factory in backends:
        try:
            return factory(source, target)
        except ImportError:
            logger.debug(f"Backend {name} not available")
            continue

    raise RuntimeError("No translation backend available")


def translate_chunk(
    chunk: str,
    index: int,
    translator: Callable[[str], str],
    delay: float,
    max_retries: int = MAX_RETRIES,
    backoff_base: int = BACKOFF_BASE,
) -> tuple[int, Optional[str]]:
    if shutdown_flag:
        return index, None

    for attempt in range(max_retries):
        try:
            if attempt > 0:
                backoff = backoff_base**attempt
                logger.info(f"Retry {attempt + 1}/{max_retries} for chunk {index} after {backoff}s delay")
                time.sleep(backoff)

            translated = translator(chunk)
            time.sleep(delay)

            if is_identity_translation(chunk, translated):
                logger.warning(f"Identity translation detected for chunk {index}, retrying")
                raise ValueError("Identity translation detected")

            return index, translated
        except Exception as e:
            logger.error(f"Attempt {attempt + 1} failed for chunk {index}: {e}")
            if attempt == max_retries - 1:
                return index, None

    return index, None


def process_chunks(
    chunks: list[str],
    translator: Callable[[str], str],
    workers: int,
    delay: float,
    save_every: int,
    output_path: Path,
    failed_path: Path,
    existing_output: dict[str, str],
) -> None:
    results = existing_output.copy()
    failed_indices = set()

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(translate_chunk, chunk, i, translator, delay): i for i, chunk in enumerate(chunks)}

        for future in as_completed(futures):
            if shutdown_flag:
                break

            index = futures[future]
            try:
                chunk_index, translated = future.result()
                if translated is not None:
                    results[str(chunk_index)] = translated
                    logger.info(f"Translated chunk {chunk_index}")

                    if len(results) % save_every == 0:
                        save_json_atomic(results, output_path)
                        logger.info(f"Periodic save after {len(results)} chunks")
                else:
                    failed_indices.add(chunk_index)
                    logger.error(f"Failed to translate chunk {chunk_index}")
            except Exception as e:
                failed_indices.add(index)
                logger.error(f"Unexpected error processing chunk {index}: {e}")

    if results and not shutdown_flag:
        save_json_atomic(results, output_path)

    if failed_indices:
        with failed_path.open("a", encoding="utf-8") as f:
            for index in sorted(failed_indices):
                f.write(f"{index}\n")
        logger.error(f"Saved {len(failed_indices)} failed chunk indices to {failed_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Translate text file in chunks")
    parser.add_argument("-i", "--input", default=DEFAULT_INPUT, help="Input text file")
    parser.add_argument("-o", "--output", default=DEFAULT_OUTPUT, help="Output JSON file")
    parser.add_argument("--failed", default=DEFAULT_FAILED, help="Failed chunk indices file")
    parser.add_argument("-s", "--source", default=DEFAULT_SOURCE, help="Source language code")
    parser.add_argument("-t", "--target", default=DEFAULT_TARGET, help="Target language code")
    parser.add_argument("-b", "--backend", help="Translator backend")
    parser.add_argument("-w", "--workers", type=int, default=DEFAULT_WORKERS, help="Number of workers")
    parser.add_argument("-d", "--delay", type=float, default=DEFAULT_DELAY, help="Delay between requests in seconds")
    parser.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE, help="Characters per chunk")
    parser.add_argument("--save-every", type=int, default=DEFAULT_SAVE_EVERY, help="Save JSON every N chunks")
    parser.add_argument("--no-continue", action="store_true", help="Start fresh, ignore existing output")

    args = parser.parse_args()

    if args.workers < 1 or args.workers > 2:
        parser.error("Workers must be between 1 and 2")

    setup_logging()
    logger.info(f"Starting translation with args: {vars(args)}")

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    input_path = Path(args.input)
    output_path = Path(args.output)
    failed_path = Path(args.failed)

    if not input_path.exists():
        logger.error(f"Input file {input_path} does not exist")
        sys.exit(1)

    existing_output = {}
    if not args.no_continue and output_path.exists():
        existing_output = load_existing_output(output_path)
        logger.info(f"Loaded existing output with {len(existing_output)} chunks")

    try:
        with input_path.open("r", encoding="utf-8") as f:
            text = f.read()
        logger.info(f"Read {len(text)} characters from {input_path}")
    except Exception as e:
        logger.error(f"Failed to read input file: {e}")
        sys.exit(1)

    chunks = split_into_chunks(text, args.chunk_size)
    logger.info(f"Split text into {len(chunks)} chunks")

    if existing_output:
        chunks = [chunk for i, chunk in enumerate(chunks) if str(i) not in existing_output]
        logger.info(f"Skipping {len(existing_output)} already translated chunks, processing {len(chunks)} remaining")

    if not chunks:
        logger.info("No new chunks to process")
        return

    try:
        translator = select_backend(args.source, args.target, args.backend)
        logger.info(f"Using {translator.__module__} backend")
    except Exception as e:
        logger.error(f"Failed to initialize translator: {e}")
        sys.exit(1)

    try:
        process_chunks(
            chunks=chunks,
            translator=translator,
            workers=args.workers,
            delay=args.delay,
            save_every=args.save_every,
            output_path=output_path,
            failed_path=failed_path,
            existing_output=existing_output,
        )
    except Exception as e:
        logger.error(f"Processing failed: {e}")
        sys.exit(1)

    logger.info("Translation completed successfully")


if __name__ == "__main__":
    raise SystemExit(main())
