#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a resumable Termux CLI chunk translator that reads a text file, splits it into character-limited chunks, translates the chunks concurrently through a pluggable backend with global rate limiting and retries, and stores results in a JSON map that survives interruption and reruns.

## Goal
Translate a plain-text input file (default input.txt) into a target language, writing a JSON object whose keys are zero-based chunk indexes as strings and whose values are the translated chunk texts (default output chunks.json). Long input is split into chunks of at most a configured character count, broken at whitespace when possible. The run is resumable: previously translated chunks are loaded from the output file and skipped; failures are recorded in a failed-index file (default failed.txt) without aborting the run. Designed for Termux/Android with several optional translation libraries, only one of which needs to be installed.

## Interface
Module-level contract:
- Translator is Callable[[str], str].
- FALLBACK_BACKENDS: fixed order deepl, deep_translator, translate, translators_bing, googletrans, pygoogletranslation.
- LANGUAGE_ALIASES: maps auto to auto, zh-cn, zh_cn, and zh to zh-CN; zh-tw and zh_tw to zh-TW; he to iw; jv to jw; pt-br and pt_br to pt.
- BACKEND_FACTORIES: dict mapping each backend name in FALLBACK_BACKENDS (except there is no auto key) to its factory Callable[[str, str], Translator].
- class TranslationError(RuntimeError).
- class RequestLimiter: __init__(delay: float) clamps delay to at least 0 and holds a lock and a next-request timestamp; wait() blocks under the lock until the scheduled time if needed (sleeping inside the lock) and then schedules the next slot monotonic-now plus delay, providing process-wide pacing across threads.
- class SerializedTranslator: wraps a Translator with a lock so concurrent calls are serialized; __call__(text: str) -> str.
- normalize_language(language: str) -> str: strip, lowercase lookup in LANGUAGE_ALIASES, else the stripped text.
- Language adapters: deep_translator form passes zh-CN and zh-TW through; DeepL form uppercases and maps EN to EN-US, PT to PT-PT, ZH-CN to ZH-HANS, ZH-TW to ZH-HANT; google-style form lowercases and replaces underscores with dashes.
- Backend factories, all returning a Translator: deep_translator builds a GoogleTranslator per call from lazily imported deep_translator; deepl requires the DEEPL_API_KEY environment variable (RuntimeError otherwise), builds one DeepLClient from the key, and returns the text attribute of each result; translate builds a from_lang/to_lang client per call from lazily imported translate; translators_bing calls translators.translate_text with translator bing from lazily imported translators; googletrans and pygoogletranslation build clients lazily, call translate with src and dest, extract the text attribute (falling back to the result object for pygoogletranslation), and each wraps its translator in SerializedTranslator.
- configure_logging() -> None: loguru with all default sinks removed, a DEBUG file sink translate_chunks.log with 5 MB rotation, UTF-8, enqueue, and a stderr sink at ERROR level, both without backtrace or diagnose.
- split_into_chunks(text: str, chunk_size: int) -> list[str]: ValueError when chunk_size <= 0; repeatedly cut chunks no longer than chunk_size, preferring the last space, tab, newline, or carriage return boundary within the window; when no whitespace boundary exists, cut hard at the limit; each chunk is stripped and empty chunks skipped.
- load_existing_output(path: Path, continue_run: bool) -> dict[str, str]: empty dict when not continuing or the file is missing; unreadable or invalid JSON and non-object content raise RuntimeError; only string values survive, keyed by their string indexes.
- atomic_save(path: Path, translations: dict[str, str]) -> None: create parent dirs, write JSON (ensure_ascii False, indent 2, plus a trailing newline) into a named temporary file in the target directory, flush and fsync, then os.replace onto the destination, removing the temp file if anything failed.
- append_failed(path: Path, chunk_index: int) -> None: create parent dirs and append the index and a newline.
- is_identity_translation(source: str, translated: str) -> bool: stripped, casefolded equality.
- choose_backend(requested: str | None) -> str: an explicit known name is returned after checking deepl's key requirement (RuntimeError otherwise); unknown names raise RuntimeError listing the valid names sorted; None or auto walks FALLBACK_BACKENDS, skipping deepl without a key, and raises RuntimeError when nothing is installed.
- translate_one(index: int, text: str, translator: Translator, limiter: RequestLimiter, attempts: int = 3) -> tuple[int, str]: per attempt take a rate slot, translate, strip; an empty result or an identity result raises TranslationError; exceptions sleep 2 raised to attempt minus one seconds between tries; exhaustion raises TranslationError naming the chunk and attempt count.
- parse_args() -> argparse.Namespace: description "Translate a text file in resumable chunks."; -i/--input default input.txt; -o/--output default chunks.json; --failed default failed.txt; -s/--source default en; -t/--target default fr; -b/--backend choices auto plus all BACKEND_FACTORIES keys, default auto; -w/--workers int default 2; -d/--delay float default 0.5; --chunk-size int default 2500; --save-every int default 10; --no-continue store_true.
- validate_args(args) -> None: ValueError unless workers is 1 or 2, delay is nonnegative, chunk_size is positive, and save_every is positive.
- read_input(path: Path) -> str: UTF-8 read; OSError becomes RuntimeError naming the file.
- run(args) -> int: full pipeline (see Behavior); main() -> int: configure logging, run, returning 130 on KeyboardInterrupt (after logging that completed translations were saved) and 1 with a fatal-error log on any other exception. Entry: main guard with raise SystemExit(main()). Exit codes: 0 success or nothing to translate; 1 fatal error or failed chunks; 130 interrupt; argparse usage errors exit 2.

## Behavior and Invariants
- Validation runs before any I/O. Input is read and chunked; the output file (when continuing) is loaded and pruned to digit keys whose index is within the current chunk count, so stale entries from a different input are dropped.
- Pending chunks are translated on a thread pool of at most two workers with a shared RequestLimiter pacing requests globally; googletrans-family translators are additionally serialized per call because their clients are not thread-safe.
- Each completed chunk updates the in-memory map; after every save_every completions and once at the end the map is saved atomically, so an interrupted run loses at most the unsaved completions. On interrupt, outstanding futures are cancelled and the map is saved via the main handler.
- Failures append the chunk index to the failed file and never abort the run; the final exit code is 1 when any chunk lacks a translation, with an error naming the failed-file path.
- Nothing-to-do runs still rewrite the output file atomically and exit 0.

## Constraints
Stdlib: argparse, json, os, pathlib, sys, tempfile, threading, time, typing, concurrent.futures (ThreadPoolExecutor, as_completed). Third-party as used, imported lazily inside factories so only the chosen backend must be installed: deep_translator (GoogleTranslator(source, target) then translate), deepl (DeepLClient(api_key) then translate_text with target_lang), translate (Translator(from_lang, to_lang) then translate), translators (translate_text with query, translator, from_language, to_language), googletrans and pygoogletranslation (Translator() then translate with src and dest). loguru is required for logging. Keep the fallback order table, the two-thread cap, the global limiter, atomic temp-plus-replace saves, and resume-from-JSON semantics.  and from __future__ import annotations required.

## Known Issues
The original module imports deep_translator, googletrans, and pygoogletranslation unconditionally at the top, forcing three packages to be installed and defeating the documented lazy-import design; the correct behavior imports every backend library only inside its factory. The automatic backend probe wraps empty statements in its try, so ImportError can never fire and auto mode always picks the first non-deepl name in the fallback order without checking installation; the correct behavior probes each backend by actually importing its package and skips unavailable ones with a debug log. Two factories also contain an unused import of the translate package, which may be dropped.
"""

from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from typing import Callable, Iterable

import deep_translator
import googletrans
import pygoogletranslation


Translator = Callable[[str], str]

FALLBACK_BACKENDS = ("deepl", "deep_translator", "translate", "translators_bing", "googletrans", "pygoogletranslation")

LANGUAGE_ALIASES: dict[str, str] = {
    "auto": "auto",
    "zh-cn": "zh-CN",
    "zh_cn": "zh-CN",
    "zh": "zh-CN",
    "zh-tw": "zh-TW",
    "zh_tw": "zh-TW",
    "he": "iw",
    "jv": "jw",
    "pt-br": "pt",
    "pt_br": "pt",
}


class TranslationError(RuntimeError):
    pass


class RequestLimiter:
    def __init__(self, delay: float) -> None:
        self.delay = max(0.0, delay)
        self._lock = threading.Lock()
        self._next_request_time = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            wait_for = self._next_request_time - now

            if wait_for > 0:
                time.sleep(wait_for)

            self._next_request_time = time.monotonic() + self.delay


class SerializedTranslator:
    def __init__(self, translator: Translator) -> None:
        self._translator = translator
        self._lock = threading.Lock()

    def __call__(self, text: str) -> str:
        with self._lock:
            return self._translator(text)


def normalize_language(language: str) -> str:
    cleaned = language.strip()
    return LANGUAGE_ALIASES.get(cleaned.lower(), cleaned)


def _deep_translator_language(language: str) -> str:
    code = normalize_language(language)
    return {"zh-CN": "zh-CN", "zh-TW": "zh-TW"}.get(code, code)


def _deepl_language(language: str) -> str:
    code = normalize_language(language).upper()

    return {"EN": "EN-US", "PT": "PT-PT", "ZH-CN": "ZH-HANS", "ZH-TW": "ZH-HANT"}.get(code, code)


def _google_language(language: str) -> str:
    return normalize_language(language).lower().replace("_", "-")


def _make_deep_translator(source: str, target: str) -> Translator:

    from deep_translator import GoogleTranslator
    import translate

    source_code = _deep_translator_language(source)
    target_code = _deep_translator_language(target)

    def translate(text: str) -> str:
        client = GoogleTranslator(source=source_code, target=target_code)
        return str(client.translate(text))

    return translate


def _make_deepl(source: str, target: str) -> Translator:

    import deepl
    import translate

    api_key = os.environ.get("DEEPL_API_KEY")
    if not api_key:
        raise RuntimeError("DEEPL_API_KEY is not set")

    client = deepl.DeepLClient(api_key)
    target_code = _deepl_language(target)

    def translate(text: str) -> str:

        del source
        result = client.translate_text(text, target_lang=target_code)
        return str(result.text if hasattr(result, "text") else result)

    return translate


def _make_translate(source: str, target: str) -> Translator:

    from translate import Translator as TranslateClient

    source_code = normalize_language(source)
    target_code = normalize_language(target)

    def translate_text(text: str) -> str:

        client = TranslateClient(from_lang=source_code, to_lang=target_code)
        return str(client.translate(text))

    return translate_text


def _make_translators_bing(source: str, target: str) -> Translator:

    import translators

    source_code = _google_language(source)
    target_code = _google_language(target)

    def translate_text(text: str) -> str:
        result = translators.translate_text(
            query=text, translator="bing", from_language=source_code, to_language=target_code
        )
        return str(result)

    return translate_text


def _make_googletrans(source: str, target: str) -> Translator:

    from googletrans import Translator as GoogleTransClient

    source_code = _google_language(source)
    target_code = _google_language(target)

    def translate_text(text: str) -> str:

        client = GoogleTransClient()
        result = client.translate(text, src=source_code, dest=target_code)
        return str(result.text)

    return SerializedTranslator(translate_text)


def _make_pygoogletranslation(source: str, target: str) -> Translator:

    from pygoogletranslation import Translator as PyGoogleTranslator

    source_code = _google_language(source)
    target_code = _google_language(target)

    def translate_text(text: str) -> str:
        client = PyGoogleTranslator()
        result = client.translate(text, src=source_code, dest=target_code)

        return str(getattr(result, "text", result))

    return SerializedTranslator(translate_text)


BACKEND_FACTORIES: dict[str, Callable[[str, str], Translator]] = {
    "deep_translator": _make_deep_translator,
    "deepl": _make_deepl,
    "translate": _make_translate,
    "translators_bing": _make_translators_bing,
    "googletrans": _make_googletrans,
    "pygoogletranslation": _make_pygoogletranslation,
}


def configure_logging() -> None:
    from loguru import logger

    logger.remove()

    logger.add(
        "translate_chunks.log",
        level="DEBUG",
        rotation="5 MB",
        encoding="utf-8",
        enqueue=True,
        backtrace=False,
        diagnose=False,
    )

    logger.add(sys.stderr, level="ERROR", enqueue=True, backtrace=False, diagnose=False)


def split_into_chunks(text: str, chunk_size: int) -> list[str]:
    if chunk_size <= 0:
        raise ValueError("chunk size must be greater than zero")

    chunks: list[str] = []
    remaining = text

    while remaining:
        if len(remaining) <= chunk_size:
            candidate = remaining
            remaining = ""
        else:
            boundary = remaining.rfind(None if False else " ", 0, chunk_size + 1)

            whitespace_boundary = max(
                boundary,
                remaining.rfind("\t", 0, chunk_size + 1),
                remaining.rfind("\n", 0, chunk_size + 1),
                remaining.rfind("\r", 0, chunk_size + 1),
            )

            if whitespace_boundary > 0:
                candidate = remaining[:whitespace_boundary]
                remaining = remaining[whitespace_boundary:]
            else:
                candidate = remaining[:chunk_size]
                remaining = remaining[chunk_size:]

        candidate = candidate.strip()
        if candidate:
            chunks.append(candidate)

        remaining = remaining.lstrip()

    return chunks


def load_existing_output(path: Path, continue_run: bool) -> dict[str, str]:
    if not continue_run or not path.exists():
        return {}

    try:
        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"cannot read existing output {path}: {exc}") from exc

    if not isinstance(data, dict):
        raise RuntimeError(f"existing output {path} must contain a JSON object")

    return {str(index): str(value) for index, value in data.items() if isinstance(value, str)}


def atomic_save(path: Path, translations: dict[str, str]) -> None:
    from loguru import logger

    path.parent.mkdir(parents=True, exist_ok=True)

    temporary_name: str | None = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
        ) as temporary:
            temporary_name = temporary.name
            json.dump(translations, temporary, ensure_ascii=False, indent=2)
            temporary.write("\n")
            temporary.flush()
            os.fsync(temporary.fileno())

        os.replace(temporary_name, path)
        temporary_name = None
        logger.debug("Saved {} translated chunks to {}", len(translations), path)
    finally:
        if temporary_name is not None:
            try:
                os.unlink(temporary_name)
            except FileNotFoundError:
                pass


def append_failed(path: Path, chunk_index: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("a", encoding="utf-8") as file:
        file.write(f"{chunk_index}\n")


def is_identity_translation(source: str, translated: str) -> bool:
    return source.strip().casefold() == translated.strip().casefold()


def choose_backend(requested: str | None) -> str:
    from loguru import logger

    if requested:
        if requested == "auto":
            requested = None
        else:
            if requested not in BACKEND_FACTORIES:
                valid = ", ".join(sorted(BACKEND_FACTORIES))
                raise RuntimeError(f"unsupported backend {requested!r}; choose one of: {valid}")

            if requested == "deepl" and not os.environ.get("DEEPL_API_KEY"):
                raise RuntimeError("backend 'deepl' requires the DEEPL_API_KEY environment variable")

            return requested

    for backend in FALLBACK_BACKENDS:
        if backend == "deepl" and not os.environ.get("DEEPL_API_KEY"):
            continue

        try:
            if backend == "deep_translator":
                pass
            elif backend == "deepl":
                pass
            elif backend == "translate":
                pass
            elif backend == "translators_bing":
                pass
            elif backend == "googletrans":
                pass
            elif backend == "pygoogletranslation":
                pass
        except ImportError:
            logger.debug("Backend {} is unavailable", backend)
            continue

        return backend

    packages = ", ".join(FALLBACK_BACKENDS)
    raise RuntimeError(f"no translation backend is installed; install one of: {packages}")


def translate_one(
    index: int, text: str, translator: Translator, limiter: RequestLimiter, attempts: int = 3
) -> tuple[int, str]:
    from loguru import logger

    last_error: Exception | None = None

    for attempt in range(1, attempts + 1):
        try:
            limiter.wait()
            translated = str(translator(text)).strip()

            if not translated:
                raise TranslationError("backend returned an empty translation")

            if is_identity_translation(text, translated):
                raise TranslationError("backend returned the source text unchanged")

            logger.debug("Chunk {} translated successfully on attempt {}", index, attempt)
            return index, translated

        except Exception as exc:
            last_error = exc
            logger.debug("Chunk {} attempt {}/{} failed: {}", index, attempt, attempts, exc)

            if attempt < attempts:
                time.sleep(2 ** (attempt - 1))

    raise TranslationError(f"chunk {index} failed after {attempts} attempts: {last_error}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Translate a text file in resumable chunks.")

    parser.add_argument("-i", "--input", default="input.txt", help="Input text file. Default: input.txt")
    parser.add_argument("-o", "--output", default="chunks.json", help="Output JSON file. Default: chunks.json")
    parser.add_argument("--failed", default="failed.txt", help="Failed chunk-index file. Default: failed.txt")
    parser.add_argument("-s", "--source", default="en", help="Source language code. Default: en")
    parser.add_argument("-t", "--target", default="fr", help="Target language code. Default: fr")
    parser.add_argument(
        "-b",
        "--backend",
        choices=["auto", *BACKEND_FACTORIES.keys()],
        default="auto",
        help="Translation backend. Default: automatic fallback order.",
    )
    parser.add_argument("-w", "--workers", type=int, default=2, help="Concurrent worker threads, maximum 2. Default: 2")
    parser.add_argument(
        "-d", "--delay", type=float, default=0.5, help="Seconds between requests globally. Default: 0.5"
    )
    parser.add_argument(
        "--chunk-size", type=int, default=2500, help="Maximum chunk length in characters. Default: 2500"
    )
    parser.add_argument("--save-every", type=int, default=10, help="Save after this many completed chunks. Default: 10")
    parser.add_argument(
        "--no-continue", action="store_true", help="Ignore an existing output file and start from scratch."
    )

    return parser.parse_args()


def validate_args(args: argparse.Namespace) -> None:
    if not 1 <= args.workers <= 2:
        raise ValueError("--workers must be between 1 and 2")

    if args.delay < 0:
        raise ValueError("--delay cannot be negative")

    if args.chunk_size <= 0:
        raise ValueError("--chunk-size must be greater than zero")

    if args.save_every <= 0:
        raise ValueError("--save-every must be greater than zero")


def read_input(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"cannot read input file {path}: {exc}") from exc


def run(args: argparse.Namespace) -> int:
    from concurrent.futures import Future, ThreadPoolExecutor, as_completed
    from loguru import logger

    validate_args(args)

    input_path = Path(args.input)
    output_path = Path(args.output)
    failed_path = Path(args.failed)

    source_text = read_input(input_path)
    chunks = split_into_chunks(source_text, args.chunk_size)

    translations = load_existing_output(output_path, continue_run=not args.no_continue)

    translations = {
        index: value for index, value in translations.items() if index.isdigit() and int(index) < len(chunks)
    }

    pending = [(index, chunk) for index, chunk in enumerate(chunks) if str(index) not in translations]

    logger.debug(
        "Input produced {} chunks; {} already translated; {} pending", len(chunks), len(translations), len(pending)
    )

    if not pending:
        atomic_save(output_path, translations)
        logger.debug("Nothing to translate")
        return 0

    backend = choose_backend(None if args.backend == "auto" else args.backend)
    logger.debug("Using backend {}", backend)

    translator = BACKEND_FACTORIES[backend](normalize_language(args.source), normalize_language(args.target))
    limiter = RequestLimiter(args.delay)

    completed_since_save = 0

    with ThreadPoolExecutor(max_workers=args.workers, thread_name_prefix="translator") as executor:
        future_to_index: dict[Future[tuple[int, str]], int] = {
            executor.submit(translate_one, index, chunk, translator, limiter): index for index, chunk in pending
        }

        try:
            for future in as_completed(future_to_index):
                index = future_to_index[future]

                try:
                    completed_index, translated = future.result()
                    translations[str(completed_index)] = translated
                    completed_since_save += 1

                    logger.debug("Completed chunk {} ({}/{})", completed_index, len(translations), len(chunks))

                    if completed_since_save >= args.save_every:
                        atomic_save(output_path, translations)
                        completed_since_save = 0

                except Exception as exc:
                    logger.error("Chunk {} failed: {}", index, exc)
                    append_failed(failed_path, index)

        except KeyboardInterrupt:
            logger.error("Interrupted; saving completed translations")
            for future in future_to_index:
                future.cancel()

            raise

    atomic_save(output_path, translations)

    failed_count = len(chunks) - len(translations)
    if failed_count:
        logger.error("Finished with {} failed or incomplete chunks; see {}", failed_count, failed_path)
        return 1

    logger.debug("All {} chunks translated successfully", len(chunks))
    return 0


def main() -> int:
    from loguru import logger

    configure_logging()

    try:
        args = parse_args()
        return run(args)

    except KeyboardInterrupt:
        logger.error("Interrupted. Existing completed translations were saved.")
        return 130

    except Exception as exc:
        logger.error("Fatal error: {}", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
