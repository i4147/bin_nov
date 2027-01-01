#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a chunked file-translation CLI that splits an input text file into space-respecting chunks, translates them concurrently through pluggable translator backends with retries and process-wide rate limiting, and persists incremental results atomically so interrupted runs can resume.

## Goal
Input: a UTF-8 text file. Output: a JSON object mapping chunk index (as a string) to translated text, plus a failed-indices file (one index per line) for chunks that failed after all retries. Resume: an existing output JSON is loaded and its chunks are skipped unless --no-continue is given.

## Interface
CLI (argparse, description "Translate a text file in independently processed chunks."):
- -i/--input: default "input.txt". -o/--output: default "chunks.json". --failed: default "failed.txt".
- -s/--source: default "en". -t/--target: default "fr".
- -b/--backend: choices sorted(FACTORIES), default None (auto-fallback).
- -w/--workers: int, default 2. -d/--delay: float, default 0.5 (minimum seconds between requests).
- --chunk-size: int, default 2500 (characters). --save-every: int, default 10. --no-continue: store_true (ignore an existing output file).
main() -> int: 0 on success, 130 on KeyboardInterrupt, 1 on any other error (logged via loguru.exception "Fatal error: ...").

Public API: parse_args() -> argparse.Namespace; validate_args(args) -> None; run(args) -> int; configure_logging() -> None; normalize_language(language: str) -> str; language_aliases(language: str) -> list[str]; backend_language(language: str, backend: str) -> str; import_optional(module_name: str) -> Any; wait_for_request_slot(delay: float) -> None; select_backend(requested: str | None, source: str, target: str) -> tuple[str, Translator]; split_chunks(text: str, chunk_size: int) -> list[str]; load_results(path: Path, continue_mode: bool) -> dict[str, str]; atomic_save(path: Path, results: dict[str, str]) -> None; append_failed(path: Path, index: int) -> None; translate_with_retry(index: int, text: str, translator: Translator, delay: float, attempts: int = 3) -> tuple[int, str]; and the eleven backend factories _make_deep_translator, _make_deepl, _make_translate, _make_translators_bing, _make_googletrans, _make_pygoogletranslation, _make_boto3, _make_baidu, _make_alibaba, _make_watson, _make_azure, each (source: str, target: str) -> Translator.

Types/constants: Translator = Callable[[str], str]. Module-level threading.Locks REQUEST_LOCK, GOOGLETRANS_LOCK, PYGOOGLETRANSLATION_LOCK and a global LAST_REQUEST_TIME float. FACTORIES maps exactly these keys to factories: "deep_translator", "deepl", "translate", "translators_bing", "googletrans", "pygoogletranslation", "boto3", "baidu", "alibaba", "watson", "azure". FALLBACK_ORDER: deepl, deep_translator, translate, translators_bing, googletrans, pygoogletranslation.

## Behavior & Invariants
Logging: configure_logging clears loguru sinks, adds the file "translate_chunks.log" (level DEBUG, UTF-8, rotation at 10 MB, retention 3) and a stderr sink at ERROR only.

Languages: normalize_language strips, converts underscores to hyphens, and lowercases. language_aliases returns the normalized code then its base, extended for zh (plus zh-cn, zh-CN), he (plus iw), id (plus in), pt (plus pt-br, pt-BR), en (plus en-us, en-US), fr (plus fr-fr, fr-FR), deduplicated preserving order. backend_language maps codes per backend: deepl uses uppercase codes (pt becomes PT-PT, pt-br PT-BR, no NB, plus the standard European language set); translate maps zh->zh and no->no; translators_bing maps zh->zh-Hans, zh-cn->zh-Hans, zh-tw->zh-Hant, no->nb; googletrans and pygoogletranslation map zh->zh-cn, zh-tw->zh-tw, no->no. Unmapped codes fall back to the normalized form, then the base code.

Backends: each factory returns a closure that lazily imports its package at call time via importlib. deep_translator: GoogleTranslator(source=..., target=...).translate. deepl: requires DEEPL_API_KEY in the environment (RuntimeError "DEEPL_API_KEY is not set" otherwise); uses deepl.Translator(api_key).translate_text(text, source_lang=..., target_lang=...). translate: Translator(from_lang=..., to_lang=...).translate. translators_bing: translators.translate_text(text, translator="bing", from_language=..., to_language=...). googletrans: Translator().translate(text, src=..., dest=...), serialized under GOOGLETRANS_LOCK. pygoogletranslation: the same shape under PYGOOGLETRANSLATION_LOCK, accepting a result with a .text attribute or a plain string, and raising RuntimeError when the module lacks Translator. boto3: client("translate").translate_text(Text=..., SourceLanguageCode=..., TargetLanguageCode=...) reading "TranslatedText". baidu and alibaba: call module.translate(text, source, target), raising RuntimeError "Unsupported {name} package API" when absent. watson: always raises RuntimeError("Unsupported watson package API: ibm_watson"). azure: requires AZURE_TRANSLATOR_ENDPOINT and AZURE_TRANSLATOR_KEY (region optional header) or RuntimeError; POSTs "{endpoint}/translate" with api-version 3.0, subscription key and region headers, JSON body [{"Text": text}], timeout 60, raises for HTTP errors, and returns payload[0]["translations"][0]["text"]; requests is imported when the factory runs.

Selection: a requested name is stripped and lowercased; unknown names record the failure "{name}: unsupported backend". With no request, factories run in FALLBACK_ORDER; the first success (after a redundant DEEPL_API_KEY check for deepl) logs "Using translator backend: {name}" and wins. With an explicit request, one failure aborts the loop. Exhaustion raises RuntimeError("No usable translation backend found: {details}").

Rate limiting: wait_for_request_slot holds REQUEST_LOCK, sleeps the remaining delay since the last request, and stamps LAST_REQUEST_TIME using the monotonic clock, giving a process-wide minimum interval between translation calls across threads.

Chunking: split_chunks raises ValueError("chunk size must be greater than zero") for non-positive sizes; it greedily takes chunk_size characters, backing off to the last space within the window when one exists after the start; chunks are stripped and empty ones skipped.

Resume: load_results returns {} unless continuing and the file exists; the payload must be a JSON object (ValueError "output JSON must contain an object" otherwise) with string values (non-strings filtered, keys and values str-coerced); any load error logs and returns {}. Pending chunks are those whose stringified index is absent from results.

Retry: translate_with_retry makes up to attempts calls: rate-limited invocation, result stripped; empty output raises "translator returned empty text"; a case-insensitive identity with the source raises "translator returned identity output"; failures sleep 1 then 2 seconds between attempts; exhaustion raises RuntimeError("chunk {index} failed after {attempts} attempts: {last_error}") chained from the last error.

Persistence: atomic_save creates the parent directory, writes JSON (ensure_ascii False, indent 2, trailing newline) through tempfile.mkstemp in the target directory, flushes and fsyncs, then os.replace; the temp file is removed on failure and the error re-raised. append_failed appends one index per line.

Run flow: validate_args raises ValueError unless workers is between 1 and 2, delay is non-negative, chunk_size is positive, and save_every is positive; a missing input raises FileNotFoundError. run logs "Backend=..., chunks=..., already translated=..., pending=..."; with nothing pending it saves and returns 0. Otherwise a ThreadPoolExecutor (workers threads, thread_name_prefix "translator") submits translate_with_retry for every pending chunk; as futures complete, results are stored and "Completed chunk {i+1}/{n}" logged, with an atomic save every save_every completions; failures log "Chunk {i} failed: ..." and append to the failed file. On KeyboardInterrupt, pending futures are cancelled, the executor shuts down without waiting, results are saved, and 130 is returned. A final atomic_save precedes returning 0.

## Constraints
Required stdlib: argparse, importlib, json, os, pathlib, sys, tempfile, threading, time, typing, concurrent.futures. Third-party: loguru (logging) and requests (azure backend only); translator packages are imported lazily at call time and only need to be installed for the chosen backend. Keep the closure-per-backend factory design, the three locks, monotonic-clock rate limiting, atomic temp-plus-rename persistence, and thread-pool concurrency (never process pools). Shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations"; full type hints.
"""

from __future__ import annotations
import argparse
import importlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from typing import Any, Callable


Translator = Callable[[str], str]

REQUEST_LOCK = threading.Lock()
GOOGLETRANS_LOCK = threading.Lock()
PYGOOGLETRANSLATION_LOCK = threading.Lock()
LAST_REQUEST_TIME = 0.0


def configure_logging() -> None:
    from loguru import logger

    logger.remove()
    logger.add("translate_chunks.log", level="DEBUG", encoding="utf-8", rotation="10 MB", retention=3)
    logger.add(sys.stderr, level="ERROR")


def normalize_language(language: str) -> str:
    return language.strip().replace("_", "-").lower()


def language_aliases(language: str) -> list[str]:
    normalized = normalize_language(language)
    base = normalized.split("-", 1)[0]
    aliases = [normalized, base]

    if base == "zh":
        aliases.extend(["zh-cn", "zh-CN", "zh"])
    elif base == "he":
        aliases.extend(["iw", "he"])
    elif base == "id":
        aliases.extend(["in", "id"])
    elif base == "pt":
        aliases.extend(["pt-br", "pt-BR", "pt"])
    elif base == "en":
        aliases.extend(["en-us", "en-US", "en"])
    elif base == "fr":
        aliases.extend(["fr-fr", "fr-FR", "fr"])

    return list(dict.fromkeys(aliases))


def backend_language(language: str, backend: str) -> str:
    normalized = normalize_language(language)
    base = normalized.split("-", 1)[0]

    maps: dict[str, dict[str, str]] = {
        "deepl": {
            "en": "EN",
            "fr": "FR",
            "de": "DE",
            "es": "ES",
            "it": "IT",
            "pt": "PT-PT",
            "pt-br": "PT-BR",
            "nl": "NL",
            "pl": "PL",
            "ru": "RU",
            "ja": "JA",
            "zh": "ZH",
            "ko": "KO",
            "da": "DA",
            "sv": "SV",
            "no": "NB",
            "fi": "FI",
            "el": "EL",
            "cs": "CS",
            "ro": "RO",
            "hu": "HU",
            "uk": "UK",
            "bg": "BG",
            "sk": "SK",
            "sl": "SL",
            "et": "ET",
            "lv": "LV",
            "lt": "LT",
            "tr": "TR",
        },
        "translate": {"zh": "zh", "no": "no"},
        "translators_bing": {"zh": "zh-Hans", "zh-cn": "zh-Hans", "zh-tw": "zh-Hant", "no": "nb"},
        "googletrans": {"zh": "zh-cn", "zh-cn": "zh-cn", "zh-tw": "zh-tw", "no": "no"},
        "pygoogletranslation": {"zh": "zh-cn", "zh-cn": "zh-cn", "zh-tw": "zh-tw", "no": "no"},
    }

    backend_map = maps.get(backend, {})
    return backend_map.get(normalized, backend_map.get(base, base))


def import_optional(module_name: str) -> Any:
    return importlib.import_module(module_name)


def _make_deep_translator(source: str, target: str) -> Translator:
    from_lang = backend_language(source, "deep_translator")
    to_lang = backend_language(target, "deep_translator")

    def translate(text: str) -> str:
        module = import_optional("deep_translator")
        translator = module.GoogleTranslator(source=from_lang, target=to_lang)
        result = translator.translate(text)
        return str(result)

    return translate


def _make_deepl(source: str, target: str) -> Translator:
    api_key = os.environ.get("DEEPL_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("DEEPL_API_KEY is not set")

    source_lang = backend_language(source, "deepl")
    target_lang = backend_language(target, "deepl")

    def translate(text: str) -> str:
        module = import_optional("deepl")
        client = module.Translator(api_key)
        result = client.translate_text(text, source_lang=source_lang, target_lang=target_lang)
        return str(result)

    return translate


def _make_translate(source: str, target: str) -> Translator:
    from_lang = backend_language(source, "translate")
    to_lang = backend_language(target, "translate")

    def translate(text: str) -> str:
        module = import_optional("translate")
        translator = module.Translator(from_lang=from_lang, to_lang=to_lang)
        return str(translator.translate(text))

    return translate


def _make_translators_bing(source: str, target: str) -> Translator:
    from_language = backend_language(source, "translators_bing")
    to_language = backend_language(target, "translators_bing")

    def translate(text: str) -> str:
        module = import_optional("translators")
        result = module.translate_text(text, translator="bing", from_language=from_language, to_language=to_language)
        return str(result)

    return translate


def _make_googletrans(source: str, target: str) -> Translator:
    source_lang = backend_language(source, "googletrans")
    target_lang = backend_language(target, "googletrans")

    def translate(text: str) -> str:
        module = import_optional("googletrans")
        with GOOGLETRANS_LOCK:
            client = module.Translator()
            result = client.translate(text, src=source_lang, dest=target_lang)
            return str(result.text)

    return translate


def _make_pygoogletranslation(source: str, target: str) -> Translator:
    source_lang = backend_language(source, "pygoogletranslation")
    target_lang = backend_language(target, "pygoogletranslation")

    def translate(text: str) -> str:
        module = import_optional("pygoogletranslation")
        with PYGOOGLETRANSLATION_LOCK:
            translator_class = getattr(module, "Translator", None)
            if translator_class is None:
                raise RuntimeError("pygoogletranslation does not expose Translator")
            client = translator_class()
            result = client.translate(text, src=source_lang, dest=target_lang)
            if hasattr(result, "text"):
                return str(result.text)
            return str(result)

    return translate


def _make_boto3(source: str, target: str) -> Translator:
    def translate(text: str) -> str:
        module = import_optional("boto3")
        client = module.client("translate")
        result = client.translate_text(Text=text, SourceLanguageCode=source, TargetLanguageCode=target)
        return str(result["TranslatedText"])

    return translate


def _make_baidu(source: str, target: str) -> Translator:
    def translate(text: str) -> str:
        module = import_optional("baidu")
        if hasattr(module, "translate"):
            return str(module.translate(text, source, target))
        raise RuntimeError("Unsupported baidu package API")

    return translate


def _make_alibaba(source: str, target: str) -> Translator:
    def translate(text: str) -> str:
        module = import_optional("alibaba")
        if hasattr(module, "translate"):
            return str(module.translate(text, source, target))
        raise RuntimeError("Unsupported alibaba package API")

    return translate


def _make_watson(source: str, target: str) -> Translator:
    def translate(text: str) -> str:
        module = import_optional("ibm_watson")
        raise RuntimeError(f"Unsupported watson package API: {module.__name__}")

    return translate


def _make_azure(source: str, target: str) -> Translator:
    import requests

    def translate(text: str) -> str:
        import_optional("requests")
        endpoint = os.environ.get("AZURE_TRANSLATOR_ENDPOINT", "").strip()
        key = os.environ.get("AZURE_TRANSLATOR_KEY", "").strip()
        region = os.environ.get("AZURE_TRANSLATOR_REGION", "").strip()

        if not endpoint or not key:
            raise RuntimeError("AZURE_TRANSLATOR_ENDPOINT and AZURE_TRANSLATOR_KEY are required")

        response = requests.post(
            f"{endpoint.rstrip('/')}/translate",
            params={"api-version": "3.0", "from": source, "to": target},
            headers={
                "Ocp-Apim-Subscription-Key": key,
                "Ocp-Apim-Subscription-Region": region,
                "Content-Type": "application/json",
            },
            json=[{"Text": text}],
            timeout=60,
        )
        response.raise_for_status()
        payload = response.json()
        return str(payload[0]["translations"][0]["text"])

    return translate


FACTORIES: dict[str, Callable[[str, str], Translator]] = {
    "deep_translator": _make_deep_translator,
    "deepl": _make_deepl,
    "translate": _make_translate,
    "translators_bing": _make_translators_bing,
    "googletrans": _make_googletrans,
    "pygoogletranslation": _make_pygoogletranslation,
    "boto3": _make_boto3,
    "baidu": _make_baidu,
    "alibaba": _make_alibaba,
    "watson": _make_watson,
    "azure": _make_azure,
}

FALLBACK_ORDER = ["deepl", "deep_translator", "translate", "translators_bing", "googletrans", "pygoogletranslation"]


def wait_for_request_slot(delay: float) -> None:
    global LAST_REQUEST_TIME

    with REQUEST_LOCK:
        now = time.monotonic()
        remaining = delay - (now - LAST_REQUEST_TIME)

        if remaining > 0:
            time.sleep(remaining)

        LAST_REQUEST_TIME = time.monotonic()


def select_backend(requested: str | None, source: str, target: str) -> tuple[str, Translator]:
    from loguru import logger

    candidates = [requested] if requested else FALLBACK_ORDER
    failures: list[str] = []

    for name in candidates:
        if name is None:
            continue

        backend = name.strip().lower()
        factory = FACTORIES.get(backend)

        if factory is None:
            failures.append(f"{backend}: unsupported backend")
            continue

        try:
            translator = factory(source, target)

            if backend == "deepl" and not os.environ.get("DEEPL_API_KEY", "").strip():
                raise RuntimeError("DEEPL_API_KEY is not set")

            logger.info("Using translator backend: {}", backend)
            return backend, translator
        except Exception as exc:
            failures.append(f"{backend}: {exc}")
            logger.debug("Backend unavailable: {}", failures[-1])

            if requested:
                break

    details = "; ".join(failures)
    raise RuntimeError(f"No usable translation backend found: {details}")


def split_chunks(text: str, chunk_size: int) -> list[str]:
    if chunk_size <= 0:
        raise ValueError("chunk size must be greater than zero")

    chunks: list[str] = []
    position = 0
    length = len(text)

    while position < length:
        end = min(position + chunk_size, length)

        if end < length:
            boundary = text.rfind(" ", position, end)
            if boundary > position:
                end = boundary

        chunk = text[position:end].strip()

        if chunk:
            chunks.append(chunk)

        position = end

    return chunks


def load_results(path: Path, continue_mode: bool) -> dict[str, str]:
    from loguru import logger

    if not continue_mode or not path.exists():
        return {}

    try:
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)

        if not isinstance(payload, dict):
            raise ValueError("output JSON must contain an object")

        return {str(key): str(value) for key, value in payload.items() if isinstance(value, str)}
    except Exception as exc:
        logger.error("Could not load existing output {}: {}", path, exc)
        return {}


def atomic_save(path: Path, results: dict[str, str]) -> None:
    from loguru import logger

    path.parent.mkdir(parents=True, exist_ok=True)

    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent), text=True)

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(results, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

        os.replace(temporary_name, path)
        logger.debug("Saved {} translated chunks to {}", len(results), path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise


def append_failed(path: Path, index: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"{index}\n")


def translate_with_retry(
    index: int, text: str, translator: Translator, delay: float, attempts: int = 3
) -> tuple[int, str]:
    from loguru import logger

    last_error: Exception | None = None

    for attempt in range(1, attempts + 1):
        try:
            wait_for_request_slot(delay)
            translated = translator(text).strip()

            if not translated:
                raise RuntimeError("translator returned empty text")

            if translated.casefold() == text.casefold():
                raise RuntimeError("translator returned identity output")

            logger.debug("Translated chunk {} on attempt {}", index, attempt)
            return index, translated
        except Exception as exc:
            last_error = exc
            logger.debug("Chunk {} attempt {} failed: {}", index, attempt, exc)

            if attempt < attempts:
                time.sleep(2 ** (attempt - 1))

    if last_error is None:
        raise RuntimeError("translation failed without an exception")

    raise RuntimeError(f"chunk {index} failed after {attempts} attempts: {last_error}") from last_error


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Translate a text file in independently processed chunks.")
    parser.add_argument("-i", "--input", default="input.txt", help="Input text file.")
    parser.add_argument("-o", "--output", default="chunks.json", help="Output JSON file.")
    parser.add_argument("--failed", default="failed.txt", help="Failed chunk indices file.")
    parser.add_argument("-s", "--source", default="en", help="Source language code.")
    parser.add_argument("-t", "--target", default="fr", help="Target language code.")
    parser.add_argument("-b", "--backend", choices=sorted(FACTORIES), default=None, help="Translator backend.")
    parser.add_argument("-w", "--workers", type=int, default=2, help="Number of concurrent translation workers.")
    parser.add_argument("-d", "--delay", type=float, default=0.5, help="Minimum delay between requests.")
    parser.add_argument("--chunk-size", type=int, default=2500, help="Maximum chunk size in characters.")
    parser.add_argument("--save-every", type=int, default=10, help="Save JSON after every N completed chunks.")
    parser.add_argument("--no-continue", action="store_true", help="Ignore an existing output file.")
    return parser.parse_args()


def validate_args(args: argparse.Namespace) -> None:
    if not 1 <= args.workers <= 2:
        raise ValueError("--workers must be between 1 and 2")

    if args.delay < 0:
        raise ValueError("--delay must not be negative")

    if args.chunk_size <= 0:
        raise ValueError("--chunk-size must be greater than zero")

    if args.save_every <= 0:
        raise ValueError("--save-every must be greater than zero")


def run(args: argparse.Namespace) -> int:
    from concurrent.futures import Future, ThreadPoolExecutor, as_completed
    from loguru import logger

    validate_args(args)

    input_path = Path(args.input)
    output_path = Path(args.output)
    failed_path = Path(args.failed)

    if not input_path.exists():
        raise FileNotFoundError(f"Input file does not exist: {input_path}")

    text = input_path.read_text(encoding="utf-8")
    chunks = split_chunks(text, args.chunk_size)
    results = load_results(output_path, not args.no_continue)

    backend_name, translator = select_backend(args.backend, args.source, args.target)

    pending: list[tuple[int, str]] = [(index, chunk) for index, chunk in enumerate(chunks) if str(index) not in results]

    logger.info(
        "Backend={}, chunks={}, already translated={}, pending={}",
        backend_name,
        len(chunks),
        len(results),
        len(pending),
    )

    if not pending:
        atomic_save(output_path, results)
        return 0

    completed_since_save = 0

    with ThreadPoolExecutor(max_workers=args.workers, thread_name_prefix="translator") as executor:
        futures: dict[Future[tuple[int, str]], int] = {
            executor.submit(translate_with_retry, index, chunk, translator, args.delay): index
            for index, chunk in pending
        }

        try:
            for future in as_completed(futures):
                index = futures[future]

                try:
                    result_index, translated = future.result()
                    results[str(result_index)] = translated
                    completed_since_save += 1
                    logger.info("Completed chunk {}/{}", result_index + 1, len(chunks))

                    if completed_since_save >= args.save_every:
                        atomic_save(output_path, results)
                        completed_since_save = 0
                except Exception as exc:
                    logger.error("Chunk {} failed: {}", index, exc)
                    append_failed(failed_path, index)

        except KeyboardInterrupt:
            logger.error("Interrupted; cancelling unfinished translations")
            for future in futures:
                future.cancel()
            executor.shutdown(wait=False, cancel_futures=True)
            atomic_save(output_path, results)
            return 130

    atomic_save(output_path, results)
    return 0


def main() -> int:
    from loguru import logger

    configure_logging()

    try:
        args = parse_args()
        return run(args)
    except KeyboardInterrupt:
        logger.error("Interrupted")
        return 130
    except Exception as exc:
        logger.exception("Fatal error: {}", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
