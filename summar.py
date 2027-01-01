#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement summar.py, a Termux script that summarises a text file with TextRank and saves the summary beside it.

## Goal
Given a text file, run summa's TextRank summarizer at a 70 percent ratio, write the summary to a sibling file named stem plus "_summsry" (that literal suffix, keeping the .txt extension), and print the summary.

## Interface
- Module docstring: purpose, "Usage: summar FILE", and an example line.
- summarize_with_summa(text: str): import summa's summarizer inside; return summarizer.summarize(text=text, ratio=0.7), the extracted summary string.
- "__main__" flow: fn = Path(sys.argv[1].strip()); txt = fn.read_text(encoding="utf-8"); result = summarize_with_summa(txt); summary_path = fn.with_stem(fn.stem + "_summsry"); dh.atomic_write(summary_path, result, encoding="utf-8"); print(result). A missing argument raises IndexError.
- ; from __future__ import annotations; stdlib pathlib and sys plus dh; third-party summa.

## Constraints
dh is a device-side helper lib: atomic_write(path, data, encoding=...) writes text durably (temporary file plus rename). Empty or unsuitable input may yield an empty summary string; it is still written and printed. No other CLI handling: errors such as missing files propagate uncaught.
"""

from __future__ import annotations
from pathlib import Path
import sys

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
