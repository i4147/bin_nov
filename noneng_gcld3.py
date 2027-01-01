#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement noneng_gcld3.py, a Termux CLI tool that detects the language of every text file below a directory with gcld3 (py3langid fallback) and reports files that are not English.

## Goal
Walk a directory tree, read each non-hidden file as utf-8 (errors ignored), classify its content, and print a table row for every file whose detected language is not "en", showing the path, language, confidence percentage, detector used, and a snippet.

## Interface
Constants: MIN_PROBABILITY: float = 0.5; _detector: a module-level gcld3.NNetLanguageIdentifier configured with min_num_bytes 0 and max_num_bytes 1000.
- @dataclass(frozen=True, slots=True) Detection with fields language: str, probability: float, source: str.
- detect_with_gcld3(text: str) -> Optional[Detection]: FindLanguage; unreliable results or probability below MIN_PROBABILITY give None; any exception gives None; success yields Detection(language, probability, "gcld3").
- detect_with_langid(text: str) -> Optional[Detection]: lazily imported py3langid.classify returns (language, score); wraps in Detection(language, float(score), "py3langid") with exceptions mapped to None.
- detect_language(text: str) -> Detection: gcld3 first, then py3langid, then Detection("unknown", 0.0, "none").
- scan_and_detect(root_dir: str = ".") -> None. Entry under the main guard calls scan_and_detect(".") (no SystemExit).

## Behavior and Invariants
scan_and_detect prints "Scanning directory: {absolute path}", a blank line, a fixed-width header (File Path 40, Language 12, Prob right-aligned 6, Source 10, then Snippet), and a 110-dash rule. os.walk skips directories and files whose names start with a dot. Empty content (after strip) is skipped. Per-file exceptions are swallowed. For non-English detections the row is: path padded to 40, language padded to 12, probability formatted as a whole percent of probability times 100 in a 5-wide field followed by a percent sign, source padded to 10, then the first 40 characters of the content with newlines replaced by spaces and an ellipsis appended when content is longer. The py3langid score is treated as a probability for display purposes.

## Constraints
; from __future__ import annotations. Stdlib: dataclasses, os, pathlib, typing (TYPE_CHECKING, Optional). Third-party: gcld3 (NNetLanguageIdentifier with FindLanguage returning an object with is_reliable, probability, language), py3langid imported lazily (classify).
"""

from __future__ import annotations
from dataclasses import dataclass
import os
from pathlib import Path
from typing import TYPE_CHECKING, Optional

import gcld3


MIN_PROBABILITY: float = 0.5
_detector: gcld3.NNetLanguageIdentifier = gcld3.NNetLanguageIdentifier(min_num_bytes=0, max_num_bytes=1000)


@dataclass(frozen=True, slots=True)
class Detection:
    language: str
    probability: float
    source: str


def detect_with_gcld3(text: str) -> Optional[Detection]:
    try:
        result = _detector.FindLanguage(text)
        if not result.is_reliable or result.probability < MIN_PROBABILITY:
            return None
        return Detection(str(result.language), float(result.probability), "gcld3")
    except Exception:
        return None


def detect_with_langid(text: str) -> Optional[Detection]:

    import py3langid as langid

    try:
        lang, score = langid.classify(text)
        return Detection(str(lang), float(score), "py3langid")
    except Exception:
        return None


def detect_language(text: str) -> Detection:
    primary = detect_with_gcld3(text)
    if primary is not None:
        return primary
    fallback = detect_with_langid(text)
    if fallback is not None:
        return fallback
    return Detection("unknown", 0.0, "none")


def scan_and_detect(root_dir: str = ".") -> None:

    print(f"Scanning directory: {Path(root_dir).absolute()}\n")
    print(f"{'File Path':<40} | {'Language':<12} | {'Prob':>6} | {'Source':<10} | Snippet")
    print("-" * 110)
    for root, dirs, files in os.walk(root_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for file in files:
            if file.startswith("."):
                continue
            file_path = Path(root).joinpath(file)
            try:
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read().strip()
                if not content:
                    continue
                det = detect_language(content)
                if det.language != "en":
                    snippet = content[:40].replace("\n", " ") + ("..." if len(content) > 40 else "")
                    print(
                        f"{file_path:<40} | {det.language:<12} | "
                        f"{det.probability * 100:5.0f}% | {det.source:<10} | {snippet}"
                    )
            except Exception:
                continue


if __name__ == "__main__":
    scan_and_detect(".")
