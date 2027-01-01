#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement tco1.py, a Termux (Android 7, 32-bit ARM) CLI that translates a one-word-per-line file into a JSON word-to-translation mapping using a selectable cloud/LAN translation backend with an automatic fallback chain, resumable progress, atomic saves, per-word retries, and Ctrl-C-safe checkpoints.

## Goal

Read a word list (default words.txt), translate every word from a source language (default fr) to a target (default en) through the chosen backend, merge results with any existing output JSON (default words.json), save periodically and at the end, and append words that exhaust their retries to a failed list (default failed.txt). Designed for Termux; heavyweight local ML engines are unsupported by design.

## Interface

Public API:

- `BackendError(RuntimeError)`; `TranslationFunction = Callable[[str], str]`.
- Constants: `_FORBIDDEN_BACKENDS` (argostranslate, libretranslate, opus_mt, nllb, m2m100, transformers, torch, sentencepiece, ctranslate2, pydantic-core, google-cloud-translate, yandex_cloud, openai, anthropic, mistralai); `_DEFAULT_CHAIN` = deepl, deep_translator, libretranslate_remote, translate, translators_bing, googletrans, pygoogletranslation; `_LANG_MAP` (deepl maps fr/en/de/es/it/pt/nl/pl/ru/ja/zh to FR, EN-US, DE, ES, IT, PT-PT, NL, PL, RU, JA, ZH; baidu maps fr->fra, en, de, es->spa, it, zh, ja->jp, ru; all other backends map identity); module-level `_console_lock`, `_results_lock`, `_failed_lock`, `_counter_lock` (threading.Lock); `_BACKEND_FACTORIES` mapping the twelve backend names deep_translator, deepl, libretranslate_remote, translate, googletrans, pygoogletranslation, translators_bing, boto3, baidu, alibaba, watson, azure to their factory functions.
- `main() -> int` as the entry point; `_parse_args() -> argparse.Namespace`.

CLI: `-i/--input` default "words.txt"; `-o/--output` default "words.json"; `--failed` default "failed.txt"; `-s/--source` default "fr"; `-t/--target` default "en"; `-b/--backend` default "default"; `-w/--workers` int default 2 (must be >= 1); `-d/--delay` float default 0.5 seconds (must be >= 0); `--save-every` int default 50 (must be >= 1); `--no-continue` store_true. Violations use parser.error (exit 2).

## Behavior & Invariants

Logging: loguru is reconfigured — a DEBUG file sink "translate_words.log" rotating at 5 MB keeping 3 files, UTF-8, format "{time} | {level} | {thread name} | {message}" style; plus an ERROR-level stderr sink.

Backend selection (_select_backend): a forbidden name raises BackendError explaining it is unavailable on Termux armv8l (native/ML/Rust/gRPC deps) and suggesting deep_translator, deepl, or a LAN LibreTranslate server. An unknown name (not "default" and not a factory key) raises BackendError listing the sorted valid names. The chain is the default chain for "default", otherwise the preferred backend followed by the remaining default chain. Candidates missing configuration are skipped with a warning: deepl without DEEPL_API_KEY, libretranslate_remote without LIBRETRANSLATE_URL. Factories run in chain order; the first success wins (log info "selected backend"), and when a fallback happens a stdout line warns that the previous backend was unavailable. Every failure logs a warning and updates last_error; exhausting the chain raises BackendError "no usable translation backend found: {last_error}".

Backend factories, all with signature (source, target, script_path) and all returning closures that convert any underlying exception to BackendError(str(cause)):
- deep_translator: per-call GoogleTranslator(source, target) and .translate.
- deepl: requires DEEPL_API_KEY; deepl.Translator(key).translate_text(text, source_lang, target_lang) with mapped codes.
- libretranslate_remote: requires LIBRETRANSLATE_URL; LibreTranslateTranslator with api_url stripped of trailing slashes.
- translate: guards against the imported translate package resolving to this script file ("rename this file" BackendError); prefers Translator(from_lang, to_lang) and falls back to GoogleTranslator(source, target); neither present -> BackendError.
- googletrans: one Translator() client serialized by a dedicated lock; client.translate(text, src, dest), returns response text.
- pygoogletranslation: one serialized client; response text via getattr fallback.
- translators_bing: warns the bing path spawns a JavaScript subprocess per request; serialized; translators.translate_text(query_text, translator="bing", from_language, to_language).
- boto3: region from AWS_REGION or AWS_DEFAULT_REGION (default us-east-1); per-call client "translate"; translate_text with Source/TargetLanguageCode; returns response["TranslatedText"].
- baidu: requires BAIDU_APP_ID and BAIDU_APP_KEY; AipNlp with optional BAIDU_SECRET_KEY; returns response data trans_result dst.
- alibaba: requires ALIBABA_ACCESS_KEY_ID and ALIBABA_ACCESS_KEY_SECRET; region ALIBABA_REGION default cn-hangzhou; AcsClient plus the SDK's TranslateGeneralRequest (scene "general", format "text"); parses the JSON response for Data.Translated.
- watson: requires WATSON_API_KEY and WATSON_URL; IAMAuthenticator and LanguageTranslatorV3 version "2018-05-01" with the service URL set; first entry of response translations.
- azure: requires AZURE_TRANSLATOR_KEY; endpoint from AZURE_TRANSLATOR_ENDPOINT (default the Microsoft translator endpoint) and optional AZURE_TRANSLATOR_REGION sent as the Ocp-Apim-Subscription-Region header; TextTranslationClient translate with body [{"text": text}], to [target], from_parameter only when source non-empty; returns response[0].translations[0].text.

Resume and input handling: existing output JSON loads as an ordered dict of string keys and string values; a non-object root or unreadable file raises BackendError "cannot load existing output '{path}': {cause}". Unless --no-continue, already-translated words are skipped (and "Loaded {n} existing translations." prints). Input lines are stripped of trailing CR/LF; blank lines are ignored and not counted; the total counts non-blank lines; pending words are deduplicated preserving first-seen order; missing input file -> BackendError.

Translation loop: a ThreadPoolExecutor of args.workers threads (thread name prefix "translator") submits one task per pending word. Each attempt sleeps args.delay first, prints "word -> result" under the console lock, and validates: a translation must be non-None, non-blank, and not casefold-equal to the source. Invalid results count as failures. Up to 3 attempts per word with exponential backoff sleeps of 0.5 then 1 second between attempts; each failed attempt logs a warning. After the third failure the word is appended (under the failed lock) to the failed file and the task returns (word, None) with an error log. Successful results are merged into the results dict under the results lock; progress prints "[i/total] check word -> translation" or "[i/total] cross word (failed -> failed.txt)" under the console lock with i from a counter lock.

Persistence: saves happen every save-every completed words, on interruption, and once at the end — always through the atomic save: create a temp file in the output directory (dot-prefixed name, .tmp suffix), dump JSON with indent 2 and ensure_ascii=False plus a trailing newline, flush and fsync, then os.replace onto the target; the temp file is removed on failure. Parent directories are created as needed.

Exit behavior: 0 on completion, including the "nothing pending" path which saves and prints that progress is saved; 130 on Ctrl-C (running futures are cancelled, results saved, "Interrupted. Progress saved to {path}." printed; before any work started a distinct "Interrupted before translation started." message appears); 2 for BackendError (logged and printed "Error: {exc}" to stderr); 1 for any unexpected exception (loguru exception log, "Unexpected error: {exc}" to stderr). Completion prints the output path, the failed-words path, and a hint to run LibreTranslate on a LAN machine with LIBRETRANSLATE_URL set.

## Constraints

Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`. Stdlib: argparse, collections.OrderedDict, concurrent.futures, json, os, pathlib, sys, tempfile, threading, time, typing. Third-party: loguru always; the twelve backend SDKs only as needed by the selected backend (deep_translator, deepl, boto3, baidu-aip, aliyun-python-sdk-alimt, ibm-watson with ibm_cloud_sdk_core, azure-ai-translation-text, googletrans 4.0.0rc1, pygoogletranslation, translate, translators). Keep the four-lock concurrency model, per-request client construction for cloud SDKs (shared clients only for googletrans/pygoogletranslation, serialized), and the temp-plus-replace atomic save.

## Known Issues

The original performs all backend-SDK imports eagerly at module top and its per-factory "install it with: pip install ..." handlers are dead try/except-pass blocks, so a missing SDK crashes at import time instead of producing the intended friendly BackendError with the pip hint. The corrected contract: the module imports cleanly with no backend installed; each factory imports its SDK lazily (or guards the import) and raises BackendError with its documented pip hint when the package is absent. The requested backend must still win the chain even when it is not first.
"""

from __future__ import annotations
import argparse
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from aip import AipNlp
from aliyunsdkalimt.request.v20181012 import TranslateGeneralRequest
from aliyunsdkcore.client import AcsClient
from azure.ai.translation.text import TextTranslationClient
from azure.core.credentials import AzureKeyCredential
import boto3
from deep_translator import GoogleTranslator, LibreTranslateTranslator
import deepl
from googletrans import Translator
from ibm_cloud_sdk_core.authenticators import IAMAuthenticator
from ibm_watson import LanguageTranslatorV3
from loguru import logger
from pygoogletranslation import Translator
import translate as translate_module
import translators


class BackendError(RuntimeError):
    pass


TranslationFunction = Callable[[str], str]

_FORBIDDEN_BACKENDS = {
    "argostranslate",
    "libretranslate",
    "opus_mt",
    "nllb",
    "m2m100",
    "transformers",
    "torch",
    "sentencepiece",
    "ctranslate2",
    "pydantic-core",
    "google-cloud-translate",
    "yandex_cloud",
    "openai",
    "anthropic",
    "mistralai",
}

_DEFAULT_CHAIN = [
    "deepl",
    "deep_translator",
    "libretranslate_remote",
    "translate",
    "translators_bing",
    "googletrans",
    "pygoogletranslation",
]

_LANG_MAP = {
    "deepl": {
        "fr": "FR",
        "en": "EN-US",
        "de": "DE",
        "es": "ES",
        "it": "IT",
        "pt": "PT-PT",
        "nl": "NL",
        "pl": "PL",
        "ru": "RU",
        "ja": "JA",
        "zh": "ZH",
    },
    "deep_translator": {},
    "translate": {},
    "googletrans": {},
    "pygoogletranslation": {},
    "translators_bing": {},
    "libretranslate_remote": {},
    "boto3": {},
    "baidu": {"fr": "fra", "en": "en", "de": "de", "es": "spa", "it": "it", "zh": "zh", "ja": "jp", "ru": "ru"},
    "alibaba": {},
    "watson": {},
    "azure": {},
}

_console_lock = threading.Lock()
_results_lock = threading.Lock()
_failed_lock = threading.Lock()
_counter_lock = threading.Lock()


def _configure_logging() -> None:
    logger.remove()
    logger.add(
        "translate_words.log",
        level="DEBUG",
        rotation="5 MB",
        retention=3,
        encoding="utf-8",
        format=("{time:YYYY-MM-DD HH:mm:ss} | {level:<8} | {thread.name} | {message}"),
    )
    logger.add(sys.stderr, level="ERROR", format="<level>{level}: {message}</level>")


def _mapped_language(backend: str, language: str) -> str:
    return _LANG_MAP.get(backend, {}).get(language.casefold(), language)


def _make_deep_translator(source: str, target: str, script_path: str) -> TranslationFunction:
    del script_path
    try:
        pass
    except Exception as exc:
        raise BackendError("install it with: pip install deep_translator") from exc

    mapped_source = _mapped_language("deep_translator", source)
    mapped_target = _mapped_language("deep_translator", target)

    def translate(text: str) -> str:
        try:
            client = GoogleTranslator(source=mapped_source, target=mapped_target)
            return str(client.translate(text))
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_deepl(source: str, target: str, script_path: str) -> TranslationFunction:
    del script_path
    api_key = os.environ.get("DEEPL_API_KEY")
    if not api_key:
        raise BackendError("DEEPL_API_KEY is not set")

    try:
        pass
    except Exception as exc:
        raise BackendError("install it with: pip install deepl") from exc

    mapped_source = _mapped_language("deepl", source)
    mapped_target = _mapped_language("deepl", target)

    def translate(text: str) -> str:
        try:
            client = deepl.Translator(api_key)
            return str(client.translate_text(text, source_lang=mapped_source, target_lang=mapped_target))
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_libretranslate_remote(source: str, target: str, script_path: str) -> TranslationFunction:
    del script_path
    api_url = os.environ.get("LIBRETRANSLATE_URL")
    if not api_url:
        raise BackendError("LIBRETRANSLATE_URL is not set")

    try:
        pass
    except Exception as exc:
        raise BackendError("install it with: pip install deep_translator") from exc

    def translate(text: str) -> str:
        try:
            client = LibreTranslateTranslator(source=source, target=target, api_url=api_url.rstrip("/"))
            return str(client.translate(text))
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_translate(source: str, target: str, script_path: str) -> TranslationFunction:
    try:
        module_path = Path(__import__("translate").__file__).resolve()
        if module_path == Path(script_path).resolve():
            raise BackendError("import translate resolves to this script; rename this file")
    except BackendError:
        raise
    except Exception as exc:
        raise BackendError("install it with: pip install translate") from exc

    translator_class = getattr(translate_module, "Translator", None)
    class_kwargs = {"from_lang": source, "to_lang": target}

    if translator_class is None:
        translator_class = getattr(translate_module, "GoogleTranslator", None)
        class_kwargs = {"source": source, "target": target}

    if translator_class is None:
        raise BackendError("installed translate package has neither Translator nor GoogleTranslator")

    def translate_text(text: str) -> str:
        try:
            client = translator_class(**class_kwargs)
            return str(client.translate(text))
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate_text


def _make_googletrans(source: str, target: str, script_path: str) -> TranslationFunction:
    del script_path
    try:
        pass
    except Exception as exc:
        raise BackendError('install it with: pip install "googletrans==4.0.0rc1"') from exc

    client = Translator()
    lock = threading.Lock()

    def translate(text: str) -> str:
        try:
            with lock:
                response = client.translate(text, src=source, dest=target)
                return str(response.text)
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_pygoogletranslation(source: str, target: str, script_path: str) -> TranslationFunction:
    del script_path
    try:
        pass
    except Exception as exc:
        raise BackendError("install it with: pip install pygoogletranslation") from exc

    client = Translator()
    lock = threading.Lock()

    def translate(text: str) -> str:
        try:
            with lock:
                response = client.translate(text, src=source, dest=target)
                return str(getattr(response, "text", response))
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_translators_bing(source: str, target: str, script_path: str) -> TranslationFunction:
    del script_path
    try:
        pass
    except Exception as exc:
        raise BackendError("install it with: pip install translators; pkg install nodejs") from exc

    logger.warning("translators_bing uses a JavaScript subprocess per request; throughput will be low on Termux")
    lock = threading.Lock()

    def translate(text: str) -> str:
        try:
            with lock:
                return str(
                    translators.translate_text(
                        query_text=text, translator="bing", from_language=source, to_language=target
                    )
                )
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_boto3(source: str, target: str, script_path: str) -> TranslationFunction:
    del script_path
    try:
        pass
    except Exception as exc:
        raise BackendError("install it with: pip install boto3") from exc

    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION", "us-east-1")
    mapped_source = _mapped_language("boto3", source)
    mapped_target = _mapped_language("boto3", target)

    def translate(text: str) -> str:
        try:
            client = boto3.client("translate", region_name=region)
            response = client.translate_text(
                Text=text, SourceLanguageCode=mapped_source, TargetLanguageCode=mapped_target
            )
            return str(response["TranslatedText"])
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_baidu(source: str, target: str, script_path: str) -> TranslationFunction:
    del script_path
    app_id = os.environ.get("BAIDU_APP_ID")
    app_key = os.environ.get("BAIDU_APP_KEY")
    if not app_id or not app_key:
        raise BackendError("BAIDU_APP_ID and BAIDU_APP_KEY are required")

    try:
        pass
    except Exception as exc:
        raise BackendError("install it with: pip install baidu-aip") from exc

    mapped_source = _mapped_language("baidu", source)
    mapped_target = _mapped_language("baidu", target)

    def translate(text: str) -> str:
        try:
            client = AipNlp(app_id, app_key, os.environ.get("BAIDU_SECRET_KEY", ""))
            response = client.translate(text, mapped_source, mapped_target)
            return str(response["data"]["trans_result"]["dst"])
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_alibaba(source: str, target: str, script_path: str) -> TranslationFunction:
    del script_path
    access_key = os.environ.get("ALIBABA_ACCESS_KEY_ID")
    access_secret = os.environ.get("ALIBABA_ACCESS_KEY_SECRET")
    if not access_key or not access_secret:
        raise BackendError("ALIBABA_ACCESS_KEY_ID and ALIBABA_ACCESS_KEY_SECRET are required")

    try:
        pass
    except Exception as exc:
        raise BackendError("install it with: pip install aliyun-python-sdk-alimt") from exc

    region = os.environ.get("ALIBABA_REGION", "cn-hangzhou")

    def translate(text: str) -> str:
        try:
            client = AcsClient(access_key, access_secret, region)
            request = TranslateGeneralRequest.TranslateGeneralRequest()
            request.set_SourceLanguage(source)
            request.set_TargetLanguage(target)
            request.set_Scene("general")
            request.set_FormatType("text")
            request.set_SourceText(text)
            response = json.loads(client.do_action_with_exception(request))
            return str(response["Data"]["Translated"])
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_watson(source: str, target: str, script_path: str) -> TranslationFunction:
    del script_path
    api_key = os.environ.get("WATSON_API_KEY")
    service_url = os.environ.get("WATSON_URL")
    if not api_key or not service_url:
        raise BackendError("WATSON_API_KEY and WATSON_URL are required")

    try:
        pass
    except Exception as exc:
        raise BackendError("install it with: pip install ibm-watson") from exc

    def translate(text: str) -> str:
        try:
            authenticator = IAMAuthenticator(api_key)
            client = LanguageTranslatorV3(version="2018-05-01", authenticator=authenticator)
            client.set_service_url(service_url)
            response = client.translate(text=text, source=source, target=target).get_result()
            return str(response["translations"][0]["translation"])
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_azure(source: str, target: str, script_path: str) -> TranslationFunction:
    del script_path
    key = os.environ.get("AZURE_TRANSLATOR_KEY")
    endpoint = os.environ.get("AZURE_TRANSLATOR_ENDPOINT", "https://api.cognitive.microsofttranslator.com")
    region = os.environ.get("AZURE_TRANSLATOR_REGION")
    if not key:
        raise BackendError("AZURE_TRANSLATOR_KEY is not set")

    try:
        pass
    except Exception as exc:
        raise BackendError("install it with: pip install azure-ai-translation-text") from exc

    def translate(text: str) -> str:
        try:
            client = TextTranslationClient(endpoint=endpoint, credential=AzureKeyCredential(key))
            kwargs = {"body": [{"text": text}], "to": [target]}
            if source:
                kwargs["from_parameter"] = source
            if region:
                kwargs["headers"] = {"Ocp-Apim-Subscription-Region": region}
            response = client.translate(**kwargs)
            return str(response[0].translations[0].text)
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


_BACKEND_FACTORIES = {
    "deep_translator": _make_deep_translator,
    "deepl": _make_deepl,
    "libretranslate_remote": _make_libretranslate_remote,
    "translate": _make_translate,
    "googletrans": _make_googletrans,
    "pygoogletranslation": _make_pygoogletranslation,
    "translators_bing": _make_translators_bing,
    "boto3": _make_boto3,
    "baidu": _make_baidu,
    "alibaba": _make_alibaba,
    "watson": _make_watson,
    "azure": _make_azure,
}


def _backend_chain(preferred: str) -> list[str]:
    if preferred == "default":
        return list(_DEFAULT_CHAIN)
    return [preferred] + [name for name in _DEFAULT_CHAIN if name != preferred]


def _select_backend(preferred: str, source: str, target: str, script_path: str) -> tuple[str, TranslationFunction]:
    if preferred in _FORBIDDEN_BACKENDS:
        raise BackendError(
            f"backend '{preferred}' is unavailable on Termux armv8l: "
            "it requires unsupported native, ML, Rust, or gRPC dependencies. "
            "Use deep_translator, deepl, or a LAN LibreTranslate server."
        )

    if preferred != "default" and preferred not in _BACKEND_FACTORIES:
        valid = ", ".join(sorted(_BACKEND_FACTORIES))
        raise BackendError(f"unknown backend '{preferred}'. Supported backends: {valid}")

    last_error = "no backend was attempted"
    chain = _backend_chain(preferred)

    for index, name in enumerate(chain):
        if name == "deepl" and not os.environ.get("DEEPL_API_KEY"):
            logger.warning("backend 'deepl' skipped: DEEPL_API_KEY is not set")
            continue
        if name == "libretranslate_remote" and not os.environ.get("LIBRETRANSLATE_URL"):
            logger.warning("backend 'libretranslate_remote' skipped: LIBRETRANSLATE_URL is not set")
            continue

        try:
            factory = _BACKEND_FACTORIES[name]
            translator = factory(source, target, script_path)
            if index:
                print(f"⚠️  Backend '{chain[index - 1]}' unavailable — falling back to '{name}'.")
            logger.info("selected backend: {}", name)
            return name, translator
        except Exception as exc:
            last_error = str(exc)
            logger.warning("backend '{}' unavailable: {}", name, exc)

    raise BackendError(f"no usable translation backend found: {last_error}")


def _load_existing(path: Path) -> "OrderedDict[str, str]":
    if not path.exists():
        return OrderedDict()

    try:
        with path.open("r", encoding="utf-8") as handle:
            loaded = json.load(handle, object_pairs_hook=OrderedDict)
        if not isinstance(loaded, dict):
            raise ValueError("JSON root must be an object")
        return OrderedDict((str(key), str(value)) for key, value in loaded.items())
    except Exception as exc:
        raise BackendError(f"cannot load existing output '{path}': {exc}") from exc


def _read_pending(input_path: Path, existing: dict[str, str], continue_job: bool) -> tuple[list[str], int]:
    if not input_path.is_file():
        raise BackendError(f"input file does not exist: {input_path}")

    pending: list[str] = []
    seen_pending = set()
    total = 0

    with input_path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            word = raw_line.rstrip("\r\n")
            if not word.strip():
                continue
            total += 1
            if continue_job and word in existing:
                continue
            if word not in seen_pending:
                pending.append(word)
                seen_pending.add(word)

    return pending, total


def _atomic_save(path: Path, results: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    directory = str(path.parent)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=directory, text=True)

    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(results, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def _append_failed(path: Path, word: str) -> None:
    with _failed_lock:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(word + "\n")


def _is_valid_translation(source: str, translated: object) -> bool:
    if translated is None:
        return False
    value = str(translated).strip()
    return bool(value) and value.casefold() != source.casefold()


def _translate_one(
    word: str, translator: TranslationFunction, delay: float, failed_path: Path
) -> tuple[str, Optional[str]]:
    last_error = "empty or identity translation"

    for attempt in range(1, 4):
        try:
            if delay:
                time.sleep(delay)

            raw_result = translator(word)
            with _console_lock:
                print(f"{word} -> {raw_result}")

            if _is_valid_translation(word, raw_result):
                return word, str(raw_result)

            last_error = "backend returned an empty or identity translation"
            raise BackendError(last_error)
        except Exception as exc:
            last_error = str(exc)
            logger.warning("attempt {}/3 failed for {!r}: {}", attempt, word, last_error)
            if attempt < 3:
                time.sleep(0.5 * (2 ** (attempt - 1)))

    _append_failed(failed_path, word)
    logger.error("giving up on {!r} after 3 attempts: {}", word, last_error)
    return word, None


def _print_progress(number: int, total: int, word: str, translation: Optional[str]) -> None:
    with _console_lock:
        if translation is None:
            print(f"[{number}/{total}] ✗ {word} (failed -> failed.txt)")
        else:
            print(f"[{number}/{total}] ✓ {word} -> {translation}")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Translate a word-list file into a JSON mapping on Termux.")
    parser.add_argument("-i", "--input", default="words.txt")
    parser.add_argument("-o", "--output", default="words.json")
    parser.add_argument("--failed", default="failed.txt")
    parser.add_argument("-s", "--source", default="fr")
    parser.add_argument("-t", "--target", default="en")
    parser.add_argument(
        "-b",
        "--backend",
        default="default",
        help=(
            "preferred backend; default uses the Termux fallback chain "
            "(the documented default chain starts with deepl when configured)"
        ),
    )
    parser.add_argument("-w", "--workers", type=int, default=2, help="concurrent worker threads (default: 2)")
    parser.add_argument(
        "-d", "--delay", type=float, default=0.5, help="delay before each request per worker (default: 0.5)"
    )
    parser.add_argument("--save-every", type=int, default=50, help="save after this many completed words (default: 50)")
    parser.add_argument("--no-continue", action="store_true", help="ignore an existing output file and start fresh")
    args = parser.parse_args()

    if args.workers < 1:
        parser.error("--workers must be at least 1")
    if args.delay < 0:
        parser.error("--delay cannot be negative")
    if args.save_every < 1:
        parser.error("--save-every must be at least 1")

    return args


def main() -> int:
    _configure_logging()
    args = _parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    failed_path = Path(args.failed)
    script_path = str(Path(__file__).resolve())

    try:
        existing = OrderedDict() if args.no_continue else _load_existing(output_path)
        pending, total = _read_pending(input_path, existing, continue_job=not args.no_continue)
        results = OrderedDict(existing)

        if not args.no_continue:
            with _console_lock:
                print(f"Loaded {len(existing)} existing translations.")

        backend_name, translator = _select_backend(args.backend, args.source, args.target, script_path)

        with _console_lock:
            print(f"Using backend '{backend_name}'. {len(pending)} words pending out of {total}.")

        if not pending:
            with _results_lock:
                _atomic_save(output_path, results)
            print(f"Nothing to translate; progress is saved in {output_path}.")
            return 0

        completed = 0

        with ThreadPoolExecutor(max_workers=args.workers, thread_name_prefix="translator") as executor:
            futures = {
                executor.submit(_translate_one, word, translator, args.delay, failed_path): word for word in pending
            }

            try:
                for future in as_completed(futures):
                    word, translation = future.result()
                    with _counter_lock:
                        completed += 1
                        number = completed

                    if translation is not None:
                        with _results_lock:
                            results[word] = translation

                    _print_progress(number, len(pending), word, translation)

                    if completed % args.save_every == 0:
                        with _results_lock:
                            _atomic_save(output_path, results)
                        logger.info("checkpoint saved after {} words", completed)
            except KeyboardInterrupt:
                logger.warning("interrupt received; cancelling unfinished work")
                for future in futures:
                    future.cancel()
                with _results_lock:
                    _atomic_save(output_path, results)
                print(f"\nInterrupted. Progress saved to {output_path}.")
                return 130

        with _results_lock:
            _atomic_save(output_path, results)

        print(f"Finished. Results saved to {output_path}.")
        print(f"Words that failed all retries were appended to {failed_path}.")
        print(
            "Next steps: for offline-style use, run LibreTranslate on a PC, "
            "VPS, or Raspberry Pi on the LAN and set LIBRETRANSLATE_URL."
        )
        return 0

    except KeyboardInterrupt:
        if "results" in locals():
            with _results_lock:
                _atomic_save(output_path, results)
            print(f"\nInterrupted. Progress saved to {output_path}.")
        else:
            print("\nInterrupted before translation started.")
        return 130
    except BackendError as exc:
        logger.error("{}", exc)
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        logger.exception("unexpected fatal error")
        print(f"Unexpected error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
