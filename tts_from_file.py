#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement tts_from_file.py, a Termux tool that reads a text file and speaks it through the termux-tts-speak command in chunks.

## Interface
- def speak_text(text: str) -> None: run termux-tts-speak with the text as its single argument via subprocess.run(check=True); a nonzero exit raises CalledProcessError, not caught here.
- def chunk_text(text: str, max_chars: int = 3000): returns the list of chunk strings.
- def main() -> None; wrapped in raise SystemExit(main()).

## Behavior and invariants
chunk_text walks the text line by line, accumulating lines into a current chunk joined by newlines while the candidate stays within max_chars; when adding a line would exceed the limit, flush the current chunk, then hard-split the oversized line into max_chars-sized slices (each slice becomes its own chunk or seeds the next current chunk) and continue. Each candidate is stripped; blank lines are skipped; a nonempty final chunk is appended; all-blank input yields an empty list.
CLI: at least one argument; otherwise print "Usage: python tts_from_file.py /path/to/file.txt" and exit 1. Missing path: print "File not found: PATH" and exit 1. Read as UTF-8 with errors ignored, chunk, print "Loaded PATH. Total chunks: N", then per chunk print "Speaking chunk i/N (chars=LEN)..." and speak it. A failing speak aborts with a traceback.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib pathlib, subprocess, sys; termux-tts-speak is an external Termux binary, not a Python package.
"""

from __future__ import annotations
from pathlib import Path
import subprocess
import sys


def speak_text(text: str) -> None:
    subprocess.run(["termux-tts-speak", text], check=True)


def chunk_text(text: str, max_chars: int = 3000):
    lines = text.splitlines()
    chunks = []
    current = ""
    for line in lines:
        candidate = (current + "\n" + line).strip() if current else line.strip()
        if not candidate:
            continue
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            while len(line) > max_chars:
                chunks.append(line[:max_chars])
                line = line[max_chars:]
            current = line.strip()
    if current.strip():
        chunks.append(current)
    return chunks


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python tts_from_file.py /path/to/file.txt")
        sys.exit(1)
    path = sys.argv[1]
    path = Path(path)
    if not path.exists():
        print(f"File not found: {path}")
        sys.exit(1)
    text = path.read_text(encoding="utf-8", errors="ignore")
    chunks = chunk_text(text)
    print(f"Loaded {path}. Total chunks: {len(chunks)}")
    for i, chunk in enumerate(chunks, start=1):
        print(f"Speaking chunk {i}/{len(chunks)} (chars={len(chunk)})...")
        speak_text(chunk)


if __name__ == "__main__":
    raise SystemExit(main())
