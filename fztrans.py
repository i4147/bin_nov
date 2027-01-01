#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an offline Persian-English dictionary CLI with exact lookup, prefix listing, fuzzy suggestions, an optional fzf selector, and an interactive readline mode.

## Goal
Load a flat JSON dictionary from ~/dic.json (Persian word to English meaning) and answer queries: single-word translation, prefix listing, typo-tolerant fuzzy search, an fzf picker, or a REPL with tab completion. Exit 0 on success paths; exit 1 on dictionary load failure, lookup miss, or prefix/fuzzy no-match.

## Interface
DICT_FILE declared Final: Path("~/dic.json").expanduser().
- load_dictionary(path: Path) -> tuple[dict[str, str], dict[str, str]]: missing file logs error "Error: Dictionary file {} not found" and sys.exit(1); parse JSON into fa_en with str(key).strip() to str(value).strip(), and en_fa as the inverse mapping; any exception logs the error and sys.exit(1).
- setup_readline(words: Iterable[str]) -> None: sorted word list; a completer returning prefix matches by state index; bind tab to complete; completer delimiters are space, tab, and newline.
- translate(word: str, fa_en, en_fa) -> str | None: fa_en.get(word) or en_fa.get(word).
- fuzzy_search(word: str, all_words: set[str], limit: int = 5, cutoff: float = 0.6) -> list[str]: difflib.get_close_matches.
- fzf_select(all_words: set[str]) -> str | None: when fzf is not on PATH, log warning "fzf not found in PATH. Falling back to normal mode." and return None; otherwise run fzf with arguments --prompt=Select word: , --height=40%, --layout=reverse, --border, feeding all words sorted and newline-joined on stdin; return the stripped stdout, or None when empty or on error (errors logged).
- interactive_mode(fa_en, en_fa) -> None: banner (globe emoji line "Offline Persian ↔ English Translator", a hint that TAB gives suggestions and Ctrl+C exits), prompt "> "; exact match prints a check-mark result; miss prints "Not found. Did you mean: ..." from fuzzy matches or "Not found"; Ctrl+C or EOF prints a goodbye and returns.
- main() -> None. Entry: raise SystemExit(main()).

## CLI contract
Positional word (nargs "*", "Word to translate"), --prefix, --fuzzy, --no-fzf (store_true). loguru configured with logger.remove() then stderr at INFO with bare "{message}" format. Order of handling: when no word, prefix, or fuzzy was given and --no-fzf is absent, run fzf_select; a selection prints "{selected} → {translation}" and exits 0; cancelling while fzf is installed exits 0. --prefix: sorted newline-joined matches then exit 0, else a no-match message naming the prefix and exit 1. --fuzzy: same pattern. word: arguments joined with spaces; a hit prints via faprint and exits 0; a miss prints suggestions via faprint to stderr ("Not found. Did you mean: ...?") or "Not found" on stderr, exit 1. With nothing given, run interactive_mode.

## Known Issues
The prefix and fuzzy no-match messages use printf-style placeholders that are never substituted (the %s stays literal and the argument prints after it). Fixed behavior: messages that actually name the prefix or query. Also setup_readline annotates Iterable without importing it; this only works because annotations are lazy, so the implementation must import Iterable from collections.abc.

## Constraints
; from __future__ import annotations. Stdlib: argparse, difflib (get_close_matches), json, pathlib, readline, shutil, subprocess, sys, typing (Final). Third-party exactly: faprint (faprint(text) prints the string, also accepts a file= keyword; used for translation output), loguru.
"""

from __future__ import annotations
import argparse
from difflib import get_close_matches
import json
from pathlib import Path
import readline
import shutil
import subprocess
import sys
from typing import Final, Iterable

from faprint import faprint
from loguru import logger


logger.remove()
logger.add(sys.stderr, level="INFO", format="{message}")
DICT_FILE: Final[str] = Path("~/dic.json").expanduser()


def load_dictionary(path: Path) -> tuple[dict[str, str], dict[str, str]]:
    if not path.exists():
        logger.error("Error: Dictionary file {} not found", path)
        sys.exit(1)
    try:
        with path.open(encoding="utf-8") as f:
            data = json.load(f)
        fa_en = {str(k).strip(): str(v).strip() for k, v in data.items()}
        en_fa = {v: k for k, v in fa_en.items()}
        return (fa_en, en_fa)
    except Exception as e:
        logger.error("Error loading dictionary: {}", e)
        sys.exit(1)


def setup_readline(words: Iterable[str]) -> None:
    sorted_words = sorted(words)

    def completer(text: str, state: int) -> str | None:
        matches = [w for w in sorted_words if w.startswith(text)]
        return matches[state] if state < len(matches) else None

    readline.set_completer(completer)
    readline.parse_and_bind("tab: complete")
    readline.set_completer_delims(" \t\n")


def translate(word: str, fa_en: dict[str, str], en_fa: dict[str, str]) -> str | None:
    return fa_en.get(word) or en_fa.get(word)


def fuzzy_search(word: str, all_words: set[str], limit: int = 5, cutoff: float = 0.6) -> list[str]:
    return get_close_matches(word, all_words, n=limit, cutoff=cutoff)


def fzf_select(all_words: set[str]) -> str | None:
    if not shutil.which("fzf"):
        logger.warning("fzf not found in PATH. Falling back to normal mode.")
        return None
    try:
        proc = subprocess.run(
            ["fzf", "--prompt=Select word: ", "--height=40%", "--layout=reverse", "--border"],
            input="\n".join(sorted(all_words)),
            text=True,
            capture_output=True,
            check=False,
        )
        selection = proc.stdout.strip()
        return selection if selection else None
    except Exception as e:
        logger.error("fzf execution error: {}", e)
        return None


def interactive_mode(fa_en: dict[str, str], en_fa: dict[str, str]) -> None:
    all_words = set(fa_en) | set(en_fa)
    setup_readline(all_words)
    print("\n🌐 Offline Persian ↔ English Translator")
    print("⌨  TAB for suggestions, Ctrl+C to exit\n")
    while True:
        try:
            word = input("> ").strip()
            if not word:
                continue
            result = translate(word, fa_en, en_fa)
            if result:
                print(f"✅ {result}")
            else:
                matches = fuzzy_search(word, all_words)
                if matches:
                    print(f"❓ Not found. Did you mean: {', '.join(matches)}?")
                else:
                    print("❌ Not found")
        except (KeyboardInterrupt, EOFError):
            print("\n👋 Bye.")
            break


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline Persian ↔ English translator")
    parser.add_argument("word", nargs="*", help="Word to translate")
    parser.add_argument("--prefix", help="List words starting with prefix")
    parser.add_argument("--fuzzy", help="Fuzzy search (typo tolerant)")
    parser.add_argument("--no-fzf", action="store_true", help="Disable interactive fzf selector")
    args = parser.parse_args()
    fa_en, en_fa = load_dictionary(Path(DICT_FILE))
    all_words = set(fa_en) | set(en_fa)
    if not args.no_fzf and (not args.word) and (not args.prefix) and (not args.fuzzy):
        selected = fzf_select(all_words)
        if selected:
            result = translate(selected, fa_en, en_fa)
            print(f"{selected} → {result}")
            sys.exit(0)
        elif shutil.which("fzf"):
            sys.exit(0)
    if args.prefix:
        matches = sorted(w for w in all_words if w.startswith(args.prefix))
        if matches:
            print("\n".join(matches))
            sys.exit(0)
        print("No matches found for prefix: %s", args.prefix)
        sys.exit(1)
    if args.fuzzy:
        matches = fuzzy_search(args.fuzzy, all_words)
        if matches:
            print("\n".join(matches))
            sys.exit(0)
        print("No close matches found for: %s", args.fuzzy)
        sys.exit(1)
    if args.word:
        word = " ".join(args.word).strip()
        result = translate(word, fa_en, en_fa)
        if result:
            faprint(result)
            sys.exit(0)
        else:
            matches = fuzzy_search(word, all_words)
            if matches:
                faprint(f"Not found. Did you mean: {', '.join(matches)}?", file=sys.stderr)
            else:
                print("Not found", file=sys.stderr)
            sys.exit(1)
    interactive_mode(fa_en, en_fa)


if __name__ == "__main__":
    raise SystemExit(main())
