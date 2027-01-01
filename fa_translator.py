#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement merged_translator.py, a Termux Persian-English translation toolkit with three subcommands: file (translate a text file line-by-line or in chunks), words (translate a word list into a resumable JSON dictionary), and lookup (offline dictionary queries with fuzzy matching, fzf, and an interactive shell).

## Goal
Unify nine legacy scripts behind one argparse CLI (prog merged_translator.py). It reads Persian or English text, sends translation units to a pluggable backend, writes JSON outputs atomically, and offers an offline lookup mode backed by a JSON dictionary such as ~/dic.json or /sdcard/isaac/dic.json. All network calls retry with delays; interruptions save partial progress; everything logs to stderr via loguru.

## Interface
Module API:
- setup_logging(verbose: bool = False) -> None: lazily import loguru, remove sinks, add a stderr sink at DEBUG when verbose else INFO with a time, level, message format.
- is_persian(text: str) -> bool: true when any character lies in the Arabic and Persian presentation blocks (0600-06FF, 0750-077F, 08A0-08FF, FB50-FDFF, FE70-FEFF); PERSIAN_RE is the compiled pattern.
- load_json_dict(path: Path) -> dict[str, str]: parse a UTF-8 JSON file, require a JSON object (ValueError naming the path otherwise), return keys and values stripped of surrounding whitespace as strings.
- save_json(data: Any, path: Path) -> None: create parent directories, write to a sibling temporary file with the .tmp suffix appended after the real suffix, then atomically replace the target; JSON dumped with ensure_ascii False and indent 2.
- translate_google(text, source="auto", target="en", retries=3, delay=0.5) -> Optional[str]: raise RuntimeError when deep-translator is not installed; construct GoogleTranslator per call; retry up to retries attempts returning the first truthy result, sleeping delay between attempts and logging warnings with the first 40 characters of input; return None when all attempts fail.
- translate_pypackage(text, source="en", target="fa", retries=1, delay=0.5) -> Optional[str]: same pattern using translate.Translator(from_lang=source, to_lang=target); RuntimeError when the translate package is missing.
- translate_cli(text, source="en", target="fa", retries=1, delay=0.5) -> Optional[str]: run the external command translate-cli with -f source, -t target, -o text, capturing output; a missing executable returns the sentinel string beginning with __ERROR__ and explaining translate-cli not found in PATH; any other pre-execution exception returns an __ERROR__ sentinel carrying the exception; exit code 0 returns stripped stdout; nonzero exit retries with delay and finally returns an __ERROR__ sentinel with the captured stderr.
- _BACKENDS: mapping of the three names deep-translator, translate-package, translate-cli to the functions above; get_backend(name) raises ValueError listing sorted choices for unknown names.
- _translate_item(item: tuple[text, backend_name, source, target, retries, delay]) -> (text, Optional[str]): resolve and call the backend; any exception logs a worker warning and yields None so one failure never kills the pool.
- split_into_chunks(lines: list[str], max_chars: int) -> list[(start_index, end_index, joined_text)]: pack consecutive lines while accumulated length plus one per separator stays within max_chars; a single line longer than max_chars becomes its own one-line chunk.
- cmd_file(args) -> int; cmd_words(args) -> int; cmd_lookup(args) -> int.
- _setup_readline(candidates: list[str]) -> None: when readline is importable, install a prefix completer over sorted candidates bound to tab with space, tab, newline delimiters; _HAVE_READLINE flag.
- _load_dictionary(path) -> (fwd, rev): exit the process with status 1 when the file is missing or unparseable; rev is the inverted mapping.
- _fuzzy(word, candidates, n=5, cutoff=0.6) -> list[str]: difflib.get_close_matches.
- _fzf_select(candidates, prompt="Select word: ") -> Optional[str]: return None when fzf is not on PATH; otherwise pipe sorted candidates newline-joined into fzf running with the prompt, height 40 percent, reverse layout, and a border, capturing output; return stripped stdout or None; execution errors are logged and yield None.
- _interactive_loop(fwd, rev) -> int; build_parser() -> argparse.ArgumentParser; main(argv=None) -> int.
CLI: top-level -v/--verbose flag. Required subcommand (dest command). file: positional input; --mode choice line/chunk default line; --chunk-size int 4500; --backend choice from sorted backend names default deep-translator; --source default fa; --target default en; --workers int 8; --executor choice process/thread default thread; --persian-only flag; --in-place flag; --output default None (means input path with suffix replaced by .json); --output-format choice dict/chunks/numbered default dict; --retries int 3; --delay float 0.5; --progress flag. words: positional input; --output default dic.json; --backend as above; --source default auto; --target default en; --workers 8; --executor thread/process default thread; --dedupe and --resume are BooleanOptionalAction default True; --retries 3; --delay 0.5; --save-every int 1000 (0 disables). lookup: positional word nargs *; --dict default ~/dic.json; --prefix default None; --fuzzy default None; --no-fzf flag. Parser uses RawDescriptionHelpFormatter with an examples epilog. Exit codes: 0 success; 1 operational failures (missing input, unreadable input, no translations produced, in-place write failure, no prefix or fuzzy matches, word not found); 130 when file mode is interrupted; argparse errors exit 2.

## Behavior and Invariants
file mode: missing input logs an error and returns 1; read errors return 1. Lines are stripped and blank lines dropped; if none remain print that no lines were found and return 0. --persian-only restricts work to lines containing Persian characters and reports the skipped count. Line mode translates each pending line as one unit; chunk mode packs lines via split_into_chunks and translates each chunk text. Work runs on a ThreadPoolExecutor (thread) or ProcessPoolExecutor (process) with workers threads or processes, submitting one future per unit; results are collected in submission order; with --progress print a progress counter every 5 completions and at the end. Ctrl+C prints an interruption notice and returns 130. Line mode keeps original-to-translation pairs for truthy results. Chunk mode splits both the original chunk and its translation on newlines and pairs them by position, logging an error for any line left without a translation on count mismatch. When no translations exist log and return 1. Output path defaults to the input with its suffix replaced by json. Format dict writes the mapping; chunks (only applied in chunk mode) writes an object with a translations list of chunk_id (string index), original chunk text, and translated chunk text; numbered writes a list of line_number (1-based over the pending lines), source, and translation looked up from the mapping. Saving failure is logged but not fatal. --in-place rewrites the input as translations joined with newlines plus a trailing newline, falling back to the original line when untranslated; a write failure returns 1.
words mode: words are stripped nonblank lines; duplicates removed unless --no-dedupe; empty list returns 0. With --resume load the existing output JSON as the starting dictionary (load failures downgrade to a warning with an empty base). Pending words are those not already translated; none pending prints nothing-to-do and returns 0. Translation runs on the chosen pool with one future per word, consumed as completed; results starting with the __ERROR__ sentinel count as failures (logged) and never enter the dictionary; successes print word, arrow, translation. tqdm drives a word-unit progress bar, with a no-op fallback class when tqdm is not installed. After every save_every new successes the dictionary is checkpointed to disk. Ctrl+C prints a saving-progress notice; the finally clause always saves the accumulated dictionary atomically and prints the entry count, returning 1 only when that final save fails. A warning reports the number of failed entries.
lookup mode: the dictionary path is user-expanded; missing or invalid dictionaries terminate with exit status 1. --prefix prints all candidate keys (forward and reverse vocabularies unioned) starting with the prefix, sorted, one per line, or a no-match message and return 1. --fuzzy prints close matches or a no-match message and return 1. With word arguments, the words are joined with single spaces and looked up forward then reverse; a hit prints the translation; a miss prints suggestions (or Not found) on stderr and returns 1. With no words and fzf available (unless --no-fzf), run the picker; a selection prints selected, arrow, translation and returns 0; fzf present but empty selection returns 0. Otherwise enter the interactive loop: banner prompts, tab completion over the vocabulary, each query checked forward then reverse (hit printed with a check mark), else fuzzy did-you-mean suggestions, else not-found; Ctrl+C or EOF prints a farewell and returns 0.

## Constraints
Pinned third parties, all optional and import-guarded or lazily imported inside functions: deep_translator (GoogleTranslator(source, target).translate), translate (Translator with from_lang and to_lang), tqdm (progress bar with dummy fallback), loguru (stderr logging). Stdlib: argparse, difflib, json, os, pathlib, re, shutil, subprocess, sys, time, typing, readline (optional side-effect import), concurrent.futures (local imports). . Must include from __future__ import annotations. Preserve the atomic temp-then-replace JSON writes, the sentinel-based error channel of the CLI backend, the pool abstraction switchable between thread and process executors, and lazy backend imports so the tool degrades gracefully per installed dependency.

## Known Issues
- None observed; all flags are reachable and the module docstring's legacy mapping is informational only.
"""

from __future__ import annotations
import argparse
from difflib import get_close_matches
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any, Iterable, Optional, Sequence


try:
    from deep_translator import GoogleTranslator
except ImportError:  # pragma: no cover - optional dependency
    GoogleTranslator = None  # type: ignore[assignment]

try:
    from translate import Translator as PyTranslator  # type: ignore
except ImportError:  # pragma: no cover - optional dependency
    PyTranslator = None  # type: ignore[assignment]

try:
    from tqdm import tqdm  # type: ignore
except ImportError:  # pragma: no cover - optional dependency

    class _DummyTqdm:
        def __init__(self, *_: Any, **__: Any) -> None:  # noqa: D401
            pass

        def update(self, _n: int = 1) -> None:
            pass

        def close(self) -> None:
            pass

        def __enter__(self) -> "_DummyTqdm":
            return self

        def __exit__(self, *_: Any) -> None:
            return None

    def tqdm(iterable: Any = None, *_: Any, **__: Any) -> Any:  # type: ignore
        if iterable is not None and hasattr(iterable, "__iter__"):
            return iterable
        return _DummyTqdm()


try:
    import readline  # noqa: F401  (side-effect import enables line editing)

    _HAVE_READLINE = True
except ImportError:  # pragma: no cover - platform dependent
    _HAVE_READLINE = False


def setup_logging(verbose: bool = False) -> None:
    from loguru import logger

    logger.remove()
    logger.add(sys.stderr, level="DEBUG" if verbose else "INFO", format="{time:HH:mm:SS} [{level}] {message}")


PERSIAN_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]")


def is_persian(text: str) -> bool:
    return bool(PERSIAN_RE.search(text))


def load_json_dict(path: Path) -> dict[str, str]:
    with path.open(encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{path} does not contain a JSON object")
    return {str(k).strip(): str(v).strip() for k, v in data.items()}


def save_json(data: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    tmp.replace(path)


def translate_google(
    text: str, source: str = "auto", target: str = "en", retries: int = 3, delay: float = 0.5
) -> Optional[str]:
    from loguru import logger

    if GoogleTranslator is None:
        raise RuntimeError("deep-translator is not installed (pip install deep-translator)")
    translator = GoogleTranslator(source=source, target=target)
    for attempt in range(retries):
        try:
            result = translator.translate(text)
            if result:
                return result
        except Exception as exc:  # noqa: BLE001 - we retry on any failure
            logger.warning("google translate failed for {} (attempt {}/{}): {}", text[:40], attempt + 1, retries, exc)
            if attempt < retries - 1:
                time.sleep(delay)
    return None


def translate_pypackage(
    text: str, source: str = "en", target: str = "fa", retries: int = 1, delay: float = 0.5
) -> Optional[str]:
    from loguru import logger

    if PyTranslator is None:
        raise RuntimeError("translate package is not installed (pip install translate)")
    translator = PyTranslator(from_lang=source, to_lang=target)
    for attempt in range(retries):
        try:
            result = translator.translate(text)
            if result:
                return result
        except Exception as exc:  # noqa: BLE001
            logger.warning("translate-package failed for {} (attempt {}/{}): {}", text[:40], attempt + 1, retries, exc)
            if attempt < retries - 1:
                time.sleep(delay)
    return None


def translate_cli(
    text: str, source: str = "en", target: str = "fa", retries: int = 1, delay: float = 0.5
) -> Optional[str]:
    cmd = ["translate-cli", "-f", source, "-t", target, "-o", text]
    last_err = ""
    for attempt in range(retries):
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        except FileNotFoundError:
            return "__ERROR__: translate-cli not found in PATH"
        except Exception as exc:  # noqa: BLE001
            return f"__ERROR__: {exc}"
        if proc.returncode == 0:
            return proc.stdout.strip()
        last_err = proc.stderr.strip()
        if attempt < retries - 1:
            time.sleep(delay)
    return f"__ERROR__: {last_err}"


_BACKENDS = {
    "deep-translator": translate_google,
    "translate-package": translate_pypackage,
    "translate-cli": translate_cli,
}


def get_backend(name: str):
    try:
        return _BACKENDS[name]
    except KeyError:
        raise ValueError(f"unknown backend: {name!r} (choose from {sorted(_BACKENDS)})") from None


def _translate_item(item: tuple[str, str, str, str, int, float]) -> tuple[str, Optional[str]]:
    from loguru import logger

    text, backend_name, source, target, retries, delay = item
    try:
        backend = get_backend(backend_name)
        result = backend(text, source=source, target=target, retries=retries, delay=delay)
    except Exception as exc:  # noqa: BLE001 - don't kill the whole pool
        logger.warning("worker error for {}: {}", text[:40], exc)
        result = None
    return text, result


def split_into_chunks(lines: list[str], max_chars: int) -> list[tuple[int, int, str]]:
    chunks: list[tuple[int, int, str]] = []
    buf: list[str] = []
    buf_len = 0
    start = 0
    for i, line in enumerate(lines):
        n = len(line) + 1
        if buf_len + n > max_chars and buf:
            chunks.append((start, i - 1, "\n".join(buf)))
            buf, buf_len, start = [], 0, i
        if n > max_chars:
            if buf:
                chunks.append((start, i - 1, "\n".join(buf)))
                buf, buf_len, start = [], 0, i
            chunks.append((i, i, line))
            start = i + 1
        else:
            buf.append(line)
            buf_len += n
    if buf:
        chunks.append((start, len(lines) - 1, "\n".join(buf)))
    return chunks


def cmd_file(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
    from loguru import logger

    input_path = Path(args.input)
    if not input_path.is_file():
        logger.error("Input file not found: {}", input_path)
        return 1

    try:
        raw_lines = input_path.read_text(encoding="utf-8").splitlines()
    except Exception as exc:  # noqa: BLE001
        logger.error("Error reading {}: {}", input_path, exc)
        return 1

    lines = [ln.strip() for ln in raw_lines if ln.strip()]
    if not lines:
        print(f"No lines found in {input_path.name}")
        return 0

    if args.persian_only:
        pending = [ln for ln in lines if is_persian(ln)]
        skipped = len(lines) - len(pending)
    else:
        pending = list(lines)
        skipped = 0

    print(f"Loaded {len(lines)} lines: {len(pending)} to translate, {skipped} skipped")
    if not pending:
        print("Nothing to translate.")
        return 0

    backend_name = args.backend
    source, target = args.source, args.target
    retries, delay = args.retries, args.delay

    if args.mode == "line":
        work_units = list(pending)
    else:
        work_units = [text for _s, _e, text in split_into_chunks(pending, args.chunk_size)]

    print(f"Translating {len(work_units)} unit(s) with {args.workers} workers via {backend_name} ({args.executor})...")

    PoolClass = ThreadPoolExecutor if args.executor == "thread" else ProcessPoolExecutor
    packed = [(text, backend_name, source, target, retries, delay) for text in work_units]

    results: list[tuple[str, Optional[str]]] = []
    try:
        with PoolClass(max_workers=args.workers) as pool:
            futures = [pool.submit(_translate_item, item) for item in packed]
            for i, fut in enumerate(futures, 1):
                try:
                    results.append(fut.result())
                except Exception as exc:  # noqa: BLE001
                    logger.error("Unexpected worker error: {}", exc)
                    results.append(("", None))
                if args.progress and (i % 5 == 0 or i == len(futures)):
                    print(f"  progress: {i}/{len(futures)}")
    except KeyboardInterrupt:
        print("Interrupted by user.")
        return 130

    translations: dict[str, str] = {}
    if args.mode == "line":
        for orig, trans in results:
            if trans:
                translations[orig] = trans
    else:
        for chunk_text, trans in results:
            if not trans:
                continue
            src_lines = chunk_text.split("\n")
            dst_lines = trans.split("\n")
            for i, src_line in enumerate(src_lines):
                if i < len(dst_lines):
                    translations[src_line] = dst_lines[i]
                else:
                    logger.error("Line-count mismatch in chunk, missing translation for: {}", src_line[:50])

    if not translations:
        logger.error("No translations were produced.")
        return 1

    output_path = Path(args.output) if args.output else input_path.with_suffix(".json")

    if args.output_format == "chunks" and args.mode == "chunk":
        payload: Any = {
            "translations": [
                {"chunk_id": str(i), "original": orig, "translated": trans}
                for i, (orig, trans) in enumerate(results)
                if trans
            ]
        }
    elif args.output_format == "numbered":
        payload = [
            {"line_number": i + 1, "source": src, "translation": translations.get(src)} for i, src in enumerate(pending)
        ]
    else:  # "dict"
        payload = translations

    try:
        save_json(payload, output_path)
        print(f"Saved {len(translations)} translations to {output_path.name}")
    except Exception as exc:  # noqa: BLE001
        logger.error("Error saving JSON: {}", exc)

    if args.in_place:
        try:
            out_lines = [translations.get(ln, ln) for ln in lines]
            input_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
            print(f"Updated {input_path.name}")
        except Exception as exc:  # noqa: BLE001
            logger.error("Error updating input file: {}", exc)
            return 1

    return 0


def cmd_words(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
    from loguru import logger

    input_path = Path(args.input)
    if not input_path.is_file():
        logger.error("Input file not found: {}", input_path)
        return 1

    output_path = Path(args.output)

    seen: set[str] = set()
    words: list[str] = []
    for raw in input_path.read_text(encoding="utf-8").splitlines():
        w = raw.strip()
        if not w:
            continue
        if args.dedupe and w in seen:
            continue
        seen.add(w)
        words.append(w)

    if not words:
        print(f"No words found in {input_path}")
        return 0

    print(f"Loaded {len(words)} words from {input_path}")

    existing: dict[str, str] = {}
    if args.resume and output_path.exists():
        try:
            existing = load_json_dict(output_path)
            print(f"Loaded {len(existing)} existing translations from {output_path}")
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not load existing {}: {}", output_path, exc)

    pending = [w for w in words if w not in existing]
    print(f"{len(pending)} to translate (skipping {len(words) - len(pending)} already translated)")
    if not pending:
        print("Nothing to do.")
        return 0

    results: dict[str, str] = dict(existing)
    progress = tqdm(total=len(pending), desc="Translating", unit="word")

    PoolClass = ThreadPoolExecutor if args.executor == "thread" else ProcessPoolExecutor
    packed = [(w, args.backend, args.source, args.target, args.retries, args.delay) for w in pending]

    saved_count = 0
    try:
        with PoolClass(max_workers=args.workers) as pool:
            futures = [pool.submit(_translate_item, item) for item in packed]
            for fut in as_completed(futures):
                try:
                    word, trans = fut.result()
                except Exception as exc:  # noqa: BLE001
                    logger.error("Worker error: {}", exc)
                    progress.update(1)
                    continue

                is_error = isinstance(trans, str) and trans.startswith("__ERROR__")
                if trans and not is_error:
                    results[word] = trans
                    print(f"{word} → {trans}")
                    saved_count += 1
                else:
                    logger.error("Could not translate: {}", word)

                progress.update(1)

                if args.save_every and saved_count and (saved_count % args.save_every == 0):
                    try:
                        save_json(results, output_path)
                        logger.info("Checkpoint: saved {} entries", len(results))
                    except Exception as exc:  # noqa: BLE001
                        logger.error("Checkpoint save failed: {}", exc)
    except KeyboardInterrupt:
        print("Interrupted by user. Saving progress...")
    finally:
        progress.close()
        try:
            save_json(results, output_path)
            print(f"Saved {len(results)} entries to {output_path}")
        except Exception as exc:  # noqa: BLE001
            logger.error("Error saving results: {}", exc)
            return 1

    failures = len(pending) - saved_count
    if failures:
        logger.warning("{} entr(ies) failed.", failures)
    return 0


def _setup_readline(candidates: list[str]) -> None:
    if not _HAVE_READLINE:
        return
    words = sorted(candidates)

    def completer(text: str, state: int) -> Optional[str]:
        matches = [w for w in words if w.startswith(text)]
        return matches[state] if state < len(matches) else None

    readline.set_completer(completer)
    readline.parse_and_bind("tab: complete")
    readline.set_completer_delims(" \t\n")


def _load_dictionary(path: Path) -> tuple[dict[str, str], dict[str, str]]:
    from loguru import logger

    if not path.exists():
        logger.error("Dictionary file not found: {}", path)
        sys.exit(1)
    try:
        fwd = load_json_dict(path)
    except Exception as exc:  # noqa: BLE001
        logger.error("Error loading dictionary: {}", exc)
        sys.exit(1)
    rev = {v: k for k, v in fwd.items()}
    return fwd, rev


def _fuzzy(word: str, candidates: Iterable[str], n: int = 5, cutoff: float = 0.6) -> list[str]:
    return get_close_matches(word, list(candidates), n=n, cutoff=cutoff)


def _fzf_select(candidates: Iterable[str], prompt: str = "Select word: ") -> Optional[str]:
    from loguru import logger

    if not shutil.which("fzf"):
        return None
    try:
        proc = subprocess.run(
            ["fzf", f"--prompt={prompt}", "--height=40%", "--layout=reverse", "--border"],
            input="\n".join(sorted(candidates)),
            text=True,
            capture_output=True,
            check=False,
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("fzf execution error: {}", exc)
        return None
    out = proc.stdout.strip()
    return out or None


def _interactive_loop(fwd: dict[str, str], rev: dict[str, str]) -> int:
    candidates = set(fwd) | set(rev)
    _setup_readline(list(candidates))
    print("\n🌐 Offline Persian ↔ English Translator")
    print("⌨  TAB for suggestions, Ctrl+C to exit\n")
    while True:
        try:
            query = input("> ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n👋 Bye.")
            return 0
        if not query:
            continue
        hit = fwd.get(query) or rev.get(query)
        if hit:
            print(f"✅ {hit}")
            continue
        matches = _fuzzy(query, candidates)
        if matches:
            print(f"❓ Not found. Did you mean: {', '.join(matches)}?")
        else:
            print("❌ Not found")


def cmd_lookup(args: argparse.Namespace) -> int:
    dict_path = Path(os.path.expanduser(args.dict))
    fwd, rev = _load_dictionary(dict_path)
    candidates = set(fwd) | set(rev)

    # --prefix
    if args.prefix:
        matches = sorted(w for w in candidates if w.startswith(args.prefix))
        if matches:
            print("\n".join(matches))
            return 0
        print(f"No matches found for prefix: {args.prefix}")
        return 1

    # --fuzzy
    if args.fuzzy:
        matches = _fuzzy(args.fuzzy, candidates)
        if matches:
            print("\n".join(matches))
            return 0
        print(f"No close matches found for: {args.fuzzy}")
        return 1

    if args.word:
        word = " ".join(args.word).strip()
        hit = fwd.get(word) or rev.get(word)
        if hit:
            print(hit)
            return 0
        matches = _fuzzy(word, candidates)
        if matches:
            print(f"Not found. Did you mean: {', '.join(matches)}?", file=sys.stderr)
        else:
            print("Not found", file=sys.stderr)
        return 1

    if not args.no_fzf:
        selected = _fzf_select(candidates)
        if selected:
            hit = fwd.get(selected) or rev.get(selected)
            print(f"{selected} → {hit}")
            return 0
        if shutil.which("fzf"):
            return 0

    return _interactive_loop(fwd, rev)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="merged_translator.py",
        description="Unified Persian ↔ English translation toolkit.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  merged_translator.py file notes.txt --persian-only --in-place\n"
            "  merged_translator.py file big.txt --mode chunk --output-format chunks\n"
            "  merged_translator.py words words.txt --output dic.json --workers 8\n"
            "  merged_translator.py lookup --prefix کتاب\n"
            "  merged_translator.py lookup\n"
        ),
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    p_file = sub.add_parser("file", help="Translate a text file (line-by-line or chunked).")
    p_file.add_argument("input", help="Path to the input text file")
    p_file.add_argument(
        "--mode",
        choices=["line", "chunk"],
        default="line",
        help="Translate each line independently (default) or in chunks",
    )
    p_file.add_argument(
        "--chunk-size", type=int, default=4500, help="Max characters per chunk in --mode chunk (default: 4500)"
    )
    p_file.add_argument(
        "--backend",
        choices=sorted(_BACKENDS),
        default="deep-translator",
        help="Translation backend (default: deep-translator)",
    )
    p_file.add_argument("--source", default="fa", help="Source language")
    p_file.add_argument("--target", default="en", help="Target language")
    p_file.add_argument("--workers", type=int, default=8, help="Parallel workers (default: 8)")
    p_file.add_argument(
        "--executor", choices=["process", "thread"], default="thread", help="Pool kind (default: thread)"
    )
    p_file.add_argument(
        "--persian-only", action="store_true", help="Only translate lines that contain Persian characters"
    )
    p_file.add_argument("--in-place", action="store_true", help="Rewrite the input file with translations")
    p_file.add_argument("--output", default=None, help="JSON output path (default: <input>.json)")
    p_file.add_argument(
        "--output-format", choices=["dict", "chunks", "numbered"], default="dict", help="JSON shape (default: dict)"
    )
    p_file.add_argument("--retries", type=int, default=3, help="Retries per translation unit (default: 3)")
    p_file.add_argument("--delay", type=float, default=0.5, help="Seconds between retries (default: 0.5)")
    p_file.add_argument("--progress", action="store_true", help="Print periodic progress lines")
    p_file.set_defaults(func=cmd_file)

    p_words = sub.add_parser("words", help="Translate a word list into a JSON dictionary.")
    p_words.add_argument("input", help="Path to the words file")
    p_words.add_argument("--output", default="dic.json", help="Output JSON dict (default: dic.json)")
    p_words.add_argument(
        "--backend",
        choices=sorted(_BACKENDS),
        default="deep-translator",
        help="Translation backend (default: deep-translator)",
    )
    p_words.add_argument("--source", default="auto", help="Source language (default: auto)")
    p_words.add_argument("--target", default="en", help="Target language (default: en)")
    p_words.add_argument("--workers", type=int, default=8, help="Parallel workers (default: 8)")
    p_words.add_argument(
        "--executor", choices=["process", "thread"], default="thread", help="Pool kind (default: thread)"
    )
    p_words.add_argument(
        "--dedupe", action=argparse.BooleanOptionalAction, default=True, help="Remove duplicate words (default: on)"
    )
    p_words.add_argument(
        "--resume",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Skip words already present in --output (default: on)",
    )
    p_words.add_argument("--retries", type=int, default=3, help="Retries per word (default: 3)")
    p_words.add_argument("--delay", type=float, default=0.5, help="Seconds between retries (default: 0.5)")
    p_words.add_argument(
        "--save-every", type=int, default=1000, help="Checkpoint the output after N new translations (0 disables)"
    )
    p_words.set_defaults(func=cmd_words)

    p_lookup = sub.add_parser("lookup", help="Offline dictionary lookup (with optional fzf).")
    p_lookup.add_argument("word", nargs="*", help="Word(s) to translate")
    p_lookup.add_argument("--dict", default="~/dic.json", help="Path to the JSON dictionary (default: ~/dic.json)")
    p_lookup.add_argument("--prefix", default=None, help="List words starting with this prefix")
    p_lookup.add_argument("--fuzzy", default=None, help="Fuzzy-search this string")
    p_lookup.add_argument("--no-fzf", action="store_true", help="Disable the interactive fzf picker")
    p_lookup.set_defaults(func=cmd_lookup)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    setup_logging(args.verbose)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
