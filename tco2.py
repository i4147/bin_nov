#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement tco2, a Termux translation batch runner that translates a one-word-per-line file into a JSON word-to-translation mapping using one of twelve selectable translation backends, with resume support, threaded workers, retries, atomic saves, and a failed-words log, targeting Python 3.12 on 32-bit ARM Android.

## Goal

Read an input file with one word per line (UTF-8), translate every word not already translated via an online translation backend, and maintain an output JSON object mapping word to translated string plus a failed.txt log of words that could not be translated. Designed for Termux Android 7 ARMv8l with limited memory: no local ML models; only stdlib plus loguru plus the chosen backend package. The run is resumable: existing output JSON is reloaded and pending words are the input minus already-translated keys. Exit codes: 0 on completion, 130 on Ctrl-C (state is saved before exit); configuration and environment problems terminate via SystemExit with a clear message.

## Interface

Types: BackendError(Exception) — the universal backend failure type; TranslatorCallable = Callable[[str], str]; Factory = Callable[[source, target, script_path], TranslatorCallable].

Module constants: _LANG_MAP, per-backend language-code maps for deepl (fr, en maps to EN-US, de, es, it, pt maps to PT-PT, nl, pl, ru, ja, zh), deep_translator (lowercase codes, zh to zh-CN), libretranslate_remote (lowercase codes), boto3 (subset fr/en/de/es/it/pt/zh), baidu (fr to fra, es to spa), azure (zh to zh-Hans); backends absent from the map use raw codes; a missing entry logs a warning and returns the code unchanged. _SERIAL_LOCKS with one threading.Lock each for googletrans, pygoogletranslation, translators_bing; plus module-level _CONSOLE_LOCK, _RESULTS_LOCK, _FAILED_LOCK, _PROGRESS_LOCK.

Backend registry: _BACKEND_FACTORIES maps exactly these names to factories: deepl, deep_translator, libretranslate_remote, translate, translators_bing, googletrans, pygoogletranslation, boto3, baidu, alibaba, watson, azure. Each factory has signature (source: str, target: str, script_path: str) and returns a thread-safe callable translating one word; every translate closure wraps all exceptions as BackendError(str(exc)).

Functions (signatures are the contract):
- _configure_logging() -> None, _print(message: str) -> None, _language(backend: str, code: str) -> str, _require_python_and_platform() -> None, _import(name: str).
- _make_deepl, _make_deep_translator, _make_libretranslate_remote, _make_translate, _make_translators_bing, _make_googletrans, _make_pygoogletranslation, _make_boto3, _make_baidu, _make_alibaba, _make_watson, _make_azure (all as Factory).
- _fallback_order() -> list[str], _select_backend(preferred: str | None, source: str, target: str, script_path: str) -> tuple[str, TranslatorCallable].
- _read_words(path: Path) -> list[str], _load_results(path: Path, continue_run: bool) -> dict[str, str], _atomic_save(path: Path, results: dict[str, str]) -> None, _append_failed(path: Path, word: str) -> None.
- _translate_one(word: str, translator: TranslatorCallable, delay: float, failed_path: Path) -> tuple[str, str | None].
- _parse_args() -> argparse.Namespace, _run(args: argparse.Namespace) -> int, main() -> int.

CLI contract (description "Translate a one-word-per-line file into a JSON mapping.", no prog override): -i/--input default "words.txt"; -o/--output default "words.json"; --failed default "failed.txt"; -s/--source default "fr"; -t/--target default "en"; -b/--backend (optional); -w/--workers int default 2; -d/--delay float default 0.5; --save-every int default 50; --no-continue store_true. Validation via parser.error: workers must be at least 1, save-every at least 1, delay may not be negative.

## Behavior & Invariants

Startup guards (_require_python_and_platform, called first from main): require exactly Python 3.12 (SystemExit otherwise, reporting the detected version); require platform.machine() casefolded to be one of armv8l, armv7l, armv7; require a 32-bit process (sys.maxsize must not exceed the 32-bit limit). Logging (_configure_logging): loguru default sinks removed; a DEBUG-level file sink "translate_words.log" with 5 MB rotation, retention of 3 files, UTF-8, format including timestamp, padded level, thread name, message; plus an ERROR-level stderr sink rendering the level in red.

Backend factories (env/config checked eagerly, packages imported via _import which converts any import failure to BackendError "cannot import <name>: <exc>"):
- deepl: requires env DEEPL_API_KEY; deepl.DeepLClient(key).translate_text(text, source_lang, target_lang) with mapped codes.
- deep_translator: deep_translator.GoogleTranslator(source, target).translate(text).
- libretranslate_remote: requires env LIBRETRANSLATE_URL; deep_translator.LibreTranslateTranslator(source, target, api_url=url with trailing slash stripped).
- translate: refuses when the running script's own stem casefolds to "translate" (shadowing hazard, BackendError telling the user to rename it); translate.Translator(from_lang=source, to_lang=target).
- translators_bing: translators.translate_text(query, translator="bing", from_language, to_language); all calls serialize on its lock and a warning is logged that each request may start a JS runtime.
- googletrans: a Translator() client is created once in the factory; client.translate(text, src, dest) result text; serialized.
- pygoogletranslation: same shape; missing Translator class is a BackendError; result text via getattr fallback to the result itself; serialized.
- boto3: boto3.client("translate").translate_text(Text, SourceLanguageCode, TargetLanguageCode), result key TranslatedText.
- baidu: requires BAIDU_APP_ID, BAIDU_API_KEY, BAIDU_SECRET_KEY; aip.AipNlp(...).translate(text, fromLang, toLang); missing trans_result key is itself a BackendError carrying the response; result key trans_result.dst.
- alibaba: requires ALIBABA_ACCESS_KEY_ID and ALIBABA_ACCESS_KEY_SECRET, region from ALIBABA_REGION defaulting to cn-hangzhou; aliyunsdkcore.client.AcsClient plus aliyunsdkalimt.request.v20181012.TranslateGeneralRequest with source/target/text setters and do_action_with_exception; the JSON reply yields Data.Translated.
- watson: requires WATSON_API_KEY and WATSON_URL; ibm_watson.LanguageTranslatorV3(version 2018-05-01, IamAuthenticator) with set_service_url; translate(text=[text], source, target).get_result() yields translations[0].translation.
- azure: requires AZURE_TRANSLATOR_KEY and AZURE_TRANSLATOR_REGION, endpoint from AZURE_TRANSLATOR_ENDPOINT defaulting to the Microsoft translator API host; POST to endpoint/translate with query params api-version 3.0, from, to; headers Ocp-Apim-Subscription-Key, Ocp-Apim-Subscription-Region, JSON content type; body [{"Text": text}]; 30 second timeout; raise_for_status; result json[0].translations[0].text.

Backend selection (_select_backend): a preferred -b name is the only candidate; an unknown name exits listing the sorted backend names; if the preferred factory raises, exit with a message naming the backend and telling the user to install its package and configure its environment variables. Without -b, candidates follow _fallback_order: deepl when DEEPL_API_KEY is set, deep_translator always, libretranslate_remote when LIBRETRANSLATE_URL is set, then translate, translators_bing, googletrans, pygoogletranslation; the first factory that succeeds wins, printing a notice that the previous candidate was unavailable and naming the chosen backend; exhausting the chain exits with a message suggesting deep_translator.

Data handling: _read_words requires an existing file (SystemExit naming the path), reads UTF-8 lines, strips, drops empties, preserves order; OSError exits with a message. _load_results returns an empty dict unless continuing and the file exists; the JSON root must be an object, every key and value coerced to str, any failure exits with "Cannot load existing output '<path>': <exc>". _atomic_save creates the parent directory, writes via tempfile.mkstemp in the target directory (prefix dot plus name, suffix .tmp), dumps JSON with ensure_ascii=False and indent 2 plus a trailing newline, flushes and fsyncs, then os.replace onto the target; the temp file is removed in a finally block if still present. _append_failed creates the parent directory and appends the word plus newline under the failed lock.

Translation loop (_translate_one): up to 3 attempts; each attempt sleeps the configured delay, translates, strips the string result, and rejects an empty result or one equal to the input case-insensitively (BackendError "empty or identity translation"); between attempts an exponential backoff of 2^(attempt-1) seconds; after the third failure the word is appended to the failed log, an error is logged, and (word, None) is returned.

Run pipeline (_run): load words and existing results; print how many existing translations were loaded (only when continuing) and how many pending words remain out of the total; with nothing pending, save the results atomically and return 0 without selecting a backend. Otherwise select the backend, print "Using backend: <name>", and create a ThreadPoolExecutor capped at min(workers, 2) threads; submit every pending word up front, then process futures as they complete: on success store under the results lock and print "[n/total] check word -> translation"; on failure print "[n/total] cross word (failed -> failed_path)"; every save-every completions take a snapshot copy and save it atomically (progress-lock guarded). After the loop save the full results and print the completion line, returning 0. On KeyboardInterrupt: shut down the executor cancelling futures, save current state atomically, print an interruption message, return 130. A finally block always shuts down the executor. All console output goes through the lock-protected printer with flush.

## Constraints

Required stdlib: argparse, importlib, json, os, pathlib, platform, sys, tempfile, threading, time, typing, concurrent.futures (imported inside _run). Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations` at top. External: loguru is mandatory (a failed import exits with an install hint); backend packages are optional and imported lazily by name at factory/translate time: deepl, deep_translator, translate, translators, googletrans, pygoogletranslation, boto3, aip, aliyunsdkcore with aliyunsdkalimt, ibm_watson with ibm_cloud_sdk_core.authenticators, requests.

Design decisions to keep: threads (not processes) with a hard cap of two workers; serializing locks for the backends known to be single-client or JS-runtime heavy; all backends behind one uniform factory signature returning stateless-per-call or client-captured callables; temp-file-plus-replace saves with fsync; resume by key presence in the JSON; per-word retry with backoff isolated in the worker so one bad word never stalls the queue. Script entry: `if __name__ == "__main__": raise SystemExit(main())`.

## Known Issues

The upfront submission of every pending word means Ctrl-C relies on cancel_futures to avoid running the whole queue; keep the exact shutdown order (cancel first, save, then a final join in finally). The executor cap of min(workers, 2) intentionally overrides larger -w values; keep it and document it in the help text rather than removing it.
"""

from __future__ import annotations
import argparse
import importlib
import json
import os
from pathlib import Path
import platform
import sys
import tempfile
import threading
import time
from typing import Callable, Iterable


try:
    from loguru import logger
except ImportError as exc:
    raise SystemExit("Missing dependency: install it with 'pip install loguru'") from exc


class BackendError(Exception):
    pass


TranslatorCallable = Callable[[str], str]
Factory = Callable[[str, str, str], TranslatorCallable]

_LANG_MAP: dict[str, dict[str, str]] = {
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
    "deep_translator": {
        "fr": "fr",
        "en": "en",
        "de": "de",
        "es": "es",
        "it": "it",
        "pt": "pt",
        "nl": "nl",
        "pl": "pl",
        "ru": "ru",
        "ja": "ja",
        "zh": "zh-CN",
    },
    "libretranslate_remote": {
        "fr": "fr",
        "en": "en",
        "de": "de",
        "es": "es",
        "it": "it",
        "pt": "pt",
        "nl": "nl",
        "pl": "pl",
        "ru": "ru",
        "ja": "ja",
        "zh": "zh",
    },
    "boto3": {"fr": "fr", "en": "en", "de": "de", "es": "es", "it": "it", "pt": "pt", "zh": "zh"},
    "baidu": {"fr": "fra", "en": "en", "de": "de", "es": "spa", "it": "it", "pt": "pt", "zh": "zh"},
    "azure": {"fr": "fr", "en": "en", "de": "de", "es": "es", "it": "it", "pt": "pt", "zh": "zh-Hans"},
}

_SERIAL_LOCKS: dict[str, threading.Lock] = {
    "googletrans": threading.Lock(),
    "pygoogletranslation": threading.Lock(),
    "translators_bing": threading.Lock(),
}

_CONSOLE_LOCK = threading.Lock()
_RESULTS_LOCK = threading.Lock()
_FAILED_LOCK = threading.Lock()
_PROGRESS_LOCK = threading.Lock()


def _configure_logging() -> None:
    logger.remove()
    logger.add(
        "translate_words.log",
        level="DEBUG",
        rotation="5 MB",
        retention=3,
        encoding="utf-8",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level:<8} | {thread.name} | {message}",
    )
    logger.add(sys.stderr, level="ERROR", format="<red>{level}</red>: {message}")


def _print(message: str) -> None:
    with _CONSOLE_LOCK:
        print(message, flush=True)


def _language(backend: str, code: str) -> str:
    mapped = _LANG_MAP.get(backend, {}).get(code.casefold())
    if mapped is None:
        logger.warning("No language mapping for backend '{}' and code '{}'; using raw code", backend, code)
        return code
    return mapped


def _require_python_and_platform() -> None:
    if sys.version_info[:2] != (3, 12):
        raise SystemExit(f"Python 3.12 is required; detected {platform.python_version()}")
    machine = platform.machine().casefold()
    if machine not in {"armv8l", "armv7l", "armv7"}:
        raise SystemExit(f"This script targets 32-bit ARM Termux; detected architecture '{machine}'")
    if sys.maxsize > 2**32:
        raise SystemExit("This script requires a 32-bit Python process")


def _import(name: str):
    try:
        return importlib.import_module(name)
    except Exception as exc:
        raise BackendError(f"cannot import {name}: {exc}") from exc


def _make_deepl(source: str, target: str, script_path: str) -> TranslatorCallable:
    key = os.getenv("DEEPL_API_KEY")
    if not key:
        raise BackendError("DEEPL_API_KEY is not set")
    _import("deepl")
    source_code = _language("deepl", source)
    target_code = _language("deepl", target)

    def translate(text: str) -> str:
        try:
            module = importlib.import_module("deepl")
            client = module.DeepLClient(key)
            return str(client.translate_text(text, source_lang=source_code, target_lang=target_code))
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_deep_translator(source: str, target: str, script_path: str) -> TranslatorCallable:
    _import("deep_translator")
    source_code = _language("deep_translator", source)
    target_code = _language("deep_translator", target)

    def translate(text: str) -> str:
        try:
            module = importlib.import_module("deep_translator")
            client = module.GoogleTranslator(source=source_code, target=target_code)
            return str(client.translate(text))
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_libretranslate_remote(source: str, target: str, script_path: str) -> TranslatorCallable:
    url = os.getenv("LIBRETRANSLATE_URL")
    if not url:
        raise BackendError("LIBRETRANSLATE_URL is not set")
    _import("deep_translator")
    source_code = _language("libretranslate_remote", source)
    target_code = _language("libretranslate_remote", target)

    def translate(text: str) -> str:
        try:
            module = importlib.import_module("deep_translator")
            client = module.LibreTranslateTranslator(source=source_code, target=target_code, api_url=url.rstrip("/"))
            return str(client.translate(text))
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_translate(source: str, target: str, script_path: str) -> TranslatorCallable:
    if Path(script_path).stem.casefold() == "translate":
        raise BackendError("the local script name resolves to the translate package; rename it")
    _import("translate")

    def translate(text: str) -> str:
        try:
            module = importlib.import_module("translate")
            client = module.Translator(from_lang=source, to_lang=target)
            return str(client.translate(text))
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_translators_bing(source: str, target: str, script_path: str) -> TranslatorCallable:
    _import("translators")
    lock = _SERIAL_LOCKS["translators_bing"]
    logger.warning("translators_bing is serialized because each request may start a JS runtime")

    def translate(text: str) -> str:
        try:
            module = importlib.import_module("translators")
            with lock:
                return str(
                    module.translate_text(query=text, translator="bing", from_language=source, to_language=target)
                )
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_googletrans(source: str, target: str, script_path: str) -> TranslatorCallable:
    module = _import("googletrans")
    client = module.Translator()
    lock = _SERIAL_LOCKS["googletrans"]

    def translate(text: str) -> str:
        try:
            with lock:
                result = client.translate(text, src=source, dest=target)
                return str(result.text)
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_pygoogletranslation(source: str, target: str, script_path: str) -> TranslatorCallable:
    module = _import("pygoogletranslation")
    client_class = getattr(module, "Translator", None)
    if client_class is None:
        raise BackendError("pygoogletranslation.Translator is unavailable")
    client = client_class()
    lock = _SERIAL_LOCKS["pygoogletranslation"]

    def translate(text: str) -> str:
        try:
            with lock:
                result = client.translate(text, src=source, dest=target)
                return str(getattr(result, "text", result))
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_boto3(source: str, target: str, script_path: str) -> TranslatorCallable:
    _import("boto3")
    source_code = _language("boto3", source)
    target_code = _language("boto3", target)

    def translate(text: str) -> str:
        try:
            module = importlib.import_module("boto3")
            client = module.client("translate")
            response = client.translate_text(Text=text, SourceLanguageCode=source_code, TargetLanguageCode=target_code)
            return str(response["TranslatedText"])
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_baidu(source: str, target: str, script_path: str) -> TranslatorCallable:
    app_id = os.getenv("BAIDU_APP_ID")
    api_key = os.getenv("BAIDU_API_KEY")
    secret_key = os.getenv("BAIDU_SECRET_KEY")
    if not all((app_id, api_key, secret_key)):
        raise BackendError("BAIDU_APP_ID, BAIDU_API_KEY, and BAIDU_SECRET_KEY are required")
    _import("aip")
    source_code = _language("baidu", source)
    target_code = _language("baidu", target)

    def translate(text: str) -> str:
        try:
            module = importlib.import_module("aip")
            client = module.AipNlp(app_id, api_key, secret_key)
            response = client.translate(text, fromLang=source_code, toLang=target_code)
            if "trans_result" not in response:
                raise BackendError(str(response))
            return str(response["trans_result"]["dst"])
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_alibaba(source: str, target: str, script_path: str) -> TranslatorCallable:
    access_key = os.getenv("ALIBABA_ACCESS_KEY_ID")
    secret = os.getenv("ALIBABA_ACCESS_KEY_SECRET")
    region = os.getenv("ALIBABA_REGION", "cn-hangzhou")
    if not access_key or not secret:
        raise BackendError("ALIBABA_ACCESS_KEY_ID and ALIBABA_ACCESS_KEY_SECRET are required")
    _import("aliyunsdkcore")
    _import("aliyunsdkalimt")
    source_code = _language("alibaba", source)
    target_code = _language("alibaba", target)

    def translate(text: str) -> str:
        try:
            core = importlib.import_module("aliyunsdkcore.client")
            request_module = importlib.import_module("aliyunsdkalimt.request.v20181012")
            client = core.AcsClient(access_key, secret, region)
            request = request_module.TranslateGeneralRequest()
            request.set_SourceLanguage(source_code)
            request.set_TargetLanguage(target_code)
            request.set_SourceText(text)
            response = client.do_action_with_exception(request)
            payload = json.loads(response)
            return str(payload["Data"]["Translated"])
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_watson(source: str, target: str, script_path: str) -> TranslatorCallable:
    api_key = os.getenv("WATSON_API_KEY")
    url = os.getenv("WATSON_URL")
    if not api_key or not url:
        raise BackendError("WATSON_API_KEY and WATSON_URL are required")
    _import("ibm_watson")

    def translate(text: str) -> str:
        try:
            module = importlib.import_module("ibm_watson")
            authenticator_module = importlib.import_module("ibm_cloud_sdk_core.authenticators")
            authenticator = authenticator_module.IamAuthenticator(api_key)
            client = module.LanguageTranslatorV3(version="2018-05-01", authenticator=authenticator)
            client.set_service_url(url)
            response = client.translate(text=[text], source=source, target=target).get_result()
            return str(response["translations"][0]["translation"])
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


def _make_azure(source: str, target: str, script_path: str) -> TranslatorCallable:
    key = os.getenv("AZURE_TRANSLATOR_KEY")
    region = os.getenv("AZURE_TRANSLATOR_REGION")
    endpoint = os.getenv("AZURE_TRANSLATOR_ENDPOINT", "https://api.cognitive.microsofttranslator.com")
    if not key or not region:
        raise BackendError("AZURE_TRANSLATOR_KEY and AZURE_TRANSLATOR_REGION are required")
    _import("requests")
    source_code = _language("azure", source)
    target_code = _language("azure", target)

    def translate(text: str) -> str:
        try:
            requests = importlib.import_module("requests")
            response = requests.post(
                f"{endpoint.rstrip('/')}/translate",
                params={"api-version": "3.0", "from": source_code, "to": target_code},
                headers={
                    "Ocp-Apim-Subscription-Key": key,
                    "Ocp-Apim-Subscription-Region": region,
                    "Content-Type": "application/json",
                },
                json=[{"Text": text}],
                timeout=30,
            )
            response.raise_for_status()
            return str(response.json()[0]["translations"][0]["text"])
        except Exception as exc:
            raise BackendError(str(exc)) from exc

    return translate


_BACKEND_FACTORIES: dict[str, Factory] = {
    "deepl": _make_deepl,
    "deep_translator": _make_deep_translator,
    "libretranslate_remote": _make_libretranslate_remote,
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


def _fallback_order() -> list[str]:
    order: list[str] = []
    if os.getenv("DEEPL_API_KEY"):
        order.append("deepl")
    order.append("deep_translator")
    if os.getenv("LIBRETRANSLATE_URL"):
        order.append("libretranslate_remote")
    order.extend(["translate", "translators_bing", "googletrans", "pygoogletranslation"])
    return order


def _select_backend(
    preferred: str | None, source: str, target: str, script_path: str
) -> tuple[str, TranslatorCallable]:
    candidates = [preferred] if preferred else _fallback_order()
    failures: list[str] = []

    for name in candidates:
        if name not in _BACKEND_FACTORIES:
            raise SystemExit(f"Unknown backend '{name}'. Choose from: " + ", ".join(sorted(_BACKEND_FACTORIES)))
        try:
            translator = _BACKEND_FACTORIES[name](source, target, script_path)
            if failures:
                _print(f"⚠️  Backend '{failures[-1]}' unavailable — falling back to '{name}'.")
            logger.debug("Selected backend '{}'", name)
            return name, translator
        except Exception as exc:
            failures.append(name)
            logger.warning("Backend '{}' unavailable: {}", name, exc)
            if preferred:
                raise SystemExit(
                    f"Backend '{name}' is unavailable: {exc}. "
                    "Install its package and configure its environment variables."
                ) from exc

    raise SystemExit("No usable backend was found. Install deep_translator or configure one of the supported backends.")


def _read_words(path: Path) -> list[str]:
    if not path.is_file():
        raise SystemExit(f"Input file does not exist: {path}")
    words: list[str] = []
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                word = line.strip()
                if word:
                    words.append(word)
    except OSError as exc:
        raise SystemExit(f"Cannot read input file '{path}': {exc}") from exc
    return words


def _load_results(path: Path, continue_run: bool) -> dict[str, str]:
    if not continue_run or not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            raise ValueError("JSON root must be an object")
        return {str(key): str(value) for key, value in data.items()}
    except Exception as exc:
        raise SystemExit(f"Cannot load existing output '{path}': {exc}") from exc


def _atomic_save(path: Path, results: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent), text=True
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(results, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


def _append_failed(path: Path, word: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _FAILED_LOCK:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"{word}\n")


def _translate_one(
    word: str, translator: TranslatorCallable, delay: float, failed_path: Path
) -> tuple[str, str | None]:
    for attempt in range(1, 4):
        try:
            time.sleep(delay)
            translated = str(translator(word)).strip()
            if not translated or translated.casefold() == word.casefold():
                raise BackendError("empty or identity translation")
            return word, translated
        except Exception as exc:
            logger.warning("Attempt {}/3 failed for word {!r}: {}", attempt, word, exc)
            if attempt < 3:
                time.sleep(2 ** (attempt - 1))
    _append_failed(failed_path, word)
    logger.error("Giving up on word {!r}; appended to {}", word, failed_path)
    return word, None


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Translate a one-word-per-line file into a JSON mapping.")
    parser.add_argument("-i", "--input", default="words.txt")
    parser.add_argument("-o", "--output", default="words.json")
    parser.add_argument("--failed", default="failed.txt")
    parser.add_argument("-s", "--source", default="fr")
    parser.add_argument("-t", "--target", default="en")
    parser.add_argument("-b", "--backend")
    parser.add_argument("-w", "--workers", type=int, default=2)
    parser.add_argument("-d", "--delay", type=float, default=0.5)
    parser.add_argument("--save-every", type=int, default=50)
    parser.add_argument("--no-continue", action="store_true")
    args = parser.parse_args()

    if args.workers < 1:
        parser.error("--workers must be at least 1")
    if args.save_every < 1:
        parser.error("--save-every must be at least 1")
    if args.delay < 0:
        parser.error("--delay cannot be negative")
    return args


def _run(args: argparse.Namespace) -> int:
    from concurrent.futures import Future, ThreadPoolExecutor, as_completed

    input_path = Path(args.input)
    output_path = Path(args.output)
    failed_path = Path(args.failed)
    words = _read_words(input_path)
    results = _load_results(output_path, not args.no_continue)

    if not args.no_continue:
        _print(f"Loaded {len(results)} existing translations from {output_path}")

    pending = [word for word in words if word not in results]
    total = len(words)
    completed = total - len(pending)
    _print(f"Processing {len(pending)} pending words out of {total}")

    if not pending:
        _atomic_save(output_path, results)
        return 0

    backend_name, translator = _select_backend(args.backend, args.source, args.target, str(Path(__file__).resolve()))
    _print(f"Using backend: {backend_name}")

    executor = ThreadPoolExecutor(max_workers=min(args.workers, 2))
    futures: dict[Future[tuple[str, str | None]], str] = {}

    try:
        for word in pending:
            future = executor.submit(_translate_one, word, translator, args.delay, failed_path)
            futures[future] = word

        for future in as_completed(futures):
            word, translated = future.result()
            completed += 1
            if translated is not None:
                with _RESULTS_LOCK:
                    results[word] = translated
                _print(f"[{completed}/{total}] ✓ {word} -> {translated}")
            else:
                _print(f"[{completed}/{total}] ✗ {word} (failed → {failed_path})")

            with _PROGRESS_LOCK:
                if completed % args.save_every == 0:
                    with _RESULTS_LOCK:
                        snapshot = dict(results)
                    _atomic_save(output_path, snapshot)
                    _print(f"Saved {len(snapshot)} translations to {output_path}")

        with _RESULTS_LOCK:
            _atomic_save(output_path, dict(results))
        _print(f"Completed. Saved {len(results)} translations to {output_path}")
        return 0
    except KeyboardInterrupt:
        executor.shutdown(wait=False, cancel_futures=True)
        with _RESULTS_LOCK:
            _atomic_save(output_path, dict(results))
        _print(f"Interrupted. Current state saved to {output_path}")
        return 130
    finally:
        executor.shutdown(wait=True, cancel_futures=True)


def main() -> int:
    _require_python_and_platform()
    _configure_logging()
    args = _parse_args()
    return _run(args)


if __name__ == "__main__":
    raise SystemExit(main())
