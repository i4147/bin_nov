#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement ctrans, a Termux CLI that translates a one-word-per-line file into a JSON word map using a chain of translation backends, with resume support, retries with backoff, per-worker throttling, a failed-words file, and a rotating log.

## Goal
Read an input file (one word per line), translate every word from source to target language, and persist a JSON object mapping word to translation. Progress resumes across runs (already-translated words are skipped), failures land in a failed-words file, output is saved periodically and atomically, and interruptions exit cleanly with partial results saved. Termux/Android context: backends unavailable on armv8l are refused with an explanation and an offline LibreTranslate alternative is suggested. Exit codes: 0 done or nothing to do, 130 interrupted, 2 user error (bad input, invalid backend, unreadable output, no backend available).

## Interface
Constants: MAX_ATTEMPTS = 3 (int), BACKOFF_BASE = 1.0 (float), LOG_FILE = "translate_words.log", Translator = Callable[[str], str]. Exceptions: BackendError(Exception), ConfigError(BackendError), UserError(Exception). Public callables:
- parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace
- iter_words(path: str) -> Iterator[str] — stripped non-empty lines, opened utf-8-sig with errors replace.
- load_results(path: str) -> dict[str, str] — missing file gives empty dict; unreadable or invalid JSON, or non-object JSON, raises UserError advising --no-continue.
- atomic_save(path: str, data: dict[str, str], lock: threading.Lock) -> bool — writes via dh.atomic_write with json format, indent 1, ensure_ascii False, under the lock; OSError logs and returns False.
- build_translator(preferred: Optional[str], source: str, target: str, script_path: str) -> tuple[str, Translator]
- translate_with_retries(sh: Shared, word: str) -> tuple[Optional[str], object, bool]
- worker(sh: Shared, word: str) -> tuple[str, Optional[str]]
- setup_logging() -> None; print_next_steps(failed_count: int, args: argparse.Namespace) -> None; run(args: argparse.Namespace) -> int; main() -> int
- class Shared: Shared(fn: Translator, results: dict[str, str], total: int, args: argparse.Namespace) holding a stop Event, a counter with its lock, a failed-lock and a file-lock.

CLI (argparse, default prog): -i/--input (words.txt), -o/--output (words.json), -f/--failed (failed.txt), -s/--source (fr), -t/--target (en), -b/--backend (None; help lists all backend names), -w/--workers (int, 2), -d/--delay (float, 0.5 seconds before each request per worker), -S/--save-every (int, 50), -n/--no-continue (store_true, ignore existing output).

Backends: a registry mapping these names to factory functions (source, target, script_path) -> Translator: deepl (env DEEPL_API_KEY; module deepl; per-call Translator(key).translate_text with uppercased language codes, target en maps to EN-US and pt to PT-PT), deep_translator (module deep_translator; service from env DEEP_TRANSLATOR_SERVICE, default google, alternatives google or mymemory else BackendError; zh variants remapped), libretranslate_remote (env LIBRETRANSLATE_URL required, optional LIBRETRANSLATE_API_KEY; deep_translator LibreTranslate class, base_url= falling back to api_url= on TypeError; instance also built eagerly once at factory time), translate (module translate; refuse when the import resolves to this script itself, advising a rename; use Translator(from_lang, to_lang) or GoogleTranslator(source, target)), translators_bing (Node.js required on PATH, else BackendError suggesting pkg install nodejs; module translators; calls serialized by a lock; warn that each call spawns a JS subprocess), googletrans (module googletrans, hint version 4.0.0rc1; lock-serialized; run the event loop for awaitable results), pygoogletranslation (lock-serialized), boto3 (no credentials -> ConfigError naming AWS keys; region from AWS_REGION or AWS_DEFAULT_REGION or us-east-1; per-call translate client), baidu (env BAIDU_APP_ID, BAIDU_API_KEY, BAIDU_SECRET_KEY; module aip; error_code in the response raises RuntimeError; extracts trans_result dst), alibaba (env ALIBABA_ACCESS_KEY_ID, ALIBABA_ACCESS_KEY_SECRET; aliyun SDK alimt TranslateGeneral against cn-hangzhou, JSON body Data.Translated), watson (env WATSON_API_KEY, WATSON_URL; ibm_watson LanguageTranslatorV3 version 2018-05-01 with IAMAuthenticator; model id source-target), azure (env AZURE_TRANSLATOR_KEY, AZURE_TRANSLATOR_REGION, optional AZURE_TRANSLATOR_ENDPOINT; azure-ai-translation-text TextTranslationClient with AzureKeyCredential; translate(body=[text], to=..., from_parameter=...) with a to_language/from_language TypeError fallback). Every backend result passes through a helper that maps None to empty string and otherwise str()-coerces, and each backend may remap language codes via a per-backend table keyed by backend name (lowercased input, passthrough default).

## Behavior & Invariants
Backend selection: a requested backend name is normalized (strip, lowercase, hyphens to underscores); names on a forbidden list (torch, ctranslate2, argostranslate, self-hosted libretranslate, opus_mt, nllb, m2m100, transformers, sentencepiece, google/yandex cloud, pydantic_core, openai, anthropic, mistralai — all rejected for Termux armv8l reasons) raise UserError with the reason plus LAN LibreTranslate instructions; unknown names raise UserError listing the valid choices. The candidate chain is the preferred backend followed by the default order deepl, deep_translator, libretranslate_remote, translate, translators_bing, googletrans, pygoogletranslation, skipping duplicates and skipping deepl/libretranslate_remote when their env vars are unset. Factories are tried in order: a ConfigError on the preferred backend becomes UserError; any other failure logs a warning and records the reason; the first working backend wins, announcing the fallback with the first failure's name and reason; when everything fails raise UserError with a per-backend detail list and a pip hint.

Logging: loguru mandatory (absence exits with a pip-install message). setup_logging removes default sinks and adds a DEBUG rotating file sink (LOG_FILE, 5 MB rotation, retention 3, utf-8, timestamp plus thread name) and an ERROR-only stderr sink written under a global console lock.

Run flow: input file must exist else UserError; workers >= 1, save-every >= 1, delay >= 0 else UserError. Reconfigure stdout and stderr to utf-8 with replace when supported. Print the chosen backend line (name, source, target, workers, delay). Without --no-continue load existing results and print how many were loaded. Truncate the failed file up front (failure to write is UserError). Pending words are input words missing from results; zero pending prints Nothing to do and returns 0. SIGTERM and SIGHUP handlers raise KeyboardInterrupt. A ThreadPoolExecutor of --workers threads runs workers over a sliding window of at most workers times 4 in-flight futures. Worker logic: cached words return immediately as successes; otherwise retry up to MAX_ATTEMPTS — each attempt first waits the delay (aborting if the stop event fires), calls the backend, logs exceptions as warnings, and accepts only non-empty results whose casefold differs from the word (identity results warn and retry); between attempts wait BACKOFF_BASE doubled per attempt. Success prints the raw result line and a check-mark progress line with the running counter; exhaustion logs GIVE UP, appends the word to the failed file under its lock, and prints a cross-mark line. Aborted (stop-event) words return a None translation without touching the failed file. Unexpected worker exceptions log and yield None. The main loop counts each finished word, adds successes to the results dict, and atomically saves every save-every words. On KeyboardInterrupt the stop event is set, queued futures are cancelled, the executor shuts down without waiting, and one final atomic save always happens in a finally block. Final print states either Interrupted with the saved/not-saved status and a rerun-to-resume hint, or Done with translated and failed counts and the output path, followed by next-steps guidance (retry failed words with another backend reusing the output as resume, or set up LAN LibreTranslate). Return 130 when interrupted else 0. main catches UserError, writes ERROR plus message to stderr, returns 2.

## Constraints

- Stdlib: argparse, asyncio, collections (deque), importlib, json, os, pathlib, platform, shutil, signal, sys, threading, typing, inspect, concurrent.futures.
- Third-party as used: loguru (required, sys.exit with install hint if missing); dh.atomic_write(path, data, format="json", indent=1, ensure_ascii=False) performing an atomic replace. All other translator SDKs are lazy per-backend imports with pip hints in the error text.
- Keep: thread pool (not processes) with a bounded sliding window, lock-protected console and file writes, exponential backoff with abortable sleeps, and atomic JSON saves on interval, interrupt, and completion.

## Spec Gaps
- None.
"""

from __future__ import annotations
import argparse
import asyncio
from collections import deque
import importlib
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import sys
import threading
from typing import TYPE_CHECKING, Any, Callable, Iterator, Optional

from dh import atomic_write


try:
    from loguru import logger
except ImportError:
    sys.exit("loguru is required:  pip install loguru")
MAX_ATTEMPTS: int = 3
BACKOFF_BASE: float = 1.0
LOG_FILE: str = "translate_words.log"
_CONSOLE_LOCK = threading.Lock()
Translator = Callable[[str], str]


class BackendError(Exception):
    pass


class ConfigError(BackendError):
    pass


class UserError(Exception):
    pass


_LANG_MAP: dict[str, dict[str, str]] = {
    "deepl:source": {
        c: c.upper()
        for c in [
            "bg",
            "cs",
            "da",
            "de",
            "el",
            "en",
            "es",
            "et",
            "fi",
            "fr",
            "hu",
            "id",
            "it",
            "ja",
            "ko",
            "lt",
            "lv",
            "nb",
            "nl",
            "pl",
            "pt",
            "ro",
            "ru",
            "sk",
            "sl",
            "sv",
            "tr",
            "uk",
            "zh",
        ]
    },
    "deepl:target": dict(
        {
            c: c.upper()
            for c in [
                "bg",
                "cs",
                "da",
                "de",
                "el",
                "es",
                "et",
                "fi",
                "fr",
                "hu",
                "id",
                "it",
                "ja",
                "ko",
                "lt",
                "lv",
                "nb",
                "nl",
                "pl",
                "ro",
                "ru",
                "sk",
                "sl",
                "sv",
                "tr",
                "uk",
                "zh",
            ]
        },
        en="EN-US",
        pt="PT-PT",
    ),
    "deep_translator": {"zh": "zh-CN", "zh-cn": "zh-CN", "zh-tw": "zh-TW"},
    "googletrans": {"zh": "zh-cn"},
    "pygoogletranslation": {"zh": "zh-cn"},
    "translators_bing": {"zh": "zh-Hans", "zh-cn": "zh-Hans", "zh-tw": "zh-Hant"},
    "boto3": {"zh": "zh", "zh-cn": "zh", "zh-tw": "zh-TW"},
    "baidu": {
        "fr": "fra",
        "es": "spa",
        "ja": "jp",
        "ko": "kor",
        "ar": "ara",
        "vi": "vie",
        "sv": "swe",
        "da": "dan",
        "fi": "fin",
        "ro": "rom",
        "bg": "bul",
        "et": "est",
        "sl": "slo",
        "zh-tw": "cht",
    },
    "alibaba": {"zh-cn": "zh", "zh-tw": "zh-tw"},
    "watson": {"zh-cn": "zh", "zh-tw": "zh-TW"},
    "azure": {"zh": "zh-Hans", "zh-cn": "zh-Hans", "zh-tw": "zh-Hant"},
}


def _map_lang(key: str, code: str) -> str:
    return _LANG_MAP.get(key, {}).get(code.lower(), code)


def _import(module: str, hint: str):

    try:
        return importlib.import_module(module)
    except Exception as exc:
        raise BackendError("cannot import '%s' (%s). Install with: %s" % (module, exc, hint))


def _require_env(name: str, backend: str) -> str:

    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError("backend '%s' needs the %s environment variable" % (backend, name))
    return value


def _as_text(value: str) -> str:
    return "" if value is None else str(value)


async def _await(awaitable: Any):
    return await awaitable


def _make_deepl(source: str, target: str, script_path: str) -> Translator:
    key = _require_env("DEEPL_API_KEY", "deepl")
    deepl = _import("deepl", "pip install deepl")
    src, tgt = _map_lang("deepl:source", source), _map_lang("deepl:target", target)

    def call(text: str) -> str:
        client = deepl.Translator(key)
        return _as_text(client.translate_text(text, source_lang=src, target_lang=tgt).text)

    return call


def _make_deep_translator(source: str, target: str, script_path: str) -> Translator:

    mod = _import("deep_translator", "pip install deep_translator")
    service = os.environ.get("DEEP_TRANSLATOR_SERVICE", "google").lower()
    cls_name = {"google": "GoogleTranslator", "mymemory": "MyMemoryTranslator"}.get(service)
    if cls_name is None or not hasattr(mod, cls_name):
        msg = "DEEP_TRANSLATOR_SERVICE must be 'google' or 'mymemory'"
        raise BackendError(msg)
    cls = getattr(mod, cls_name)
    src, tgt = (_map_lang("deep_translator", source), _map_lang("deep_translator", target))

    def call(text: str) -> str:
        return _as_text(cls(source=src, target=tgt).translate(text))

    return call


def _make_libretranslate_remote(source: str, target: str, script_path: str) -> Translator:

    url = _require_env("LIBRETRANSLATE_URL", "libretranslate_remote")
    mod = _import("deep_translator", "pip install deep_translator")
    cls = getattr(mod, "LibreTranslator", None) or getattr(mod, "LibreTranslateTranslator", None)
    if cls is None:
        msg = "this deep_translator has no LibreTranslate class; upgrade it"
        raise BackendError(msg)
    base = url.rstrip("/") + "/"
    api_key = os.environ.get("LIBRETRANSLATE_API_KEY", "")

    def build():
        kwargs = {"source": source, "target": target}
        if api_key:
            kwargs["api_key"] = api_key
        try:
            return cls(base_url=base, **kwargs)
        except TypeError:
            return cls(api_url=base, **kwargs)

    build()

    def call(text: str) -> str:
        return _as_text(build().translate(text))

    return call


def _make_translate(source: str, target: str, script_path: str) -> Translator:

    mod = _import("translate", "pip install translate")
    mod_file = getattr(mod, "__file__", None)
    if mod_file and os.path.realpath(mod_file) == os.path.realpath(script_path):
        msg = "'import translate' resolved to this script itself; rename the script (e.g. translate_words.py) and retry"
        raise BackendError(msg)
    if hasattr(mod, "Translator"):

        def call(text: str) -> str:
            return _as_text(mod.Translator(from_lang=source, to_lang=target).translate(text))

    elif hasattr(mod, "GoogleTranslator"):

        def call(text: str) -> str:
            return _as_text(mod.GoogleTranslator(source=source, target=target).translate(text))

    else:
        msg = "module 'translate' has neither Translator nor GoogleTranslator"
        raise BackendError(msg)
    return call


def _make_translators_bing(source: str, target: str, script_path: str) -> Translator:

    if shutil.which("node") is None:
        msg = "Node.js not found. Install it with: pkg install nodejs"
        raise BackendError(msg)
    ts = _import("translators", "pip install translators")
    src, tgt = (_map_lang("translators_bing", source), _map_lang("translators_bing", target))
    lock = threading.Lock()
    logger.warning("translators_bing spawns a JS subprocess per call: expect low throughput")

    def call(text: str) -> str:
        with lock:
            fn = getattr(ts, "translate_text", None)
            if fn is not None:
                return _as_text(fn(text, translator="bing", from_language=src, to_language=tgt))
            return _as_text(ts.bing(text, from_language=src, to_language=tgt))

    return call


def _make_googletrans(source: str, target: str, script_path: str) -> Translator:
    import inspect

    mod = _import("googletrans", 'pip install "googletrans==4.0.0rc1"')
    instance = mod.Translator()
    lock = threading.Lock()
    src, tgt = _map_lang("googletrans", source), _map_lang("googletrans", target)

    def call(text: str) -> str:

        with lock:
            res = instance.translate(text, src=src, dest=tgt)
            if inspect.isawaitable(res):
                res = asyncio.run(_await(res))
            return _as_text(res.text)

    return call


def _make_pygoogletranslation(source: str, target: str, script_path: str) -> Translator:
    mod = _import("pygoogletranslation", "pip install pygoogletranslation")
    instance = mod.Translator()
    lock = threading.Lock()
    src, tgt = (_map_lang("pygoogletranslation", source), _map_lang("pygoogletranslation", target))

    def call(text: str) -> str:
        with lock:
            res = instance.translate(text, src=src, dest=tgt)
            return _as_text(getattr(res, "text", res))

    return call


def _make_boto3(source: str, target: str, script_path: str) -> Translator:

    boto3 = _import("boto3", "pip install boto3")
    if boto3.Session().get_credentials() is None:
        msg = "backend 'boto3' found no AWS credentials (set AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY)"
        raise ConfigError(msg)
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"
    src, tgt = _map_lang("boto3", source), _map_lang("boto3", target)

    def call(text: str) -> str:
        client = boto3.client("translate", region_name=region)
        return _as_text(
            client.translate_text(Text=text, SourceLanguageCode=src, TargetLanguageCode=tgt)["TranslatedText"]
        )

    return call


def _make_baidu(source: str, target: str, script_path: str) -> Translator:
    app_id = _require_env("BAIDU_APP_ID", "baidu")
    api_key = _require_env("BAIDU_API_KEY", "baidu")
    secret = _require_env("BAIDU_SECRET_KEY", "baidu")
    aip = _import("aip", "pip install baidu-aip")
    src, tgt = _map_lang("baidu", source), _map_lang("baidu", target)

    def call(text: str) -> str:
        client = aip.AipMachineTranslation(app_id, api_key, secret)
        res = client.translate(text, src, tgt)
        if "error_code" in res:
            raise RuntimeError("baidu error %s: %s" % (res.get("error_code"), res.get("error_msg")))
        return _as_text(res["result"]["trans_result"][0]["dst"])

    return call


def _make_alibaba(source: str, target: str, script_path: str) -> Translator:
    key_id = _require_env("ALIBABA_ACCESS_KEY_ID", "alibaba")
    key_secret = _require_env("ALIBABA_ACCESS_KEY_SECRET", "alibaba")
    core = _import("aliyunsdkcore.client", "pip install aliyun-python-sdk-alimt")
    req_mod = _import("aliyunsdkalimt.request.v20181012.TranslateGeneralRequest", "pip install aliyun-python-sdk-alimt")
    src, tgt = _map_lang("alibaba", source), _map_lang("alibaba", target)

    def call(text: str) -> str:

        client = core.AcsClient(key_id, key_secret, "cn-hangzhou")
        request = req_mod.TranslateGeneralRequest()
        request.set_SourceLanguage(src)
        request.set_TargetLanguage(tgt)
        request.set_SourceText(text)
        request.set_FormatType("text")
        request.set_Scene("general")
        body = json.loads(client.do_action_with_exception(request))
        return _as_text(body["Data"]["Translated"])

    return call


def _make_watson(source: str, target: str, script_path: str) -> Translator:
    api_key = _require_env("WATSON_API_KEY", "watson")
    url = _require_env("WATSON_URL", "watson")
    wat = _import("ibm_watson", "pip install ibm-watson")
    auth = _import("ibm_cloud_sdk_core.authenticators", "pip install ibm-watson")
    model = "%s-%s" % (_map_lang("watson", source), _map_lang("watson", target))

    def call(text: str) -> str:
        service = wat.LanguageTranslatorV3(version="2018-05-01", authenticator=auth.IAMAuthenticator(api_key))
        service.set_service_url(url)
        res = service.translate(text=text, model_id=model).get_result()
        return _as_text(res["translations"][0]["translation"])

    return call


def _make_azure(source: str, target: str, script_path: str) -> Translator:

    key = _require_env("AZURE_TRANSLATOR_KEY", "azure")
    region = _require_env("AZURE_TRANSLATOR_REGION", "azure")
    endpoint = os.environ.get("AZURE_TRANSLATOR_ENDPOINT", "")
    text_mod = _import("azure.ai.translation.text", "pip install azure-ai-translation-text")
    cred_mod = _import("azure.core.credentials", "pip install azure-ai-translation-text")
    src, tgt = _map_lang("azure", source), _map_lang("azure", target)

    def call(text: str) -> str:
        kwargs = {"credential": cred_mod.AzureKeyCredential(key), "region": region}
        if endpoint:
            kwargs["endpoint"] = endpoint
        client = text_mod.TextTranslationClient(**kwargs)
        try:
            res = client.translate(body=[text], to=[tgt], from_parameter=src)
        except TypeError:
            res = client.translate(body=[text], to_language=[tgt], from_language=src)
        return _as_text(res[0].translations[0].text)

    return call


_BACKEND_FACTORIES: dict[str, Callable[[str, str, str], Translator]] = {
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
_DEFAULT_CHAIN: list[str] = [
    "deepl",
    "deep_translator",
    "libretranslate_remote",
    "translate",
    "translators_bing",
    "googletrans",
    "pygoogletranslation",
]
_FORBIDDEN: dict[str, str] = {
    "argostranslate": "depends on ctranslate2 (no 32-bit ARM wheel)",
    "libretranslate": "self-hosting needs ctranslate2 + sentencepiece",
    "opus_mt": "depends on torch",
    "nllb": "depends on torch",
    "m2m100": "depends on torch",
    "transformers": "depends on torch",
    "torch": "no linux_armv8l wheel",
    "sentencepiece": "no 32-bit ARM wheel",
    "ctranslate2": "no 32-bit ARM wheel",
    "google_cloud_translate": "depends on grpcio/protobuf native extensions",
    "google_cloud": "depends on grpcio/protobuf native extensions",
    "yandex_cloud": "depends on grpcio/protobuf native extensions",
    "pydantic_core": "Rust extension, cannot be built on Termux Android 7",
    "openai": "pulls pydantic>=2 -> pydantic-core (Rust)",
    "anthropic": "pulls pydantic>=2 -> pydantic-core (Rust)",
    "mistralai": "pulls pydantic>=2 -> pydantic-core (Rust)",
}


def _validate_backend_name(name: str) -> str:
    key = name.strip().lower().replace("-", "_")
    if key in _FORBIDDEN:
        raise UserError(
            "Backend '%s' is not available on Termux Android 7 / armv8l: %s.\n"
            "Offline alternative: run a LibreTranslate server on another machine "
            "on your LAN, then:\n"
            "  export LIBRETRANSLATE_URL=http://192.168.1.50:5000\n"
            "  python translate_words.py -b libretranslate_remote" % (name, _FORBIDDEN[key])
        )
    if key not in _BACKEND_FACTORIES:
        raise UserError("Unknown backend '%s'. Choose one of: %s" % (name, ", ".join(sorted(_BACKEND_FACTORIES))))
    return key


def _build_chain(preferred: Optional[str]) -> list[str]:

    chain: list[str] = [preferred] if preferred else []
    for name in _DEFAULT_CHAIN:
        if name in chain:
            continue
        if name == "deepl" and not os.environ.get("DEEPL_API_KEY"):
            continue
        if name == "libretranslate_remote" and not os.environ.get("LIBRETRANSLATE_URL"):
            continue
        chain.append(name)
    return chain


def build_translator(preferred: Optional[str], source: str, target: str, script_path: str) -> tuple[str, Translator]:
    failed: list[tuple[str, str]] = []
    for name in _build_chain(preferred):
        try:
            fn = _BACKEND_FACTORIES[name](source, target, script_path)
        except ConfigError as exc:
            if name == preferred:
                raise UserError(str(exc))
            logger.warning("backend {!r} skipped: {}", name, exc)
            failed.append((name, str(exc)))
        except BackendError as exc:
            logger.warning("backend {!r} unavailable: {}", name, exc)
            failed.append((name, str(exc)))
        except Exception as exc:
            logger.warning("backend {!r} crashed during init: {!r}", name, exc)
            failed.append((name, repr(exc)))
        else:
            if failed:
                logger.warning("falling back from {!r} to {!r}", failed[0][0], name)
                with _CONSOLE_LOCK:
                    print("\u26a0\ufe0f  Backend '%s' unavailable \u2014 falling back to '%s'." % (failed[0][0], name))
                    print("    reason: %s" % failed[0][1])
            return name, fn
    detail = "\n".join("  - %s: %s" % item for item in failed)
    raise UserError(
        "No translation backend could be initialised.\n%s\nInstall one, e.g.: pip install deep_translator" % detail
    )


def _stderr_sink(message: str) -> None:
    with _CONSOLE_LOCK:
        sys.stderr.write(str(message))
        sys.stderr.flush()


def setup_logging() -> None:
    logger.remove()
    logger.add(
        LOG_FILE,
        level="DEBUG",
        rotation="5 MB",
        retention=3,
        encoding="utf-8",
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {thread.name} | {message}",
    )
    logger.add(_stderr_sink, level="ERROR", format="{level}: {message}\n")


def iter_words(path: str) -> Iterator[str]:
    with open(path, "r", encoding="utf-8-sig", errors="replace") as handle:
        for line in handle:
            word = line.strip()
            if word:
                yield word


def load_results(path: str) -> dict[str, str]:

    if not Path(path).exists():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        raise UserError(
            "Cannot read existing output '%s' (%s). Fix or delete it, or rerun with --no-continue." % (path, exc)
        )
    if not isinstance(data, dict):
        raise UserError("Output '%s' is not a JSON object; use --no-continue." % path)
    return data


def atomic_save(path: str, data: dict[str, str], lock: threading.Lock) -> bool:

    try:
        with lock:
            atomic_write(path, data, format="json", indent=1, ensure_ascii=False)
    except OSError as exc:
        logger.error("could not save {!r}: {}", path, exc)
        return False
    return True


class Shared:
    def __init__(self, fn: Translator, results: dict[str, str], total: int, args: argparse.Namespace) -> None:
        self.fn = fn
        self.results = results
        self.total = total
        self.args = args
        self.stop = threading.Event()
        self.counter = 0
        self.counter_lock = threading.Lock()
        self.failed_lock = threading.Lock()
        self.file_lock = threading.Lock()


def translate_with_retries(sh: Shared, word: str) -> tuple[Optional[str], object, bool]:
    last_raw: object = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        if sh.stop.wait(sh.args.delay):
            return None, last_raw, True
        try:
            raw = sh.fn(word)
        except Exception as exc:
            logger.warning("attempt {}/{} for {!r} raised {!r}", attempt, MAX_ATTEMPTS, word, exc)
        else:
            last_raw = raw
            text = raw.strip() if isinstance(raw, str) else ""
            if text and text.casefold() != word.casefold():
                return text, raw, False
            logger.warning("attempt {}/{} for {!r}: empty or identity result {!r}", attempt, MAX_ATTEMPTS, word, raw)
        if attempt < MAX_ATTEMPTS and sh.stop.wait(BACKOFF_BASE * 2 ** (attempt - 1)):
            return None, last_raw, True
    return None, last_raw, False


def worker(sh: Shared, word: str) -> tuple[str, Optional[str]]:
    try:
        if word in sh.results:
            translation, raw, aborted = sh.results[word], sh.results[word], False
        else:
            translation, raw, aborted = translate_with_retries(sh, word)
        if aborted:
            return word, None
        with sh.counter_lock:
            sh.counter += 1
            n = sh.counter
        shown = raw if isinstance(raw, str) else ("<no result>" if raw is None else repr(raw))
        if translation is not None:
            with _CONSOLE_LOCK:
                print("  %s => %s" % (word, shown))
                print("[%d/%d] \u2713 %s -> %s" % (n, sh.total, word, translation))
        else:
            logger.error("GIVE UP on {!r} after {} attempts", word, MAX_ATTEMPTS)
            with sh.failed_lock:
                try:
                    with open(sh.args.failed, "a", encoding="utf-8") as handle:
                        handle.write(word + "\n")
                except OSError as exc:
                    logger.error("could not append {!r} to {!r}: {}", word, sh.args.failed, exc)
            with _CONSOLE_LOCK:
                print("  %s => %s" % (word, shown))
                print("[%d/%d] \u2717 %s (failed -> %s)" % (n, sh.total, word, sh.args.failed))
        return word, translation
    except Exception as exc:
        logger.error("unexpected worker error for {!r}: {!r}", word, exc)
        return word, None


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:

    p = argparse.ArgumentParser(description="Translate a one-word-per-line file into a JSON map (Termux-friendly).")
    p.add_argument("-i", "--input", default="words.txt", help="input file (default: words.txt)")
    p.add_argument("-o", "--output", default="words.json", help="output JSON (default: words.json)")
    p.add_argument("-f", "--failed", default="failed.txt", help="failed words file (default: failed.txt)")
    p.add_argument("-s", "--source", default="fr", help="source language (default: fr)")
    p.add_argument("-t", "--target", default="en", help="target language (default: en)")
    p.add_argument(
        "-b",
        "--backend",
        default=None,
        help="preferred backend (default: deep_translator, after deepl if "
        "DEEPL_API_KEY is set). Choices: %s" % ", ".join(sorted(_BACKEND_FACTORIES)),
    )
    p.add_argument("-w", "--workers", type=int, default=2, help="worker threads (default: 2)")
    p.add_argument(
        "-d", "--delay", type=float, default=0.5, help="seconds before each request, per worker (default: 0.5)"
    )
    p.add_argument("-S", "--save-every", type=int, default=50, help="save every N words (default: 50)")
    p.add_argument("-n", "--no-continue", action="store_true", help="ignore existing output; start fresh")
    return p.parse_args(argv)


def _raise_interrupt(signum: int, frame: Any) -> None:
    raise KeyboardInterrupt


def print_next_steps(failed_count: int, args: argparse.Namespace) -> None:
    with _CONSOLE_LOCK:
        print("\nNext steps:")
        if failed_count:
            print("  * %d word(s) are in %s. Retry them with another backend, e.g.:" % (failed_count, args.failed))
            print("      python translate_words.py -i %s -o %s -b translate" % (args.failed, args.output))
            print("    (the output file is resumed, so only missing words are redone)")
        print("  * Offline setup: run LibreTranslate on a LAN machine, then")
        print("      export LIBRETRANSLATE_URL=http://192.168.1.50:5000")
        print("      python translate_words.py -b libretranslate_remote")


def run(args: argparse.Namespace) -> int:

    from concurrent.futures import ThreadPoolExecutor

    if not Path(args.input).is_file():
        raise UserError("Input file '%s' not found. Create it with one word per line or pass -i." % args.input)
    if args.workers < 1 or args.save_every < 1 or args.delay < 0:
        msg = "--workers and --save-every must be >= 1 and --delay >= 0."
        raise UserError(msg)
    preferred = _validate_backend_name(args.backend) if args.backend else None
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    setup_logging()
    logger.debug("python {} on {} ({})", platform.python_version(), platform.machine(), platform.system())
    script_path = os.path.abspath(__file__)
    name, fn = build_translator(preferred, args.source, args.target, script_path)
    print(
        "Backend: %s  (%s -> %s, %d worker(s), delay %.2fs)"
        % (name, args.source, args.target, args.workers, args.delay)
    )
    results: dict[str, str] = {} if args.no_continue else load_results(args.output)
    if results:
        print("Loaded %d existing translation(s) from %s" % (len(results), args.output))
    try:
        open(args.failed, "w", encoding="utf-8").close()
    except OSError as exc:
        raise UserError("Cannot write failed-words file '%s': %s" % (args.failed, exc))
    pending = [w for w in iter_words(args.input) if w not in results]
    total = len(pending)
    if total == 0:
        print("Nothing to do: every word is already translated.")
        return 0
    print("%d word(s) to translate." % total)
    sh = Shared(fn, results, total, args)
    signal.signal(signal.SIGTERM, _raise_interrupt)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, _raise_interrupt)
    executor = ThreadPoolExecutor(max_workers=args.workers)
    window: deque = deque()
    max_inflight = args.workers * 4
    next_i = since_save = failed_count = 0
    interrupted = False
    try:
        while next_i < total or window:
            while next_i < total and len(window) < max_inflight:
                window.append(executor.submit(worker, sh, pending[next_i]))
                next_i += 1
            word, translation = window.popleft().result()
            since_save += 1
            if translation is None:
                failed_count += 1
            else:
                results[word] = translation
            if since_save >= args.save_every:
                atomic_save(args.output, results, sh.file_lock)
                since_save = 0
    except KeyboardInterrupt:
        interrupted = True
        sh.stop.set()
        for fut in window:
            fut.cancel()
    finally:
        executor.shutdown(wait=not interrupted)
        saved = atomic_save(args.output, results, sh.file_lock)
    done = len(results)
    with _CONSOLE_LOCK:
        if interrupted:
            print(
                "\nInterrupted. %d translation(s) %s %s (rerun to resume)."
                % (done, "saved to" if saved else "NOT saved to", args.output)
            )
        else:
            print("\nDone: %d translated, %d failed. Output: %s" % (done, failed_count, args.output))
    print_next_steps(failed_count, args)
    return 130 if interrupted else 0


def main() -> int:
    try:
        return run(parse_args())
    except UserError as exc:
        sys.stderr.write("ERROR: %s\n" % exc)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
