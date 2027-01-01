#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement dcode, a stdlib-only Termux CLI that recursively peels encodings off an input string through a bounded best-first search of decoder transformations and ranks the resulting candidates by English-text plausibility, printing or saving the chains.

## Goal
Take a string (argument, file via -i, or stdin), apply every registered decoder to it and to each decoded output up to a configurable depth, score every candidate for English-likeness, and emit the full tree of results either as an indented JSON document or as ranked one-line summaries. Fully offline; runs on Android/Termux with no third-party dependencies.

## Interface
CLI (argparse):
- Positional `string` (nargs "?"): the text to decode.
- `-i` / `--input` (str): read the input from this file (UTF-8, errors ignored).
- `-o` / `--output` (str): write results to this file instead of stdout (JSON mode writes the JSON document; text mode writes the lines joined with newlines).
- `-j` / `--json` (store_true): JSON output.
- `-q` / `--quiet` (store_true): suppress stdout printing (file output still written).
- `-n` / `--no-color` (store_true): disable colored output; the tool never emits ANSI codes, so with plain output this is an accepted no-op.
- `-m` / `--max-depth` (int, default 2): maximum recursion depth.
- `-s` / `--sensitive` (store_true): accepted for sensitive data; the tool never transmits data anywhere (offline), so it must not change output.
- Input resolution order: positional string, else -i file (only if it exists), else stdin when it is not a TTY, else print help and exit 1. Empty input after stripping exits 0 silently. Normal completion exits 0.

Constants and registry:
- `ENGLISH_FREQS`: dict mapping each uppercase letter A-Z to its English frequency percentage (standard values, E 12.02 down to Z 0.07), part of the scoring contract.
- `DECODERS`: module-level list of (name, function) pairs populated by the `register_decoder(name)` decorator; the decorated function is returned unchanged.
- Decoder names in registration order: "base64", "base32", "base16", "base58", "hex", "url", "rot13", "rot47", "atbash", "binary", "html_entities", "unicode_escape", "gzip_zlib", "xor_single".

Functions:
- `calculate_score(text: str) -> float`: 0.0 for empty text or text with no alphabetic characters; otherwise printable_ratio * 100.0 - chi_square * 0.01, where printable counts characters with code 32-126 plus newline, carriage return and tab over the full length, and chi_square is computed over the 26 letters comparing observed uppercase counts against expected counts from ENGLISH_FREQS (expected uses a divisor of 1 when zero).
- `register_decoder(name: str) -> Callable`: decorator appending (name, func) to DECODERS.
- `DecodeNode.__init__(self, text: str, method: str, depth: int, score: float, path: list[str]) -> None`: stores all five attributes; `path` is the ordered list of decoder names applied since the input, empty for the root whose method is "input".
- One decoder per name, each with signature `(s: str) -> list[str]`: every decoder swallows all exceptions and never returns the unchanged input; decoded bytes are decoded as UTF-8 with errors ignored except where noted.
- `search_pipeline(initial_string: str, max_depth: int, quiet: bool, no_color: bool) -> list[DecodeNode]`
- `main() -> None`

Decoder contracts: base64 strips, pads with "=" to a multiple of 4 and tries standard then URL-safe decoding (deduplicated); base32 pads to a multiple of 8 and uses casefold; base16 uses casefold; base58 uses the Bitcoin alphabet, converts to a big integer, pads the hex to even length and unhexlifies; hex strips all non-hexadecimal characters and requires an even length of at least 2; url applies urllib.parse.unquote; rot13 and atbash apply fixed letter translation tables; rot47 rotates printable ASCII 33-126 by 47 modulo 94; binary accepts space-stripped strings of only 0/1 whose length is a multiple of 8 and converts big-endian; html_entities applies html.unescape; unicode_escape encodes to bytes and decodes with the unicode-escape codec; gzip_zlib encodes to latin-1 and tries zlib, gzip, bz2 and lzma decompression in that order, collecting every success; xor_single encodes to latin-1 and tries all 256 single-byte XOR keys, keeping only strict-UTF-8-valid results (this decoder legitimately returns many candidates).

## Behavior and Invariants
- Search: best-first breadth expansion. A visited set seeded with the original string prevents duplicates; the queue is re-sorted by score descending before each pop, the popped node is appended to the results list, and expansion stops for nodes whose depth has reached max_depth. For each decoder (guarded by a blanket try/except), each new non-empty unseen output becomes a DecodeNode with depth+1 and path extended by the decoder name. The returned list includes the root input node first (it was popped first) followed by nodes in best-first order; the root node is included even though it is not a decode result.
- JSON output: a list of objects with keys "text", "method", "depth", "score", "path" (path as an array), serialized with indent=2; written to -o if given, else printed.
- Text output: for each node, a line "[<score to 2 decimals>] (<method path joined with ' -> ', or 'original' when empty>): <text>". In quiet mode the lines are built but not printed; with -o the lines are written joined by newlines (no trailing newline appended).
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, stdlib only (argparse, base64, binascii, bz2, gzip, html, json, lzma, pathlib, re, sys, typing, urllib.parse, zlib), main-guard entry raising SystemExit(main()).

## Known Issues
- The import of urllib.request is dead; the tool must stay fully offline, so drop it.
- search_pipeline accepts quiet and no_color but ignores them: quiet is handled at print time in main, and no_color currently has no effect anywhere. Required behavior: keep -n as the switch that guarantees no ANSI color escape sequences in any output (satisfied by emitting plain text) and keep -s accepted with no behavioral change beyond the offline guarantee.
"""

from __future__ import annotations
import argparse
import base64
import binascii
import bz2
import gzip
import html
import json
import lzma
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Any, Callable
import urllib.parse
import urllib.request
import zlib


ENGLISH_FREQS: dict[str, float] = {
    "E": 12.02,
    "T": 9.10,
    "A": 8.12,
    "O": 7.68,
    "I": 7.31,
    "N": 6.95,
    "S": 6.28,
    "R": 6.02,
    "H": 5.92,
    "D": 4.32,
    "L": 3.98,
    "U": 2.88,
    "C": 2.71,
    "M": 2.61,
    "F": 2.30,
    "Y": 2.11,
    "W": 2.09,
    "G": 2.03,
    "P": 1.82,
    "B": 1.49,
    "V": 1.11,
    "K": 0.69,
    "X": 0.17,
    "Q": 0.11,
    "J": 0.10,
    "Z": 0.07,
}


def calculate_score(text: str) -> float:
    if not text:
        return 0.0
    upper = text.upper()
    total = sum(1 for c in upper if c.isalpha())
    if total == 0:
        return 0.0
    chi_sq = 0.0
    for char, freq in ENGLISH_FREQS.items():
        observed = upper.count(char)
        expected = total * (freq / 100.0)
        chi_sq += ((observed - expected) ** 2) / (expected if expected > 0 else 1)
    printable_ratio = sum(1 for c in text if 32 <= ord(c) < 127 or c in "\n\r\t") / len(text)
    return printable_ratio * 100.0 - chi_sq * 0.01


class DecodeNode:
    def __init__(self, text: str, method: str, depth: int, score: float, path: list[str]) -> None:
        self.text = text
        self.method = method
        self.depth = depth
        self.score = score
        self.path = path


DECODERS: list[tuple[str, Callable[[str], list[str]]]] = []


def register_decoder(name: str) -> Callable[..., Any]:

    def decorator(func: Callable[[str], list[str]]) -> Callable[[str], list[str]]:
        DECODERS.append((name, func))
        return func

    return decorator


@register_decoder("base64")
def decode_base64(s: str) -> list[str]:

    res = []
    clean = s.strip().encode("utf-8")
    try:
        padded = clean + b"=" * (-len(clean) % 4)
        decoded = base64.b64decode(padded).decode("utf-8", errors="ignore")
        if decoded and decoded != s:
            res.append(decoded)
    except Exception:
        pass
    try:
        decoded_url = base64.urlsafe_b64decode(padded).decode("utf-8", errors="ignore")
        if decoded_url and decoded_url != s and decoded_url not in res:
            res.append(decoded_url)
    except Exception:
        pass
    return res


@register_decoder("base32")
def decode_base32(s: str) -> list[str]:

    res = []
    clean = s.strip().encode("utf-8")
    try:
        padded = clean + b"=" * (-len(clean) % 8)
        decoded = base64.b32decode(padded, casefold=True).decode("utf-8", errors="ignore")
        if decoded and decoded != s:
            res.append(decoded)
    except Exception:
        pass
    return res


@register_decoder("base16")
def decode_base16(s: str) -> list[str]:

    res = []
    clean = s.strip().encode("utf-8")
    try:
        decoded = base64.b16decode(clean, casefold=True).decode("utf-8", errors="ignore")
        if decoded and decoded != s:
            res.append(decoded)
    except Exception:
        pass
    return res


@register_decoder("base58")
def decode_base58(s: str) -> list[str]:

    res = []
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    try:
        n = 0
        for char in s.strip():
            if char not in alphabet:
                raise ValueError
            n = n * 58 + alphabet.index(char)
        hx = f"{n:x}"
        if len(hx) % 2 != 0:
            hx = "0" + hx
        decoded = binascii.unhexlify(hx).decode("utf-8", errors="ignore")
        if decoded and decoded != s:
            res.append(decoded)
    except Exception:
        pass
    return res


@register_decoder("hex")
def decode_hex(s: str) -> list[str]:

    res = []
    clean = re.sub(r"[^0-9a-fA-F]", "", s)
    if len(clean) >= 2 and len(clean) % 2 == 0:
        try:
            decoded = binascii.unhexlify(clean).decode("utf-8", errors="ignore")
            if decoded and decoded != s:
                res.append(decoded)
        except Exception:
            pass
    return res


@register_decoder("url")
def decode_url(s: str) -> list[str]:

    res = []
    try:
        decoded = urllib.parse.unquote(s)
        if decoded != s:
            res.append(decoded)
    except Exception:
        pass
    return res


@register_decoder("rot13")
def decode_rot13(s: str) -> list[str]:
    res = []
    try:
        trans = str.maketrans(
            "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
            "nopqrstuvwxyzabcdefghijklmNOPQRSTUVWXYZABCDEFGHIJKLM",
        )
        decoded = s.translate(trans)
        if decoded != s:
            res.append(decoded)
    except Exception:
        pass
    return res


@register_decoder("rot47")
def decode_rot47(s: str) -> list[str]:
    res = []
    try:
        chars = []
        for c in s:
            o = ord(c)
            if 33 <= o <= 126:
                chars.append(chr(33 + ((o - 33 + 47) % 94)))
            else:
                chars.append(c)
        decoded = "".join(chars)
        if decoded != s:
            res.append(decoded)
    except Exception:
        pass
    return res


@register_decoder("atbash")
def decode_atbash(s: str) -> list[str]:
    res = []
    try:
        trans = str.maketrans(
            "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
            "zyxwvutsrqponmlkjihgfedcbaZYXWVUTSRQPONMLKJIHGFEDCBA",
        )
        decoded = s.translate(trans)
        if decoded != s:
            res.append(decoded)
    except Exception:
        pass
    return res


@register_decoder("binary")
def decode_binary(s: str) -> list[str]:

    res = []
    clean = s.strip().replace(" ", "")
    if re.match(r"^[01]+$", clean) and len(clean) % 8 == 0:
        try:
            byte_array = int(clean, 2).to_bytes((len(clean) + 7) // 8, byteorder="big")
            decoded = byte_array.decode("utf-8", errors="ignore")
            if decoded and decoded != s:
                res.append(decoded)
        except Exception:
            pass
    return res


@register_decoder("html_entities")
def decode_html(s: str) -> list[str]:
    res = []
    try:
        decoded = html.unescape(s)
        if decoded != s:
            res.append(decoded)
    except Exception:
        pass
    return res


@register_decoder("unicode_escape")
def decode_unicode(s: str) -> list[str]:
    res = []
    try:
        decoded = s.encode().decode("unicode-escape")
        if decoded != s:
            res.append(decoded)
    except Exception:
        pass
    return res


@register_decoder("gzip_zlib")
def decode_compression(s: str) -> list[str]:

    res = []
    try:
        raw = s.encode("latin-1")
        for algo in [zlib.decompress, gzip.decompress, bz2.decompress, lzma.decompress]:
            try:
                decoded = algo(raw).decode("utf-8", errors="ignore")
                if decoded and decoded != s:
                    res.append(decoded)
            except Exception:
                pass
    except Exception:
        pass
    return res


@register_decoder("xor_single")
def decode_xor_single(s: str) -> list[str]:
    res = []
    try:
        raw = s.encode("latin-1")
        for key in range(256):
            xored = bytes([b ^ key for b in raw])
            try:
                decoded = xored.decode("utf-8", errors="strict")
                if decoded and decoded != s:
                    res.append(decoded)
            except Exception:
                pass
    except Exception:
        pass
    return res


def search_pipeline(initial_string: str, max_depth: int, quiet: bool, no_color: bool) -> list[DecodeNode]:
    visited: set[str] = {initial_string}
    queue: list[DecodeNode] = [DecodeNode(initial_string, "input", 0, calculate_score(initial_string), [])]
    results: list[DecodeNode] = []
    while queue:
        queue.sort(key=lambda x: x.score, reverse=True)
        current = queue.pop(0)
        results.append(current)
        if current.depth >= max_depth:
            continue
        for name, dec_func in DECODERS:
            try:
                outputs = dec_func(current.text)
                for out in outputs:
                    if out not in visited and len(out) > 0:
                        visited.add(out)
                        score = calculate_score(out)
                        new_path = current.path + [name]
                        node = DecodeNode(out, name, current.depth + 1, score, new_path)
                        queue.append(node)
            except Exception:
                pass
    return results


def main() -> None:

    parser = argparse.ArgumentParser()
    parser.add_argument("string", nargs="?", help="String to be decoded")
    parser.add_argument("-i", "--input", help="Read input from file")
    parser.add_argument("-o", "--output", help="Write output to file")
    parser.add_argument("-j", "--json", action="store_true", help="Output results in JSON format")
    parser.add_argument("-q", "--quiet", action="store_true", help="Quiet mode")
    parser.add_argument("-n", "--no-color", action="store_true", help="Disable color output")
    parser.add_argument("-m", "--max-depth", type=int, default=2, help="Maximum recursion depth")
    parser.add_argument("-s", "--sensitive", action="store_true", help="For sensitive data")
    args = parser.parse_args()
    input_str = ""
    if args.string:
        input_str = args.string
    elif args.input:
        if Path(args.input).exists():
            with open(args.input, "r", encoding="utf-8", errors="ignore") as f:
                input_str = f.read()
    elif not sys.stdin.isatty():
        input_str = sys.stdin.read()
    else:
        parser.print_help()
        sys.exit(1)
    input_str = input_str.strip()
    if not input_str:
        sys.exit(0)
    results = search_pipeline(input_str, args.max_depth, args.quiet, args.no_color)
    output_data = []
    for r in results:
        output_data.append({"text": r.text, "method": r.method, "depth": r.depth, "score": r.score, "path": r.path})
    if args.json:
        out_json = json.dumps(output_data, indent=2)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(out_json)
        else:
            print(out_json)
    else:
        lines = []
        for r in results:
            path_str = " -> ".join(r.path) if r.path else "original"
            line = f"[{r.score:.2f}] ({path_str}): {r.text}"
            lines.append(line)
            if not args.quiet:
                print(line)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))


if __name__ == "__main__":
    raise SystemExit(main())
