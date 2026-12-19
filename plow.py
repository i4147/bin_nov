#!/data/data/com.termux/files/usr/bin/env python

"""
Render Markdown or text (file, URL, stdin) in the terminal with rich and a pager.

"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any
from urllib.request import urlopen

from rich.console import Console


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
    from rich.syntax import Syntax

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
        from rich.markdown import Markdown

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
    parser.add_argument(
        "source", nargs="?", default=None, help="Markdown file path, URL, or '-' for stdin"
    )
    parser.add_argument(
        "--pager",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="Page output when it exceeds terminal height",
    )
    parser.add_argument(
        "--pager-cmd", default=None, metavar="CMD", help="Custom pager command (e.g. 'less -R')"
    )
    parser.add_argument(
        "--syntax-theme", default="monokai", help="Pygments theme for code blocks"
    )
    parser.add_argument(
        "--line-numbers",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Render line numbers in code blocks",
    )
    parser.add_argument(
        "--highlight",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Enable syntax highlighting for code blocks",
    )
    parser.add_argument(
        "--code-only", action="store_true", help="Only print fenced code blocks"
    )
    parser.add_argument(
        "--default-language", default="python", help="Fallback language for un-tagged code fences"
    )
    parser.add_argument("--width", type=int, default=None, help="Console width override")
    parser.add_argument(
        "--color", action=argparse.BooleanOptionalAction, default=True, help="Enable color output"
    )
    parser.add_argument(
        "--hyperlinks",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Enable terminal hyperlinks",
    )
    parser.add_argument(
        "--soft-wrap", action="store_true", help="Word-wrap long lines inside code blocks"
    )
    parser.add_argument("--tab-size", type=int, default=4, help="Tab expansion width")
    parser.add_argument(
        "--strip", action="store_true", help="Render plain text (no markdown styling)"
    )
    parser.add_argument(
        "--output", type=Path, default=None, help="Write rendered output to file"
    )
    parser.add_argument(
        "--list-syntax-themes", action="store_true", help="List available Pygments themes and exit"
    )
    parser.add_argument(
        "--verbose", action="store_true", help="Verbose logging to stderr"
    )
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

    from loguru import logger
    from pygments.styles import get_all_styles
    from rich.console import Console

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
            import io
            import shlex
            import subprocess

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
