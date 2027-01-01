#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an NLTK extractive summarizer: score sentences of a text file by stemmed word frequency and write the top sentences to a summary file next to the input.

## Interface
- Import side effect: at module import, nltk.download("punkt_tab", quiet=True) and nltk.download("stopwords", quiet=True) must run so first use needs no manual setup.
- _score_sentences(text: str, top_n: int = 5) -> list[str]: sentence split with nltk.tokenize.sent_tokenize; at most top_n sentences returns them unchanged. Otherwise: English stopwords set and PorterStemmer; build an nltk FreqDist over lowercased word_tokenize tokens that are alnum and not stopwords, keyed by stem. A sentence scores the sum of its stemmed frequencies normalized by the maximum frequency. Select the top_n sentence indices with heapq.nlargest and return the sentences in their original order.
- summarize_file(input_path: str | Path, top_n: int = 5) -> Path: a missing input raises FileNotFoundError("Input file not found: <path>"). Read utf-8 errors=replace; empty or whitespace-only text logs the loguru warning "Input file is empty, writing empty summary" and yields no summary lines. Output path is the sibling file <stem>_summary<suffix>; write the newline-joined summary lines utf-8; log "Summary saved to <path>" through loguru logger.info; return the output Path.

## Behavior & Invariants
As a script (main guard): argv[1] is required; absence logs a loguru error with usage "python summarize.py <input_file> [top_n]" and exits 1. Optional argv[2] is parsed as int top_n, default 5. No argparse.

## Constraints
; from __future__ import annotations; stdlib collections/heapq/pathlib/typing/sys; third-party loguru (logger) and nltk (download, corpus.stopwords, probability.FreqDist, stem.PorterStemmer, tokenize).
"""

from __future__ import annotations
from collections import defaultdict
import heapq
from pathlib import Path
from typing import TYPE_CHECKING

from loguru import logger
import nltk


nltk.download("punkt_tab", quiet=True)
nltk.download("stopwords", quiet=True)


def _score_sentences(text: str, top_n: int = 5) -> list[str]:

    from nltk.corpus import stopwords
    from nltk.probability import FreqDist
    from nltk.stem import PorterStemmer
    from nltk.tokenize import sent_tokenize, word_tokenize

    sentences = sent_tokenize(text)
    if len(sentences) <= top_n:
        return sentences

    stop_words = set(stopwords.words("english"))
    ps = PorterStemmer()
    word_freq: FreqDist = FreqDist()

    for sent in sentences:
        words = word_tokenize(sent.lower())
        for w in words:
            if w.isalnum() and w not in stop_words:
                word_freq[ps.stem(w)] += 1

    max_freq = max(word_freq.values(), default=1)

    sent_scores: dict[int, float] = {}
    for i, sent in enumerate(sentences):
        words = word_tokenize(sent.lower())
        score = 0.0
        for w in words:
            if w.isalnum() and w not in stop_words:
                score += word_freq[ps.stem(w)] / max_freq
        sent_scores[i] = score

    top_indices = heapq.nlargest(top_n, sent_scores, key=lambda i: sent_scores[i])
    return [sentences[i] for i in sorted(top_indices)]


def summarize_file(input_path: str | Path, top_n: int = 5) -> Path:

    src = Path(input_path)
    if not src.is_file():
        msg = f"Input file not found: {src}"
        raise FileNotFoundError(msg)

    text = src.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        logger.warning("Input file is empty, writing empty summary")
        summary_lines: list[str] = []
    else:
        summary_lines = _score_sentences(text, top_n)

    out_path = src.with_name(f"{src.stem}_summary{src.suffix}")
    out_path.write_text("\n".join(summary_lines), encoding="utf-8")
    logger.info(f"Summary saved to {out_path}")
    return out_path


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        logger.error("Usage: python summarize.py <input_file> [top_n]")
        raise SystemExit(1)

    input_file = sys.argv[1]
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    summarize_file(input_file, n)
