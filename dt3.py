#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement dt3.py, a resumable chunked file translator for Termux that fans text chunks out to a thread pool across pluggable translation backends, saving progress atomically every N chunks and recording permanently failed chunk indexes.

## Goal
Translate a UTF-8 text file in independently resumable chunks: input text is split into roughly chunk-size pieces, each piece is translated by one of several backend libraries or HTTP APIs, results land in a JSON object keyed by chunk index, failures are appended to a failure file, and interrupted runs resume by skipping already-translated chunks.

## Interface
CLI (argparse):
- -i/--input Path default "input.txt"; -o/--output Path default "chunks.json"; --failed Path default "failed.txt".
- -s/--source str default "en"; -t/--target str default "fr".
- -b/--backend default "auto", choices sorted((*BACKEND_FACTORIES, "auto")).
- -w/--workers int default 2 (validated: must be 1 or 2); -d/--delay float default 0.5 (validated: non-negative).
- --chunk-size int default 2500 (must exceed zero); --save-every int default 10 (must exceed zero); --no-continue store_true (ignore existing output).
Entry: main() -> int behind the __main__ guard; the guard first configures loguru: remove the default sink, add a stderr sink at level ERROR with enqueue, and add a "translate_chunks.log" sink at level DEBUG with rotation "5 MB" and retention 3 and enqueue; then raise SystemExit(main()) wrapped so KeyboardInterrupt logs and exits 130 and any other exception logs via logger.exception and exits 1.

Module contract:
- Translator: TypeAlias = Callable[[str], str].
- LANGUAGE_CODES: dict mapping common codes (auto, ar, bg, bn, ca, cs, da, de, el, en, es, et, fa, fi, fr, he, hi, hr, hu, id, it, ja, ko, lt, lv, ms, nb, nl, no, pl, pt, pt-br, ro, ru, sk, sl, sr, sv, sw, ta, te, th, tl, tr, uk, ur, vi, zh, zh-cn, zh-tw) to backend codes; nb maps to no, pt-br to pt, zh to zh-cn.
- DEEPL_LANGUAGE_CODES: LANGUAGE_CODES plus uppercase overrides en to EN, en-us to EN-US, en-gb to EN-GB, pt to PT-PT, pt-br to PT-BR, zh to ZH, zh-cn to ZH.
- GOOGLE_LANGUAGE_CODES: LANGUAGE_CODES with zh mapped to zh-cn.
- _TRANSLATION_LOCK: a shared threading.Lock used by the googletrans and pygoogletranslation factories.
- BACKEND_FACTORIES: dict with keys deep_translator, deepl, translate, translators_bing, googletrans, pygoogletranslation, boto3, azure, baidu, alibaba, watson; values are factories taking (source: str, target: str) and returning a Translator.
- FALLBACK_ORDER: ("googletrans", "deep_translator", "translate", "translators_bing", "deepl", "pygoogletranslation").
- class RequestLimiter: __init__(self, delay: float) -> None; wait(self) -> None. Thread-safe minimum-interval limiter; delay clamped to at least zero; wait() sleeps under the lock until delay has elapsed since the previous wait, using time.monotonic.

Functions: _map_language(language, mapping); _make_deep_translator / _make_deepl / _make_translate / _make_translators_bing / _make_googletrans / _make_pygoogletranslation / _make_boto3 / _make_azure / _make_baidu (each (source, target) -> Translator); _make_alibaba and _make_watson always raise; _module_available(module_name: str) -> bool; _select_backend(requested: str, source: str, target: str) -> tuple[str, Translator]; _split_chunks(text: str, chunk_size: int) -> list[str]; _load_output(path: Path) -> dict[str, str]; _atomic_save(path: Path, translations: dict[str, str]) -> None; _is_identity_translation(original: str, translated: str) -> bool; _translate_with_retry(index: int, text: str, translator: Translator, limiter: RequestLimiter, source: str, target: str) -> tuple[int, str]; _append_failed(path: Path, index: int) -> None; _parse_args() -> argparse.Namespace; main() -> int.

## Behavior & Invariants
- Language mapping: strip and lowercase the code; unknown codes raise ValueError listing the sorted supported codes.
- Backends construct a translating closure per factory call: deep_translator builds GoogleTranslator(source, target) per invocation and raises TypeError on non-string results; deepl requires env DEEPL_API_KEY (otherwise RuntimeError "DEEPL_API_KEY is not set") and calls deepl.Translator(api_key).translate_text with source_lang None for auto; translate wraps translate.Translator(from_lang, to_lang); translators_bing calls translators.translate_text(query_text, translator="bing", from_language, to_language); googletrans and pygoogletranslation serialize client creation and the translate call through _TRANSLATION_LOCK, the latter also accepting dict results via translatedText/translation/text keys; boto3 calls boto3.client("translate").translate_text; azure requires AZURE_TRANSLATOR_KEY (endpoint overridable via AZURE_TRANSLATOR_ENDPOINT, default https://api.cognitive.microsofttranslator.com), POSTs Translator v3 JSON with a 60 second timeout and wraps URLError in RuntimeError; baidu requires BAIDU_APP_ID and BAIDU_SECRET_KEY, signs with the MD5 hex of appid + text + salt + secret (salt a random int from 10000 to 99999), POSTs to the Baidu vip/translate endpoint, raises RuntimeError on error_code, and joins per-item dst fields with newline; alibaba and watson always raise RuntimeError stating they are not configured.
- _select_backend: an explicit name missing from the factories raises ValueError listing sorted names; an explicit name invokes its factory immediately. auto: iterate FALLBACK_ORDER, skip deepl when DEEPL_API_KEY is unset, skip backends whose import module is absent (importlib.util.find_spec) or whose factory raises (logged at debug), and return the first usable one; none usable raises RuntimeError "No usable translation backend was found. Install one of: ..." listing FALLBACK_ORDER.
- Chunking: chunk_size at or below zero raises ValueError; split at whitespace boundaries when possible, hard-cut at chunk_size otherwise; chunks are stripped and empty chunks dropped.
- Resume: _load_output returns an empty dict for a missing file, raises ValueError on invalid JSON or non-object JSON, and keeps only str-to-str entries. Unless --no-continue, saved translations are loaded and pending is the chunks whose string index is absent. When nothing is pending: save atomically, log, return 0.
- Identity guard: a translation equal to the source after whitespace normalization and casefold, an empty result, or a difflib SequenceMatcher ratio of at least 0.995 is treated as failure and retried.
- Retry: when source equals target (stripped, case-insensitive) the chunk is returned unchanged. Otherwise three attempts, each preceded by limiter.wait(); failures log via logger.exception and back off 1 then 2 seconds (2 ** (attempt - 1)); exhaustion raises RuntimeError "Chunk {index} failed after 3 attempts: {last_error}".
- Concurrency: ThreadPoolExecutor(max_workers=workers, thread_name_prefix="translator"); all pending chunks are submitted up front and results are collected with as_completed. Success stores translations[str(index)]. Permanent failure logs and appends the index plus a newline to the failed file (parent directory created first). Both outcomes count toward the save cadence: every save_every completions triggers an atomic save with an info log.
- Atomicity: _atomic_save creates the parent directory, writes digit keys only, sorted numerically, into a NamedTemporaryFile in the target directory (prefix dot plus name, suffix .tmp, delete=False) with ensure_ascii=False and indent=2 plus one trailing newline, flushes and fsyncs, then replaces the target.
- Shutdown: on KeyboardInterrupt, log, cancel futures, save, shutdown(wait=False, cancel_futures=True), return 130. The finally block performs a final save when completions occurred since the last save and shuts the executor down. The final log reports the translated count and remaining failures; return 0.

## Constraints

- Stdlib: argparse, difflib.SequenceMatcher, hashlib, importlib.util, json, os, pathlib, random, sys, tempfile.NamedTemporaryFile, threading, time, typing, urllib (error/parse/request), concurrent.futures.
- Third-party pinned: loguru (logger with brace placeholder formatting); backend libraries are imported lazily inside their factory functions only: deep_translator (GoogleTranslator), deepl, translate, translators, googletrans, pygoogletranslation, boto3.

## Known Issues
- The original chunker calls str.rfind with None as the search argument, which raises TypeError whenever a boundary search is needed. The intended behavior, specified above, is to split at the last whitespace character before the hard boundary and fall back to the hard cut when none exists.
"""

from __future__ import annotations
import argparse
from difflib import SequenceMatcher
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import sys
from tempfile import NamedTemporaryFile
import threading
import time
from typing import Callable, Iterable, TypeAlias
import urllib.error
import urllib.parse
import urllib.request

from loguru import logger


Translator: TypeAlias = Callable[[str], str]
LANGUAGE_CODES: dict[str, str] = {
    "auto": "auto",
    "ar": "ar",
    "bg": "bg",
    "bn": "bn",
    "ca": "ca",
    "cs": "cs",
    "da": "da",
    "de": "de",
    "el": "el",
    "en": "en",
    "es": "es",
    "et": "et",
    "fa": "fa",
    "fi": "fi",
    "fr": "fr",
    "he": "he",
    "hi": "hi",
    "hr": "hr",
    "hu": "hu",
    "id": "id",
    "it": "it",
    "ja": "ja",
    "ko": "ko",
    "lt": "lt",
    "lv": "lv",
    "ms": "ms",
    "nb": "no",
    "nl": "nl",
    "no": "no",
    "pl": "pl",
    "pt": "pt",
    "pt-br": "pt",
    "ro": "ro",
    "ru": "ru",
    "sk": "sk",
    "sl": "sl",
    "sr": "sr",
    "sv": "sv",
    "sw": "sw",
    "ta": "ta",
    "te": "te",
    "th": "th",
    "tl": "tl",
    "tr": "tr",
    "uk": "uk",
    "ur": "ur",
    "vi": "vi",
    "zh": "zh-cn",
    "zh-cn": "zh-cn",
    "zh-tw": "zh-tw",
}
DEEPL_LANGUAGE_CODES: dict[str, str] = {
    **LANGUAGE_CODES,
    "en": "EN",
    "en-us": "EN-US",
    "en-gb": "EN-GB",
    "pt": "PT-PT",
    "pt-br": "PT-BR",
    "zh": "ZH",
    "zh-cn": "ZH",
}
GOOGLE_LANGUAGE_CODES: dict[str, str] = {**LANGUAGE_CODES, "zh": "zh-cn"}
_TRANSLATION_LOCK = threading.Lock()


class RequestLimiter:
    def __init__(self, delay: float) -> None:
        self.delay = max(0.0, delay)
        self._lock = threading.Lock()
        self._last_request = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            remaining = self.delay - (now - self._last_request)
            if remaining > 0:
                time.sleep(remaining)
            self._last_request = time.monotonic()


def _map_language(language: str, mapping: dict[str, str]) -> str:
    normalized = language.strip().lower()
    if normalized not in mapping:
        supported = ", ".join(sorted(mapping))
        raise ValueError(f"Unsupported language code {language!r}. Supported codes include: {supported}")
    return mapping[normalized]


def _make_deep_translator(source: str, target: str) -> Translator:

    from deep_translator import GoogleTranslator

    mapped_source = _map_language(source, LANGUAGE_CODES)
    mapped_target = _map_language(target, LANGUAGE_CODES)

    def translate(text: str) -> str:
        translator = GoogleTranslator(source=mapped_source, target=mapped_target)
        result = translator.translate(text)
        if not isinstance(result, str):
            raise TypeError("deep_translator returned a non-string result")
        return result

    return translate


def _make_deepl(source: str, target: str) -> Translator:

    import deepl

    api_key = os.environ.get("DEEPL_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("DEEPL_API_KEY is not set")
    mapped_source = _map_language(source, DEEPL_LANGUAGE_CODES)
    mapped_target = _map_language(target, DEEPL_LANGUAGE_CODES)

    def translate(text: str) -> str:
        client = deepl.Translator(api_key)
        result = client.translate_text(
            text, source_lang=None if mapped_source == "auto" else mapped_source, target_lang=mapped_target
        )
        translated = getattr(result, "text", result)
        if not isinstance(translated, str):
            raise TypeError("deepl returned a non-string result")
        return translated

    return translate


def _make_translate(source: str, target: str) -> Translator:

    from translate import Translator as TranslateClient

    mapped_source = _map_language(source, LANGUAGE_CODES)
    mapped_target = _map_language(target, LANGUAGE_CODES)

    def translate(text: str) -> str:
        client = TranslateClient(from_lang=mapped_source, to_lang=mapped_target)
        result = client.translate(text)
        if not isinstance(result, str):
            raise TypeError("translate returned a non-string result")
        return result

    return translate


def _make_translators_bing(source: str, target: str) -> Translator:

    import translators

    mapped_source = _map_language(source, LANGUAGE_CODES)
    mapped_target = _map_language(target, LANGUAGE_CODES)

    def translate(text: str) -> str:
        result = translators.translate_text(
            query_text=text, translator="bing", from_language=mapped_source, to_language=mapped_target
        )
        if not isinstance(result, str):
            raise TypeError("translators returned a non-string result")
        return result

    return translate


def _make_googletrans(source: str, target: str) -> Translator:

    from googletrans import Translator as GoogleTransClient

    mapped_source = _map_language(source, GOOGLE_LANGUAGE_CODES)
    mapped_target = _map_language(target, GOOGLE_LANGUAGE_CODES)

    def translate(text: str) -> str:
        with _TRANSLATION_LOCK:
            client = GoogleTransClient()
            result = client.translate(text, src=mapped_source, dest=mapped_target)
        translated = getattr(result, "text", result)
        if not isinstance(translated, str):
            raise TypeError("googletrans returned a non-string result")
        return translated

    return translate


def _make_pygoogletranslation(source: str, target: str) -> Translator:

    from pygoogletranslation import Translator as PyGoogleClient

    mapped_source = _map_language(source, GOOGLE_LANGUAGE_CODES)
    mapped_target = _map_language(target, GOOGLE_LANGUAGE_CODES)

    def translate(text: str) -> str:
        with _TRANSLATION_LOCK:
            client = PyGoogleClient()
            result = client.translate(text, src=mapped_source, dest=mapped_target)
        translated = getattr(result, "text", result)
        if isinstance(result, dict):
            translated = result.get("translatedText") or result.get("translation") or result.get("text")
        if not isinstance(translated, str):
            raise TypeError("pygoogletranslation returned an unsupported result")
        return translated

    return translate


def _make_boto3(source: str, target: str) -> Translator:

    import boto3

    mapped_source = _map_language(source, LANGUAGE_CODES)
    mapped_target = _map_language(target, LANGUAGE_CODES)

    def translate(text: str) -> str:
        client = boto3.client("translate")
        result = client.translate_text(Text=text, SourceLanguageCode=mapped_source, TargetLanguageCode=mapped_target)
        translated = result.get("TranslatedText")
        if not isinstance(translated, str):
            raise TypeError("boto3 returned no translated text")
        return translated

    return translate


def _make_azure(source: str, target: str) -> Translator:
    endpoint = os.environ.get("AZURE_TRANSLATOR_ENDPOINT", "https://api.cognitive.microsofttranslator.com").rstrip("/")
    api_key = os.environ.get("AZURE_TRANSLATOR_KEY", "").strip()
    region = os.environ.get("AZURE_TRANSLATOR_REGION", "").strip()
    if not api_key:
        raise RuntimeError("AZURE_TRANSLATOR_KEY is not set")
    mapped_source = _map_language(source, LANGUAGE_CODES)
    mapped_target = _map_language(target, LANGUAGE_CODES)

    def translate(text: str) -> str:
        query = urllib.parse.urlencode({"api-version": "3.0", "from": mapped_source, "to": mapped_target})
        body = json.dumps([{"Text": text}]).encode("utf-8")
        request = urllib.request.Request(
            f"{endpoint}/translate?{query}",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Ocp-Apim-Subscription-Key": api_key,
                "Ocp-Apim-Subscription-Region": region,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Azure request failed: {exc}") from exc
        translated = payload[0]["translations"][0]["text"]
        if not isinstance(translated, str):
            raise TypeError("Azure returned no translated text")
        return translated

    return translate


def _make_baidu(source: str, target: str) -> Translator:
    app_id = os.environ.get("BAIDU_APP_ID", "").strip()
    secret_key = os.environ.get("BAIDU_SECRET_KEY", "").strip()
    if not app_id or not secret_key:
        raise RuntimeError("BAIDU_APP_ID and BAIDU_SECRET_KEY must both be set")
    mapped_source = _map_language(source, LANGUAGE_CODES)
    mapped_target = _map_language(target, LANGUAGE_CODES)

    def translate(text: str) -> str:
        salt = str(random.randint(10000, 99999))
        sign = hashlib.md5(f"{app_id}{text}{salt}{secret_key}".encode("utf-8")).hexdigest()
        payload = urllib.parse.urlencode({
            "q": text,
            "from": mapped_source,
            "to": mapped_target,
            "appid": app_id,
            "salt": salt,
            "sign": sign,
        }).encode("utf-8")
        request = urllib.request.Request(
            "https://fanyi-api.baidu.com/api/trans/vip/translate", data=payload, method="POST"
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            result = json.loads(response.read().decode("utf-8"))
        if "error_code" in result:
            raise RuntimeError(f"Baidu error {result['error_code']}: {result.get('error_msg', 'unknown error')}")
        translated = "\n".join(item["dst"] for item in result.get("trans_result", []))
        if not translated:
            raise TypeError("Baidu returned no translated text")
        return translated

    return translate


def _make_alibaba(source: str, target: str) -> Translator:
    raise RuntimeError(
        "Alibaba backend requires a product-specific API integration and is not configured by this script"
    )


def _make_watson(source: str, target: str) -> Translator:
    raise RuntimeError(
        "Watson backend requires a product-specific API integration and is not configured by this script"
    )


BACKEND_FACTORIES: dict[str, Callable[[str, str], Translator]] = {
    "deep_translator": _make_deep_translator,
    "deepl": _make_deepl,
    "translate": _make_translate,
    "translators_bing": _make_translators_bing,
    "googletrans": _make_googletrans,
    "pygoogletranslation": _make_pygoogletranslation,
    "boto3": _make_boto3,
    "azure": _make_azure,
    "baidu": _make_baidu,
    "alibaba": _make_alibaba,
    "watson": _make_watson,
}
FALLBACK_ORDER: tuple[str, ...] = (
    "googletrans",
    "deep_translator",
    "translate",
    "translators_bing",
    "deepl",
    "pygoogletranslation",
)


def _module_available(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


def _select_backend(requested: str, source: str, target: str) -> tuple[str, Translator]:
    if requested != "auto":
        if requested not in BACKEND_FACTORIES:
            choices = ", ".join(sorted(BACKEND_FACTORIES))
            raise ValueError(f"Unknown backend {requested!r}. Available backends: {choices}")
        return requested, BACKEND_FACTORIES[requested](source, target)
    for backend in FALLBACK_ORDER:
        if backend == "deepl" and not os.environ.get("DEEPL_API_KEY", "").strip():
            continue
        module_name = {
            "deep_translator": "deep_translator",
            "deepl": "deepl",
            "translate": "translate",
            "translators_bing": "translators",
            "googletrans": "googletrans",
            "pygoogletranslation": "pygoogletranslation",
        }[backend]
        if not _module_available(module_name):
            continue
        try:
            translator = BACKEND_FACTORIES[backend](source, target)
        except Exception as exc:
            logger.debug("Backend initialization failed for {}: {}", backend, exc)
            continue
        return backend, translator
    raise RuntimeError("No usable translation backend was found. Install one of: " + ", ".join(FALLBACK_ORDER))


def _split_chunks(text: str, chunk_size: int) -> list[str]:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero")
    chunks: list[str] = []
    position = 0
    text_length = len(text)
    while position < text_length:
        remaining = text_length - position
        end = min(position + chunk_size, text_length)
        if remaining > chunk_size:
            split_at = text.rfind(None, position, end)
            if split_at < position:
                split_at = end
            else:
                split_at += 1
            if split_at <= position:
                split_at = end
        else:
            split_at = end
        chunk = text[position:split_at].strip()
        if chunk:
            chunks.append(chunk)
        position = split_at
    return chunks


def _load_output(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a JSON object")
    output: dict[str, str] = {}
    for key, value in payload.items():
        if isinstance(key, str) and isinstance(value, str):
            output[key] = value
    return output


def _atomic_save(path: Path, translations: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = {
        str(index): translations[str(index)]
        for index in sorted((int(key) for key in translations if key.isdigit()))
        if str(index) in translations
    }
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
        json.dump(ordered, temporary, ensure_ascii=False, indent=2)
        temporary.write("\n")
        temporary.flush()
        os.fsync(temporary.fileno())
    temporary_path.replace(path)


def _is_identity_translation(original: str, translated: str) -> bool:
    left = " ".join(original.split()).casefold()
    right = " ".join(translated.split()).casefold()
    if not right:
        return True
    if left == right:
        return True
    return SequenceMatcher(None, left, right).ratio() >= 0.995


def _translate_with_retry(
    index: int, text: str, translator: Translator, limiter: RequestLimiter, source: str, target: str
) -> tuple[int, str]:
    if source.strip().lower() == target.strip().lower():
        return index, text
    last_error: Exception | None = None
    for attempt in range(1, 4):
        try:
            limiter.wait()
            translated = translator(text).strip()
            if _is_identity_translation(text, translated):
                raise RuntimeError("Translation result appears identical to the source")
            logger.debug("Chunk {} translated successfully on attempt {}", index, attempt)
            return index, translated
        except Exception as exc:
            last_error = exc
            logger.exception("Chunk {} attempt {} failed: {}", index, attempt, exc)
            if attempt < 3:
                time.sleep(2 ** (attempt - 1))
    if last_error is None:
        last_error = RuntimeError("Unknown translation failure")
    raise RuntimeError(f"Chunk {index} failed after 3 attempts: {last_error}") from last_error


def _append_failed(path: Path, index: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(f"{index}\n")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Translate a text file in independently resumable chunks.")
    parser.add_argument("-i", "--input", default="input.txt", type=Path)
    parser.add_argument("-o", "--output", default="chunks.json", type=Path)
    parser.add_argument("--failed", default="failed.txt", type=Path)
    parser.add_argument("-s", "--source", default="en")
    parser.add_argument("-t", "--target", default="fr")
    parser.add_argument("-b", "--backend", default="auto", choices=sorted((*BACKEND_FACTORIES, "auto")))
    parser.add_argument("-w", "--workers", default=2, type=int)
    parser.add_argument("-d", "--delay", default=0.5, type=float)
    parser.add_argument("--chunk-size", default=2500, type=int)
    parser.add_argument("--save-every", default=10, type=int)
    parser.add_argument("--no-continue", action="store_true")
    return parser.parse_args()


def main() -> int:
    from concurrent.futures import Future, ThreadPoolExecutor, as_completed

    args = _parse_args()
    if not 1 <= args.workers <= 2:
        raise ValueError("--workers must be 1 or 2")
    if args.delay < 0:
        raise ValueError("--delay cannot be negative")
    if args.save_every <= 0:
        raise ValueError("--save-every must be greater than zero")
    if not args.input.exists():
        raise FileNotFoundError(f"Input file does not exist: {args.input}")
    text = args.input.read_text(encoding="utf-8")
    chunks = _split_chunks(text, args.chunk_size)
    translations: dict[str, str] = {}
    if not args.no_continue:
        translations = _load_output(args.output)
    pending: list[tuple[int, str]] = [
        (index, chunk) for index, chunk in enumerate(chunks) if str(index) not in translations
    ]
    if not pending:
        _atomic_save(args.output, translations)
        logger.info("All {} chunks are already translated", len(chunks))
        return 0
    backend_name, translator = _select_backend(args.backend, args.source, args.target)
    logger.info(
        "Using backend={} workers={} pending={} total={}", backend_name, args.workers, len(pending), len(chunks)
    )
    limiter = RequestLimiter(args.delay)
    completed_since_save = 0
    executor = ThreadPoolExecutor(max_workers=args.workers, thread_name_prefix="translator")
    futures: dict[Future[tuple[int, str]], int] = {}
    try:
        for index, chunk in pending:
            future = executor.submit(_translate_with_retry, index, chunk, translator, limiter, args.source, args.target)
            futures[future] = index
        for future in as_completed(futures):
            index = futures[future]
            try:
                completed_index, translated = future.result()
                translations[str(completed_index)] = translated
                completed_since_save += 1
                if completed_since_save >= args.save_every:
                    _atomic_save(args.output, translations)
                    completed_since_save = 0
                    logger.info("Saved progress after completing chunk {}", completed_index)
            except Exception as exc:
                logger.error("Chunk {} permanently failed: {}", index, exc)
                _append_failed(args.failed, index)
                completed_since_save += 1
                if completed_since_save >= args.save_every:
                    _atomic_save(args.output, translations)
                    completed_since_save = 0
    except KeyboardInterrupt:
        logger.error("Interrupted; saving completed translations")
        for future in futures:
            future.cancel()
        _atomic_save(args.output, translations)
        executor.shutdown(wait=False, cancel_futures=True)
        return 130
    finally:
        if completed_since_save:
            _atomic_save(args.output, translations)
        executor.shutdown(wait=True)
    logger.info("Finished: {} translated, {} pending failures", len(translations), len(chunks) - len(translations))
    return 0


if __name__ == "__main__":
    logger.remove()
    logger.add(sys.stderr, level="ERROR", enqueue=True)
    logger.add("translate_chunks.log", level="DEBUG", rotation="5 MB", retention=3, enqueue=True)
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        logger.error("Interrupted before translation started")
        raise SystemExit(130)
    except Exception as exc:
        logger.exception("Fatal error: {}", exc)
        raise SystemExit(1)
