#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Read a text file and speak it on Termux by feeding chunks to termux-tts-speak.

## Interface
- def speak_text(text: str) -> None: run ["termux-tts-speak", text] with check=True (failure raises CalledProcessError).
- def read_text_file(path: str) -> str: a missing file raises FileNotFoundError("error: file not found"); otherwise return the UTF-8 contents.
- def chunk_text(text: str, max_chars=3000): pack whole lines (splitlines) into chunks no longer than max_chars; a line longer than the limit is split only when the buffer is empty (head of max_chars emitted, remainder kept for the next round); each emitted chunk is stripped and empty chunks are dropped.
- def text_file_to_speech(path: str) -> None: read, chunk, and speak each chunk after printing "Speaking chunk {i}/{n}..." (1-based).
Entry: text_file_to_speech("/sdcard/Download/sample.txt") — the default input path is hardcoded; there are no CLI arguments.

## Behavior
Exit 0 after the last chunk; a missing file or a failing TTS call surfaces as an uncaught exception (non-zero exit).

## Constraints
; from __future__ import annotations; stdlib pathlib, subprocess only. termux-tts-speak is the Termux API text-to-speech command, assumed installed.
"""

from __future__ import annotations
from pathlib import Path
import subprocess


def speak_text(text: str) -> None:
    subprocess.run(["termux-tts-speak", text], check=True)


def read_text_file(path: str) -> str:
    path = Path(path)
    if not path.exists():
        msg = "error: file not found"
        raise FileNotFoundError(msg)
    return path.read_text(encoding="utf-8")


def chunk_text(text: str, max_chars=3000):
    chunks = []
    current = ""
    for paragraph in text.splitlines():
        if len(current) + len(paragraph) + 1 > max_chars:
            if current:
                chunks.append(current.strip())
                current = paragraph
            else:
                chunks.append(paragraph[:max_chars])
                current = paragraph[max_chars:]
        else:
            current += paragraph + "\n"
    if current.strip():
        chunks.append(current.strip())
    return chunks


def text_file_to_speech(path: str) -> None:
    text = read_text_file(path)
    chunks = chunk_text(text)
    for i, chunk in enumerate(chunks, start=1):
        print(f"Speaking chunk {i}/{len(chunks)}...")
        speak_text(chunk)


if __name__ == "__main__":
    text_file_to_speech("/sdcard/Download/sample.txt")
