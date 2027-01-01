#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI translator that finds non-English comments and string literals in Python files, translates the detected chunks to English through an HTTP translation service, and rewrites the files in place only when the translated source still parses as valid Python.

## Goal
The tool walks the given Python files or directories (defaulting to a recursive scan of the current directory), tokenizes each file to locate comments and string payloads that probably contain non-English text, splits long payloads into size-limited chunks, translates the chunks concurrently with a global rate limit, and applies the translations back at exact character offsets. It targets Termux/Android use where network translation is the only option. Every rewritten file is re-validated before writing; a dry-run mode validates and reports without writing. Inputs are Python sources; outputs are either rewritten files (atomic writes) or a change report.

## Interface
Module constants: DEFAULT_CHUNK_SIZE 2500, DEFAULT_DELAY 1.5, DEFAULT_TIMEOUT 60.0, MAX_RETRIES 5; _NON_LATIN_RE matching any non-ASCII character (including Cyrillic, Arabic, Devanagari, kana, CJK, and Hangul ranges); _NON_ENGLISH_WORDS, a frozen set of space-delimited common Spanish, German, French, Portuguese, and Arabic function words used as markers; _RGLIB_SKIP_DIRS, the standard skip set of VCS, cache, virtualenv, and tooling directories.

Dataclasses (frozen, slots): TextEdit(start: int, end: int, replacement: str); TranslationJob(text: str, start: int, end: int).

Functions:
- rglob(root, pattern="*", skip_dirs=None): scandir-based recursive matcher that never follows symlinks, skips skip_dirs, matches names with fnmatchcase, and delegates slash-containing patterns to pathlib.
- parse_arguments() -> argparse.Namespace: description "Translate detectable non-English Python comments and strings."; positional paths (nargs *, type Path); -b/--backend choices google, libretranslate, default google; -l/--libre-url default http://127.0.0.1:5000/translate; -c/--chunk-size int default 2500; -d/--delay float default 1.5 (seconds, global minimum between requests); -t/--timeout float default 60; -e/--encoding default utf-8; -D/--dry-run store_true.
- discover_python_files(inputs: list[Path]) -> list[Path]: default root is the current directory; missing paths raise FileNotFoundError; directories contribute every resolved .py file found by rglob; file inputs contribute only when their suffix is .py (otherwise silently ignored); anything else raises OSError; the result is a sorted list of unique resolved paths.
- contains_probable_non_english(text: str) -> bool: blank text is False; any non-ASCII match is True; otherwise a casefolded, space-padded search for any marker word.
- split_text(text: str, limit: int) -> list[tuple[int, int, str]]: ValueError when limit <= 0; greedy chunks of at most limit characters that prefer breaking at the last space or newline inside the window when that keeps progress; empty pieces skipped; tuples carry absolute start and end offsets.
- position_to_offset(line_offsets: list[int], row: int, column: int) -> int.
- token_payload_bounds(token_text: str, token_start: int) -> tuple[int, int] | None: given a full string token, locate the payload between the prefix letters (r, u, b, f, any case and combination) and its quotes, covering triple-quoted and single-quoted forms, handling a missing closing quote by treating the payload as running to the token end; None when no quote form matches or the payload would be inverted.
- extract_jobs(source: str, chunk_size: int) -> list[TranslationJob]: build per-line offsets, then walk tokenize tokens; COMMENT tokens contribute the text after the hash marker, STRING tokens contribute the payload inside the quotes; f-string and bytes tokens are skipped with a logged warning naming the line; each detected region is split by split_text and becomes chunk jobs carrying absolute source offsets.
- acquire_rate_slot() -> None: loop that claims the next slot under a shared lock when the monotonic clock has passed the recorded next-request time (recording now plus the configured delay), otherwise sleeps outside the lock for at most a quarter second.
- http_json_request(request: Request, timeout: float) -> object: urlopen, read, UTF-8 decode, json.loads.
- translate_google(text: str, timeout: float) -> str: GET translate.googleapis.com/translate_a/single with client gtx, source auto, target en, dt t, and the text query-encoded; User-Agent python-translation-script/1.0; the response must be a list whose first element is a list of segment lists whose first items are strings, joined into the translation; a malformed or empty result raises ValueError.
- translate_libretranslate(text: str, url: str, timeout: float) -> str: POST JSON with q, source auto, target en, format text, JSON content and accept headers and the same User-Agent; the response must be a dict with a nonempty string translatedText, else ValueError.
- translate_with_retry(text: str) -> str: up to MAX_RETRIES attempts, each taking a rate slot first, dispatching on the configured backend, catching HTTPError, URLError, TimeoutError, OSError, and ValueError, logging a warning and sleeping min(60.0, 2 raised to the attempt index times max(delay, 1.0)) between attempts; exhaustion raises RuntimeError naming the attempt count and last error.
- worker_initializer(backend: str, libre_url: str, timeout: float, delay: float, next_request: Synchronized[float], rate_lock: LockType) -> None: installs those values into per-process globals.
- translate_job(job: TranslationJob) -> tuple[TranslationJob, str].
- apply_translations(source: str, results: list[tuple[TranslationJob, str]]) -> str: edits sorted by descending start; any overlap (an edit ending after the previously applied start), negative start, or end before start raises ValueError with an overlap message; splicing proceeds from the end of the file backwards.
- validate_python(source: str, path: Path) -> None: ast.parse then compile; SyntaxError is re-raised with the path and error in the message.
- process_file(path: Path, pool: Pool, encoding: str, dry_run: bool, chunk_size: int) -> bool: read with the encoding, extract jobs (none means log and return False), submit translate_job for each chunk asynchronously, collect results, apply translations, validate, return False when unchanged, and in dry-run only log the validated change; otherwise write atomically and return True.
- main() -> int: validate chunk_size > 0, delay >= 0, timeout > 0 (ValueError otherwise); discover files (none logs a warning and returns 0); create a multiprocessing Manager holding a shared float starting at 0.0 and a shared lock; run a Pool of MAX_WORKERS processes initialized with the worker settings; process files sequentially through that pool, counting changed and failed (per-file exceptions logged with traceback); shut the manager down in a finally block; return 1 when any file failed, else 0.

CLI behavior: entry guarded with KeyboardInterrupt translating to exit 130 after logging "Interrupted by user", and any other fatal exception logged with traceback and exit 1; success exit 0; argparse usage errors exit 2.

## Behavior and Invariants
- Detection is conservative: only comments and plain (non-f, non-bytes) string payloads that contain non-ASCII characters or known non-English marker words are candidates; code semantics are never altered because edits are confined to token payloads.
- Translations apply at absolute character offsets computed from token positions, so multi-line payloads and unicode are handled exactly; overlapping edits are impossible by construction and rejected defensively.
- Rate limiting is global across all workers via the shared manager value and lock; every request, including retries, consumes a slot.
- A failed chunk translation fails only its file; remaining files continue to be processed and the final exit code reflects any failure.
- Files are only written when the fully translated source passes both parse and compile validation.

## Constraints
Stdlib: argparse, ast, dataclasses, fnmatch, json, multiprocessing (manager, pool, shared value and lock types), os, pathlib, re, time, tokenize, typing, urllib.error, urllib.parse, urllib.request. External as used: dh providing MAX_WORKERS (the pool process count) and atomic_write(path, content, encoding) performing a safe write of the translated source; loguru logger for all diagnostics.  and from __future__ import annotations required. Keep the scandir walker with its skip table, the tokenize-based extraction, the process pool with the shared rate limiter, and the write-only-if-valid guarantee.
"""

from __future__ import annotations
import argparse
import ast
from dataclasses import dataclass
from fnmatch import fnmatchcase
import json
from multiprocessing.context import BaseContext
from multiprocessing.managers import SyncManager
from multiprocessing.pool import Pool
from multiprocessing.sharedctypes import Synchronized
from multiprocessing.synchronize import Lock as LockType
import os
from pathlib import Path
import re
import time
import tokenize
from typing import TYPE_CHECKING, Final
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from dh import MAX_WORKERS, atomic_write
from loguru import logger


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


DEFAULT_CHUNK_SIZE: Final[int] = 2500
DEFAULT_DELAY: Final[float] = 1.5
DEFAULT_TIMEOUT: Final[float] = 60.0
MAX_RETRIES: Final[int] = 5
_NON_LATIN_RE: Final[re.Pattern[str]] = re.compile(
    r"[^\x00-\x7f]|[\u0400-\u04ff\u0600-\u06ff\u0900-\u097f" r"\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]"
)
_NON_ENGLISH_WORDS: Final[frozenset[str]] = frozenset({
    " el ",
    " la ",
    " los ",
    " las ",
    " una ",
    " uno ",
    " que ",
    " para ",
    " con ",
    " por ",
    " como ",
    " del ",
    " der ",
    " die ",
    " das ",
    " und ",
    " nicht ",
    " ist ",
    " ein ",
    " eine ",
    " des ",
    " les ",
    " une ",
    " dans ",
    " pour ",
    " avec ",
    " est ",
    " de ",
    " en ",
    " un ",
    " uma ",
    " não ",
    " não",
    " são ",
    " com ",
    " هذا ",
    " هذه ",
    " من ",
    " إلى ",
    " و ",
})
_WORKER_BACKEND: str
_WORKER_LIBRE_URL: str
_WORKER_TIMEOUT: float
_WORKER_DELAY: float
_WORKER_NEXT_REQUEST: Synchronized[float]
_WORKER_RATE_LOCK: LockType


@dataclass(frozen=True, slots=True)
class TextEdit:
    start: int
    end: int
    replacement: str


@dataclass(frozen=True, slots=True)
class TranslationJob:
    text: str
    start: int
    end: int


def parse_arguments() -> argparse.Namespace:

    parser = argparse.ArgumentParser(description="Translate detectable non-English Python comments and strings.")
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="Python files or directories; with no arguments, recurse from the current directory.",
    )
    parser.add_argument(
        "-b",
        "--backend",
        choices=("google", "libretranslate"),
        default="google",
        help="Translation backend. Default: google.",
    )
    parser.add_argument("-l", "--libre-url", default="http://127.0.0.1:5000/translate", help="LibreTranslate endpoint.")
    parser.add_argument(
        "-c",
        "--chunk-size",
        type=int,
        default=DEFAULT_CHUNK_SIZE,
        help="Maximum extracted text chunk size. Default: 2500.",
    )
    parser.add_argument(
        "-d",
        "--delay",
        type=float,
        default=DEFAULT_DELAY,
        help="Minimum delay between translation requests globally. Default: 1.5 seconds.",
    )
    parser.add_argument(
        "-t", "--timeout", type=float, default=DEFAULT_TIMEOUT, help="HTTP timeout in seconds. Default: 60."
    )
    parser.add_argument("-e", "--encoding", default="utf-8", help="Input/output encoding. Default: utf-8.")
    parser.add_argument(
        "-D", "--dry-run", action="store_true", help="Validate and report changes without writing files."
    )
    return parser.parse_args()


def discover_python_files(inputs: list[Path]) -> list[Path]:

    roots = inputs or [Path.cwd()]
    discovered: set[Path] = set()
    for root in roots:
        path = root.expanduser()
        if not path.exists():
            msg = f"Input path does not exist: {path}"
            raise FileNotFoundError(msg)
        if path.is_file():
            if path.suffix == ".py":
                discovered.add(path.resolve())
        elif path.is_dir():
            discovered.update(candidate.resolve() for candidate in rglob(path, "*.py") if candidate.is_file())
        else:
            msg = f"Input path is neither a regular file nor directory: {path}"
            raise OSError(msg)
    return sorted(discovered)


def contains_probable_non_english(text: str) -> bool:
    if not text.strip():
        return False
    if _NON_LATIN_RE.search(text):
        return True
    normalized = f" {text.casefold()} "
    return any(marker in normalized for marker in _NON_ENGLISH_WORDS)


def split_text(text: str, limit: int) -> list[tuple[int, int, str]]:
    if limit <= 0:
        msg = "chunk size must be greater than zero"
        raise ValueError(msg)
    chunks: list[tuple[int, int, str]] = []
    start = 0
    while start < len(text):
        end = min(start + limit, len(text))
        if end < len(text):
            boundary = max(text.rfind(" ", start, end), text.rfind("\n", start, end))
            if boundary > start:
                end = boundary
        piece = text[start:end]
        if piece:
            chunks.append((start, end, piece))
        start = end
    return chunks


def position_to_offset(line_offsets: list[int], row: int, column: int) -> int:
    return line_offsets[row - 1] + column


def token_payload_bounds(token_text: str, token_start: int) -> tuple[int, int] | None:
    match = re.match(r"(?is)^([rubf]*)(\"\"\"|'''|\"|')", token_text)
    if match is None:
        return None
    prefix_end = match.end(1)
    quote = match.group(2)
    payload_start = prefix_end + len(quote)
    if token_text.endswith(quote):
        payload_end = len(token_text) - len(quote)
    else:
        payload_end = len(token_text)
    if payload_end < payload_start:
        return None
    return token_start + payload_start, token_start + payload_end


def extract_jobs(source: str, chunk_size: int) -> list[TranslationJob]:

    lines = source.splitlines(keepends=True)
    line_offsets: list[int] = []
    offset = 0
    for line in lines:
        line_offsets.append(offset)
        offset += len(line)
    if not lines:
        line_offsets.append(0)
    jobs: list[TranslationJob] = []
    tokens = tokenize.generate_tokens(iter(source.splitlines(keepends=True)).__next__)
    for token in tokens:
        if token.type == tokenize.COMMENT:
            absolute_start = position_to_offset(line_offsets, token.start[0], token.start[1])
            marker_end = absolute_start + 1
            text_start = marker_end
            text = source[text_start : position_to_offset(line_offsets, token.end[0], token.end[1])]
            if contains_probable_non_english(text):
                for relative_start, relative_end, piece in split_text(text, chunk_size):
                    jobs.append(TranslationJob(piece, text_start + relative_start, text_start + relative_end))
        elif token.type == tokenize.STRING:
            token_start = position_to_offset(line_offsets, token.start[0], token.start[1])
            token_end = position_to_offset(line_offsets, token.end[0], token.end[1])
            token_text = source[token_start:token_end]
            prefix_match = re.match(r"(?i)^([rubf]*)", token_text)
            prefix = prefix_match.group(1) if prefix_match else ""
            if "f" in prefix.casefold():
                logger.warning(
                    "Skipping f-string at line {} because translating it safely requires parsing embedded expressions.",
                    token.start[0],
                )
                continue
            if "b" in prefix.casefold():
                logger.warning("Skipping bytes literal at line {} because its content is not text.", token.start[0])
                continue
            bounds = token_payload_bounds(token_text, token_start)
            if bounds is None:
                continue
            payload_start, payload_end = bounds
            payload = source[payload_start:payload_end]
            if contains_probable_non_english(payload):
                for relative_start, relative_end, piece in split_text(payload, chunk_size):
                    jobs.append(TranslationJob(piece, payload_start + relative_start, payload_start + relative_end))
    return jobs


def acquire_rate_slot() -> None:

    while True:
        with _WORKER_RATE_LOCK:
            now = time.monotonic()
            wait_for = _WORKER_NEXT_REQUEST.value - now
            if wait_for <= 0:
                _WORKER_NEXT_REQUEST.value = now + _WORKER_DELAY
                return
        time.sleep(min(wait_for, 0.25))


def http_json_request(request: Request, timeout: float) -> object:

    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def translate_google(text: str, timeout: float) -> str:

    query = urlencode({"client": "gtx", "sl": "auto", "tl": "en", "dt": "t", "q": text})
    request = Request(
        f"https://translate.googleapis.com/translate_a/single?{query}",
        headers={"User-Agent": "python-translation-script/1.0"},
    )
    payload = http_json_request(request, timeout)
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], list):
        msg = "Google returned an unexpected response"
        raise ValueError(msg)
    translated = "".join(item[0] for item in payload[0] if isinstance(item, list) and item and isinstance(item[0], str))
    if not translated:
        msg = "Google returned empty translation"
        raise ValueError(msg)
    return translated


def translate_libretranslate(text: str, url: str, timeout: float) -> str:

    body = json.dumps({"q": text, "source": "auto", "target": "en", "format": "text"}).encode("utf-8")
    request = Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "python-translation-script/1.0",
        },
    )
    payload = http_json_request(request, timeout)
    if not isinstance(payload, dict) or not isinstance(payload.get("translatedText"), str):
        msg = "LibreTranslate returned an unexpected response"
        raise ValueError(msg)
    translated = payload["translatedText"]
    if not translated:
        msg = "LibreTranslate returned empty translation"
        raise ValueError(msg)
    return translated


def translate_with_retry(text: str) -> str:

    last_error: Exception | None = None
    for attempt in range(MAX_RETRIES):
        try:
            acquire_rate_slot()
            if _WORKER_BACKEND == "google":
                return translate_google(text, _WORKER_TIMEOUT)
            return translate_libretranslate(text, _WORKER_LIBRE_URL, _WORKER_TIMEOUT)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
            last_error = error
            wait = min(60.0, 2.0**attempt * max(_WORKER_DELAY, 1.0))
            logger.warning(
                "Translation request failed on attempt {}/{}: {}. Retrying in {:.1f}s.",
                attempt + 1,
                MAX_RETRIES,
                error,
                wait,
            )
            time.sleep(wait)
    msg = f"Translation failed after {MAX_RETRIES} attempts: {last_error}"
    raise RuntimeError(msg)


def worker_initializer(
    backend: str, libre_url: str, timeout: float, delay: float, next_request: Synchronized[float], rate_lock: LockType
) -> None:
    global _WORKER_BACKEND
    global _WORKER_LIBRE_URL
    global _WORKER_TIMEOUT
    global _WORKER_DELAY
    global _WORKER_NEXT_REQUEST
    global _WORKER_RATE_LOCK
    _WORKER_BACKEND = backend
    _WORKER_LIBRE_URL = libre_url
    _WORKER_TIMEOUT = timeout
    _WORKER_DELAY = delay
    _WORKER_NEXT_REQUEST = next_request
    _WORKER_RATE_LOCK = rate_lock


def translate_job(job: TranslationJob) -> tuple[TranslationJob, str]:
    return job, translate_with_retry(job.text)


def apply_translations(source: str, results: list[tuple[TranslationJob, str]]) -> str:
    edits = [TextEdit(job.start, job.end, translated) for job, translated in results]
    edits.sort(key=lambda edit: edit.start, reverse=True)
    previous_start = len(source) + 1
    output = source
    for edit in edits:
        if edit.end > previous_start or edit.start < 0 or edit.end < edit.start:
            msg = "Overlapping or invalid translation edit detected"
            raise ValueError(msg)
        output = output[: edit.start] + edit.replacement + output[edit.end :]
        previous_start = edit.start
    return output


def validate_python(source: str, path: Path) -> None:

    try:
        ast.parse(source, filename=str(path))
        compile(source, str(path), "exec")
    except SyntaxError as error:
        msg = f"Translated source is invalid for {path}: {error}"
        raise SyntaxError(msg) from error


def process_file(path: Path, pool: Pool, encoding: str, dry_run: bool, chunk_size: int) -> bool:

    logger.info("Reading {}", path)
    source = path.read_text(encoding=encoding)
    jobs = extract_jobs(source, chunk_size)
    if not jobs:
        logger.info("No probable non-English text found in {}", path)
        return False
    logger.info("Translating {} chunks in {}", len(jobs), path)
    async_results = [pool.apply_async(translate_job, (job,)) for job in jobs]
    results = [result.get() for result in async_results]
    translated_source = apply_translations(source, results)
    validate_python(translated_source, path)
    if translated_source == source:
        logger.info("No changes required for {}", path)
        return False
    if dry_run:
        logger.info("Validated changes for {} (dry run; not written)", path)
    else:
        atomic_write(path, translated_source, encoding)
        logger.success("Updated {}", path)
    return True


def main() -> int:

    import multiprocessing

    args = parse_arguments()
    if args.chunk_size <= 0:
        msg = "--chunk-size must be greater than zero"
        raise ValueError(msg)
    if args.delay < 0:
        msg = "--delay cannot be negative"
        raise ValueError(msg)
    if args.timeout <= 0:
        msg = "--timeout must be greater than zero"
        raise ValueError(msg)
    files = discover_python_files(args.paths)
    logger.info("Discovered {} Python file(s)", len(files))
    if not files:
        logger.warning("No Python files found")
        return 0
    manager = multiprocessing.Manager()
    next_request = manager.Value("d", 0.0)
    rate_lock = manager.Lock()
    changed = 0
    failed = 0
    try:
        with Pool(
            processes=MAX_WORKERS,
            initializer=worker_initializer,
            initargs=(args.backend, args.libre_url, args.timeout, args.delay, next_request, rate_lock),
        ) as pool:
            for path in files:
                try:
                    if process_file(path, pool, args.encoding, args.dry_run, args.chunk_size):
                        changed += 1
                except Exception:
                    failed += 1
                    logger.exception("Failed to process {}", path)
    finally:
        manager.shutdown()
    logger.info("Finished: {} file(s) changed, {} file(s) failed", changed, failed)
    if failed:
        logger.error("One or more files failed; no failure was silently ignored")
        return 1
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        logger.error("Interrupted by user")
        raise SystemExit(130)
    except Exception:
        logger.exception("Fatal error")
        raise SystemExit(1)
