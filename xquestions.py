#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement xquestions.py, which harvests question sentences from markdown and text files into q.txt, or rewrites every sentence as a question with -m.

## Goal
Scan .md and .txt files under the current directory (recursive, hidden trees excluded), pull out sentences that end in a question mark (Persian ؟ or ASCII ?), dedupe them, and write them one per line to q.txt. With -m every sentence of the corpus is converted into a question instead. Persian text must pass through untouched (UTF-8).

## Interface
Constants:
- OUTPUT: Path = Path("q.txt").
- TEXT_EXT: set of the extensions .txt, .md, .csv, .json, .xml, .html, .htm, .log, .py, .yaml, .yml (declared; collection is limited to .md/.txt, see Behavior).
- TERMINATORS: the characters period, exclamation mark, question mark, Persian question mark U+061F, and ellipsis U+2026.
- SENTENCE_PATTERN: a maximal run of characters other than terminators or line breaks, optionally closed by terminator characters.
- QUESTION_PATTERN: a run of non-terminator, non-newline characters ending with a Persian or ASCII question mark.
- PERSIAN_PATTERN: any codepoint in U+0600 through U+06FF.

Functions:
- rglob(root, pattern="*", skip_dirs=None): the shared helper contract.
- collect_files() -> list[Path]
- read_text(path: Path) -> str | None
- extract_questions(text: str) -> list[str]
- to_question(sentence: str) -> str | None
- convert_sentences(text: str) -> list[str]
- main() -> None; entry raise SystemExit(main()).

Argparse: description "Extract question sentences, or convert all sentences to questions (-m)."; -m/--make-questions store_true.

## Behavior & Invariants
- collect_files: keep only regular entries whose suffix is .md or .txt, with no dot-prefixed path component, excluding a file named q.txt.
- read_text: UTF-8 read; UnicodeDecodeError or OSError yields None and the file is skipped.
- extract_questions: every QUESTION_PATTERN match stripped, empties dropped.
- to_question: strip, then strip trailing terminators, spaces, and tabs; an empty body yields None; append ؟ when the body contains Persian characters, else ?.
- convert_sentences: to_question over every SENTENCE_PATTERN match, dropping Nones.
- Results across all files are deduplicated preserving first occurrence (dict.fromkeys), joined with newlines, and written via dh.atomic_write (UTF-8, atomic rename). Final line: "Wrote {n} questions into {OUTPUT}".

## Constraints
 Stdlib: argparse, fnmatch.fnmatchcase, os, pathlib, re. External dh: atomic_write only. Persian text must survive without encoding loss.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re

from dh import atomic_write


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


OUTPUT: Path = Path("q.txt")

# Text-based file extensions to scan
TEXT_EXT: set[str] = {".txt", ".md", ".csv", ".json", ".xml", ".html", ".htm", ".log", ".py", ".yaml", ".yml"}

TERMINATORS: str = ".!?؟…"

# A sentence is a run of characters up to a sentence terminator or line break,
# plus the terminator(s) that close it.
SENTENCE_PATTERN = re.compile(rf"[^{re.escape(TERMINATORS)}\r\n]+[{re.escape(TERMINATORS)}]*")

# A question is the text since the previous terminator, ending in a question mark.
QUESTION_PATTERN = re.compile(rf"[^{re.escape(TERMINATORS)}\r\n]*[؟?]")

PERSIAN_PATTERN = re.compile(r"[\u0600-\u06FF]")


def collect_files() -> list[Path]:
    files = []
    for path in rglob(Path(), "*"):
        if path.suffix not in {".md", ".txt"}:
            continue
        if not path.is_file():
            continue
        # Skip hidden files and directories such as .git
        if any(part.startswith(".") for part in path.parts):
            continue
        if path.name == OUTPUT.name or path.suffix.lower() not in TEXT_EXT:
            continue
        files.append(path)
    return files


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None


def extract_questions(text: str) -> list[str]:
    matches = (m.group().strip() for m in QUESTION_PATTERN.finditer(text))
    return [m for m in matches if m]


def to_question(sentence: str) -> str | None:
    body = sentence.strip().rstrip(TERMINATORS + " \t")
    if not body:
        return None
    mark = "؟" if PERSIAN_PATTERN.search(body) else "?"
    return body + mark


def convert_sentences(text: str) -> list[str]:
    questions = []
    for m in SENTENCE_PATTERN.finditer(text):
        question = to_question(m.group())
        if question:
            questions.append(question)
    return questions


def main() -> None:

    parser = argparse.ArgumentParser(
        description="Extract question sentences, or convert all sentences to questions (-m)."
    )
    parser.add_argument(
        "-m", "--make-questions", action="store_true", help="convert every sentence in the input files into a question"
    )
    args = parser.parse_args()

    results: list[str] = []

    for path in collect_files():
        text = read_text(path)
        if text is None:
            continue

        if args.make_questions:
            results.extend(convert_sentences(text))
        else:
            results.extend(extract_questions(text))

    # Remove duplicates while preserving order
    results = list(dict.fromkeys(results))

    atomic_write(OUTPUT, "\n".join(results), encoding="utf-8")

    print(f"Wrote {len(results)} questions into {OUTPUT}")


if __name__ == "__main__":
    raise SystemExit(main())
