#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a three-subcommand text-encoding repair kit (to-utf8, probe, unescape) that detects encodings, converts files to UTF-8 in place, and decodes escape sequences.

## Goal

A Termux tool that repairs legacy-encoded text files: detect or accept a source encoding and rewrite files as UTF-8; probe which common encodings strictly decode a file (optionally writing a converted copy); and decode literal unicode/hex/HTML-entity/numeric-code escapes in place or to stdout.

## Interface

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path] (shared walk helper)
- strict_decodings(data: bytes) -> list[str]
- detect_encoding(data: bytes) -> str | None
- convert_one(job: tuple[Path, str | None, bool]) -> tuple[Path, str]
- collect_files(inputs: Sequence[Path]) -> list[Path]
- cmd_to_utf8(args: argparse.Namespace) -> int
- cmd_probe(args: argparse.Namespace) -> int
- decode_hex_escapes(text: str) -> str
- decode_unicode_escapes(text: str) -> str
- decode_code_lines(text: str) -> str
- cmd_unescape(args: argparse.Namespace) -> int
- build_parser() -> argparse.ArgumentParser
- main(argv: Sequence[str] | None = None) -> int

Constants: SAMPLE_SIZE = 100000; COMMON_ENCODINGS ordered tuple (utf-8, utf-8-sig, cp1252, cp1251, cp1256, cp437, cp850, cp866, iso-8859-1, iso-8859-2, iso-8859-5, iso-8859-6, iso-8859-7, iso-8859-8, iso-8859-9, mac_roman, utf-16, utf-32, gbk, big5, shift_jis, euc_jp, euc_kr, latin-1); HEX_ESCAPE, a compiled pattern matching a literal backslash-x prefix followed by exactly two hexadecimal digits; UNESCAPE_KINDS mapping "unicode", "hex", "html", "codes" to the decoders (html is html.unescape).

CLI: description "Encoding detection, UTF-8 conversion and unescaping."; subcommand required (dest command); each subparser sets a handler default resolved by main as int(handler(args)).
- to-utf8: paths nargs="*" type=Path (files or dirs, default .); -f/--from (dest from_encoding, default None, source encoding, default auto-detect); -n/--dry-run; -v/--verbose; -j/--workers type=int default MAX_WORKERS.
- probe: file (type=Path); -p/--preview type=int default 80 (preview chars per encoding); -e/--encoding default None (encoding to use with -o, default first match); -o/--output type=Path default None (write UTF-8 conversion here).
- unescape: files nargs="+" type=Path; -k/--kind choices sorted(UNESCAPE_KINDS) default "unicode" (unicode: backslash-uXXXX and backslash-letter escapes; hex: backslash-xXX; html: entities; codes: bare hex per line); -s/--stdout store_true (print instead of rewriting).
Exit codes: 0 normally; 1 when probe finds no candidate encoding or unescape hits a missing file.

dh usage: MAX_WORKERS (int); atomic_write(path, data, encoding=...) atomic temp-plus-rename file write; is_binary(data) binary-content sniff on bytes.

## Behavior & Invariants

Detection: strict UTF-8 decode wins first; then chardet.detect on the first SAMPLE_SIZE bytes (only a non-empty string result is accepted); otherwise the first COMMON_ENCODINGS entry that decodes the data strictly; None when nothing does. strict_decodings skips UnicodeDecodeError and LookupError.

to-utf8: collect inputs (default cwd) — file arguments taken directly, directories walked with the skip helper and with ".git" excluded from any path part; result is a sorted set; no files -> print "No files found." and rc 0. Each conversion job returns a status line: unreadable -> "error: {exc}"; binary data -> "skipped (binary)"; encoding None -> "failed (encoding undetectable)"; encoding equivalent to utf-8, utf8, or ascii after lowercasing and underscore-to-dash normalization -> "already utf-8"; decode failure -> "failed ({encoding}: {exc})"; otherwise "would convert ({encoding} -> utf-8)" in dry-run or an atomic UTF-8 rewrite plus "converted ({encoding} -> utf-8)". Run in a ProcessPoolExecutor with max(1, workers) via map; print "{path}: {status}" for every line unless it starts with already or skipped and -v is off; count statuses starting with converted or would; final line "Done: {changed} converted / {total} file(s)."

probe: print "{file}: {size} bytes"; with no strict candidates print "No common encoding decodes this file strictly." and rc 1; otherwise per candidate decode with errors="replace", truncate to the preview length, replace newline characters with spaces, and print the encoding left-justified in a 15-character field followed by the repr of the preview. With -o write the chosen decoding (the -e encoding or the first candidate) as UTF-8 via atomic_write and report the destination.

unescape: decode each file's text (read as UTF-8 errors="replace") with the selected kind and either print it verbatim with no added trailing newline (-s) or rewrite the file atomically and print "{path}: decoded ({kind})". Kinds: unicode = encode UTF-8 then decode with the unicode_escape codec; hex = replace each backslash-x escape with chr of its two hex digits; html = html.unescape; codes = per line, a stripped nonblank line parsed as one hexadecimal code becomes chr of it, blank lines stay empty, output rejoined with newlines plus one trailing newline. A missing file prints "Error: file not found: {path}" to stderr and aborts with rc 1.

## Constraints

; from __future__ import annotations. Stdlib: argparse, collections.abc, fnmatch, html, os, pathlib, re, sys, typing; concurrent.futures imported lazily inside cmd_to_utf8. Third parties: chardet (chardet.detect(bytes) -> dict with an "encoding" key) imported lazily; dh as above. Keep the COMMON_ENCODINGS tuple order as the probe preference order.

## Known Issues

detect_encoding must be chardet-optional as documented: put the chardet import inside the guarded block so a missing package falls through to the strict-decode probe instead of raising ImportError out of convert_one.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from fnmatch import fnmatchcase
import html
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Any

from dh import MAX_WORKERS, atomic_write, is_binary


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


SAMPLE_SIZE: int = 100_000
COMMON_ENCODINGS: tuple[str, ...] = (
    "utf-8",
    "utf-8-sig",
    "cp1252",
    "cp1251",
    "cp1256",
    "cp437",
    "cp850",
    "cp866",
    "iso-8859-1",
    "iso-8859-2",
    "iso-8859-5",
    "iso-8859-6",
    "iso-8859-7",
    "iso-8859-8",
    "iso-8859-9",
    "mac_roman",
    "utf-16",
    "utf-32",
    "gbk",
    "big5",
    "shift_jis",
    "euc_jp",
    "euc_kr",
    "latin-1",
)
HEX_ESCAPE: re.Pattern[str] = re.compile(r"\\x([0-9a-fA-F]{2})")


def strict_decodings(data: bytes) -> list[str]:
    """Return common encodings that decode *data* without errors."""
    ok: list[str] = []
    for encoding in COMMON_ENCODINGS:
        try:
            data.decode(encoding)
            ok.append(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return ok


def detect_encoding(data: bytes) -> str | None:
    """Best-guess encoding: strict UTF-8, then chardet, then first strict hit."""
    import chardet

    try:
        data.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        guess: object = chardet.detect(data[:SAMPLE_SIZE]).get("encoding")
        if isinstance(guess, str) and guess:
            return guess
    except ImportError:
        pass
    candidates: list[str] = strict_decodings(data)
    return candidates[0] if candidates else None


def convert_one(job: tuple[Path, str | None, bool]) -> tuple[Path, str]:
    """Convert one file to UTF-8 in place; return (path, status line)."""

    path, source_encoding, dry_run = job
    try:
        data: bytes = path.read_bytes()
    except OSError as exc:
        return path, f"error: {exc}"
    if is_binary(data):
        return path, "skipped (binary)"
    encoding: str | None = source_encoding or detect_encoding(data)
    if encoding is None:
        return path, "failed (encoding undetectable)"
    if encoding.lower().replace("_", "-") in ("utf-8", "utf8", "ascii"):
        return path, "already utf-8"
    try:
        text: str = data.decode(encoding)
    except (UnicodeDecodeError, LookupError) as exc:
        return path, f"failed ({encoding}: {exc})"
    if not dry_run:
        atomic_write(path, text, encoding="utf-8")
    return path, f"{'would convert' if dry_run else 'converted'} ({encoding} -> utf-8)"


def collect_files(inputs: Sequence[Path]) -> list[Path]:
    """Collect files from file/dir arguments."""

    roots: list[Path] = list(inputs) or [Path.cwd()]
    found: set[Path] = set()
    for root in roots:
        if root.is_file():
            found.add(root)
        elif root.is_dir():
            found.update(p for p in rglob(root, "*") if p.is_file() and ".git" not in p.parts)
    return sorted(found)


def cmd_to_utf8(args: argparse.Namespace) -> int:
    """Run the ``to-utf8`` subcommand."""

    from concurrent.futures import ProcessPoolExecutor

    files: list[Path] = collect_files(args.paths)
    if not files:
        print("No files found.")
        return 0
    jobs: list[tuple[Path, str | None, bool]] = [(p, args.from_encoding, args.dry_run) for p in files]
    changed: int = 0
    with ProcessPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for path, status in pool.map(convert_one, jobs):
            changed += 1 if status.startswith(("converted", "would")) else 0
            if args.verbose or not status.startswith(("already", "skipped")):
                print(f"{path}: {status}")
    print(f"Done: {changed} converted / {len(files)} file(s).")
    return 0


def cmd_probe(args: argparse.Namespace) -> int:
    """List encodings that can decode a file (optionally write UTF-8)."""

    data: bytes = args.file.read_bytes()
    candidates: list[str] = strict_decodings(data)
    print(f"{args.file}: {len(data)} bytes")
    if not candidates:
        print("No common encoding decodes this file strictly.")
        return 1
    for encoding in candidates:
        preview: str = data.decode(encoding, errors="replace")[: args.preview].replace("\n", " ")
        print(f"  {encoding:15} {preview!r}")
    if args.output is not None:
        chosen: str = args.encoding or candidates[0]
        atomic_write(args.output, data.decode(chosen), encoding="utf-8")
        print(f"Wrote UTF-8 ({chosen}) to {args.output}")
    return 0


def decode_hex_escapes(text: str) -> str:
    """Turn literal ``\\x41`` sequences into ``A``."""

    def repl(match: re.Match[str]) -> str:
        return chr(int(match.group(1), 16))

    return HEX_ESCAPE.sub(repl, text)


def decode_unicode_escapes(text: str) -> str:
    """Turn literal ``\\u00e9`` / ``\\n`` escapes into real characters."""
    return text.encode("utf-8").decode("unicode_escape")


def decode_code_lines(text: str) -> str:
    """Decode lines that each hold one bare hex code like ``0627``."""
    out: list[str] = []
    for line in text.splitlines():
        code: str = line.strip()
        out.append(chr(int(code, 16)) if code else "")
    return "\n".join(out) + "\n"


UNESCAPE_KINDS: dict[str, Any] = {
    "unicode": decode_unicode_escapes,
    "hex": decode_hex_escapes,
    "html": html.unescape,
    "codes": decode_code_lines,
}


def cmd_unescape(args: argparse.Namespace) -> int:
    """Decode escape sequences / HTML entities in place (or to stdout)."""

    decoder = UNESCAPE_KINDS[args.kind]
    for path in args.files:
        if not path.is_file():
            print(f"Error: file not found: {path}", file=sys.stderr)
            return 1
        result: str = decoder(path.read_text(encoding="utf-8", errors="replace"))
        if args.stdout:
            print(result, end="")
        else:
            atomic_write(path, result, encoding="utf-8")
            print(f"{path}: decoded ({args.kind})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="Encoding detection, UTF-8 conversion and unescaping.")
    sub = parser.add_subparsers(dest="command", required=True)

    tu = sub.add_parser("to-utf8", help="Convert text files to UTF-8 in place")
    tu.add_argument("paths", nargs="*", type=Path, help="Files or dirs (default: .)")
    tu.add_argument("-f", "--from", dest="from_encoding", default=None, help="Source encoding (default: auto-detect)")
    tu.add_argument("-n", "--dry-run", action="store_true")
    tu.add_argument("-v", "--verbose", action="store_true")
    tu.add_argument("-j", "--workers", type=int, default=MAX_WORKERS)
    tu.set_defaults(handler=cmd_to_utf8)

    pr = sub.add_parser("probe", help="Show encodings that decode a file")
    pr.add_argument("file", type=Path)
    pr.add_argument("-p", "--preview", type=int, default=80, help="Preview chars per encoding (default: 80)")
    pr.add_argument("-e", "--encoding", default=None, help="Encoding to use with -o (default: first match)")
    pr.add_argument("-o", "--output", type=Path, default=None, help="Write UTF-8 conversion here")
    pr.set_defaults(handler=cmd_probe)

    un = sub.add_parser("unescape", help="Decode escapes/entities in files")
    un.add_argument("files", nargs="+", type=Path)
    un.add_argument(
        "-k",
        "--kind",
        choices=sorted(UNESCAPE_KINDS),
        default="unicode",
        help="unicode: \\uXXXX/\\n escapes; hex: \\xXX; html: entities; codes: bare hex per line",
    )
    un.add_argument("-s", "--stdout", action="store_true", help="Print instead of rewriting")
    un.set_defaults(handler=cmd_unescape)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
