#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a line-range comment and uncomment tool that picks the correct comment tokens per file extension and supports token override, undo, dry-run, stdout and backup modes.

## Goal
cout2 comment FILE START [END] with its options comments or uncomments the 1-based line range START..END (default end of file) using the language-appropriate token, preserving indentation and line endings, and writes the file back atomically.

## Interface
- DEFAULT_COMMENT = "#"; COMMENT_TOKENS maps lowercase suffixes to (open, close) pairs: .py .sh .bash .yaml .yml .toml .rb .pl to (#, empty); .js .ts .cpp .cc .c .h .cs .java .go .rs to (//, empty); .lua .sql to (--, empty); .vim to (double-quote, empty); .html to (<!--, -->); .css to (/*, */).
- tokens_for(path: Path, override: str | None) -> tuple[str, str]: an override wins as (override, empty); otherwise the lowercased suffix is looked up; an unknown suffix prints "warning: unknown extension {suffix!r}, using '#'" to stderr and falls back to DEFAULT_COMMENT.
- comment_line(line, open_token, close_token) -> str: blank lines and lines already starting (after indentation) with the open token pass through unchanged; otherwise indent + token + space + body with the original trailing newline preserved and, when a close token exists, a space plus the close token appended.
- uncomment_line(line, open_token, close_token) -> str: only lines whose content starts with the open token change; the token, one following space and the trailing newline are removed; when a close token exists and the body ends with it, the close token and trailing spaces go too; indentation is preserved.
- process_lines(lines: list[str], start: int, end: int | None, open_token, close_token, undo: bool) -> int: applies the transformer over indices start-1 through (len(lines) when end is None else min(end, len(lines))), returning the number of changed lines.
- cmd_comment(args: argparse.Namespace) -> int; build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int; entry raises SystemExit(main()).
- dh helper: atomic_write(path, text, encoding="utf-8") replaces the file content atomically (temporary file plus rename).

## Behavior & Invariants
- Parser: description "Comment/uncomment a line range in a file."; a required subcommand comment (dest command) whose positionals are file (type Path), start (int, "First line (1-based)") and end (nargs ?, int, default None, "Last line (default: EOF)"); flags -t/--token (default None), -u/--undo, -n/--dry-run, -s/--stdout, -b/--backup, all store_true except the token; the subcommand is wired via set_defaults(handler=cmd_comment) and main returns int(args.handler(args)).
- cmd_comment: a missing file prints "Error: file not found: {path}" to stderr and returns 1; start < 1 or end < start prints "Error: lines are 1-based and end must be >= start." and returns 2; the file is read UTF-8 with errors ignored and split into lines keeping their ends; a start beyond the file length prints an exceeds-file-length error and returns 1.
- --stdout prints the joined lines without adding a trailing newline and returns 0; --dry-run prints "Would change {N} line(s) in {path} using {token!r}." and returns 0; --backup copies the original to the path with .bak appended after the existing suffix via shutil.copy2 before writing; otherwise the result is written with atomic_write and "Commented|Uncommented {N} line(s) in {path} using {token!r}." prints; return 0.

## Constraints
Shebang line: #!/data/data/com.termux/files/usr/bin/env python. Must include from __future__ import annotations. Stdlib: argparse, collections.abc, pathlib, shutil, sys, typing. Third-party: dh, only atomic_write.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from pathlib import Path
import shutil
import sys
from typing import TYPE_CHECKING

from dh import atomic_write


DEFAULT_COMMENT: str = "#"
COMMENT_TOKENS: dict[str, tuple[str, str]] = {
    ".py": ("#", ""),
    ".sh": ("#", ""),
    ".bash": ("#", ""),
    ".yaml": ("#", ""),
    ".yml": ("#", ""),
    ".toml": ("#", ""),
    ".rb": ("#", ""),
    ".pl": ("#", ""),
    ".js": ("//", ""),
    ".ts": ("//", ""),
    ".cpp": ("//", ""),
    ".cc": ("//", ""),
    ".c": ("//", ""),
    ".h": ("//", ""),
    ".cs": ("//", ""),
    ".java": ("//", ""),
    ".go": ("//", ""),
    ".rs": ("//", ""),
    ".lua": ("--", ""),
    ".sql": ("--", ""),
    ".vim": ('"', ""),
    ".html": ("<!--", "-->"),
    ".css": ("/*", "*/"),
}


def tokens_for(path: Path, override: str | None) -> tuple[str, str]:

    if override:
        return override, ""
    found: tuple[str, str] | None = COMMENT_TOKENS.get(path.suffix.lower())
    if found is None:
        print(f"warning: unknown extension {path.suffix!r}, using {DEFAULT_COMMENT!r}", file=sys.stderr)
        return DEFAULT_COMMENT, ""
    return found


def comment_line(line: str, open_token: str, close_token: str) -> str:
    stripped: str = line.lstrip()
    if not stripped or stripped.startswith(open_token):
        return line
    indent: str = line[: len(line) - len(stripped)]
    ending: str = "\n" if stripped.endswith("\n") else ""
    body: str = stripped.rstrip("\n")
    closer: str = f" {close_token}" if close_token else ""
    return f"{indent}{open_token} {body}{closer}{ending}"


def uncomment_line(line: str, open_token: str, close_token: str) -> str:
    stripped: str = line.lstrip()
    if not stripped.startswith(open_token):
        return line
    indent: str = line[: len(line) - len(stripped)]
    body: str = stripped[len(open_token) :].removeprefix(" ").rstrip("\n")
    ending: str = "\n" if stripped.endswith("\n") else ""
    if close_token and body.rstrip().endswith(close_token):
        body = body.rstrip()[: -len(close_token)].rstrip()
    return f"{indent}{body}{ending}"


def process_lines(lines: list[str], start: int, end: int | None, open_token: str, close_token: str, undo: bool) -> int:
    last: int = len(lines) if end is None else min(end, len(lines))
    changed: int = 0
    for index in range(start - 1, last):
        new: str = (uncomment_line if undo else comment_line)(lines[index], open_token, close_token)
        if new != lines[index]:
            lines[index] = new
            changed += 1
    return changed


def cmd_comment(args: argparse.Namespace) -> int:

    path: Path = args.file
    if not path.is_file():
        print(f"Error: file not found: {path}", file=sys.stderr)
        return 1
    if args.start < 1 or (args.end is not None and args.end < args.start):
        print("Error: lines are 1-based and end must be >= start.", file=sys.stderr)
        return 2
    lines: list[str] = path.read_text(encoding="utf-8", errors="ignore").splitlines(keepends=True)
    if args.start > len(lines):
        print(f"Error: start line {args.start} exceeds file length ({len(lines)} lines).", file=sys.stderr)
        return 1
    open_token, close_token = tokens_for(path, args.token)
    changed: int = process_lines(lines, args.start, args.end, open_token, close_token, args.undo)
    verb: str = "Uncommented" if args.undo else "Commented"
    if args.stdout:
        print("".join(lines), end="")
        return 0
    if args.dry_run:
        print(f"Would change {changed} line(s) in {path} using {open_token!r}.")
        return 0
    if args.backup:
        shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))
    atomic_write(path, "".join(lines), encoding="utf-8")
    print(f"{verb} {changed} line(s) in {path} using {open_token!r}.")
    return 0


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(description="Comment/uncomment a line range in a file.")
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("comment", help="Comment (or --undo) lines START..END")
    cmd.add_argument("file", type=Path)
    cmd.add_argument("start", type=int, help="First line (1-based)")
    cmd.add_argument("end", nargs="?", type=int, default=None, help="Last line (default: EOF)")
    cmd.add_argument("-t", "--token", default=None, help="Comment token override, e.g. --token //")
    cmd.add_argument("-u", "--undo", action="store_true", help="Uncomment instead of commenting")
    cmd.add_argument("-n", "--dry-run", action="store_true", help="Only report how many lines change")
    cmd.add_argument("-s", "--stdout", action="store_true", help="Print result instead of writing the file")
    cmd.add_argument("-b", "--backup", action="store_true", help="Keep a .bak copy before writing")
    cmd.set_defaults(handler=cmd_comment)
    return parser


def main(argv: Sequence[str] | None = None) -> int:

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
