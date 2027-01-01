#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a text scanner that converts declarative sentences in text files into questions and writes the collected questions to qmade.txt.

## Goal

Walk the current directory tree, read all text-ish files (by extension), split them into sentences, mechanically transform each declarative sentence into an interrogative form, deduplicate, and atomically write every generated question, one per line, to qmade.txt in the current directory. Termux/Android CLI; importable.

## Interface

Constants: EXTENSIONS = {".txt", ".md", ".csv", ".json", ".xml", ".html", ".htm", ".log"} (matched case-insensitively); AUXILIARIES = tuple of "is", "are", "am", "was", "were", "has", "have", "had", "can", "could", "will", "would", "shall", "should", "may", "might", "must".

- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive fnmatch matcher; skips symlinks and the standard heavy skip-dir set (_RGLIB_SKIP_DIRS: VCS dirs, caches, venvs, node_modules, site-packages, build/dist/target, editor dirs); silently tolerates unreadable directories; patterns containing a slash delegate to pathlib rglob; the root itself is never returned.
- to_question(sentence: str) -> str | None: transform one sentence, or None when no question should be produced. Rules in order:
  1. Strip the sentence; empty yields None; a sentence already ending in "?" yields None.
  2. Strip trailing runs of ".", "!", and ";" then re-strip; empty yields None.
  3. If the first word (lowercased) is in AUXILIARIES, or the first word ends with a negation/contraction suffix ("n't", "'re", "'ve", "'ll", "'d"), invert by lowercasing the sentence's first character and appending "?". (Example shape: "Is it ready?" from "Is it is ready"-style input is not intended; the rule is purely mechanical: first word fronted is already in position.)
  4. Else, if the sentence has at least two words and the second word is a known irregular past verb (went, came, saw, made, took, gave, found, knew, bought, wrote, ate, ran, spoke) or any word ending in "ed", prefix "Did " to the sentence with its first character lowercased and append "?".
  5. Else, if the sentence has at least two words and the second word (lowercased) ends in "s" or "es" but is not "is", "has", or "does", produce "Does {subject} {rest}?" where subject is the first word and rest is the remainder of the sentence joined by single spaces.
  6. Fallback: "Is it true that {sentence with first character lowercased}?".
- main() -> None: scan rglob of the current directory for files; skip non-files, the output file qmade.txt itself, and files whose suffix is not in EXTENSIONS. Read each as UTF-8, silently skipping files that raise UnicodeDecodeError or OSError. Split text into sentences with a regex that cuts after ".", "!", or "?" followed by whitespace. Convert each sentence with to_question, collecting non-None results in encounter order. Deduplicate preserving first occurrence. Atomically write the questions joined with newlines to qmade.txt via dh.atomic_write (UTF-8). Print "Converted {n} sentences." then "Saved to qmade.txt". Entry point: raise SystemExit(main()) under the main guard.

## Behavior & Invariants

- The transformation is a deterministic mechanical heuristic: no parsing beyond tokenization; every rule is prefix- or suffix-based as listed.
- Only whole sentences ending in sentence punctuation feed the pipeline; sentences already interrogative are never duplicated or altered.
- Output is stable across runs for the same input tree (same scan order, same dedupe policy).
- The output file always exists after a successful run, even when zero questions were produced (empty content).

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: fnmatch, os, pathlib, re. Third-party: dh (atomic_write(path, text, encoding=...) writing files atomically).
- No argparse; no command-line options.

## Spec Gaps

- Sentence splitting intentionally treats any punctuation-terminated run as a sentence; behavior for abbreviations, quotes, and multiline constructs is unspecified and follows mechanically from the split rule.
"""

from __future__ import annotations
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


EXTENSIONS: set[str] = {".txt", ".md", ".csv", ".json", ".xml", ".html", ".htm", ".log"}

AUXILIARIES: tuple[str, ...] = (
    "is",
    "are",
    "am",
    "was",
    "were",
    "has",
    "have",
    "had",
    "can",
    "could",
    "will",
    "would",
    "shall",
    "should",
    "may",
    "might",
    "must",
)


def to_question(sentence: str) -> str | None:

    sentence = sentence.strip()

    if not sentence:
        return None

    if sentence.endswith("?"):
        return None

    sentence = re.sub(r"[.!;]+$", "", sentence).strip()

    if not sentence:
        return None

    words = sentence.split()
    first = words[0].lower()

    if first in AUXILIARIES:
        return sentence[0].lower() + sentence[1:] + "?"

    if first.endswith(("n't", "'re", "'ve", "'ll", "'d")):
        return sentence[0].lower() + sentence[1:] + "?"

    if len(words) >= 2:
        subject = words[0]
        verb = words[1]

        if verb.lower() in {
            "went",
            "came",
            "saw",
            "made",
            "took",
            "gave",
            "found",
            "knew",
            "bought",
            "wrote",
            "ate",
            "ran",
            "spoke",
        }:
            return f"Did {sentence[0].lower() + sentence[1:]}?"

        if verb.lower().endswith("ed"):
            return f"Did {sentence[0].lower() + sentence[1:]}?"

    if len(words) >= 2:
        verb = words[1].lower()

        if verb.endswith(("s", "es")) and verb not in {"is", "has", "does"}:
            subject = words[0]
            rest = " ".join(words[1:])
            return f"Does {subject} {rest}?"

    return "Is it true that " + sentence[0].lower() + sentence[1:] + "?"


def main() -> None:

    results = []

    for path in rglob(Path(), "*"):
        if not path.is_file():
            continue
        if path.name == "qmade.txt":
            continue

        if path.suffix.lower() not in EXTENSIONS:
            continue

        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue

        sentences = re.split(r"(?<=[.!?])\s+", text)

        for sentence in sentences:
            question = to_question(sentence)

            if question:
                results.append(question)

    results = list(dict.fromkeys(results))

    atomic_write(Path("qmade.txt"), "\n".join(results), encoding="utf-8")

    print(f"Converted {len(results)} sentences.")
    print("Saved to qmade.txt")


if __name__ == "__main__":
    raise SystemExit(main())
