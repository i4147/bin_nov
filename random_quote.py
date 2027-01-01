#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that prints one random quote from a local JSON collection, framed for the terminal.

## Goal
Show a randomly chosen quote and author from /sdcard/data/quotes/quotes.json inside horizontal rules sized to the terminal, with colored blinking text.

## Interface
- Module constant FILE_NAME = "/sdcard/data/quotes/quotes.json".
- def display_random_quote(): no parameters, returns None.
- CLI: no arguments; the main guard calls display_random_quote().

## Behavior & Invariants
- If the file is missing, the JSON is unparseable, or the list is empty, exit silently without output.
- Pick one entry with random.choice; the "quote" field defaults to "No quote content." and the "author" field defaults to "Unknown Author" when absent.
- Output layout: a leading blank line; a rule of U+2500 box characters repeated to the terminal width from shutil.get_terminal_size()[0]; the quote in double quotes rendered with ANSI SGR 5;96 (blink bright cyan) followed by SGR 0 reset; the author line, an em-dash then two spaces, rendered with ANSI SGR 5;94 (blink bright blue) followed by reset; a closing rule and a trailing blank line.

## Constraints
Stdlib only: json, os, random, shutil.get_terminal_size.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
import json
import os
import random
from shutil import get_terminal_size


FILE_NAME = "/sdcard/data/quotes/quotes.json"


def display_random_quote():
    if not os.path.exists(FILE_NAME):
        return
    with open(FILE_NAME, "r", encoding="utf-8") as f:
        try:
            quotes = json.load(f)
        except json.JSONDecodeError:
            return
    if not quotes:
        return
    selected = random.choice(quotes)
    quote_text = selected.get("quote", "No quote content.")
    author_text = selected.get("author", "Unknown Author")
    N = get_terminal_size()[0]
    print("\n" + "─" * N)
    print(f'\033[5;96m"{quote_text}"\033[0m')
    print(f"\033[5;94m  — {author_text}\033[0m")
    print("─" * N + "\n")


if __name__ == "__main__":
    display_random_quote()
