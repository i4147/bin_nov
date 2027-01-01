#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI that rewrites comments, docstrings, and print-string literals in Python files (and optionally any text file) by translating non-English text to a target language via deep-translator, with five subcommands, language detectors, dry-run and backup support.

## Goal
Merge five legacy scripts into one tool: scan (pycld2 detection), detect (langdetect), ast (docstring/comment only), japanese (Japanese-only), batch (all-file line-based). Input is a file or directory tree of Python sources (or arbitrary files in batch mode); output is the same files rewritten in place with translated text, preserving all code structure, plus loguru console logging and a summary line. Excluded directories are never entered; symlinks are never followed.

## Interface
Module API:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based walk, skips symlinks and skip_dirs (default _RGLIB_SKIP_DIRS), empty on OSError, slashed patterns delegate to Path.rglob.
- contains_non_ascii(text) -> bool; contains_japanese(text) -> bool (hiragana, katakana, or CJK ideograph present); contains_non_latin(text) -> bool (any alphabetic non-ASCII character).
- is_ignored_text(text, config, *, conservative: bool) -> bool.
- should_translate_pycld2 / should_translate_langdetect / should_translate_japanese / should_translate_non_ascii, each (text: str, config: TranslationConfig) -> bool.
- iter_python_files(root, excluded_dirs) and iter_all_files(root, excluded_dirs) -> Iterator[Path]: yield the path itself when it is a file (python variant requires a .py suffix), else walk with rglob and drop paths containing any excluded dir component.
- line_offsets(source) -> list[int] (cumulative line-start offsets, first 0); absolute_offset(offsets, line, column) -> int (1-based line).
- literal_parts(token_text) -> tuple of prefix, quote, closing quote; raises ValueError on tokens that do not start with a recognized string prefix (letters r R u U b B f F, any case, any combination) plus quote (triple single, triple double, single, double).
- encode_literal(value, original_token) -> str: rebuild a string literal token from a new value keeping the original prefix and quote style; f-string prefixes raise ValueError (never rewritten); raw prefixes escape only backslashes; other prefixes additionally escape newline, carriage return, and tab as two-character escape sequences; escape occurrences of the closing quote with a leading backslash.
- ast_string_locations(tree) -> (print_locations, docstring_locations) as sets of (lineno, col_offset): arguments of calls to the bare name print that are string constants; and first-statement bare string constants of module, function, async function, and class bodies.
- replace_token_text(source, replacements) -> str: apply (start, end, replacement) spans after sorting by start descending.
- translate_python_tokens(source, translator, predicate, *, include_print_strings, include_docstrings, include_comments, batch=False) -> (str, int); translate_ast_mode(source, translator, predicate) -> (str, int) (docstrings plus comments, no print strings, never batched).
- translate_file(path, translator, transform, *, config) -> (Path, changed: bool, count: int).
- process_in_parallel(files, processor, *, workers: int) -> TranslationStats.
- run_python_mode(args, *, detector, include_print_strings, include_docstrings, include_comments, ast_mode=False, batch=False) -> int; translate_plain_text(source, translator, predicate, *, batch) -> (str, int); run_batch_mode(args) -> int.
- add_common_arguments(parser) -> None; build_parser() -> argparse.ArgumentParser; main(argv=None) -> int.
Data: TranslationConfig frozen dataclass (target_language "en", source_language "auto", delay 0.5, excluded_dirs frozenset DEFAULT_EXCLUDED_DIRS, markers frozenset DEFAULT_MARKERS, dry_run False, backup False, max_chars None). TranslationStats dataclass (changed_files 0, translated_items 0, failed_items 0). Translator(config) with translate(text) -> str and translate_many(texts) -> list[str]. Constants: DEFAULT_EXCLUDED_DIRS = lazy, .git, __pycache__, .mypy_cache, .ruff_cache, .pytest_cache, .venv; DEFAULT_MARKERS = TODO, FIXME, HACK, XXX, NOTE, BUG, PYLINT, NOQA, TYPE:IGNORE, PRAGMA, CODING:, ENCODING:, CHARSET:, DRYRUN, DRY-RUN, RESCURSIVE MODE ENABLED, .GITIGNORE; PYCLD2_CODES_TO_SKIP = en, un; JAPANESE_RE and NON_ASCII_RE compiled patterns; _RGLIB_SKIP_DIRS.
CLI: prog defaults to the module name; module docstring is the parser description with RawDescriptionHelpFormatter; required subcommand (dest command). Subcommands scan, detect, ast, japanese share these arguments via add_common_arguments: positional path nargs ? default "."; --target default en; --source default auto; --delay float 0.5; --workers int 8; --exclude append default from DEFAULT_EXCLUDED_DIRS; --marker append default from DEFAULT_MARKERS; --backup flag; --dry-run flag; --max-chars int default None. Mode wiring: scan uses the pycld2 detector and translates print strings, docstrings, and comments; detect uses langdetect with the same includes; ast uses the non-ASCII detector with docstrings and comments only, ast_mode on; japanese uses the Japanese detector with docstrings and comments only. Subcommand batch instead takes positional paths nargs * default ["."] plus --target en, --source auto, --delay 0.5, --workers 8, --exclude, --marker, --backup, --dry-run, and --max-chars int default 5000; it handles Python and non-Python files with batch translation. Exit code is the handler's int (0 on success); argparse errors exit 2.

## Behavior and Invariants
Ignored text: blank strings, anything starting with a hash character after stripping (covers shebangs), any text whose uppercase contains one of the configured markers, and text with no alphabetic characters are never translated. In conservative mode (pycld2 detector) additionally ignore pure-ASCII snippets of at most 2 words and fewer than 30 characters. Markers supplied on the command line are uppercased before storage.
Detectors: pycld2 detector imports pycld2 lazily, detects on the stripped text, and skips codes en and un; detection failure logs a warning and returns False. langdetect detector treats any non-Latin text as translatable and otherwise translates when langdetect detect of the stripped text differs from the target; detection errors fall back to the non-Latin test. The Japanese and non-ASCII detectors are pure regex/character checks.
Translator: translate builds a GoogleTranslator (deep_translator) per call with the configured source and target; whitespace-only input and inputs longer than max_chars (when set) return unchanged; success sleeps delay seconds (only when positive); a falsy result returns the original; any exception logs a warning and returns the original. translate_many joins texts with a separator line of three equals signs, three pipes, three equals signs between newlines, sends one request, splits the reply on the same separator, and strips each part; a falsy reply or an exception, or a part-count mismatch (logged warning), falls back to individual translate calls.
Token rewriting: tokenize and ast.parse the source; parse failures (TokenError, IndentationError, SyntaxError) log a warning and return the source untouched. Candidate comments are token strings with all leading hash characters stripped, kept when the predicate accepts them. Candidate strings are print-call arguments or docstrings by location set membership, evaluated with ast.literal_eval (evaluation failures skipped), kept when the value is a str the predicate accepts. All candidates go through translate_many when batch else per-item translate. Comments become a hash, one space, translated text; strings are re-encoded with encode_literal (ValueError skips that item with a warning). Items whose translation equals the original are not counted. After splicing replacements, re-parse the result; a SyntaxError discards every change (log error, return original source and zero count).
Plain text rewriting (batch non-Python): split into lines keeping endings, test each line without its trailing carriage return or newline, replace the content part and preserve the original line ending; batch translation.
File handling: read as UTF-8 ignoring errors (OSError logs and counts as unchanged); transform exceptions log and leave the file untouched; zero changes means no write. Dry run logs "[dry-run] Would update PATH" and still reports the file and count as changed. With --backup copy the file to its own name plus a .bak suffix before writing (copy failure aborts that file with an error log). Successful writes log "[updated] PATH". Parallelism: ThreadPoolExecutor with max(1, workers) threads, results consumed as completed; worker exceptions increment failed_items and log "Worker failed: ...". Python-mode runs print "Found N Python files. Processing with W workers..." then "Done. Modified X files; translated Y items." and return 0 (also when no files: "No Python files found."). Batch mode prints "Processing N files with W workers..." (or "No files to process." with return 0), expands directories through iter_all_files, warns on missing paths, and routes .py files to token mode with the non-ASCII predicate, print strings, docstrings, and comments all included, batch on; every other file goes through plain-text mode, batch on. When invoked as a script, first reconfigure logging: remove sinks, add a stderr sink at INFO with message-only format, then run main and exit with its status.

## Constraints
Pinned third parties: deep_translator (GoogleTranslator used as above), langdetect (detect), loguru (logger), pycld2 (detect returning a details table whose first entry carries the language code); all imported lazily where noted. Stdlib: argparse, ast, dataclasses, fnmatch, io, os, pathlib, re, shutil, sys, time, tokenize, typing, concurrent.futures (local import). . Must include from __future__ import annotations as the first import. Keep the token-splice design (offsets, reverse-ordered replacement, final re-parse validation) and thread-based parallelism; never rewrite f-string literals; never follow symlinks; excluded directories are matched against every path component.

## Known Issues
- The DEFAULT_MARKERS set contains the historical misspelling RESCURSIVE MODE ENABLED; keep it verbatim for compatibility.
- Comments are stripped of all leading hash characters before predicate evaluation, so a comment whose translation is produced loses its original indentation style of extra hashes; the specified behavior (hash, one space, text) is intended.
- The zip over candidates and translations tolerates length mismatch silently (strict=False semantics); a short translation list simply yields fewer rewrites rather than an error.
"""

from __future__ import annotations
import argparse
import ast
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
import io
import os
from pathlib import Path
import re
import shutil
import sys
import time
import tokenize
from typing import Iterable, Iterator, Sequence

from langdetect import detect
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


DEFAULT_EXCLUDED_DIRS = frozenset({
    "lazy",
    ".git",
    "__pycache__",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
    ".venv",
})

DEFAULT_MARKERS = frozenset({
    "TODO",
    "FIXME",
    "HACK",
    "XXX",
    "NOTE",
    "BUG",
    "PYLINT",
    "NOQA",
    "TYPE:IGNORE",
    "PRAGMA",
    "CODING:",
    "ENCODING:",
    "CHARSET:",
    "DRYRUN",
    "DRY-RUN",
    "RESCURSIVE MODE ENABLED",
    ".GITIGNORE",
})

JAPANESE_RE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
NON_ASCII_RE = re.compile(r"[^\x00-\x7f]")
PYCLD2_CODES_TO_SKIP = {"en", "un"}


@dataclass(frozen=True)
class TranslationConfig:
    target_language: str = "en"
    source_language: str = "auto"
    delay: float = 0.5
    excluded_dirs: frozenset[str] = DEFAULT_EXCLUDED_DIRS
    markers: frozenset[str] = DEFAULT_MARKERS
    dry_run: bool = False
    backup: bool = False
    max_chars: int | None = None


@dataclass
class TranslationStats:
    changed_files: int = 0
    translated_items: int = 0
    failed_items: int = 0


class Translator:
    def __init__(self, config: TranslationConfig) -> None:
        self.config = config

    def translate(self, text: str) -> str:
        from deep_translator import GoogleTranslator

        if not text.strip():
            return text

        if self.config.max_chars is not None and len(text) > self.config.max_chars:
            return text

        try:
            result = GoogleTranslator(source=self.config.source_language, target=self.config.target_language).translate(
                text
            )

            if self.config.delay > 0:
                time.sleep(self.config.delay)

            return result or text
        except Exception as exc:
            logger.warning("Translation failed for {}: {}", text[:80], exc)
            return text

    def translate_many(self, texts: Sequence[str]) -> list[str]:
        from deep_translator import GoogleTranslator

        if not texts:
            return []

        separator = "\n===|||===\n"
        combined = separator.join(texts)

        try:
            result = GoogleTranslator(source=self.config.source_language, target=self.config.target_language).translate(
                combined
            )

            if not result:
                return list(texts)

            translated = [part.strip() for part in result.split(separator)]
            if len(translated) == len(texts):
                return translated

            logger.warning(
                "Batch translation count mismatch: got {}, expected {}; falling back to individual translation",
                len(translated),
                len(texts),
            )
        except Exception as exc:
            logger.warning("Batch translation failed: {}", exc)

        return [self.translate(text) for text in texts]


def contains_non_ascii(text: str) -> bool:
    return bool(NON_ASCII_RE.search(text))


def contains_japanese(text: str) -> bool:
    return bool(JAPANESE_RE.search(text))


def contains_non_latin(text: str) -> bool:
    return any(character.isalpha() and not character.isascii() for character in text)


def is_ignored_text(text: str, config: TranslationConfig, *, conservative: bool) -> bool:
    stripped = text.strip()

    if not stripped:
        return True

    if stripped.startswith("#!") or stripped.startswith("#"):
        return True

    upper = stripped.upper()
    if any(marker in upper for marker in config.markers):
        return True

    if not any(character.isalpha() for character in stripped):
        return True

    if conservative:
        if stripped.isascii() and (len(stripped.split()) <= 2 and len(stripped) < 30):
            return True

    return False


def should_translate_pycld2(text: str, config: TranslationConfig) -> bool:
    import pycld2

    if is_ignored_text(text, config, conservative=True):
        return False

    try:
        _, _, details = pycld2.detect(text.strip())
        language_code = details[0][1]
        return language_code not in PYCLD2_CODES_TO_SKIP
    except Exception as exc:
        logger.warning("pycld2 detection failed: {}", exc)
        return False


def should_translate_langdetect(text: str, config: TranslationConfig) -> bool:
    if is_ignored_text(text, config, conservative=False):
        return False

    if contains_non_latin(text):
        return True

    try:
        return detect(text.strip()) != config.target_language
    except Exception:
        return contains_non_latin(text)


def should_translate_japanese(text: str, config: TranslationConfig) -> bool:
    if is_ignored_text(text, config, conservative=False):
        return False

    return contains_japanese(text)


def should_translate_non_ascii(text: str, config: TranslationConfig) -> bool:
    if is_ignored_text(text, config, conservative=False):
        return False

    return contains_non_ascii(text)


def iter_python_files(root: Path, excluded_dirs: frozenset[str]) -> Iterator[Path]:
    if root.is_file():
        if root.suffix == ".py":
            yield root
        return

    for path in rglob(root, "*.py"):
        if not any(part in excluded_dirs for part in path.parts):
            yield path


def iter_all_files(root: Path, excluded_dirs: frozenset[str]) -> Iterator[Path]:
    if root.is_file():
        yield root
        return

    for path in rglob(root, "*"):
        if path.is_file() and not any(part in excluded_dirs for part in path.parts):
            yield path


def line_offsets(source: str) -> list[int]:
    offsets = [0]
    for line in source.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    return offsets


def absolute_offset(offsets: Sequence[int], line: int, column: int) -> int:
    return offsets[line - 1] + column


def literal_parts(token_text: str) -> tuple[str, str, str]:
    match = re.match(r"(?P<prefix>[rRuUbBfF]*)(?P<quote>'''|\"\"\"|'|\")", token_text)
    if not match:
        raise ValueError(f"Unsupported string token: {token_text!r}")

    prefix = match.group("prefix")
    quote = match.group("quote")
    return prefix, quote, quote


def encode_literal(value: str, original_token: str) -> str:
    prefix, quote, closing_quote = literal_parts(original_token)

    if "f" in prefix.lower():
        raise ValueError("Formatted string literals are not rewritten")

    if "r" in prefix.lower():
        escaped = value.replace("\\", "\\\\")
    else:
        escaped = value.replace("\\", "\\\\")
        escaped = escaped.replace("\n", "\\n").replace("\r", "\\r")
        escaped = escaped.replace("\t", "\\t")

    escaped = escaped.replace(closing_quote, "\\" + closing_quote)
    return f"{prefix}{quote}{escaped}{quote}"


def ast_string_locations(tree: ast.AST) -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
    print_locations: set[tuple[int, int]] = set()
    docstring_locations: set[tuple[int, int]] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id == "print":
                for argument in node.args:
                    if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                        print_locations.add((argument.lineno, argument.col_offset))

        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = getattr(node, "body", [])
            if not body:
                continue

            first = body[0]
            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            ):
                docstring_locations.add((first.value.lineno, first.value.col_offset))

    return print_locations, docstring_locations


def replace_token_text(source: str, replacements: Sequence[tuple[int, int, str]]) -> str:
    result = source

    for start, end, replacement in sorted(replacements, key=lambda item: item[0], reverse=True):
        result = result[:start] + replacement + result[end:]

    return result


def translate_python_tokens(
    source: str,
    translator: Translator,
    predicate,
    *,
    include_print_strings: bool,
    include_docstrings: bool,
    include_comments: bool,
    batch: bool = False,
) -> tuple[str, int]:
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
        tree = ast.parse(source)
    except (tokenize.TokenError, IndentationError, SyntaxError) as exc:
        logger.warning("Skipping Python source with parse error: {}", exc)
        return source, 0

    offsets = line_offsets(source)
    print_locations, docstring_locations = ast_string_locations(tree)
    candidates: list[tuple[int, int, str, str]] = []

    for token in tokens:
        start = absolute_offset(offsets, *token.start)
        end = absolute_offset(offsets, *token.end)

        if token.type == tokenize.COMMENT and include_comments:
            text = token.string.lstrip("#").strip()
            if predicate(text):
                candidates.append((start, end, text, "comment"))

        elif token.type == tokenize.STRING:
            location = (token.start[0], token.start[1])
            is_print = location in print_locations
            is_docstring = location in docstring_locations

            if (is_print and include_print_strings) or (is_docstring and include_docstrings):
                try:
                    value = ast.literal_eval(token.string)
                except (SyntaxError, ValueError):
                    continue

                if isinstance(value, str) and predicate(value):
                    kind = "docstring" if is_docstring else "print-string"
                    candidates.append((start, end, value, kind))

    if not candidates:
        return source, 0

    texts = [candidate[2] for candidate in candidates]
    translated = translator.translate_many(texts) if batch else [translator.translate(text) for text in texts]

    replacements: list[tuple[int, int, str]] = []
    changed = 0

    for candidate, translated_text in zip(candidates, translated, strict=False):
        start, end, original_text, kind = candidate

        if translated_text == original_text:
            continue

        try:
            if kind == "comment":
                replacement = "# " + translated_text
            else:
                original_token = source[start:end]
                replacement = encode_literal(translated_text, original_token)
        except ValueError as exc:
            logger.warning("Skipping literal at offset {}: {}", start, exc)
            continue

        logger.info("  [{}] {} -> {}", kind, original_text, translated_text)
        replacements.append((start, end, replacement))
        changed += 1

    updated = replace_token_text(source, replacements)

    try:
        ast.parse(updated)
    except SyntaxError as exc:
        logger.error("Generated invalid Python; discarding changes: {}", exc)
        return source, 0

    return updated, changed


def translate_ast_mode(source: str, translator: Translator, predicate) -> tuple[str, int]:
    return translate_python_tokens(
        source,
        translator,
        predicate,
        include_print_strings=False,
        include_docstrings=True,
        include_comments=True,
        batch=False,
    )


def translate_file(
    path: Path, translator: Translator, transform, *, config: TranslationConfig
) -> tuple[Path, bool, int]:
    try:
        original = path.read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        logger.error("Could not read {}: {}", path, exc)
        return path, False, 0

    try:
        updated, count = transform(original)
    except Exception as exc:
        logger.error("Failed to process {}: {}", path, exc)
        return path, False, 0

    if count == 0 or updated == original:
        return path, False, 0

    if config.dry_run:
        logger.info("[dry-run] Would update {}", path)
        return path, True, count

    if config.backup:
        backup_path = path.with_suffix(path.suffix + ".bak")
        try:
            shutil.copyfile(path, backup_path)
        except OSError as exc:
            logger.error("Could not create backup {}: {}", backup_path, exc)
            return path, False, 0

    try:
        path.write_text(updated, encoding="utf-8")
    except OSError as exc:
        logger.error("Could not write {}: {}", path, exc)
        return path, False, 0

    logger.info("[updated] {}", path)
    return path, True, count


def process_in_parallel(files: Sequence[Path], processor, *, workers: int) -> TranslationStats:
    from concurrent.futures import ThreadPoolExecutor, as_completed

    stats = TranslationStats()

    if not files:
        return stats

    worker_count = max(1, workers)

    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        futures = [executor.submit(processor, path) for path in files]

        for future in as_completed(futures):
            try:
                _, changed, count = future.result()
                if changed:
                    stats.changed_files += 1
                stats.translated_items += count
            except Exception as exc:
                stats.failed_items += 1
                logger.error("Worker failed: {}", exc)

    return stats


def run_python_mode(
    args: argparse.Namespace,
    *,
    detector,
    include_print_strings: bool,
    include_docstrings: bool,
    include_comments: bool,
    ast_mode: bool = False,
    batch: bool = False,
) -> int:
    excluded = frozenset(args.exclude)
    config = TranslationConfig(
        target_language=args.target,
        source_language=args.source,
        delay=args.delay,
        excluded_dirs=excluded,
        markers=frozenset(marker.upper() for marker in args.marker),
        dry_run=args.dry_run,
        backup=args.backup,
        max_chars=args.max_chars,
    )
    translator = Translator(config)

    root = Path(args.path).resolve()
    files = list(iter_python_files(root, excluded))

    if not files:
        print("No Python files found.")
        return 0

    def process(path: Path):
        def transform(source: str) -> tuple[str, int]:
            if ast_mode:
                return translate_ast_mode(source, translator, detector)

            return translate_python_tokens(
                source,
                translator,
                detector,
                include_print_strings=include_print_strings,
                include_docstrings=include_docstrings,
                include_comments=include_comments,
                batch=batch,
            )

        _, changed, count = translate_file(path, translator, transform, config=config)
        return path, changed, count

    print(f"Found {len(files)} Python files. Processing with {args.workers} workers...")
    stats = process_in_parallel(files, process, workers=args.workers)
    print(f"Done. Modified {stats.changed_files} files; translated {stats.translated_items} items.")
    return 0


def translate_plain_text(source: str, translator: Translator, predicate, *, batch: bool) -> tuple[str, int]:
    lines = source.splitlines(keepends=True)
    candidates: list[tuple[int, str, str]] = []

    for index, line in enumerate(lines):
        content = line.rstrip("\r\n")
        if predicate(content):
            candidates.append((index, content, line[len(content) :]))

    if not candidates:
        return source, 0

    texts = [item[1] for item in candidates]
    translated = translator.translate_many(texts) if batch else [translator.translate(text) for text in texts]

    changed = 0
    for (index, original, newline), replacement in zip(candidates, translated, strict=False):
        if replacement != original:
            lines[index] = replacement + newline
            changed += 1

    return "".join(lines), changed


def run_batch_mode(args: argparse.Namespace) -> int:
    excluded = frozenset(args.exclude)
    config = TranslationConfig(
        target_language=args.target,
        source_language=args.source,
        delay=args.delay,
        excluded_dirs=excluded,
        markers=frozenset(marker.upper() for marker in args.marker),
        dry_run=args.dry_run,
        backup=args.backup,
        max_chars=args.max_chars,
    )
    translator = Translator(config)

    paths: list[Path] = []
    for argument in args.paths:
        path = Path(argument).resolve()
        if path.is_dir():
            paths.extend(iter_all_files(path, excluded))
        elif path.is_file():
            paths.append(path)
        else:
            logger.warning("Path does not exist: {}", path)

    if not paths:
        print("No files to process.")
        return 0

    def process(path: Path):
        if path.suffix == ".py":
            predicate = lambda text: should_translate_non_ascii(text, config)
            transform = lambda source: translate_python_tokens(
                source,
                translator,
                predicate,
                include_print_strings=True,
                include_docstrings=True,
                include_comments=True,
                batch=True,
            )
        else:
            predicate = lambda text: should_translate_non_ascii(text, config)
            transform = lambda source: translate_plain_text(source, translator, predicate, batch=True)

        _, changed, count = translate_file(path, translator, transform, config=config)
        return path, changed, count

    print(f"Processing {len(paths)} files with {args.workers} workers...")
    stats = process_in_parallel(paths, process, workers=args.workers)
    print(f"Done. Modified {stats.changed_files} files; translated {stats.translated_items} items.")
    return 0


def add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "path", nargs="?", default=".", help="File or directory to process; default: current directory."
    )
    parser.add_argument("--target", default="en", help="Target language code; default: en.")
    parser.add_argument("--source", default="auto", help="Source language code; default: auto.")
    parser.add_argument("--delay", type=float, default=0.5, help="Delay between individual translations; default: 0.5.")
    parser.add_argument("--workers", type=int, default=8, help="Number of worker threads; default: 8.")
    parser.add_argument(
        "--exclude",
        action="append",
        default=list(DEFAULT_EXCLUDED_DIRS),
        help="Directory name to exclude; may be repeated.",
    )
    parser.add_argument(
        "--marker",
        action="append",
        default=list(DEFAULT_MARKERS),
        help="Text marker that prevents translation; may be repeated.",
    )
    parser.add_argument("--backup", action="store_true", help="Write a .bak file before modifying each file.")
    parser.add_argument("--dry-run", action="store_true", help="Report changes without writing files.")
    parser.add_argument(
        "--max-chars", type=int, default=None, help="Do not translate individual strings longer than this."
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan = subparsers.add_parser("scan", help="pytrans.py-compatible pycld2 mode.")
    add_common_arguments(scan)
    scan.set_defaults(
        handler=lambda args: run_python_mode(
            args,
            detector=should_translate_pycld2,
            include_print_strings=True,
            include_docstrings=True,
            include_comments=True,
        )
    )

    detect = subparsers.add_parser("detect", help="pytranslator.py-compatible langdetect mode.")
    add_common_arguments(detect)
    detect.set_defaults(
        handler=lambda args: run_python_mode(
            args,
            detector=should_translate_langdetect,
            include_print_strings=True,
            include_docstrings=True,
            include_comments=True,
        )
    )

    ast_mode = subparsers.add_parser("ast", help="trans_py.py-compatible AST/docstring mode.")
    add_common_arguments(ast_mode)
    ast_mode.set_defaults(
        handler=lambda args: run_python_mode(
            args,
            detector=should_translate_non_ascii,
            include_print_strings=False,
            include_docstrings=True,
            include_comments=True,
            ast_mode=True,
        )
    )

    japanese = subparsers.add_parser("japanese", help="transjap.py-compatible Japanese-only mode.")
    add_common_arguments(japanese)
    japanese.set_defaults(
        handler=lambda args: run_python_mode(
            args,
            detector=should_translate_japanese,
            include_print_strings=False,
            include_docstrings=True,
            include_comments=True,
        )
    )

    batch = subparsers.add_parser("batch", help="ultralinetrans.py-compatible all-file batch mode.")
    batch.add_argument("paths", nargs="*", default=["."], help="Files or directories; default: current directory.")
    batch.add_argument("--target", default="en")
    batch.add_argument("--source", default="auto")
    batch.add_argument("--delay", type=float, default=0.5)
    batch.add_argument("--workers", type=int, default=8)
    batch.add_argument("--exclude", action="append", default=list(DEFAULT_EXCLUDED_DIRS))
    batch.add_argument("--marker", action="append", default=list(DEFAULT_MARKERS))
    batch.add_argument("--backup", action="store_true")
    batch.add_argument("--dry-run", action="store_true")
    batch.add_argument("--max-chars", type=int, default=5000)
    batch.set_defaults(handler=run_batch_mode)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    logger.remove()
    logger.add(sys.stderr, level="INFO", format="{message}")
    raise SystemExit(main())
