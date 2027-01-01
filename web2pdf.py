#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a CLI that converts a URL, local HTML file, or bare domain into a PDF using WeasyPrint, with configurable page geometry, running headers and footers, and extra CSS.

## Goal
web2pdf INPUT [options]: resolve the input to an http(s) URL, file URI, or local path; optionally fetch remote HTML; render to PDF with a generated @page stylesheet plus user CSS files; report progress and the output size on stderr (module-level console = Console(stderr=True)), keeping stdout clean.

## Interface
- Constants: PAPER maps A3 (297x420), A4 (210x297), A5 (148x210), Letter (216x279), Legal (216x356), Tabloid (279x432) to millimeters as (width, height); UA is a Chrome 124 Linux user-agent string.
- build_parser() -> argparse.ArgumentParser, prog "web2pdf", description "Convert web pages or local HTML files to PDF (WeasyPrint backend).": positional input ("URL, local .html file, or bare domain"); -o / --output, type=Path; -p / --paper, choices sorted(PAPER), default "A4"; -L / --landscape, store_true; -m / --margin, type=float, default 12.0 ("Margin in mm (default 12)"); -n / --no-background, store_true ("Drop CSS backgrounds"); -h / --header ("Header text. Supports {page} and {pages}."); -f / --footer ("Footer text. Supports {page} and {pages}."); -H / --header-size, type=float, default 9.0; -F / --footer-size, type=float, default 9.0; -u / --user-agent, default UA; -t / --timeout, type=float, default 30.0 ("Fetch timeout in seconds"); -c / --css, type=Path, action append, default [] ("Extra CSS file(s)").
- is_url(s: str) -> bool: scheme in http, https, file, data and (non-empty netloc or scheme is file).
- to_target(raw: str) -> str: URLs pass through; existing paths become resolved file URIs; anything else is prefixed "https://".
- fetch(url: str, timeout: float, user_agent: str) -> str: urllib Request with UA, an HTML Accept header and Accept-Language en-US; decode using the response charset or utf-8 with replacement.
- _esc(s: str) -> str: doubles backslashes and escapes double quotes for CSS string literals. _content(s: str) -> str: splits on {page} and {pages}; literal chunks become escaped CSS strings, placeholders become counter(page) and counter(pages); an empty result is the empty CSS string.
- build_css(paper, landscape, margin_mm, header, footer, header_size, footer_size, no_background) -> str: an @page rule with size (width/height swapped when landscape) and margin in mm; @top-center and @bottom-center blocks when header/footer are given, using _content for the value, pt font sizes, color 555 and sans-serif; when no_background a universal background-transparent rule; always plus img/svg/video max-width, pre/code pre-wrap, and table max-width rules; joined with newlines.
- default_output(target: str) -> Path: file URIs reuse the URL path with a .pdf suffix; otherwise the host (or path) with every non-alnum character except .-_ replaced by "_", stripped, or "output"; always ends ".pdf".
- main(argv: list[str] | None = None) -> int: a negative margin prints "[red]error:[/red] --margin must be ≥ 0" and returns 2; the output defaults from default_output, expanduser plus resolve, parent directories created; stylesheets are the generated CSS followed by CSS(filename=...) for each -c; http(s) targets are fetched then parsed as HTML(string=..., base_url=target); file URIs open the URL path; other targets open the file directly; progress prints "[cyan]→[/cyan] loading {target}" and "[cyan]→[/cyan] rendering with WeasyPrint"; write_pdf(target=str(output), stylesheets=...); KeyboardInterrupt prints "[yellow]aborted[/yellow]" and returns 130; any failure prints "[red]render failed:[/red] {type name}: {e}" and returns 1; success prints "[green]✓[/green] {output}  [dim]({kb:.1f} KB)[/dim]" and returns 0. Entry: raise SystemExit(main()).

## Behavior & Invariants
- All rich output goes to stderr; only nothing is printed to stdout (piping-friendly).
- Rendering failures never leave a partial PDF claim: the success line prints only after write_pdf completes.

## Constraints
 Stdlib plus rich.console and weasyprint (HTML with filename/string/base_url and write_pdf(target=, stylesheets=); CSS with string= or filename=); urllib.request imported lazily in fetch, weasyprint lazily in main.

## Known Issues
- The source adds -h for --header while argparse's automatic help action also claims -h, so building the parser raises a conflicting-option error and the CLI never starts. Fixed contract: construct the parser with add_help=False and register an explicit --help action, so -h stays bound to header while long-form help still works.
"""

from __future__ import annotations
import argparse
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlparse

from rich.console import Console


console = Console(stderr=True)
PAPER: dict[str, tuple[float, float]] = {
    "A3": (297, 420),
    "A4": (210, 297),
    "A5": (148, 210),
    "Letter": (216, 279),
    "Legal": (216, 356),
    "Tabloid": (279, 432),
}
UA: str = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def is_url(s: str) -> bool:

    p = urlparse(s)
    return p.scheme in {"http", "https", "file", "data"} and bool(p.netloc or p.scheme == "file")


def to_target(raw: str) -> str:

    if is_url(raw):
        return raw
    path = Path(raw).expanduser()
    if path.exists():
        return path.resolve().as_uri()
    return f"https://{raw}"


def fetch(url: str, timeout: float, user_agent: str) -> str:

    from urllib.request import Request, urlopen

    req = Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urlopen(req, timeout=timeout) as r:
        charset = r.headers.get_content_charset() or "utf-8"
        return r.read().decode(charset, errors="replace")


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def _content(s: str) -> str:
    parts, buf, i = [], "", 0
    while i < len(s):
        if s.startswith("{page}", i):
            parts.append(f'"{_esc(buf)}"')
            parts.append("counter(page)")
            buf, i = "", i + 6
        elif s.startswith("{pages}", i):
            parts.append(f'"{_esc(buf)}"')
            parts.append("counter(pages)")
            buf, i = "", i + 7
        else:
            buf += s[i]
            i += 1
    if buf:
        parts.append(f'"{_esc(buf)}"')
    return " ".join(parts) or '""'


def build_css(
    paper: str,
    landscape: bool,
    margin_mm: float,
    header: str | None,
    footer: str | None,
    header_size: float,
    footer_size: float,
    no_background: bool,
) -> str:
    w, h = PAPER[paper]
    if landscape:
        w, h = h, w
    rules = ["@page {", f"  size: {w}mm {h}mm;", f"  margin: {margin_mm}mm;"]
    if header:
        rules += [
            "  @top-center {",
            f"    content: {_content(header)};",
            f"    font-size: {header_size}pt;",
            "    color: #555;",
            "    font-family: sans-serif;",
            "  }",
        ]
    if footer:
        rules += [
            "  @bottom-center {",
            f"    content: {_content(footer)};",
            f"    font-size: {footer_size}pt;",
            "    color: #555;",
            "    font-family: sans-serif;",
            "  }",
        ]
    rules.append("}")
    if no_background:
        rules.append("*, *::before, *::after { background: transparent !important; }")
    rules += [
        "img, svg, video { max-width: 100% !important; height: auto !important; }",
        "pre, code { white-space: pre-wrap !important; word-wrap: break-word !important; }",
        "table { max-width: 100% !important; }",
    ]
    return "\n".join(rules)


def default_output(target: str) -> Path:

    if target.startswith("file://"):
        return Path(urlparse(target).path).with_suffix(".pdf")
    host = urlparse(target).netloc or urlparse(target).path
    safe = "".join(c if c.isalnum() or c in ".-_" else "_" for c in host).strip("_")
    return Path(f"{safe or 'output'}.pdf")


def build_parser() -> argparse.ArgumentParser:

    p = argparse.ArgumentParser(
        prog="web2pdf", description="Convert web pages or local HTML files to PDF (WeasyPrint backend)."
    )
    p.add_argument("input", help="URL, local .html file, or bare domain")
    p.add_argument("-o", "--output", type=Path, help="Output PDF path")
    p.add_argument("-p", "--paper", choices=sorted(PAPER), default="A4")
    p.add_argument("-L", "--landscape", action="store_true")
    p.add_argument("-m", "--margin", type=float, default=12.0, help="Margin in mm (default 12)")
    p.add_argument("-n", "--no-background", action="store_true", help="Drop CSS backgrounds")
    p.add_argument("-h", "--header", help="Header text. Supports {page} and {pages}.")
    p.add_argument("-f", "--footer", help="Footer text. Supports {page} and {pages}.")
    p.add_argument("-H", "--header-size", type=float, default=9.0)
    p.add_argument("-F", "--footer-size", type=float, default=9.0)
    p.add_argument("-u", "--user-agent", default=UA)
    p.add_argument("-t", "--timeout", type=float, default=30.0, help="Fetch timeout in seconds")
    p.add_argument("-c", "--css", type=Path, action="append", default=[], help="Extra CSS file(s)")
    return p


def main(argv: list[str] | None = None) -> int:

    from weasyprint import CSS, HTML

    args = build_parser().parse_args(argv)
    if args.margin < 0:
        console.print("[red]error:[/red] --margin must be ≥ 0")
        return 2
    target = to_target(args.input)
    output = (args.output or default_output(target)).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    page_css = build_css(
        args.paper,
        args.landscape,
        args.margin,
        args.header,
        args.footer,
        args.header_size,
        args.footer_size,
        args.no_background,
    )
    stylesheets = [CSS(string=page_css)]
    for css_path in args.css:
        stylesheets.append(CSS(filename=str(css_path)))
    try:
        console.print(f"[cyan]→[/cyan] loading {target}")
        if target.startswith(("http://", "https://")):
            html = fetch(target, args.timeout, args.user_agent)
            doc = HTML(string=html, base_url=target)
        else:
            doc = HTML(filename=(urlparse(target).path if target.startswith("file://") else target))
        console.print(f"[cyan]→[/cyan] rendering with WeasyPrint")
        doc.write_pdf(target=str(output), stylesheets=stylesheets)
    except KeyboardInterrupt:
        console.print("[yellow]aborted[/yellow]")
        return 130
    except Exception as e:
        console.print(f"[red]render failed:[/red] {type(e).__name__}: {e}")
        return 1
    size_kb = output.stat().st_size / 1024
    console.print(f"[green]✓[/green] {output}  [dim]({size_kb:.1f} KB)[/dim]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
