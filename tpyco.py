#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI that finds probable non-English comments and string literals in Python source files, translates them to English through a selectable HTTP backend under a global rate limit with retries, and rewrites the files atomically after re-validating that they still compile.

## Goal

The tool translates Python codebases: it recursively discovers .py files (default: recurse from the current directory), tokenizes each file, extracts comment text and ordinary string literal payloads that look non-English, translates chunks of up to about 2500 characters through Google Translate or a LibreTranslate server using eight worker processes, splices translations back at exact source offsets, verifies the result still parses, and replaces the file in place. A dry-run mode validates and reports without writing. Designed for Termux/Android with network access.

## Interface

Constants: WORKER_COUNT = 8, DEFAULT_CHUNK_SIZE = 2500, DEFAULT_DELAY = 1.5, DEFAULT_TIMEOUT = 60.0, MAX_RETRIES = 5. _NON_LATIN_RE matches any character outside ASCII or in the Cyrillic, Arabic, Devanagari, Hiragana/Katakana, CJK or Hangul blocks. _NON_ENGLISH_WORDS is a set of space-wrapped lowercase stopword markers (Spanish, German, French, Portuguese and Arabic articles and prepositions).

Frozen dataclasses: TextEdit(start: int, end: int, replacement: str) and TranslationJob(text: str, start: int, end: int) carrying absolute source offsets.

Functions:
- rglob(root, pattern="*", skip_dirs=None): the standard scandir-based recursive walk that skips symlinks and the shared heavy-directory skip table.
- parse_arguments() -> argparse.Namespace (default prog name).
- discover_python_files(inputs: list[Path]) -> list[Path]: roots default to [cwd]; a missing path raises FileNotFoundError; a path that is neither regular file nor directory raises OSError; plain files must have a .py suffix; directories are scanned with rglob pattern "*.py" keeping regular files; returns a sorted list of unique resolved paths.
- contains_probable_non_english(text: str) -> bool: false for blank text; true when _NON_LATIN_RE matches, or when the casefolded text wrapped in spaces contains any stopword marker.
- split_text(text: str, limit: int) -> list[tuple[int, int, str]]: raises ValueError when limit <= 0; cuts text into chunks of at most limit characters, preferring the last space or newline before each cut; each item is (start, end, piece).
- position_to_offset(line_offsets: list[int], row: int, column: int) -> int: converts a 1-based tokenize row plus column into an absolute offset using the line-start offset table.
- token_payload_bounds(token_text: str, token_start: int) -> tuple[int, int] | None: parses an optional r/u/b/f prefix (case-insensitive) and the quote style (triple or single); returns the absolute payload span, or None when the payload is empty or unparseable.
- extract_jobs(source: str, chunk_size: int) -> list[TranslationJob]: tokenizes the source; COMMENT tokens contribute the text after the hash marker; STRING tokens skip f-strings (loguru warning, because embedded expressions cannot be translated safely) and bytes literals (warning); each qualifying chunk becomes a job with absolute offsets.
- acquire_rate_slot() -> None: under the shared lock, if now is at or past the next allowed monotonic timestamp, advance it by the delay and return; otherwise sleep min(wait, 0.25) seconds outside the lock and retry.
- http_json_request(request: Request, timeout: float) -> object: urlopen plus json.loads of the UTF-8 body.
- translate_google(text: str, timeout: float) -> str: GET translate.googleapis.com/translate_a/single with client=gtx, sl=auto, tl=en, dt=t and the urlencoded query, User-Agent python-translation-script/1.0; joins the first element of each segment of payload[0]; ValueError on unexpected shape or empty translation.
- translate_libretranslate(text: str, url: str, timeout: float) -> str: POST a JSON body with q, source auto, target en, format text; returns translatedText; ValueError on unexpected shape or empty translation.
- translate_with_retry(text: str) -> str: up to MAX_RETRIES attempts, each gated by acquire_rate_slot, dispatching on the worker backend; retries HTTPError, URLError, TimeoutError, OSError and ValueError with wait min(60, 2^attempt * max(delay, 1)) seconds; raises RuntimeError after the final attempt.
- worker_initializer(backend: str, libre_url: str, timeout: float, delay: float, next_request: Value, rate_lock: Lock) -> None: binds the six worker globals (backend, LibreTranslate URL, timeout, delay, shared next-request Value, shared rate Lock) in each pool process.
- translate_job(job: TranslationJob) -> tuple[TranslationJob, str].
- apply_translations(source: str, results: list[tuple[TranslationJob, str]]) -> str: builds TextEdits, sorts by start descending, rejects overlapping or invalid ranges with ValueError, splices replacements from the end backward.
- validate_python(source: str, path: Path) -> None: ast.parse plus compile; SyntaxError re-raised with the path named.
- atomic_write(path: Path, content: str, encoding: str) -> None: preserves the original mode; writes a NamedTemporaryFile in the target directory (prefix dot plus the file name, suffix .tmp, delete disabled, opened with newline="" so no newline translation occurs), flushes, chmods to the original mode, then Path.replace; the temp file is removed on failure.
- process_file(path: Path, pool: Pool, encoding: str, dry_run: bool, chunk_size: int) -> bool: read, extract, return False when no jobs; submit one translate_job per job with apply_async and collect the results; apply and validate; return False when unchanged; dry-run logs the validated plan and returns True without writing; otherwise atomic_write and return True.
- main() -> int.

CLI: paths (nargs="*", type=Path, default recurse from cwd); -b/--backend choices google, libretranslate, default google; --libre-url default http://127.0.0.1:5000/translate; --chunk-size int default 2500; --delay float default 1.5; --timeout float default 60; --encoding default utf-8; --dry-run store_true. Exit codes: 0 on success; 1 when any file failed or a fatal error occurred (logged with traceback); 130 on Ctrl-C (logged).

## Behavior and Invariants

- Argument validation before any work: chunk-size > 0, delay >= 0, timeout > 0, each a ValueError otherwise.
- Concurrency model: a multiprocessing Pool of 8 processes using the initializer; a multiprocessing Manager supplies a shared Value (monotonic next-request timestamp, initialized 0.0) and a shared Lock so all workers serialize request starts globally --delay seconds apart; the manager is shut down in a finally.
- Files are processed sequentially, but each file's chunk translations run concurrently in the shared pool; per-file exceptions are caught, logged with traceback, and counted, so one bad file never aborts the run. Final log line reports changed and failed counts.
- Translations replace only the payload text between offsets; quote characters, string prefixes and the comment hash marker are preserved verbatim.
- A file is rewritten only when the translated source validates and differs from the original; empty discovery logs a warning and exits 0.
- The top level catches KeyboardInterrupt (logged, exit 130) and any other exception (logged with traceback, exit 1).

## Constraints


- Stdlib: argparse, ast, dataclasses, fnmatch, json, multiprocessing (Lock, Pool, Value and Manager), os, pathlib, re, sys, tempfile.NamedTemporaryFile, time, tokenize, typing.Final, urllib.error, urllib.parse, urllib.request.
- Third-party exactly: loguru (logger with info, warning, success and exception calls).
- Keep the tokenizer-driven extraction (never whole-file regex rewriting), the offset-based chunking, the manager-backed global rate limiter, and the temp-file-plus-rename durability model.
"""

from __future__ import annotations
import argparse
import ast
from dataclasses import dataclass
from fnmatch import fnmatchcase
import json
from multiprocessing import Lock, Pool, Value
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
import time
import tokenize
from typing import Final
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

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


WORKER_COUNT: Final[int] = 8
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
    " que ",
    " les ",
    " los ",
    " las ",
    " de ",
    " en ",
    " un ",
    " uma ",
    " uma ",
    " não ",
    " não",
    " são ",
    " que ",
    " para ",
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
_WORKER_NEXT_REQUEST: Value
_WORKER_RATE_LOCK: Lock


@dataclass(frozen=True)
class TextEdit:
    start: int
    end: int
    replacement: str


@dataclass(frozen=True)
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
    parser.add_argument("--libre-url", default="http://127.0.0.1:5000/translate", help="LibreTranslate endpoint.")
    parser.add_argument(
        "--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE, help="Maximum extracted text chunk size. Default: 2500."
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=DEFAULT_DELAY,
        help="Minimum delay between translation requests globally. Default: 1.5 seconds.",
    )
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="HTTP timeout in seconds. Default: 60.")
    parser.add_argument("--encoding", default="utf-8", help="Input/output encoding. Default: utf-8.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and report changes without writing files.")
    return parser.parse_args()


def discover_python_files(inputs: list[Path]) -> list[Path]:
    roots = inputs or [Path.cwd()]
    discovered: set[Path] = set()

    for root in roots:
        path = root.expanduser()
        if not path.exists():
            raise FileNotFoundError(f"Input path does not exist: {path}")

        if path.is_file():
            if path.suffix == ".py":
                discovered.add(path.resolve())
        elif path.is_dir():
            discovered.update(candidate.resolve() for candidate in rglob(path, "*.py") if candidate.is_file())
        else:
            raise OSError(f"Input path is neither a regular file nor directory: {path}")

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
        raise ValueError("chunk size must be greater than zero")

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
        raise ValueError("Google returned an unexpected response")

    translated = "".join(item[0] for item in payload[0] if isinstance(item, list) and item and isinstance(item[0], str))
    if not translated:
        raise ValueError("Google returned empty translation")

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
        raise ValueError("LibreTranslate returned an unexpected response")

    translated = payload["translatedText"]
    if not translated:
        raise ValueError("LibreTranslate returned empty translation")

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

    raise RuntimeError(f"Translation failed after {MAX_RETRIES} attempts: {last_error}")


def worker_initializer(
    backend: str, libre_url: str, timeout: float, delay: float, next_request: Value, rate_lock: Lock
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
            raise ValueError("Overlapping or invalid translation edit detected")
        output = output[: edit.start] + edit.replacement + output[edit.end :]
        previous_start = edit.start

    return output


def validate_python(source: str, path: Path) -> None:
    try:
        ast.parse(source, filename=str(path))
        compile(source, str(path), "exec")
    except SyntaxError as error:
        raise SyntaxError(f"Translated source is invalid for {path}: {error}") from error


def atomic_write(path: Path, content: str, encoding: str) -> None:
    original_mode = path.stat().st_mode

    with NamedTemporaryFile(
        mode="w", encoding=encoding, newline="", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
        temporary.write(content)
        temporary.flush()

    try:
        temporary_path.chmod(original_mode)
        temporary_path.replace(path)
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise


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
        raise ValueError("--chunk-size must be greater than zero")
    if args.delay < 0:
        raise ValueError("--delay cannot be negative")
    if args.timeout <= 0:
        raise ValueError("--timeout must be greater than zero")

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
            processes=WORKER_COUNT,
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
