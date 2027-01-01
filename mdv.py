#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement mdv.py, a Termux terminal pager that views a Markdown file page by page.

## Goal
Render a Markdown file with rich and display it one screen at a time, navigating with keys (next, previous, quit). Default file is README.md in the current directory. Exit 0 on normal quit or empty file, 1 on any read error.

## Interface
- read_markdown(path: str | Path) -> str: returns the file decoded as utf-8; missing file raises FileNotFoundError("File not found: {path}").
- build_parser() -> argparse.ArgumentParser: prog "mdview", description "View a Markdown file in the terminal, page by page.", single positional "file" with nargs "?", type str, default "README.md", help "Path to a Markdown file (default: README.md)".
- main() -> int. Entry: raise SystemExit(main()) under the main guard.
- Module constant HAVE_READCHAR: True when the third-party readchar package imports successfully (readchar.readkey and readchar.key), False on any import failure.

## Behavior and Invariants
Errors are printed to a rich stderr console with a red "Error:" prefix and return 1: FileNotFoundError shows the exception text; PermissionError shows "Permission denied: {file}"; UnicodeDecodeError shows "{file} is not a valid UTF-8 text file."; other OSError shows the exception text. Render the Markdown once into a string using a console capture, split it into lines; empty content prints a dim "(empty file)" and returns 0. Page height is the console height minus 2, minimum 1; page count is the line count divided by height rounded up, minimum 1. Each iteration clears the console, writes the current page's lines to stdout raw and flushes, then (when readchar is available) blocks for a key: page down, space, right arrow, or down arrow advance (at the last page print a dim "(already at last page)"); page up, left arrow, or up arrow go back (at the first page print a dim "(already at first page)"); q or Q exits returning 0; any other key re-renders. EOFError or KeyboardInterrupt while reading keys exits the loop and returns 0.

## Constraints
; from __future__ import annotations. Stdlib: argparse, pathlib, sys. Third-party: rich (Console, Markdown; imported inside main) and readchar (optional import wrapped in try/except).

## Spec Gaps
When readchar is unavailable the key block never runs, so the loop cannot advance or quit; reproduce this behavior as specified (the import guard exists to degrade gracefully, but interactive paging requires readchar).
"""

from __future__ import annotations
import argparse
from pathlib import Path
import sys


try:
    from readchar import (
        key as RKEY,
        readkey,
    )

    HAVE_READCHAR = True
except Exception:
    HAVE_READCHAR = False


def read_markdown(path: str | Path) -> str:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    return path.read_text(encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mdview", description="View a Markdown file in the terminal, page by page.")
    parser.add_argument(
        "file", nargs="?", default="README.md", type=str, help="Path to a Markdown file (default: README.md)"
    )
    return parser


def main() -> int:
    from rich.console import Console
    from rich.markdown import Markdown

    parser = build_parser()
    args = parser.parse_args()
    console = Console()
    err_console = Console(stderr=True)
    try:
        markdown_text = read_markdown(args.file)
    except FileNotFoundError as error:
        err_console.print(f"[red]Error:[/red] {error}")
        return 1
    except PermissionError:
        err_console.print(f"[red]Error:[/red] Permission denied: {args.file}")
        return 1
    except UnicodeDecodeError:
        err_console.print(f"[red]Error:[/red] {args.file} is not a valid UTF-8 text file.")
        return 1
    except OSError as error:
        err_console.print(f"[red]Error:[/red] {error}")
        return 1
    md = Markdown(markdown_text)
    with console.capture() as capture:
        console.print(md)
    rendered = capture.get()
    lines = rendered.splitlines()
    if not lines:
        console.print("[dim](empty file)[/dim]")
        return 0
    height = max(console.size.height - 2, 1)
    page_count = max((len(lines) + height - 1) // height, 1)
    current_page = 0
    while True:
        console.clear()
        start = current_page * height
        end = start + height
        for line in lines[start:end]:
            sys.stdout.write(line + "\n")
        sys.stdout.flush()
        try:
            if HAVE_READCHAR:
                k = readkey()
                if k in (RKEY.PAGE_DOWN, RKEY.SPACE, RKEY.RIGHT, RKEY.DOWN):
                    if current_page < page_count - 1:
                        current_page += 1
                    else:
                        console.print("[dim](already at last page)[/dim]")
                elif k in (RKEY.PAGE_UP, RKEY.LEFT, RKEY.UP):
                    if current_page > 0:
                        current_page -= 1
                    else:
                        console.print("[dim](already at first page)[/dim]")
                elif k in ("q", "Q"):
                    break
                else:
                    continue
        except (EOFError, KeyboardInterrupt):
            break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
