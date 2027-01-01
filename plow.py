#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a terminal viewer that renders Markdown or plain text from a file path, URL or stdin with rich, optionally paging the output, printing only code blocks, and writing rendered output to a file.

## Goal

plow reads Markdown or plain text (a file path, an http or https URL, or stdin when the source is "-", empty or omitted), renders it in the terminal using rich, and can pipe long output through a pager or save it to a file. Termux/Android CLI; typical use is reading README-style Markdown with highlighted code fences.

## Interface

Functions:
- _read_source(source: str) -> str
- _parse_blocks(content: str) -> list[tuple[str, str]]; (fence tag, code body) pairs for every fenced block.
- _render(console: rich.console.Console, content: str, syntax_theme: str, line_numbers: bool, highlight: bool, default_language: str, code_only: bool, soft_wrap: bool, strip: bool) -> None
- build_parser() -> argparse.ArgumentParser
- _run(source: str | None = None, pager: bool = False, pager_cmd: str | None = None, syntax_theme: str = "monokai", line_numbers: bool = True, highlight: bool = True, code_only: bool = False, default_language: str = "python", width: int | None = None, color: bool = True, hyperlinks: bool = True, soft_wrap: bool = False, tab_size: int = 4, strip: bool = False, output: Path | None = None, list_syntax_themes: bool = False, verbose: bool = False) -> None
- main(argv: list[str] | None = None) -> None; parse argv (default sys.argv) and call _run with every namespace field as a keyword argument.

CLI (no explicit prog; the description matches the Goal): positional source nargs="?" default None; BooleanOptionalAction flags (each also accepting a --no- counterpart): --pager default False, --line-numbers default True, --highlight default True, --color default True, --hyperlinks default True; store_true flags --code-only, --soft-wrap, --strip, --list-syntax-themes, --verbose; value flags --pager-cmd (metavar CMD, default None), --syntax-theme default monokai, --default-language default python, --width int default None, --tab-size int default 4, --output Path default None. Flag names map onto the _run parameters of the same name.

## Behavior and Invariants

- Input: "" or "-" (or None, normalized to "-") reads sys.stdin; a source starting with http:// or https:// is fetched with urllib.request.urlopen and decoded utf-8; otherwise it is read as a utf-8 file. Any read failure logs the traceback through loguru at error level and exits with SystemExit(1).
- --list-syntax-themes prints every Pygments style name, sorted, one per line, and returns without rendering.
- --verbose reconfigures loguru to emit DEBUG and above to stderr.
- The console is built with the width override, no_color when color is off, color system "auto" when on, soft_wrap, tab_size, and rich's automatic text highlighting disabled, so only code blocks receive Pygments styling.
- Fences: a line beginning with three backticks toggles code mode; the language is the rest of that line stripped, falling back to default_language when empty; text between fences accumulates as prose; an unterminated fence is flushed as a code block at the end. Fence detection is by line prefix only.
- Prose chunks render with rich Markdown, or as plain text with markup and highlighting disabled when --strip is given; empty chunks print nothing.
- Code bodies render through rich Syntax with the chosen theme, line numbers per flag, and word wrap equal to soft_wrap; with highlighting disabled the raw body prints unstyled.
- --code-only renders only fenced blocks and never prints prose.
- Output routing by precedence: --output opens the file (utf-8, newline translation disabled) as the console sink and closes it in a finally block; --pager wraps rendering in console.pager(styles=True, links=hyperlinks); --pager-cmd alone (even without --pager) renders into an in-memory console with identical settings and feeds the captured text to a pager spawned via shlex.split and subprocess with a text stdin pipe; otherwise render to the console directly. Pager paths are skipped when --output is set.
- Rendering failures log the traceback through loguru and exit with SystemExit(1).

## Constraints


- Third-party pinned: rich (Console, Markdown, Syntax as used above), loguru (logger, logger.opt(exception=True).error), pygments.styles.get_all_styles. Stdlib: argparse, io, pathlib, shlex, subprocess, sys, typing, urllib.request.
- The input is read into memory once; rendering proceeds block by block.
"""

from __future__ import annotations
import argparse
import io
from pathlib import Path
import shlex
import subprocess
import sys
from typing import Any
from urllib.request import urlopen

from loguru import logger
from pygments.styles import get_all_styles
from rich.console import Console
from rich.markdown import Markdown
from rich.syntax import Syntax


def _read_source(source: str) -> str:

    if source in ("", "-"):
        return sys.stdin.read()
    if source.startswith(("http://", "https://")):
        with urlopen(source) as resp:
            return resp.read().decode("utf-8")
    return Path(source).read_text(encoding="utf-8")


def _parse_blocks(content: str) -> list[tuple[str, str]]:
    blocks: list[tuple[str, str]] = []
    lang = ""
    buf: list[str] = []
    inside = False
    for line in content.splitlines():
        if line.startswith("```"):
            if inside:
                blocks.append((lang, "\n".join(buf)))
                buf = []
                inside = False
            else:
                inside = True
                lang = line[3:].strip()
        elif inside:
            buf.append(line)
    if inside:
        blocks.append((lang, "\n".join(buf)))
    return blocks


def _render(
    console: Console,
    content: str,
    syntax_theme: str,
    line_numbers: bool,
    highlight: bool,
    default_language: str,
    code_only: bool,
    soft_wrap: bool,
    strip: bool,
) -> None:

    if code_only:
        for lang, code in _parse_blocks(content):
            if highlight:
                console.print(
                    Syntax(
                        code,
                        lang or default_language,
                        theme=syntax_theme,
                        line_numbers=line_numbers,
                        word_wrap=soft_wrap,
                    )
                )
            else:
                console.print(code)
        return

    lines = content.splitlines()
    in_code = False
    code_lang = ""
    code_buf: list[str] = []
    text_buf: list[str] = []

    def flush_text() -> None:

        if not text_buf:
            return
        chunk = "\n".join(text_buf).strip("\n")
        if chunk:
            if strip:
                console.print(chunk, markup=False, highlight=False)
            else:
                console.print(Markdown(chunk))
        text_buf.clear()

    for line in lines:
        if line.startswith("```"):
            if in_code:
                flush_text()
                body = "\n".join(code_buf)
                if highlight:
                    console.print(
                        Syntax(
                            body,
                            code_lang or default_language,
                            theme=syntax_theme,
                            line_numbers=line_numbers,
                            word_wrap=soft_wrap,
                        )
                    )
                else:
                    console.print(body)
                code_buf = []
                in_code = False
            else:
                flush_text()
                in_code = True
                code_lang = line[3:].strip() or default_language
        elif in_code:
            code_buf.append(line)
        else:
            text_buf.append(line)

    if in_code:
        body = "\n".join(code_buf)
        if highlight:
            console.print(
                Syntax(
                    body,
                    code_lang or default_language,
                    theme=syntax_theme,
                    line_numbers=line_numbers,
                    word_wrap=soft_wrap,
                )
            )
        else:
            console.print(body)
    flush_text()


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        description="Render Markdown or text (file, URL, stdin) in the terminal with rich and a pager."
    )
    parser.add_argument("source", nargs="?", default=None, help="Markdown file path, URL, or '-' for stdin")
    parser.add_argument(
        "--pager",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Page output when it exceeds terminal height",
    )
    parser.add_argument("--pager-cmd", default=None, metavar="CMD", help="Custom pager command (e.g. 'less -R')")
    parser.add_argument("--syntax-theme", default="monokai", help="Pygments theme for code blocks")
    parser.add_argument(
        "--line-numbers", action=argparse.BooleanOptionalAction, default=True, help="Render line numbers in code blocks"
    )
    parser.add_argument(
        "--highlight",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Enable syntax highlighting for code blocks",
    )
    parser.add_argument("--code-only", action="store_true", help="Only print fenced code blocks")
    parser.add_argument("--default-language", default="python", help="Fallback language for un-tagged code fences")
    parser.add_argument("--width", type=int, default=None, help="Console width override")
    parser.add_argument("--color", action=argparse.BooleanOptionalAction, default=True, help="Enable color output")
    parser.add_argument(
        "--hyperlinks", action=argparse.BooleanOptionalAction, default=True, help="Enable terminal hyperlinks"
    )
    parser.add_argument("--soft-wrap", action="store_true", help="Word-wrap long lines inside code blocks")
    parser.add_argument("--tab-size", type=int, default=4, help="Tab expansion width")
    parser.add_argument("--strip", action="store_true", help="Render plain text (no markdown styling)")
    parser.add_argument("--output", type=Path, default=None, help="Write rendered output to file")
    parser.add_argument("--list-syntax-themes", action="store_true", help="List available Pygments themes and exit")
    parser.add_argument("--verbose", action="store_true", help="Verbose logging to stderr")
    return parser


def _run(
    source: str | None = None,
    pager: bool = False,
    pager_cmd: str | None = None,
    syntax_theme: str = "monokai",
    line_numbers: bool = True,
    highlight: bool = True,
    code_only: bool = False,
    default_language: str = "python",
    width: int | None = None,
    color: bool = True,
    hyperlinks: bool = True,
    soft_wrap: bool = False,
    tab_size: int = 4,
    strip: bool = False,
    output: Path | None = None,
    list_syntax_themes: bool = False,
    verbose: bool = False,
) -> None:

    if verbose:
        logger.remove()
        logger.add(sys.stderr, level="DEBUG")

    if list_syntax_themes:
        for name in sorted(get_all_styles()):
            print(name)
        return

    try:
        content = _read_source(source or "-")
    except Exception:
        logger.opt(exception=True).error("Failed to read input")
        raise SystemExit(1)

    out_handle = None
    try:
        if output is not None:
            out_handle = output.open("w", encoding="utf-8", newline="")

        console = Console(
            file=out_handle if out_handle is not None else None,
            width=width,
            no_color=not color,
            color_system=None if not color else "auto",
            soft_wrap=soft_wrap,
            tab_size=tab_size,
            highlight=False,
        )

        render_kwargs: dict[str, Any] = dict(
            syntax_theme=syntax_theme,
            line_numbers=line_numbers,
            highlight=highlight,
            default_language=default_language,
            code_only=code_only,
            soft_wrap=soft_wrap,
            strip=strip,
        )

        if pager and out_handle is None and pager_cmd is None:
            with console.pager(styles=True, links=hyperlinks):
                _render(console, content, **render_kwargs)
        elif pager_cmd and out_handle is None:
            buf = io.StringIO()
            capture = Console(
                file=buf,
                width=width,
                no_color=not color,
                color_system=None if not color else "auto",
                soft_wrap=soft_wrap,
                tab_size=tab_size,
                highlight=False,
            )
            _render(capture, content, **render_kwargs)
            proc = subprocess.Popen(shlex.split(pager_cmd), stdin=subprocess.PIPE, text=True)
            proc.communicate(buf.getvalue())
        else:
            _render(console, content, **render_kwargs)
    except Exception:
        logger.opt(exception=True).error("Rendering failed")
        raise SystemExit(1)
    finally:
        if out_handle is not None:
            out_handle.close()


def main(argv: list[str] | None = None) -> None:

    args = build_parser().parse_args(argv)
    _run(**vars(args))


if __name__ == "__main__":
    main()
