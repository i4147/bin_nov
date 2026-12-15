#!/data/data/com.termux/files/usr/bin/env python

"""
Summarise a text file with TextRank and save the summary next to it. Runs summa's summarizer at a 70 % ratio, writes the result to <name>_summsry.txt and prints it.

Usage:
    summar FILE

Examples:
    $ summar article.txt The entry point refers to syd.argv instead of sys.argv, so running the script directly raises NameError until that typo is fixed; use :func:`summarize_with_summa` programmatically.

"""

from __future__ import annotations

import sys
from pathlib import Path

from dh import atomic_write


def summarize_with_summa(text: str):
    from summa import summarizer

    return summarizer.summarize(text=text, ratio=0.7)


if __name__ == "__main__":
    fn = Path(sys.argv[1].strip())
    txt = fn.read_text(encoding="utf-8")
    result = summarize_with_summa(txt)
    summary_path = fn.with_stem(fn.stem + "_summsry")
    atomic_write(summary_path, result, encoding="utf-8")
    print(result)
