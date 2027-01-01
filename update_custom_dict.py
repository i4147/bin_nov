#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a word-frequency builder that tokenizes every text file below the current directory in a process pool, filters out already-known spelling words, and writes a custom dictionary plus a frequency JSON.

## Goal
Scan CWD for text files (skipping the two output files, known binary extensions, empty files and anything over 5 MiB), tokenize them with a selectable tokenizer, count word frequencies, then write two artifacts: ~/.personal_dict (one word per line, the words unknown to SpellChecker, alphabetically sorted) and ./word_freq.json (a JSON array of [word, count] pairs sorted by count descending then word). Print a summary.

## Interface
Constants: CWD (captured at import), DICT_PATH = Path.home() / ".personal_dict", JSON_PATH = CWD / "word_freq.json", MAX_BYTES = 5 times 1048576, WORD_RE = compiled pattern matching runs of 2 or more ASCII letters, _TOKENIZER module global, TOKENIZER_FACTORIES dict mapping "regex", "nltk", "blingfire", "sacremoses", "spacy", "pyonmttok" to zero-argument factories returning a callable text -> list[str].
Functions: _ensure_punkt() -> None; _make_regex/_make_nltk/_make_blingfire/_make_sacremoses/_make_spacy/_make_pyonmttok() -> Callable; _init_worker(mode: str) -> None (sets _TOKENIZER from TOKENIZER_FACTORIES[mode]()); decode_bytes(data: bytes) -> str; walk(root: Path) -> Iterator[Path]; process_file(path_str: str) -> Counter; write_json_stream(path: Path, pairs: Sequence[tuple[str, int]]) -> None; main() -> None.
CLI: -t/--tokenizer with choices from TOKENIZER_FACTORIES, default "nltk".

## Behavior & Invariants
- All tokenizers lowercase and keep alphabetic tokens of length greater than 1 (regex keeps its 2-plus-letter matches as-is, lowercased). nltk: word_tokenize after ensuring punkt and punkt_tab resources (nltk.download quietly, exceptions suppressed). blingfire: text_to_words then split. sacremoses: MosesTokenizer(lang="en").tokenize(text, return_str=False). spacy: load en_core_web_sm with ner, parser, lemmatizer, tagger and attribute_ruler disabled, falling back to spacy.blank("en") on OSError; keep t.is_alpha tokens. pyonmttok: Tokenizer("conservative", joiner_annotate=False); tokenize returns (tokens, tags) and tokens are used. Any tokenizer exception for a given text yields an empty list.
- decode_bytes tries utf-8-sig, utf-8, cp1252, latin-1 in order; total failure gives "".
- walk: iterative os.scandir stack walk; prune directory names present in dh.SKIP_DIRS; yield only regular non-symlink files; OSError silently ignored.
- Candidate selection: exclude resolved DICT_PATH and JSON_PATH, files whose lowercase suffix is in dh.BINARY_EXT, and sizes of 0 or over MAX_BYTES; sort candidates by size descending; process in mp.Pool(min(8, cpu_count or 1), initializer=_init_worker, initargs=(mode,)) with imap_unordered chunksize 1. process_file: unreadable gives an empty Counter; a NUL byte within the first 8192 bytes gives an empty Counter; otherwise Counter over the decoded text.
- Output: drop words present in SpellChecker().word_frequency.words(). The dictionary file receives alphabetically sorted words joined with newlines plus a final newline only when non-empty, via dh.atomic_write. The JSON file receives one "[word, count]" pair per line at two-space indent (json.dumps ensure_ascii=False, comma between entries) wrapped in brackets, pairs sorted by negative count then word, via atomic_write with trailing_newline=False. Summary prints the labels "Tokenizer:", "Files scanned:", "Unique tokens found:", "Words added to custom dictionary:", "Dictionary written to:", "Word+freq JSON written to:" each padded with spaces so values align at a fixed column.

## Constraints
Shebang; from __future__ import annotations; stdlib argparse, collections, contextlib, json, os, pathlib, re, typing; multiprocessing lazy. Third-party, each imported lazily in its factory or main: nltk, blingfire, sacremoses, spacy, pyonmttok, spellchecker (SpellChecker). dh: BINARY_EXT (binary file extensions), SKIP_DIRS (pruned directory names), atomic_write(path, text, trailing_newline=False) performing an atomic text write without appending an extra newline.
"""

from __future__ import annotations
import argparse
from collections import Counter
import contextlib
import json
import os
from pathlib import Path
import re
from typing import TYPE_CHECKING, Any, Callable, Iterable, Iterator, Sequence

from dh import BINARY_EXT, SKIP_DIRS, atomic_write


CWD = Path.cwd()
DICT_PATH = Path.home() / ".personal_dict"
JSON_PATH = CWD / "word_freq.json"
MAX_BYTES: int = 5 * 1024 * 1024
WORD_RE = re.compile(r"[A-Za-z]{2,}")
_TOKENIZER: Any = None


def _ensure_punkt() -> None:

    import nltk

    for res in ("tokenizers/punkt", "tokenizers/punkt_tab"):
        try:
            nltk.data.find(res)
        except LookupError:
            with contextlib.suppress(Exception):
                nltk.download(res.split("/")[-1], quiet=True)


def _make_regex() -> Callable[..., Any]:

    def tok(text: str) -> list[str]:
        return [m.group().lower() for m in WORD_RE.finditer(text)]

    return tok


def _make_nltk() -> Callable[..., Any]:

    from nltk.tokenize import word_tokenize

    _ensure_punkt()

    def tok(text: str) -> list[str]:
        try:
            return [t.lower() for t in word_tokenize(text) if t.isalpha() and len(t) > 1]
        except Exception:
            return []

    return tok


def _make_blingfire() -> Callable[..., Any]:

    import blingfire

    def tok(text: str) -> list[str]:
        try:
            raw = blingfire.text_to_words(text)
        except Exception:
            return []
        return [w.lower() for w in raw.split() if w.isalpha() and len(w) > 1]

    return tok


def _make_sacremoses() -> Callable[..., Any]:

    from sacremoses import MosesTokenizer

    mt = MosesTokenizer(lang="en")

    def tok(text: str) -> list[str]:
        try:
            toks = mt.tokenize(text, return_str=False)
        except Exception:
            return []
        return [w.lower() for w in toks if w.isalpha() and len(w) > 1]

    return tok


def _make_spacy() -> Callable[..., Any]:

    import spacy

    try:
        nlp = spacy.load("en_core_web_sm", disable=["ner", "parser", "lemmatizer", "tagger", "attribute_ruler"])
    except OSError:
        nlp = spacy.blank("en")

    def tok(text: str) -> list[str]:
        try:
            doc = nlp(text)
        except Exception:
            return []
        return [t.text.lower() for t in doc if t.is_alpha and len(t.text) > 1]

    return tok


def _make_pyonmttok() -> Callable[..., Any]:

    import pyonmttok

    tokenizer = pyonmttok.Tokenizer("conservative", joiner_annotate=False)

    def tok(text: str) -> list[str]:
        try:
            tokens, _ = tokenizer.tokenize(text)
        except Exception:
            return []
        return [w.lower() for w in tokens if w.isalpha() and len(w) > 1]

    return tok


TOKENIZER_FACTORIES: dict[str, Any] = {
    "regex": _make_regex,
    "nltk": _make_nltk,
    "blingfire": _make_blingfire,
    "sacremoses": _make_sacremoses,
    "spacy": _make_spacy,
    "pyonmttok": _make_pyonmttok,
}


def _init_worker(mode: str) -> None:
    global _TOKENIZER
    _TOKENIZER = TOKENIZER_FACTORIES[mode]()


def decode_bytes(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return ""


def walk(root: Path) -> Iterator[Path]:

    stack = [root]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if e.name in SKIP_DIRS:
                                continue
                            stack.append(Path(e.path))
                        elif e.is_file(follow_symlinks=False):
                            yield Path(e.path)
                    except OSError:
                        continue
        except OSError:
            continue


def process_file(path_str: str):

    try:
        data = Path(path_str).read_bytes()
    except OSError:
        return Counter()
    if b"\x00" in data[:8192]:
        return Counter()
    text = decode_bytes(data)
    if not text:
        return Counter()
    return Counter(_TOKENIZER(text))


def write_json_stream(path: Path, pairs: Sequence[tuple[str, int]]) -> None:

    n = len(pairs)
    lines = []
    for i, (w, c) in enumerate(pairs):
        lines.append("  " + json.dumps([w, c], ensure_ascii=False) + ("," if i < n - 1 else ""))
    text = "[\n" + "".join(line + "\n" for line in lines) + "]\n"
    atomic_write(path, text, trailing_newline=False)


def main() -> None:

    import multiprocessing as mp
    from spellchecker import SpellChecker

    parser = argparse.ArgumentParser()
    parser.add_argument("-t", "--tokenizer", choices=tuple(TOKENIZER_FACTORIES), default="nltk")
    args = parser.parse_args()
    skip = {DICT_PATH.resolve(), JSON_PATH.resolve()}
    candidates = []
    for p in walk(CWD):
        try:
            rp = p.resolve()
        except OSError:
            continue
        if rp in skip:
            continue
        if p.suffix.lower() in BINARY_EXT:
            continue
        try:
            size = p.stat().st_size
        except OSError:
            continue
        if size == 0 or size > MAX_BYTES:
            continue
        candidates.append((str(p), size))
    candidates.sort(key=lambda x: -x[1])
    paths = [c[0] for c in candidates]
    counter = Counter()
    if paths:
        procs = min(8, mp.cpu_count() or 1)
        with mp.Pool(processes=procs, initializer=_init_worker, initargs=(args.tokenizer,)) as pool:
            for c in pool.imap_unordered(process_file, paths, chunksize=1):
                counter.update(c)

    spell = SpellChecker()
    known = spell.word_frequency.words()
    custom = {w: c for w, c in counter.items() if w not in known}
    words_sorted = sorted(custom)
    atomic_write(DICT_PATH, "\n".join(words_sorted) + ("\n" if words_sorted else ""))
    pairs = sorted(custom.items(), key=lambda kv: (-kv[1], kv[0]))
    write_json_stream(JSON_PATH, pairs)
    print(f"Tokenizer:                        {args.tokenizer}")
    print(f"Files scanned:                    {len(paths)}")
    print(f"Unique tokens found:              {len(counter)}")
    print(f"Words added to custom dictionary: {len(words_sorted)}")
    print(f"Dictionary written to:            {DICT_PATH}")
    print(f"Word+freq JSON written to:        {JSON_PATH}")


if __name__ == "__main__":
    raise SystemExit(main())
