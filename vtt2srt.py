#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement vtt2srt.py, a Termux script that converts WebVTT subtitle files to SRT format.

## Goal
Given a .vtt file, write an equivalent .srt file next to it with numeric cue counters and comma decimal separators in timestamps.

## Interface
- convert_vtt_to_srt(vtt_content: str) -> str: the pure conversion function; returns the SRT text.
- Script flow: input path from sys.argv[1] (a missing argument raises IndexError); read UTF-8, convert, write to path.with_suffix(".srt") as UTF-8, print "File saved.".
- ; from __future__ import annotations; stdlib pathlib and sys only.

## Behavior
Conversion rules, in order:
- Work on the list of lines. If the first line strips to "WEBVTT", skip it; a file without the header still converts.
- Scan forward, skipping blank lines and any line that does not contain "-->".
- On a line containing "-->" (already stripped): emit the current cue number as a line (counting from 1), then the timestamp with every "." replaced by ",", then the following consecutive non-blank lines verbatim as cue text, then one blank line; increment the counter.
- Cue text lines are kept with their original spacing; timestamps are stripped before conversion.
- Return every emitted line joined with newlines; blank lines between cues guarantee standard SRT block separation. No other validation is performed.
"""

from __future__ import annotations
from pathlib import Path
import sys


def convert_vtt_to_srt(vtt_content: str) -> str:
    lines = vtt_content.splitlines()
    srt_lines = []
    start_index = 0
    if lines and lines[0].strip() == "WEBVTT":
        start_index = 1
    counter = 1
    i = start_index
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        if "-->" in line:
            timestamp = line.replace(".", ",")
            srt_lines.extend((str(counter), timestamp))
            counter += 1
            i += 1
            while i < len(lines) and lines[i].strip():
                srt_lines.append(lines[i])
                i += 1
            srt_lines.append("")
        else:
            i += 1
    return "\n".join(srt_lines)


if __name__ == "__main__":
    fn = Path(sys.argv[1])
    vtt = fn.read_text(encoding="utf-8")
    srt_output = convert_vtt_to_srt(vtt)
    srtfile = fn.with_suffix(".srt")
    srtfile.write_text(srt_output, encoding="utf-8")
    print("File saved.")
