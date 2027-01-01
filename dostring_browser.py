#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement pydocview, a terminal browser that pages through the module docstrings of every .py file in a directory rendered as Markdown.

## Goal
Termux reader: scan a directory (default: the current directory) for .py files, extract each module docstring with ast, render it with rich Markdown, and page through the documents one file at a time with single-key or line-based controls.

## Interface
- HAVE_READCHAR flag: True when readchar imports cleanly, else False.
- _key_set(*names) -> set[str]: collects the string values of the named constants on readchar.key (an empty set without readchar).
- Key sets: NEXT_KEYS (space, j, f, newline, carriage return plus the readchar SPACE, ENTER, PAGE_DOWN, RIGHT, DOWN, TAB constants), PREV_KEYS (b, k plus PAGE_UP, LEFT, UP, BACKSPACE), NEXT_FILE_KEYS (n, "]", ">"), PREV_FILE_KEYS (p, "[", "<"), FIRST_KEYS (g), LAST_KEYS (G), QUIT_KEYS (q, Q, the Ctrl+C and Ctrl+D control characters, Escape).
- classify(key: str) -> str | None: an empty string means "next_page"; membership in the sets above yields "next_page", "prev_page", "next_file", "prev_file", "first", "last", "quit"; otherwise None.
- read_action() -> str: with readchar, classify(readkey()) or "" (EOF and Ctrl-C mean "quit"); without, a line-input prompt "  [enter]=next  b=back  n/p=file  q=quit > " whose first typed character is classified (an empty line behaves like Enter; EOF and Ctrl-C mean "quit").
- @dataclass(slots=True) Document: name: str, docstring: str | None = None, error: str | None = None.
- extract_docstring(path: Path) -> Document: utf-8 read (UnicodeDecodeError gives error "not a valid UTF-8 text file"; OSError gives the error string); ast.parse (SyntaxError gives "syntax error on line <N>: <msg>"; ValueError gives the message); success stores ast.get_docstring(tree).
- render_document(console: Console, document: Document, width: int) -> list[str]: header lines "  <name>  " and blank; an error line "(could not read module docstring: <error>)"; a missing or blank docstring line "(this module has no docstring)"; otherwise the docstring printed through rich Markdown captured with console.width temporarily set to width, split into lines.
- paginate(lines: list[str], height: int) -> list[list[str]]: height clamped to at least 1; fixed-size pages; empty input returns [[]].
- build_parser() -> argparse.ArgumentParser: prog "pydocview", a description about browsing module docstrings as Markdown, an epilog documenting the controls and the line-based fallback; positional directory (nargs "?", default ".").
- main() -> int. Guard: raise SystemExit(main()).

## Behavior & Invariants
The directory must exist and be a directory (a red error and exit 1; OSError gives an error and exit 1). Files are the sorted non-recursive *.py glob restricted to regular files; none prints a yellow "No .py files found in <resolved path>" and exits 0. Rendered pages cache per (file index, width). Each frame clears the console and prints a status line truncated to width (" <name>  file i/N  page p/P  q=quit"), the current page, then any transient message which is consumed after one frame. Width is the console width (minimum 20); page height is the console height minus 2 (minimum 1). Paging: next on the last page advances to the next file (message "(end of last file)" at the very end); prev on the first page goes to the last page of the previous file ("(start of first file)" at the boundary); next and prev file clamp with "(last file)" and "(first file)" messages; g and G jump to the first or last file. Quit exits 0.

## Constraints
; from __future__ import annotations. Stdlib: argparse, ast, dataclasses, pathlib, sys, typing. Third-party: rich (Console with size, capture, clear, print; Markdown), readchar (optional: readkey and key constants).
"""

from __future__ import annotations
import argparse
import ast
from dataclasses import dataclass
from pathlib import Path
import sys
from typing import TYPE_CHECKING

from rich.console import Console


try:
    from readchar import (
        key as RKEY,
        readkey,
    )

    HAVE_READCHAR = True
except Exception:
    HAVE_READCHAR = False


def _key_set(*names: str) -> set[str]:
    keys: set[str] = set()
    for name in names:
        value = getattr(RKEY, name, None) if HAVE_READCHAR else None
        if isinstance(value, str):
            keys.add(value)
    return keys


NEXT_KEYS = {" ", "j", "f", "\n", "\r"} | _key_set("SPACE", "ENTER", "PAGE_DOWN", "RIGHT", "DOWN", "TAB")
PREV_KEYS = {"b", "k"} | _key_set("PAGE_UP", "LEFT", "UP", "BACKSPACE")
NEXT_FILE_KEYS: set[str] = {"n", "]", ">"}
PREV_FILE_KEYS: set[str] = {"p", "[", "<"}
FIRST_KEYS: set[str] = {"g"}
LAST_KEYS: set[str] = {"G"}
QUIT_KEYS: set[str] = {"q", "Q", "\x03", "\x04", "\x1b"}


def classify(key: str) -> str | None:
    if key == "":
        return "next_page"
    if key in NEXT_KEYS:
        return "next_page"
    if key in PREV_KEYS:
        return "prev_page"
    if key in NEXT_FILE_KEYS:
        return "next_file"
    if key in PREV_FILE_KEYS:
        return "prev_file"
    if key in FIRST_KEYS:
        return "first"
    if key in LAST_KEYS:
        return "last"
    if key in QUIT_KEYS:
        return "quit"
    return None


def read_action() -> str:
    if HAVE_READCHAR:
        try:
            return classify(readkey()) or ""
        except (EOFError, KeyboardInterrupt):
            return "quit"
    try:
        line = input("  [enter]=next  b=back  n/p=file  q=quit > ").strip()
    except (EOFError, KeyboardInterrupt):
        return "quit"
    return classify(line[:1] if line else "") or ""


@dataclass(slots=True)
class Document:
    name: str
    docstring: str | None = None
    error: str | None = None


def extract_docstring(path: Path) -> Document:

    try:
        source = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return Document(path.name, error="not a valid UTF-8 text file")
    except OSError as error:
        return Document(path.name, error=str(error))
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError as error:
        return Document(path.name, error=f"syntax error on line {error.lineno}: {error.msg}")
    except ValueError as error:
        return Document(path.name, error=str(error))
    return Document(path.name, docstring=ast.get_docstring(tree))


def render_document(console: Console, document: Document, width: int) -> list[str]:

    from rich.markdown import Markdown

    lines = [f"  {document.name}  ", ""]
    if document.error is not None:
        lines.append(f"  (could not read module docstring: {document.error})")
        return lines
    if document.docstring is None or not document.docstring.strip():
        lines.append("  (this module has no docstring)")
        return lines
    previous_width = console.width
    console.width = width
    try:
        with console.capture() as capture:
            console.print(Markdown(document.docstring))
    finally:
        console.width = previous_width
    lines.extend(capture.get().splitlines())
    return lines


def paginate(lines: list[str], height: int) -> list[list[str]]:
    height = max(height, 1)
    pages = [lines[i : i + height] for i in range(0, len(lines), height)]
    return pages or [[]]


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        prog="pydocview",
        description=(
            "Browse the module docstrings of the .py files in a directory, "
            "rendered as Markdown and paged in the terminal."
        ),
        epilog=(
            "Controls: space/right/down = next page (or next file), "
            "left/up/b = previous page (or previous file), n = next file, "
            "p = previous file, g/G = first/last file, q = quit. "
            "If single-key input is unavailable the viewer falls back to "
            "line-based paging: press Enter to continue, or type a command."
        ),
    )
    parser.add_argument(
        "directory", nargs="?", default=".", help="Directory to scan for .py files (default: current directory)"
    )
    return parser


def main() -> int:

    args = build_parser().parse_args()
    console = Console()
    err_console = Console(stderr=True)
    directory = Path(args.directory)
    try:
        if not directory.is_dir():
            err_console.print(f"[red]Error:[/red] not a directory: {directory}")
            return 1
        paths = sorted(p for p in directory.glob("*.py") if p.is_file())
    except OSError as error:
        err_console.print(f"[red]Error:[/red] {error}")
        return 1
    if not paths:
        console.print(f"[yellow]No .py files found in[/yellow] {directory.resolve()}")
        return 0
    documents = [extract_docstring(path) for path in paths]
    rendered: dict[tuple[int, int], list[str]] = {}

    def lines_for(index: int, width: int) -> list[str]:
        key = (index, width)
        cached = rendered.get(key)
        if cached is None:
            cached = render_document(console, documents[index], width)
            rendered[key] = cached
        return cached

    doc_index = 0
    page_index = 0
    message = ""
    while True:
        width = max(console.size.width, 20)
        height = max(console.size.height - 2, 1)
        body = lines_for(doc_index, width)
        pages = paginate(body, height)
        page_index = max(0, min(page_index, len(pages) - 1))
        status = (
            f" {documents[doc_index].name}"
            f"  ·  file {doc_index + 1}/{len(documents)}"
            f"  ·  page {page_index + 1}/{len(pages)}"
            f"  ·  q=quit "
        )[:width]
        console.clear()
        frame = [status, *pages[page_index]]
        if message:
            frame.append(message)
            message = ""
        sys.stdout.write("\n".join(frame) + "\n")
        sys.stdout.flush()
        action = read_action()
        if action == "quit":
            break
        if action == "next_page":
            if page_index < len(pages) - 1:
                page_index += 1
            elif doc_index < len(documents) - 1:
                doc_index += 1
                page_index = 0
            else:
                message = "(end of last file)"
        elif action == "prev_page":
            if page_index > 0:
                page_index -= 1
            elif doc_index > 0:
                doc_index -= 1
                page_index = len(paginate(lines_for(doc_index, width), height)) - 1
            else:
                message = "(start of first file)"
        elif action == "next_file":
            if doc_index < len(documents) - 1:
                doc_index += 1
                page_index = 0
            else:
                message = "(last file)"
        elif action == "prev_file":
            if doc_index > 0:
                doc_index -= 1
                page_index = 0
            else:
                message = "(first file)"
        elif action == "first":
            doc_index = 0
            page_index = 0
        elif action == "last":
            doc_index = len(documents) - 1
            page_index = 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
