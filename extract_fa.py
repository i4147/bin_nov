#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a parallel extractor of unique Persian words from text files under a directory.

## Goal
Walk a directory tree (Termux-oriented), skip binary and hidden files, tokenize text with a Persian NLP tokenizer, collect unique Persian-script words, and write them sorted one per line to an output file, with a rich progress bar. Requires the spasy, binaryornot and rich packages.

## Interface
Module constant OUTPUT_DEFAULT: str = "fa.txt".

- process_file(path: str, min_len: int) -> set: read the file as utf-8 with errors="replace" (OSError or empty text gives an empty set); tokenize with a per-process cached blank Persian pipeline; keep tokens whose length is at least min_len and that pass the Persian-word test; return the resulting set.
- _get_nlp() -> Any: lazy singleton stored in module global _NLP; creates spasy.blank("fa") on first use (tokenizer-only pipeline, no tagging or NER).
- _is_persian_word(text: str) -> bool: a word counts as Persian when every alphabetic character is Persian/Arabic script (spasy.util.is_persian_char) and at least one such letter exists; tokens mixing in Latin letters fail; digits, ZWNJ, punctuation and whitespace are neutral and ignored.
- iter_text_files(root: str) -> Iterator[str]: os.walk generator; prunes hidden directories and __pycache__ from the walk; skips hidden files and any file named fa.txt; yields paths that binaryornot.check.is_binary classifies as text.
- main(argv: list[str] | None = None) -> int: argparse, description "Extract unique Persian words from text files under a directory."; positional root nargs="?" default ".", help "directory to walk (default: .)"; -o/--output default OUTPUT_DEFAULT, help "output file (default: fa.txt)"; -j/--jobs int default 4, help "number of worker processes (default: 4)"; -m/--min-len int default 1, help "minimum word length to keep (default: 1)".

## Behavior & Invariants
- Fail fast at import: importing spasy.util.is_persian_char happens top-level, and a guarded spasy import exits with a message telling the user to pip install spasy when it is missing.
- Collect the file list before processing so the progress bar has a total; no files prints "no text files found under {root!r}" and returns 0.
- Progress: rich Progress composed of SpinnerColumn, TextColumn (task description), BarColumn, MofNCompleteColumn, TaskProgressColumn, TimeElapsedColumn; task description "extracting Persian words"; advances once per finished future.
- Execution: concurrent.futures ProcessPoolExecutor with max_workers=jobs; per-file futures are unioned into one set; a worker exception prints a red error line naming the file and never aborts the run.
- Output: sorted unique words, one per line, written (utf-8) even when empty; final line "done: %d files scanned, %d unique Persian words -> %s". Returns 0.

## Constraints
; from __future__ import annotations. Stdlib: argparse, os, sys, typing, concurrent.futures (imported lazily in main). Third-party as used: spasy (spasy.blank("fa") tokenizer; spasy.util.is_persian_char), binaryornot (check.is_binary(path) -> bool), rich (Progress plus the columns listed above).
"""

from __future__ import annotations
import argparse
import os
import sys
from typing import TYPE_CHECKING, Any, Iterator

from spasy.util import is_persian_char


try:
    import spasy
except ImportError:
    sys.exit("spasy is not installed:  pip install spasy  (or see README)")

# --------------------------------------------------------------------------
# worker (runs in a child process)
# --------------------------------------------------------------------------


def process_file(path: str, min_len: int) -> set:
    """Tokenize one file and return the set of Persian words in it.

    Uses a blank fa pipeline (tokenizer only) — no tagging/NER needed for
    word extraction, which keeps it fast.
    """
    nlp = _get_nlp()
    words = set()
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return words
    if not text:
        return words
    doc = nlp(text)
    for tok in doc:
        if len(tok.text) < min_len:
            continue
        if _is_persian_word(tok.text):
            words.add(tok.text)
    return words


def _get_nlp() -> Any:
    """One tokenizer per worker process (cached at module level)."""
    global _NLP
    if _NLP is None:
        _NLP = spasy.blank("fa")
    return _NLP


_NLP = None


def _is_persian_word(text: str) -> bool:
    """A word counts as Persian when ALL of its letters are Persian/Arabic
    script (digits, ZWNJ and punctuation alone don't count)."""

    letters = 0
    for ch in text:
        if is_persian_char(ch):
            letters += 1
        elif ch.isalpha():
            return False  # mixed-script token (e.g. latin) -> not Persian
        # digits, ZWNJ, punctuation, spaces: neutral, ignored
    return letters > 0


# --------------------------------------------------------------------------
# generator-style fs walker
# --------------------------------------------------------------------------


def iter_text_files(root: str) -> Iterator[str]:
    """Yield text file paths under `root` (generator, skips binaries)."""

    from binaryornot.check import is_binary

    for dirpath, dirnames, filenames in os.walk(root):
        # prune hidden dirs and common VCS dirs
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d != "__pycache__"]
        for fname in filenames:
            if fname.startswith(".") or fname == OUTPUT_DEFAULT:
                continue
            path = os.path.join(dirpath, fname)
            if is_binary(path):
                continue
            yield path


OUTPUT_DEFAULT: str = "fa.txt"

# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:

    from concurrent.futures import ProcessPoolExecutor, as_completed
    from rich.progress import (
        BarColumn,
        MofNCompleteColumn,
        Progress,
        SpinnerColumn,
        TaskProgressColumn,
        TextColumn,
        TimeElapsedColumn,
    )

    ap = argparse.ArgumentParser(description="Extract unique Persian words from text files under a directory.")
    ap.add_argument("root", nargs="?", default=".", help="directory to walk (default: .)")
    ap.add_argument("-o", "--output", default=OUTPUT_DEFAULT, help="output file (default: fa.txt)")
    ap.add_argument("-j", "--jobs", type=int, default=4, help="number of worker processes (default: 4)")
    ap.add_argument("-m", "--min-len", type=int, default=1, help="minimum word length to keep (default: 1)")
    args = ap.parse_args(argv)

    # collect the file list first so the progress bar has a total; the
    # walker itself is a generator (memory-safe for huge trees)
    files = list(iter_text_files(args.root))
    if not files:
        print("no text files found under %r" % args.root)
        return 0

    unique_words = set()
    progress = Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TaskProgressColumn(),
        TimeElapsedColumn(),
    )
    with progress:
        task = progress.add_task("extracting Persian words", total=len(files))
        # 4 parallel workers
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            futures = {pool.submit(process_file, path, args.min_len): path for path in files}
            for future in as_completed(futures):
                try:
                    unique_words |= future.result()
                except Exception as exc:  # never lose the whole run
                    progress.console.print("[red]error in %s: %s[/red]" % (futures[future], exc))
                progress.advance(task)

    with open(args.output, "w", encoding="utf-8") as f:
        f.writelines(word + "\n" for word in sorted(unique_words))

    print("done: %d files scanned, %d unique Persian words -> %s" % (len(files), len(unique_words), args.output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
