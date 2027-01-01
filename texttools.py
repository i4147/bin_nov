#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a five-subcommand text-file sanitizer CLI that removes control and zero-width characters, normalizes lines, collapses exotic whitespace, and rewraps paragraphs to a 120-character maximum with punctuation-aware breaks.

## Goal
Termux CLI (prog "texttools") that edits a single text file in place via five subcommands, each taking one positional filename: clean (drop control characters), normalize-lines (slug-style line normalization), norm-white (replace exotic spaces, remove zero-width characters), reformat-text (sentence-split and rewrap paragraphs, keeping a .bak backup), and reformatext (word-wrap variant with comma-preferring breaks, also keeping a .bak backup). All writes go through the dh atomic_write helper so files are never left half-written.

## Interface
Constants:
- MAX_LEN = 120.
- BREAK_PUNCTS = [",", ";", ":", "?"].
- WS_PATTERN: matches U+00A0, U+2000 through U+200F, U+2028, U+2029, U+202F, U+205F, U+3000, and U+FEFF.
- ZW_PATTERN: matches U+200B through U+200D and U+FEFF.
- SENT_PATTERN: matches runs of characters without "." or "!" terminated by "." or "!" (multiline + dotall flags), used by reformat-text.
- PARA_SPLIT: matches a blank-line paragraph break (a newline, optional whitespace, newline).
- SENT_SPLIT: splits after ".", "?", or "!" followed by whitespace, with negative lookbehinds that avoid splitting inside abbreviations like single-letter initials or letter-dot-letter-dot patterns; used by reformatext.

Functions (each cmd_* takes argparse.Namespace and returns int):
- _clean_file(filename: Path) -> None and cmd_clean: read as UTF-8; keep every character whose Unicode category does not start with "C", except that newline, carriage return, and tab are always kept; write back atomically and print "Successfully cleaned: <path>"; missing file prints "Error: The file '<path>' was not found."; any other failure prints "An error occurred: <e>". cmd_clean always returns 0.
- _normalize_line(line: str) -> str: NFKC normalize; drop non-printable characters; drop all punctuation-category characters (category starting with P); casefold; join whitespace-separated tokens with underscores.
- _normalize_file_in_place(path: Path) -> None: read with newline preservation, apply _normalize_line to every line (trailing newline stripped first, one newline appended), write atomically with trailing_newline=False (exact content, no added final newline).
- cmd_normalize_lines: missing file prints "Error: not a file: <path>" to stderr, return 1; UnicodeDecodeError prints "Error: <path> is not valid UTF-8." to stderr, return 1; success 0.
- _normalize_white_space(input_path: Path) -> None: read UTF-8 ignoring errors, WS_PATTERN matches become a single space, ZW_PATTERN matches are deleted, atomic write.
- cmd_norm_white: missing file prints "Error: file '<path>' does not exist." to stderr, return 1; success 0 (no stdout message).
- _split_sentences(text: str) -> list[str]: SENT_PATTERN findall, stripped, empties dropped.
- _break_long_sentence(sentence: str, max_len: int = MAX_LEN) -> list[str]: repeatedly cut sentences longer than max_len at the rightmost BREAK_PUNCTS character found in the leading max_len window (or at exactly max_len when no break character exists), stripping each part; the final remainder is appended when nonempty.
- _restructure_paragraph(paragraph: str) -> str: sentences split then long-broken, joined with newlines.
- _restructure_file(path: Path) -> None: first write a backup at "<name><suffix>.bak" containing the original text (errors ignored on read), then split the stripped text into paragraphs with PARA_SPLIT, restructure each, join paragraphs with blank lines, and append a final newline; writes are atomic.
- cmd_reformat_text: missing file prints "Error: file '<path>' does not exist." (stdout, not stderr), return 1; success 0.
- _restructure_text_file(path: Path) -> None: missing file prints "Error: File not found at <path>" and returns; read UTF-8 (read errors print "Error reading file <path>: <e>" and return); write the .bak backup and print "Backup created at: <bak>" (backup failure prints "Error creating backup file <bak>: <e>" and aborts); split content on literal double-newline paragraphs; empty paragraphs stay as empty lines; split sentences with SENT_SPLIT and greedy word-wrap to MAX_LEN where a line that would overflow first tries to break after the last word ending with a comma (keeping that comma word on the current line and carrying the rest over), otherwise breaks before the new word; join everything with newlines, atomic write, print "File successfully restructured: <path>" or "Error writing to file <path>: <e>".
- cmd_reformatext: always returns 0, even when the file is missing.
- build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int: parser with prog "texttools", REQUIRED subcommand (dest "command"); each of clean, normalize-lines, norm-white, reformat-text, reformatext takes positional filename and binds its cmd function; main returns int(args.func(args)); KeyboardInterrupt prints "Operation cancelled by user" (preceded by a blank line) and returns 130. __main__ guard: raise SystemExit(main()).

## Behavior & Invariants
- Every subcommand operates destructively in place on the given file; reformat-text and reformatext always create the .bak backup BEFORE modifying the file, and the backup step failing prevents modification.
- normalize-lines is intentionally aggressive (punctuation removal, casefolding, underscore joining); keep that behavior.
- Exit codes: 0 on success or handled clean errors, 1 for file-missing/decode errors in normalize-lines and norm-white, 1 for missing file in reformat-text, 130 on Ctrl-C. clean and reformatext mask their failures as 0.
- All file writes must be atomic (temp plus rename via dh.atomic_write).

## Constraints
- Shebang exactly: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Third-party dep: dh (device-side helper exporting atomic_write(path, data, encoding="utf-8", trailing_newline=True) performing temp-file-and-rename; the trailing_newline=False form must reproduce content byte-for-byte without appending a newline).
- Stdlib: argparse, pathlib, re, sys, typing, unicodedata.
- The two reflow variants must remain separate implementations as specified: reformat-text uses regex sentence splitting with break-punctuation cutting; reformatext uses the lookbehind sentence splitter with word-accumulation wrapping and comma-preferring overflow handling. The comma-break carry-over logic (remainder plus the pending word continue on the next line) must match the described algorithm exactly.

## Spec Gaps
- norm-white and reformat-text print no success message in the original; success is silent apart from the return code. Preserve that.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Final, Sequence
import unicodedata

from dh import atomic_write


MAX_LEN: Final[int] = 120
BREAK_PUNCTS: Final[list[str]] = [",", ";", ":", "?"]
WS_PATTERN: Final[re.Pattern[str]] = re.compile(r"[\u00A0\u2000-\u200F\u2028\u2029\u202F\u205F\u3000\uFEFF]")
ZW_PATTERN: Final[re.Pattern[str]] = re.compile(r"[\u200B-\u200D\uFEFF]")
SENT_PATTERN: Final[re.Pattern[str]] = re.compile(r"[^.!]+[.!]", re.MULTILINE | re.DOTALL)
PARA_SPLIT: Final[re.Pattern[str]] = re.compile(r"\n\s*\n", re.MULTILINE)
SENT_SPLIT: Final[re.Pattern[str]] = re.compile(r"(?<!\w\.\w.)(?<![A-Z][a-z]\.)(?<=\.|\?|!)\s+")


def _clean_file(filename: Path) -> None:

    try:
        text = filename.read_text(encoding="utf-8")
        cleaned = "".join(ch for ch in text if unicodedata.category(ch)[0] != "C" or ch in "\n\r\t")
        atomic_write(filename, cleaned, encoding="utf-8")
        print(f"Successfully cleaned: {filename}")
    except FileNotFoundError:
        print(f"Error: The file '{filename}' was not found.")
    except Exception as e:
        print(f"An error occurred: {e}")


def cmd_clean(args: argparse.Namespace) -> int:

    _clean_file(Path(args.filename))
    return 0


def _normalize_line(line: str) -> str:

    text = unicodedata.normalize("NFKC", line)
    text = "".join(ch for ch in text if ch.isprintable())
    text = "".join(ch for ch in text if not unicodedata.category(ch).startswith("P"))
    text = text.casefold()
    text = "_".join(text.split())
    return text


def _normalize_file_in_place(path: Path) -> None:

    with path.open("r", encoding="utf-8", newline="") as source:
        text = "".join(_normalize_line(line.rstrip("\n")) + "\n" for line in source)
    atomic_write(path, text, trailing_newline=False)


def cmd_normalize_lines(args: argparse.Namespace) -> int:

    input_path = Path(args.filename)
    if not input_path.is_file():
        print(f"Error: not a file: {input_path}", file=sys.stderr)
        return 1
    try:
        _normalize_file_in_place(input_path)
    except UnicodeDecodeError:
        print(f"Error: {input_path} is not valid UTF-8.", file=sys.stderr)
        return 1
    return 0


def _normalize_white_space(input_path: Path) -> None:

    text = input_path.read_text(encoding="utf-8", errors="ignore")
    cleaned = WS_PATTERN.sub(" ", text)
    cleaned = ZW_PATTERN.sub("", cleaned)
    atomic_write(input_path, cleaned, encoding="utf-8")


def cmd_norm_white(args: argparse.Namespace) -> int:

    path = Path(args.filename)
    if not path.is_file():
        print(f"Error: file '{path}' does not exist.", file=sys.stderr)
        return 1
    _normalize_white_space(path)
    return 0


def _split_sentences(text: str) -> list[str]:
    sentences = SENT_PATTERN.findall(text)
    return [s.strip() for s in sentences if s.strip()]


def _break_long_sentence(sentence: str, max_len: int = MAX_LEN) -> list[str]:
    parts: list[str] = []
    while len(sentence) > max_len:
        break_pos = -1
        window = sentence[:max_len]
        for p in BREAK_PUNCTS:
            pos = window.rfind(p)
            break_pos = max(break_pos, pos)
        if break_pos < 0:
            break_pos = max_len
        parts.append(sentence[: break_pos + 1].strip())
        sentence = sentence[break_pos + 1 :].strip()
    if sentence:
        parts.append(sentence.strip())
    return parts


def _restructure_paragraph(paragraph: str) -> str:
    sentences = _split_sentences(paragraph)
    lines: list[str] = []
    for s in sentences:
        lines.extend(_break_long_sentence(s, MAX_LEN))
    return "\n".join(lines)


def _restructure_file(path: Path) -> None:

    backup = path.with_suffix(path.suffix + ".bak")
    text = path.read_text(encoding="utf-8", errors="ignore")
    atomic_write(backup, text, encoding="utf-8")
    paragraphs = PARA_SPLIT.split(text.strip())
    new_paragraphs = [_restructure_paragraph(p) for p in paragraphs]
    new_text = "\n\n".join(new_paragraphs) + "\n"
    atomic_write(path, new_text, encoding="utf-8")


def cmd_reformat_text(args: argparse.Namespace) -> int:

    file_arg = Path(args.filename)
    if not file_arg.exists():
        print(f"Error: file '{file_arg}' does not exist.")
        return 1
    _restructure_file(file_arg)
    return 0


def _restructure_text_file(path: Path) -> None:

    if not path.is_file():
        print(f"Error: File not found at {path}")
        return
    try:
        content = path.read_text(encoding="utf-8")
    except Exception as e:
        print(f"Error reading file {path}: {e}")
        return
    bak_path = path.with_suffix(path.suffix + ".bak")
    try:
        atomic_write(bak_path, content, encoding="utf-8")
        print(f"Backup created at: {bak_path}")
    except Exception as e:
        print(f"Error creating backup file {bak_path}: {e}")
        return
    restructured_lines: list[str] = []
    paragraphs = content.split("\n\n")
    for paragraph in paragraphs:
        if not paragraph.strip():
            restructured_lines.append("")
            continue
        sentences = SENT_SPLIT.split(paragraph)
        for sentence in sentences:
            if not sentence.strip():
                continue
            processed_sentence_parts: list[str] = []
            current_line_length = 0
            current_line_words: list[str] = []
            words = sentence.split()
            for word in words:
                potential_line_length = current_line_length + len(word) + (1 if current_line_words else 0)
                if potential_line_length > MAX_LEN and current_line_length > 0:
                    break_point = -1
                    for i, w in enumerate(current_line_words):
                        if w.endswith(","):
                            break_point = i
                    if break_point != -1:
                        processed_sentence_parts.append(" ".join(current_line_words[: break_point + 1]))
                        current_line_words = current_line_words[break_point + 1 :]
                        current_line_length = len(" ".join(current_line_words))
                    else:
                        processed_sentence_parts.append(" ".join(current_line_words))
                        current_line_words = [word]
                        current_line_length = len(word)
                else:
                    current_line_words.append(word)
                    current_line_length = potential_line_length
            if current_line_words:
                processed_sentence_parts.append(" ".join(current_line_words))
            restructured_lines.extend(processed_sentence_parts)
    try:
        atomic_write(path, "\n".join(restructured_lines), encoding="utf-8")
        print(f"File successfully restructured: {path}")
    except Exception as e:
        print(f"Error writing to file {path}: {e}")


def cmd_reformatext(args: argparse.Namespace) -> int:

    path = Path(args.filename)
    _restructure_text_file(path)
    return 0


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(prog="texttools")
    sub = parser.add_subparsers(dest="command", required=True)
    p_clean = sub.add_parser("clean")
    p_clean.add_argument("filename")
    p_clean.set_defaults(func=cmd_clean)
    p_norm = sub.add_parser("normalize-lines")
    p_norm.add_argument("filename")
    p_norm.set_defaults(func=cmd_normalize_lines)
    p_ws = sub.add_parser("norm-white")
    p_ws.add_argument("filename")
    p_ws.set_defaults(func=cmd_norm_white)
    p_ref = sub.add_parser("reformat-text")
    p_ref.add_argument("filename")
    p_ref.set_defaults(func=cmd_reformat_text)
    p_rex = sub.add_parser("reformatext")
    p_rex.add_argument("filename")
    p_rex.set_defaults(func=cmd_reformatext)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        print("\nOperation cancelled by user")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
