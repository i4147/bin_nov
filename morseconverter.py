#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Morse code file converter CLI: encrypt a text file into Morse code, or decrypt a Morse file back to text.

## Interface
- MORSE_CODE_DICT: standard International Morse mapping for A-Z and 0-9 plus space mapping to "/". REVERSE_MORSE_DICT is its exact inverse.
- text_to_morse(text: str) -> str: uppercase the input; map every known character through the dict; unknown characters pass through unchanged; join the tokens with single spaces.
- morse_to_text(morse: str) -> str: split on single spaces; known codes map back to characters; unknown non-empty tokens pass through; empty tokens are dropped; concatenate with no separator.
- encrypt_file(input_filename, output_filename) -> None and decrypt_file(input_filename, output_filename) -> None: read utf-8, convert, write utf-8; any failure (missing input, decode or write error) exits via sys.exit(1) with no traceback.
- main() -> None: argparse description "Morse Code Encryptor/Decryptor".

## Behavior & Invariants
Positionals input_file ("Input file name") and output_file ("Output file name"). Flags --encrypt ("Encrypt text to Morse code") and --decrypt ("Decrypt Morse code to text"), both store_true. Exactly one mode is required: both flags set exits 1; neither set exits 1. --encrypt runs encrypt_file, --decrypt runs decrypt_file. Word separators encode as "/" and a slash decodes back to a space.

## Constraints
; from __future__ import annotations; stdlib only: argparse, pathlib, sys.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import sys


MORSE_CODE_DICT = {
    "A": ".-",
    "B": "-...",
    "C": "-.-.",
    "D": "-..",
    "E": ".",
    "F": "..-.",
    "G": "--.",
    "H": "....",
    "I": "..",
    "J": ".---",
    "K": "-.-",
    "L": ".-..",
    "M": "--",
    "N": "-.",
    "O": "---",
    "P": ".--.",
    "Q": "--.-",
    "R": ".-.",
    "S": "...",
    "T": "-",
    "U": "..-",
    "V": "...-",
    "W": ".--",
    "X": "-..-",
    "Y": "-.--",
    "Z": "--..",
    "1": ".----",
    "2": "..---",
    "3": "...--",
    "4": "....-",
    "5": ".....",
    "6": "-....",
    "7": "--...",
    "8": "---..",
    "9": "----.",
    "0": "-----",
    " ": "/",
}
REVERSE_MORSE_DICT = {v: k for k, v in MORSE_CODE_DICT.items()}


def text_to_morse(text: str) -> str:
    morse = []
    for char in text.upper():
        if char in MORSE_CODE_DICT:
            morse.append(MORSE_CODE_DICT[char])
        else:
            morse.append(char)
    return " ".join(morse)


def morse_to_text(morse: str) -> str:
    text = []
    morse_chars = morse.split(" ")
    for code in morse_chars:
        if code in REVERSE_MORSE_DICT:
            text.append(REVERSE_MORSE_DICT[code])
        elif code:
            text.append(code)
    return "".join(text)


def encrypt_file(input_filename, output_filename) -> None:
    try:
        content = Path(input_filename).read_text(encoding="utf-8")
        morse_content = text_to_morse(content)
        Path(output_filename).write_text(morse_content, encoding="utf-8")
    except FileNotFoundError:
        sys.exit(1)
    except Exception:
        sys.exit(1)


def decrypt_file(input_filename, output_filename) -> None:
    try:
        morse_content = Path(input_filename).read_text(encoding="utf-8")
        text_content = morse_to_text(morse_content)
        Path(output_filename).write_text(text_content, encoding="utf-8")
    except FileNotFoundError:
        sys.exit(1)
    except Exception:
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Morse Code Encryptor/Decryptor")
    parser.add_argument("input_file", help="Input file name")
    parser.add_argument("output_file", help="Output file name")
    parser.add_argument("--encrypt", action="store_true", help="Encrypt text to Morse code")
    parser.add_argument("--decrypt", action="store_true", help="Decrypt Morse code to text")
    args = parser.parse_args()
    if args.encrypt and args.decrypt:
        sys.exit(1)
    if not args.encrypt and not args.decrypt:
        sys.exit(1)
    if args.encrypt:
        encrypt_file(args.input_file, args.output_file)
    elif args.decrypt:
        decrypt_file(args.input_file, args.output_file)


if __name__ == "__main__":
    raise SystemExit(main())
