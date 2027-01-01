#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an HTML template generator with three subcommands: new blank pages, wrap CodePen fragments in full documents, and merge a tree of pages into one template with a table of contents.

## Goal
Termux CLI (python html_template_tool.py). new creates a minimal or linked blank page; wrap turns a fragment file into a complete document; merge concatenates the bodies of every HTML file under a root into one styled template with deduplicated head tags and a TOC. Output written atomically as UTF-8.

## Interface
argparse, default prog, description "HTML template generation."; subparsers dest command required, each setting handler; main returns the handler result.
new: positional output nargs "?" type Path default index.html; -t/--title default "Document"; -s/--style choices minimal,linked default minimal; -l/--lang default "en"; -f/--force store_true.
wrap: positional input type Path; -o/--output type Path default None (default: rewrite the input); -T/--title default None (default: derived from the filename); -c/--charset default "UTF-8"; -C/--css default "style.css"; -j/--js default "script.js".
merge: positional root nargs "?" type Path default Path.cwd(); -o/--output type Path default template.html; -i/--title default "Merged HTML Template".
Constants: PAGE_CSS, a newline-joined stylesheet defining body (Arial, line-height 1.6, no margin, 20px padding, light gray background), .container (max-width 1200px, auto margins, white, 20px padding, subtle box shadow) and .merged-content (40px bottom margin, 20px padding, 4px solid dark left border, near-white background).
Functions: rglob(root, pattern="*", skip_dirs=None) shared scandir walk (symlink-safe, prunes the _RGLIB_SKIP_DIRS set, delegates slashed patterns to pathlib); blank_page(title: str, style: str, lang: str) -> str; wrap_fragment(fragment: str, title: str, charset: str, css_href: str, js_src: str) -> str; title_from_stem(path: Path) -> str; cmd_new/cmd_wrap/cmd_merge(args: argparse.Namespace) -> int; build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int.
BodyExtractor(html.parser.HTMLParser): __init__(self) -> None with entity conversion disabled, attribute head_tags: list[str]; overrides handle_starttag, handle_startendtag, handle_endtag, handle_data; property body_html -> str, the collected body HTML.

## Behavior and Invariants
blank_page emits an HTML5 doctype, html with the given lang, UTF-8 meta charset, viewport meta and the title. minimal style: an h1 Hello, World! plus an HTML comment placeholder. linked style: a link tag for style.css in head, a script tag for script.js before the body closes, body replaced by a div with an h2 Heading2.
wrap_fragment builds lang en, the given charset, title, stylesheet link, the fragment right-stripped, then the script tag, closing the document.
cmd_new: existing output without --force prints "Error: {path} exists (use --force)." to stderr, exit 1; else atomic_write the page and print "Created {path} (style={style}, title={title!r})".
cmd_wrap: missing input prints "Error: file not found: {path}" to stderr, exit 1; title falls back to title_from_stem (hyphens and underscores as spaces, title-cased); output falls back to the input path; fragment read as UTF-8; prints "Converted: {input} -> {output} (title={title!r})".
cmd_merge collects files under root via rglob("*"), keeping .html/.htm files (lowercased suffix) whose resolved path differs from the resolved output, sorted; none prints "No HTML files found.", exit 0. Parse each file with a fresh BodyExtractor over UTF-8 text read with errors=replace; parse failure prints "warning: skipping {path}: {exc}" and continues. head_tags records raw start-tag text of meta and link tags inside head plus script tags carrying src with a closing script tag appended; duplicates drop, keeping first occurrence. Each file contributes a TOC entry (anchor = file stem, link text = path relative to root when root is a parent, else the path) and a section: an HTML comment naming the source, a section tag with class merged-content, id = stem, data-source = file name, the body HTML, closing section tag. Document: doctype, lang en, UTF-8 charset and viewport metas, merge title, deduplicated head tags each indented four spaces, PAGE_CSS in a style element, a container div holding a nav.toc with a Contents heading and the link list, then the sections. atomic_write; prints "Merged {n} file(s) into {output}".
BodyExtractor: start tags captured via the parser's raw start-tag text (synthesized angle-bracket fallback); head/body tracking toggles on those tags; end tags inside body append verbatim; body text appends; with entity conversion disabled and no entity handlers, character references in body are dropped.
main returns the handler result unchanged.

## Constraints
Stdlib: argparse, collections.abc, fnmatch, html.parser, os, pathlib, sys, typing. Third-party: dh.atomic_write(path, text, encoding="utf-8") (atomic temp plus rename). Shebang and annotations future import required; keep the shared rglob implementation.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from fnmatch import fnmatchcase
import html.parser
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING

from dh import atomic_write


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


PAGE_CSS: str = (
    "body { font-family: Arial, sans-serif; line-height: 1.6; margin: 0; "
    "padding: 20px; background: #f4f4f4; }\n"
    ".container { max-width: 1200px; margin: 0 auto; background: #fff; "
    "padding: 20px; box-shadow: 0 0 10px rgba(0,0,0,.1); }\n"
    ".merged-content { margin-bottom: 40px; padding: 20px; "
    "border-left: 4px solid #333; background: #fafafa; }"
)


def blank_page(title: str, style: str, lang: str) -> str:
    """A minimal HTML5 page, optionally linking style.css/script.js."""
    links: str = ""
    scripts: str = ""
    body: str = "    <h1>Hello, World!</h1>\n    <!-- Your content here -->"
    if style == "linked":
        links = '    <link rel="stylesheet" href="style.css">\n'
        scripts = '    <script src="script.js"></script>\n'
        body = "    <div>\n      <h2>Heading2</h2>\n    </div>"
    return (
        "<!DOCTYPE html>\n"
        f'<html lang="{lang}">\n<head>\n'
        '    <meta charset="UTF-8">\n'
        '    <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        f"    <title>{title}</title>\n{links}</head>\n<body>\n{body}\n{scripts}</body>\n</html>\n"
    )


def wrap_fragment(fragment: str, title: str, charset: str, css_href: str, js_src: str) -> str:
    """Wrap a CodePen-style body fragment in a complete document."""
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n'
        f'    <meta charset="{charset}">\n'
        '    <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        f"    <title>{title}</title>\n"
        f'    <link rel="stylesheet" href="{css_href}">\n'
        "</head>\n<body>\n"
        f"{fragment.rstrip()}\n"
        f'    <script src="{js_src}"></script>\n'
        "</body>\n</html>\n"
    )


class BodyExtractor(html.parser.HTMLParser):
    """Collect <meta>/<link> head tags and the inner HTML of <body>."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.head_tags: list[str] = []
        self._in_head: bool = False
        self._in_body: bool = False
        self._body: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        raw: str = self.get_starttag_text() or f"<{tag}>"
        if tag == "head":
            self._in_head = True
        elif tag == "body":
            self._in_body = True
        elif self._in_head and tag in ("meta", "link"):
            self.head_tags.append(raw)
        elif self._in_head and tag == "script" and dict(attrs).get("src"):
            self.head_tags.append(raw + "</script>")
        elif self._in_body:
            self._body.append(raw)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        raw: str = self.get_starttag_text() or f"<{tag}/>"
        if self._in_head and tag in ("meta", "link"):
            self.head_tags.append(raw)
        elif self._in_body:
            self._body.append(raw)

    def handle_endtag(self, tag: str) -> None:
        if tag == "head":
            self._in_head = False
        elif tag == "body":
            self._in_body = False
        elif self._in_body:
            self._body.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if self._in_body:
            self._body.append(data)

    @property
    def body_html(self) -> str:
        """Inner body HTML collected so far."""
        return "".join(self._body).strip()


def title_from_stem(path: Path) -> str:
    """``my-page.html`` -> ``My Page``."""
    return path.stem.replace("-", " ").replace("_", " ").title()


def cmd_new(args: argparse.Namespace) -> int:
    """Create a new blank HTML page."""

    if args.output.exists() and not args.force:
        print(f"Error: {args.output} exists (use --force).", file=sys.stderr)
        return 1
    atomic_write(args.output, blank_page(args.title, args.style, args.lang), encoding="utf-8")
    print(f"Created {args.output} (style={args.style}, title={args.title!r})")
    return 0


def cmd_wrap(args: argparse.Namespace) -> int:
    """Wrap a fragment file in a full HTML document."""

    if not args.input.is_file():
        print(f"Error: file not found: {args.input}", file=sys.stderr)
        return 1
    title: str = args.title or title_from_stem(args.input)
    output: Path = args.output or args.input
    fragment: str = args.input.read_text(encoding="utf-8")
    atomic_write(output, wrap_fragment(fragment, title, args.charset, args.css, args.js), encoding="utf-8")
    print(f"Converted: {args.input} -> {output} (title={title!r})")
    return 0


def cmd_merge(args: argparse.Namespace) -> int:
    """Merge all HTML files under a root into one template page."""

    output: Path = args.output.resolve()
    files: list[Path] = sorted(
        p
        for p in rglob(args.root, "*")
        if p.is_file() and p.suffix.lower() in (".html", ".htm") and p.resolve() != output
    )
    if not files:
        print("No HTML files found.")
        return 0
    head_tags: list[str] = []
    seen: set[str] = set()
    sections: list[str] = []
    toc: list[str] = []
    for path in files:
        extractor = BodyExtractor()
        try:
            extractor.feed(path.read_text(encoding="utf-8", errors="replace"))
            extractor.close()
        except Exception as exc:
            print(f"warning: skipping {path}: {exc}")
            continue
        for tag in extractor.head_tags:
            if tag not in seen:
                seen.add(tag)
                head_tags.append(tag)
        anchor: str = path.stem
        rel: object = path.relative_to(args.root) if args.root in path.parents else path
        toc.append(f'      <li><a href="#{anchor}">{rel}</a></li>')
        sections.append(
            f"    <!-- Content from: {rel} -->\n"
            f'    <section class="merged-content" id="{anchor}" data-source="{path.name}">\n'
            f"{extractor.body_html}\n    </section>"
        )
    indent_head: str = "\n".join("    " + tag for tag in head_tags)
    document: str = (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n'
        '    <meta charset="UTF-8">\n'
        '    <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        f"    <title>{args.title}</title>\n{indent_head}\n"
        f"    <style>\n{PAGE_CSS}\n    </style>\n</head>\n<body>\n"
        '  <div class="container">\n    <nav class="toc"><h2>Contents</h2><ul>\n'
        + "\n".join(toc)
        + "\n    </ul></nav>\n"
        + "\n".join(sections)
        + "\n  </div>\n</body>\n</html>\n"
    )
    atomic_write(args.output, document, encoding="utf-8")
    print(f"Merged {len(files)} file(s) into {args.output}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="HTML template generation.")
    sub = parser.add_subparsers(dest="command", required=True)
    nw = sub.add_parser("new", help="Create a blank HTML page")
    nw.add_argument("output", nargs="?", type=Path, default=Path("index.html"))
    nw.add_argument("-t", "--title", default="Document")
    nw.add_argument(
        "-s",
        "--style",
        choices=("minimal", "linked"),
        default="minimal",
        help="minimal: Hello World; linked: style.css + script.js",
    )
    nw.add_argument("-l", "--lang", default="en")
    nw.add_argument("-f", "--force", action="store_true", help="Overwrite if it exists")
    nw.set_defaults(handler=cmd_new)
    wr = sub.add_parser("wrap", help="Wrap a CodePen fragment in a full document")
    wr.add_argument("input", type=Path)
    wr.add_argument("-o", "--output", type=Path, default=None, help="Default: rewrite input")
    wr.add_argument("-T", "--title", default=None, help="Default: derived from filename")
    wr.add_argument("-c", "--charset", default="UTF-8")
    wr.add_argument("-C", "--css", default="style.css")
    wr.add_argument("-j", "--js", default="script.js")
    wr.set_defaults(handler=cmd_wrap)
    me = sub.add_parser("merge", help="Merge many pages into one template")
    me.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    me.add_argument("-o", "--output", type=Path, default=Path("template.html"))
    me.add_argument("-i", "--title", default="Merged HTML Template")
    me.set_defaults(handler=cmd_merge)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
