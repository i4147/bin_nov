#!/data/data/com.termux/files/usr/bin/env python

from __future__ import annotations

FILE_NAME: str = "/sdcard/data/quotes/quotes.json"


def display_random_quote() -> None:
    import json
    import random
    from shutil import get_terminal_size
    from pathlib import Path

    from dh import cprint, rainbow

    if not Path(FILE_NAME).exists():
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
    rainbow("\n" + "─" * N + "\n")
    cprint(f"{quote_text}", color=(62, 227, 240))
    cprint(f" — {author_text}", color=(206, 236, 131))
    rainbow("─" * N + "\n")


if __name__ == "__main__":
    display_random_quote()
