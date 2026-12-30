#!/data/data/com.termux/files/usr/bin/env python

"""
Convert declarative sentences found in text files into questions written to qmade.txt.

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
