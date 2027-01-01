#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement fatrans.py (argparse prog name translator.py), a unified deep_translator-based translation toolkit for Termux exposing four subcommands that reproduce four legacy Farsi translation pipelines.

## Goal
Four pipelines behind one CLI, all built on deep_translator.GoogleTranslator: to-fa translates a file to Farsi (auto-detected source by default), lines-to-en translates the Farsi lines of one file into English with a process pool, inplace-to-en recursively rewrites Farsi content inside files in place, and batch-json translates every matching file in a directory into per-file JSON translation maps. Runtime dependencies: deep-translator, tqdm, loguru.

## Interface
Parser: prog translator.py, RawDescriptionHelpFormatter, subparsers dest "command", required, each subcommand wiring func via set_defaults; main(argv: Optional[Sequence[str]] = None) -> int dispatches args.func(args).
- to-fa: positional input; positional source nargs="?" default "auto"; --target default "fa"; --output-suffix default "fa"; --chunk-size int default 5000; --retries int default 3; --overwrite store_true.
- lines-to-en: positional input; --output-suffix default "en"; --workers int default 4; --encoding default "utf-8".
- inplace-to-en: positional path nargs="?" default "."; --workers int default 8; --chunk-size int default 4900; --sleep float default 1.5; --final-sleep float default 2.0; --suffixes nargs="+" default list(DEFAULT_SUFFIXES); --exclude nargs="+" default list(DEFAULT_EXCLUDES).
- batch-json: positional directory nargs="?" default "."; --workers int default 8; --glob default "*.txt"; --out-dir default "./translations".

Module contract: rglob(root, pattern="*", skip_dirs=None) plus _RGLIB_SKIP_DIRS (same skip set as other corpus tools); FARSI_RE, a single-character regex covering the Arabic block U+0600 through U+06FF plus supplements U+0750 through U+077F and U+08A0 through U+08FF; TOFA_MARKERS = (newline, CRLF, ".  ", "!  ", "?  ", "; ", ", ", " ") in priority order; INPLACE_BREAK_RE matching runs of whitespace and the punctuation dot, exclamation, question mark, semicolon; DEFAULT_SUFFIXES = (".txt", ".md", ".py", ".json", ".csv"); DEFAULT_EXCLUDES = ("lazy", ".git", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache").

Functions: read_text_any_encoding(path: Path) -> str; contains_farsi(text: str) -> bool; derive_output_path(src: Path, suffix: str) -> Path; translate_with_retry(text: str, source: str = "auto", target: str = "fa", retries: int = 3, base_delay: float = 1.0) -> str; chunk_by_markers(text: str, max_chars: int, markers: Sequence[str] = TOFA_MARKERS) -> list[str]; chunk_by_regex(text: str, max_chars: int, pattern: re.Pattern[str] = INPLACE_BREAK_RE) -> list[str]; collect_files(root: Path, suffixes: Iterable[str], exclude: Iterable[str]) -> list[Path]; _worker_line_to_en(line: str) -> Optional[tuple[str, str]]; _worker_chunk_to_en(payload: tuple[str, float]) -> str; _worker_file_to_dict(path: Path) -> tuple[Path, dict[str, str]]; cmd_to_fa, cmd_lines_to_en, cmd_inplace_to_en, cmd_batch_json (each (args: argparse.Namespace) -> int); _translate_file_to_target(content: str, source: str, target: str, chunk_size: int, retries: int) -> str; _inplace_translate_one(path: Path, workers: int, chunk_size: int, sleep: float, final_sleep: float) -> None; _save_translations(src: Path, mapping: dict[str, str], out_dir: str) -> Path; build_parser() -> argparse.ArgumentParser.

## Behavior & Invariants
- read_text_any_encoding tries utf-8, latin-1, cp1252, iso-8859-1 in order, moving on at OSError or UnicodeDecodeError, then raises OSError "Could not read file {path} with any encoding".
- derive_output_path returns parent/{stem}_{suffix}{original suffix}.
- translate_with_retry builds GoogleTranslator(source, target) fresh per attempt; a None result raises RuntimeError "Translator returned None"; each failure prints a [WARN] line to stderr and sleeps base_delay + attempt seconds (attempt is zero-based); after retries attempts it raises RuntimeError "Translation failed after {retries} attempts: {last_error}".
- chunk_by_markers: text within max_chars is one chunk; otherwise each window cuts after the first marker (TOFA_MARKERS priority) whose last occurrence in the window is at index above zero, falling back to the last space, then a hard cut; position advances by the cut length.
- chunk_by_regex: cut at the end of the last regex match inside the window when it advances past the current position, else the hard cut.
- collect_files walks with rglob "*", drops any path having a part that starts with a dot or sits in the exclude set, requires a lowercased suffix in the suffix set, and returns a sorted list.
- Workers are top-level, pickle-safe functions importing their dependencies lazily. _worker_line_to_en strips, skips empty or non-Farsi lines, translates fa to en, returns (original, result) or None (loguru.debug on error). _worker_chunk_to_en returns non-Farsi chunks unchanged, translates fa to en, prints a 30-character preview, sleeps the payload seconds, and returns the original chunk on any failure (loguru.error). _worker_file_to_dict reads utf-8, returns (path, empty dict) for empty or unreadable files, translates the whole text fa to en (None becomes empty), pairs stripped non-empty source and result lines when the counts match, and otherwise falls back to per-line translation mapping failures to "TRANSLATION_ERROR: {exc}".
- to-fa: missing input logs and returns 1; an existing output without --overwrite prints [INFO] skip lines and returns 0; reads via read_text_any_encoding; content at or under chunk_size goes in one request, otherwise chunk_by_markers with a tqdm progress bar (desc "Translating", unit chunk); a failed chunk appends the original chunk text; output written utf-8 with [INFO]/[SUCCESS] summary lines; errors return 1.
- lines-to-en: reads with --encoding; ProcessPoolExecutor(workers) over every line; prints "orig -> trans" per success; writes "orig = trans" lines utf-8 to the derived output; read or write errors log and return 1.
- inplace-to-en: missing path returns 1; no files found prints and returns 0; per file it skips unreadable (loguru.warning) and non-Farsi files, chunks with chunk_by_regex, runs a multiprocessing Pool(workers) with apply_async per (chunk, sleep) payload, concatenates results in order, writes back in place utf-8, and sleeps final_sleep after each file.
- batch-json: directory.glob(--glob) sorted; no matches logs and returns 1; Pool(workers) with apply_async per file; empty mappings count as failures; non-empty mappings saved via _save_translations (mkdir parents, {stem}_translations.json, json indent=2 ensure_ascii=False); prints ok and fail counts plus elapsed seconds; returns 0.
- The [INFO]/[SUCCESS]/[WARN] prefixes and check/cross emoji prints are part of the observable output.

## Constraints

- Stdlib: argparse, fnmatch.fnmatchcase, json, os, pathlib, re, sys, time, typing, concurrent.futures, multiprocessing.
- Third-party pinned: deep_translator (GoogleTranslator.translate returns a string or None), loguru (logger.debug/error/warning), tqdm (tqdm(total, desc, unit)). All three are imported lazily inside the functions that use them so module import stays light for multiprocessing pickling.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Callable, Iterable, Optional, Sequence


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


FARSI_RE: re.Pattern[str] = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")

TOFA_MARKERS: tuple[str, ...] = ("\n", "\r\n", ".  ", "!  ", "?  ", "; ", ", ", " ")

INPLACE_BREAK_RE: re.Pattern[str] = re.compile(r"[\s\n\.\!\?\;]+")

DEFAULT_SUFFIXES: tuple[str, ...] = (".txt", ".md", ".py", ".json", ".csv")

DEFAULT_EXCLUDES: tuple[str, ...] = ("lazy", ".git", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache")


def read_text_any_encoding(path: Path) -> str:
    for enc in ("utf-8", "latin-1", "cp1252", "iso-8859-1"):
        try:
            return Path(path).read_text(encoding=enc)
        except (OSError, UnicodeDecodeError):
            continue
    raise OSError(f"Could not read file {path} with any encoding")


def contains_farsi(text: str) -> bool:
    return bool(FARSI_RE.search(text))


def derive_output_path(src: Path, suffix: str) -> Path:
    return src.parent / f"{src.stem}_{suffix}{src.suffix}"


def translate_with_retry(
    text: str, source: str = "auto", target: str = "fa", retries: int = 3, base_delay: float = 1.0
) -> str:
    from deep_translator import GoogleTranslator

    last_error: Optional[Exception] = None
    for attempt in range(retries):
        try:
            result = GoogleTranslator(source=source, target=target).translate(text)
            if result is None:
                raise RuntimeError("Translator returned None")
            return result
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            print(f"[WARN] Translation failed (attempt {attempt + 1}/{retries}): {exc}", file=sys.stderr)
            time.sleep(base_delay + attempt)
    raise RuntimeError(f"Translation failed after {retries} attempts: {last_error}")


def chunk_by_markers(text: str, max_chars: int, markers: Sequence[str] = TOFA_MARKERS) -> list[str]:
    if len(text) <= max_chars:
        return [text]

    chunks: list[str] = []
    pos = 0
    while pos < len(text):
        remaining = text[pos:]
        if len(remaining) <= max_chars:
            chunks.append(remaining)
            break

        head = remaining[:max_chars]
        cut = max_chars
        for marker in markers:
            idx = head.rfind(marker)
            if idx > 0:
                cut = idx + len(marker)
                break
        else:
            idx = head.rfind(" ")
            if idx > 0:
                cut = idx + 1

        chunks.append(remaining[:cut])
        pos += cut

    return chunks


def chunk_by_regex(text: str, max_chars: int, pattern: re.Pattern[str] = INPLACE_BREAK_RE) -> list[str]:
    if len(text) <= max_chars:
        return [text]

    chunks: list[str] = []
    pos = 0
    while pos < len(text):
        end = min(pos + max_chars, len(text))
        if end == len(text):
            chunks.append(text[pos:])
            break

        last = None
        for match in pattern.finditer(text, pos, end):
            last = match

        cut = last.end() if (last is not None and last.end() > pos) else end
        chunks.append(text[pos:cut])
        pos = cut

    return chunks


def collect_files(root: Path, suffixes: Iterable[str], exclude: Iterable[str]) -> list[Path]:
    suffix_set = {s.lower() for s in suffixes}
    exclude_set = set(exclude)
    found: list[Path] = []
    for p in rglob(root, "*"):
        if any(part.startswith(".") or part in exclude_set for part in p.parts):
            continue
        if p.is_file() and p.suffix.lower() in suffix_set:
            found.append(p)
    return sorted(found)


def _worker_line_to_en(line: str) -> Optional[tuple[str, str]]:
    from deep_translator import GoogleTranslator
    from loguru import logger

    stripped = line.strip()
    if not stripped or not contains_farsi(stripped):
        return None
    try:
        result = GoogleTranslator(source="fa", target="en").translate(stripped)
        return (stripped, result) if result else None
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"Translation error for '{stripped[:20]}': {exc}")
        return None


def _worker_chunk_to_en(payload: tuple[str, float]) -> str:
    from deep_translator import GoogleTranslator
    from loguru import logger

    chunk, sleep_sec = payload
    if not contains_farsi(chunk):
        return chunk
    try:
        result = GoogleTranslator(source="fa", target="en").translate(chunk)
        if result:
            preview = result[:30].replace("\n", " ")
            print(f"Chunk translated: {preview}...")
            time.sleep(sleep_sec)
            return result
    except Exception as exc:  # noqa: BLE001
        logger.error(f"Chunk translation error: {exc}")
    return chunk


def _worker_file_to_dict(path: Path) -> tuple[Path, dict[str, str]]:
    from deep_translator import GoogleTranslator
    from loguru import logger

    try:
        content = path.read_text(encoding="utf-8").strip()
        if not content:
            logger.warning(f"⚠️  Empty file: {path.name}")
            return (path, {})

        translated = GoogleTranslator(source="fa", target="en").translate(content)
        if translated is None:
            translated = ""

        src_lines = [l.strip() for l in content.split("\n") if l.strip()]
        out_lines = [l.strip() for l in translated.split("\n") if l.strip()]

        mapping: dict[str, str] = {}
        if len(src_lines) != len(out_lines):
            for i, line in enumerate(src_lines):
                if not line:
                    continue
                try:
                    res = GoogleTranslator(source="fa", target="en").translate(line)
                    mapping[line] = res or ""
                except Exception as exc:  # noqa: BLE001
                    mapping[line] = f"TRANSLATION_ERROR: {exc}"
                    logger.warning(f"  ⚠️  Error translating line {i + 1} in {path.name}: {exc}")
        else:
            mapping = dict(zip(src_lines, out_lines))

        print(f"✅ Translated: {path.name} ({len(mapping)} words)")
        return (path, mapping)
    except Exception as exc:  # noqa: BLE001
        logger.error(f"❌ Error processing {path.name}: {exc}")
        return (path, {})


def cmd_to_fa(args: argparse.Namespace) -> int:
    from loguru import logger

    src = Path(args.input)
    if not src.exists():
        logger.error(f"File not found: {src}")
        return 1

    dst = derive_output_path(src, args.output_suffix)
    if dst.exists() and not args.overwrite:
        print(f"[INFO] Output file already exists: {dst}")
        print(f"[INFO] Skipping translation (use --overwrite to re-run)")
        return 0

    print(f"[INFO] Reading file: {src}")
    try:
        content = read_text_any_encoding(src)
    except OSError as exc:
        logger.error(str(exc))
        return 1

    print(f"[INFO] File size: {len(content)} characters")
    print(f"[INFO] Input:   {src}")
    print(f"[INFO] Output:  {dst}")
    print(f"[INFO] Source language: {args.source}")

    try:
        translated = _translate_file_to_target(
            content, source=args.source, target=args.target, chunk_size=args.chunk_size, retries=args.retries
        )
    except Exception as exc:  # noqa: BLE001
        logger.error(f"Translation failed: {exc}")
        return 1

    print(f"\n[INFO] Saving result to: {dst}")
    dst.write_text(translated, encoding="utf-8")
    print("\n[SUCCESS] Translation complete!")
    print(f"[INFO] Output file: {dst}")
    print(f"[INFO] Output size: {len(translated)} characters")
    return 0


def _translate_file_to_target(content: str, source: str, target: str, chunk_size: int, retries: int) -> str:
    from tqdm import tqdm

    if len(content) <= chunk_size:
        print(f"[INFO] Content fits in single request ({len(content)} chars)")
        print("[INFO] Translating...")
        return translate_with_retry(content, source=source, target=target, retries=retries)

    chunks = chunk_by_markers(content, chunk_size)
    total = len(chunks)
    print(f"[INFO] Content split into {total} chunks")
    print(f"[INFO] Chunk sizes: {[len(c) for c in chunks]}")

    results: list[str] = []
    progress = tqdm(total=total, desc="Translating", unit="chunk")
    try:
        for i, chunk in enumerate(chunks):
            print(f"\n[INFO] Translating chunk {i + 1}/{total} ({len(chunk)} chars)...")
            try:
                results.append(translate_with_retry(chunk, source=source, target=target, retries=retries))
            except Exception as exc:  # noqa: BLE001
                print(f"[ERROR] Failed to translate chunk {i + 1}: {exc}")
                results.append(chunk)
            finally:
                progress.update(1)
    finally:
        progress.close()

    return "".join(results)


def cmd_lines_to_en(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor, as_completed
    from loguru import logger

    src = Path(args.input)
    if not src.exists():
        logger.error(f"File not found: {src}")
        return 1

    try:
        lines = src.read_text(encoding=args.encoding).splitlines()
    except Exception as exc:  # noqa: BLE001
        logger.error(f"Error reading file: {exc}")
        return 1

    dst = derive_output_path(src, args.output_suffix)
    print(f"Translating {len(lines)} lines from {src.name}...")

    results: list[tuple[str, str]] = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = {executor.submit(_worker_line_to_en, line): line for line in lines}
        for fut in as_completed(futures):
            res = fut.result()
            if res:
                orig, trans = res
                print(f"{orig} -> {trans}")
                results.append(res)

    try:
        with dst.open("w", encoding="utf-8") as fh:
            for orig, trans in results:
                fh.write(f"{orig} = {trans}\n")
    except Exception as exc:  # noqa: BLE001
        logger.error(f"Error writing output file: {exc}")
        return 1

    print(f"✓ Translated output saved to {dst}")
    return 0


def cmd_inplace_to_en(args: argparse.Namespace) -> int:
    from loguru import logger

    root = Path(args.path)
    if not root.exists():
        logger.error(f"Path does not exist: {root}")
        return 1

    files = collect_files(root, args.suffixes, args.exclude)
    if not files:
        print("No files found to process.")
        return 0

    print(f"Processing {len(files)} files...")
    for path in files:
        _inplace_translate_one(
            path, workers=args.workers, chunk_size=args.chunk_size, sleep=args.sleep, final_sleep=args.final_sleep
        )
    return 0


def _inplace_translate_one(path: Path, workers: int, chunk_size: int, sleep: float, final_sleep: float) -> None:
    from multiprocessing import Pool
    from loguru import logger

    try:
        content = path.read_text(encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"Skipping unreadable file {path}: {exc}")
        return

    if not contains_farsi(content):
        return

    print(f"Translating: {path.name}")
    chunks = chunk_by_regex(content, chunk_size)

    translated_chunks: list[str] = []
    with Pool(processes=workers) as pool:
        async_results = [pool.apply_async(_worker_chunk_to_en, ((c, sleep),)) for c in chunks]
        for ar in async_results:
            translated_chunks.append(ar.get())

    new_content = "".join(translated_chunks)
    try:
        path.write_text(new_content, encoding="utf-8")
        print(f"✓ Updated: {path.name}")
    except Exception as exc:  # noqa: BLE001
        logger.error(f"Error writing to {path}: {exc}")

    time.sleep(final_sleep)


def cmd_batch_json(args: argparse.Namespace) -> int:
    from multiprocessing import Pool
    from loguru import logger

    directory = Path(args.directory)
    files = sorted(directory.glob(args.glob))
    if not files:
        logger.error(f"❌ No files matching {args.glob!r} found in {directory}")
        return 1

    print(f"📚 Found {len(files)} file(s) to translate")
    print(f"🚀 Starting translation with {args.workers} parallel workers")
    print("-" * 40)

    start = time.time()
    ok = 0
    fail = 0

    with Pool(processes=args.workers) as pool:
        async_results = [pool.apply_async(_worker_file_to_dict, (f,)) for f in files]
        for path, ar in zip(files, async_results):
            try:
                src, mapping = ar.get()
                if mapping:
                    _save_translations(src, mapping, args.out_dir)
                    ok += 1
                else:
                    fail += 1
            except Exception as exc:  # noqa: BLE001
                logger.error(f"❌ Failed to process {path.name}: {exc}")
                fail += 1

    elapsed = time.time() - start
    print("=" * 40)
    print("✨ Translation complete!")
    print(f"   ✅ Successful: {ok} files")
    if fail:
        logger.warning(f"   ❌ Failed: {fail} files")
    print(f"   ⏱️  Time elapsed: {elapsed:.2f} seconds")
    print(f"   📁 Output directory: {Path(args.out_dir).absolute()}")
    return 0


def _save_translations(src: Path, mapping: dict[str, str], out_dir: str) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"{src.stem}_translations.json"
    target.write_text(json.dumps(mapping, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"💾 Saved: {target.name}")
    return target


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="translator.py",
        description="Unified translation toolkit (merged tofa/transfa/transfa2/transfamp).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Subcommand → original script:\n"
            "  to-fa         -> tofa.py\n"
            "  lines-to-en   -> transfa.py\n"
            "  inplace-to-en -> transfa2.py\n"
            "  batch-json    -> transfamp.py\n"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("to-fa", help="Translate a single file to Farsi (auto-detect source by default).")
    p.add_argument("input", help="Input file")
    p.add_argument("source", nargs="?", default="auto", help="Source language code (default: 'auto').")
    p.add_argument("--target", default="fa", help="Target language (default: fa)")
    p.add_argument(
        "--output-suffix", default="fa", help="Suffix appended to the stem of the output file (default: fa)."
    )
    p.add_argument("--chunk-size", type=int, default=5000, help="Max chars per request (default: 5000, as in tofa.py).")
    p.add_argument("--retries", type=int, default=3, help="Translation retries per chunk (default: 3).")
    p.add_argument("--overwrite", action="store_true", help="Overwrite output if it already exists (default: skip).")
    p.set_defaults(func=cmd_to_fa)

    p = sub.add_parser("lines-to-en", help="Translate Farsi lines of one file into English (line-by-line).")
    p.add_argument("input", help="Input file (utf-8)")
    p.add_argument("--output-suffix", default="en", help="Suffix for the output file (default: en).")
    p.add_argument("--workers", type=int, default=4, help="ProcessPoolExecutor workers (default: 4).")
    p.add_argument("--encoding", default="utf-8", help="Input encoding (default: utf-8).")
    p.set_defaults(func=cmd_lines_to_en)

    p = sub.add_parser("inplace-to-en", help="Recursively translate Farsi files into English, in place.")
    p.add_argument("path", nargs="?", default=".", help="Root directory to walk (default: current dir).")
    p.add_argument("--workers", type=int, default=8, help="Pool workers per file (default: 8).")
    p.add_argument("--chunk-size", type=int, default=4900, help="Max chunk chars (default: 4900, as in transfa2.py).")
    p.add_argument("--sleep", type=float, default=1.5, help="Sleep seconds after each translated chunk (default: 1.5).")
    p.add_argument(
        "--final-sleep", type=float, default=2.0, help="Sleep seconds after finishing each file (default: 2.0)."
    )
    p.add_argument("--suffixes", nargs="+", default=list(DEFAULT_SUFFIXES), help="File suffixes to process.")
    p.add_argument("--exclude", nargs="+", default=list(DEFAULT_EXCLUDES), help="Directory names to skip.")
    p.set_defaults(func=cmd_inplace_to_en)

    p = sub.add_parser("batch-json", help="Translate every *.txt in a directory into per-file JSON maps.")
    p.add_argument(
        "directory", nargs="?", default=".", help="Directory containing the .txt files (default: current dir)."
    )
    p.add_argument("--workers", type=int, default=8, help="Pool workers (default: 8).")
    p.add_argument("--glob", default="*.txt", help="Glob pattern for input files (default: *.txt).")
    p.add_argument("--out-dir", default="./translations", help="Directory where the *_translations.json files go.")
    p.set_defaults(func=cmd_batch_json)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    func: Callable[[argparse.Namespace], int] = args.func
    return func(args)


if __name__ == "__main__":
    raise SystemExit(main())
