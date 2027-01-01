#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an HTML skeleton generator that fetches a URL or reads a local page, strips scripts, styles, media, and SVG, and emits a cleaned structural template with placeholder strings, preserved class/id/role attributes, and kept head CSS.

## Goal
Turn a live web page or a local HTML file into a reusable structural template: a fresh HTML document (doctype, generated-from comment with UTC timestamp, head with charset, viewport, title placeholder, base and stylesheet links and inline styles copied over, body skeleton). Text content becomes Jinja-style placeholders like {{ body_content }}, {{ image_url }}, {{ button_text }}. Output goes to stdout (-p) or to a uniquely named file under the output directory (default templates/). Termux-friendly CLI.

## Interface
Constants:
- TEMPLATES_DIR = "templates"; DEFAULT_MAX_DEPTH = 6.
- DROP_TAGS: set of tag names removed entirely: script, style, noscript, iframe, svg, canvas, video, audio, source, track, embed, object, template, map, math, picture, br, hr.
- ATTRS_TO_KEEP: ("class", "id", "role").

Functions:
- fetch_url(url: str, timeout: int = 15) -> str: GET with a desktop Chrome User-Agent header, raise_for_status, return response text.
- read_local_file(path: Path) -> str: read UTF-8 with errors="replace".
- copy_attrs(src: Tag, dst: Tag) -> None: copy only class/id/role; list-valued attributes (e.g. class) are joined with single spaces.
- clone_tag(tag: Tag, soup: BeautifulSoup) -> Tag: new tag of the same name with ALL attributes copied (lists joined with spaces).
- skeletonize(node: Tag | NavigableString, soup: BeautifulSoup, depth: int = 0, max_depth: int = DEFAULT_MAX_DEPTH) -> Optional[Tag]: recursive builder (rules in Behavior).
- build_template(html: str, source_label: str, max_depth: int = DEFAULT_MAX_DEPTH) -> str: assemble the full template document.
- slugify_url(url: str) -> str: "<host>_<path>" (host from netloc or "site", path stripped of slashes or "index"), slashes to underscores, any run of non-alphanumeric/underscore/dash characters to a single underscore, collapse and trim underscores; empty result becomes "template".
- slugify_path(path: Path) -> str: same sanitation applied to the file stem.
- unique_path(directory: Path, base_name: str, ext: str = ".html") -> Path: create the directory (parents allowed) and return the first free base_name.ext, base_name_1.ext, base_name_2.ext, ...
- resolve_source(source: str) -> tuple[str, str, str]: returns (kind, label, slug) where kind is "url" (source starts with http:// or https://; slug from slugify_url), "file" (existing path; label is the resolved absolute path, slug from slugify_path), or "url" for a bare domain like example.com/page (prefixed with https://); otherwise raise ValueError("Neither a URL nor an existing file: <source>").
- main() -> int; __main__ guard: raise SystemExit(main()).

CLI (description "Generate a structural HTML skeleton template from a URL or a local HTML file, preserving head CSS for visual fidelity."):
- positional source; -o/--out-dir (default TEMPLATES_DIR); -n/--name (base filename, no extension); -d/--max-depth (int, default 6); -p/--print (dest print_only, store_true): print to stdout instead of writing a file.

## Behavior & Invariants
- skeletonize rules: comments and non-element nodes yield nothing; DROP_TAGS yield nothing. For surviving tags, copy class/id/role; additionally preserve href on <a>, action and method on <form>; <img> becomes a leaf with src="{{ image_url }}" and alt copied (empty string default); input/textarea/select become leaves keeping type, name, placeholder; button becomes a leaf keeping type, name, with text "{{ button_text }}". When depth reaches max_depth the tag is returned as an empty shell without children. Otherwise children are skeletonized recursively (body children start at depth 1); if a tag ends up with no surviving children but has visible text, its string becomes "{{ <tagname>_content }}".
- build_template constructs a brand-new document (never reuses source nodes): html tag copies lang/dir/class from the source html element and defaults lang to "en"; head always contains a utf-8 charset meta, a viewport meta (width=device-width, initial-scale=1), and a title with string "{{ page_title }}"; then from the source head, clone every <base>, every <link> whose rel list contains "stylesheet" (case-insensitive), and every <style> with its attributes and full text content. The body copies class/id/role of the source body and appends skeletonized children. Output text is "<!DOCTYPE html>" + newline + a comment "Skeleton generated from <source_label> on <UTC ISO-8601 timestamp>" + newline + the prettified soup. Parsing uses BeautifulSoup with the "html.parser" builder.
- Errors and status messages go to stderr: "[!] <reason>" (exit 1) for unresolvable source; "[+] Fetching <url>" or "[+] Reading <path>" before load; "[!] Load failed: <e>" (exit 1) when fetching or reading raises; "[+] Template saved: <path>" after writing. Exit 0 on success; -p prints the template to stdout and exits 0 without touching the filesystem.
- File naming: -n/--name overrides the slug; collisions are avoided via the _N counter scheme; writing must use the dh atomic_write helper (temp file plus rename, no partial templates on crash).

## Constraints
- Shebang exactly: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Third-party pinned deps: bs4 (BeautifulSoup with html.parser, Comment, NavigableString, Tag, new_tag, attrs, get_text, find_all, prettify), requests (lazy import inside fetch_url, GET with headers and timeout), dh (device-side helper exporting atomic_write(path, data, encoding) that writes via temp-file-and-rename).
- Stdlib: argparse, datetime (timezone-aware UTC stamp), pathlib, re, sys, typing, urllib.parse (urlparse).
- Recursion must respect max_depth and the body-starts-at-depth-1 rule; keep the placeholder naming exactly ({{ page_title }}, {{ image_url }}, {{ button_text }}, {{ <tag>_content }}).

## Spec Gaps
- Exact handling of non-ASCII text in slugs (they collapse to underscores) and of self-closing source tags follows BeautifulSoup semantics; no further normalization is specified.
"""

from __future__ import annotations
import argparse
from datetime import datetime, timezone
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Optional, cast
from urllib.parse import urlparse

from bs4 import BeautifulSoup, Comment, NavigableString, Tag
from dh import atomic_write


TEMPLATES_DIR: str = "templates"
DEFAULT_MAX_DEPTH: int = 6

DROP_TAGS: set[str] = {
    "script",
    "style",
    "noscript",
    "iframe",
    "svg",
    "canvas",
    "video",
    "audio",
    "source",
    "track",
    "embed",
    "object",
    "template",
    "map",
    "math",
    "picture",
    "br",
    "hr",
}

ATTRS_TO_KEEP: tuple[str, ...] = ("class", "id", "role")


def fetch_url(url: str, timeout: int = 15) -> str:

    import requests

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0 Safari/537.36"
        )
    }
    r = requests.get(url, headers=headers, timeout=timeout)
    r.raise_for_status()
    return r.text


def read_local_file(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def copy_attrs(src: Tag, dst: Tag) -> None:
    for attr in ATTRS_TO_KEEP:
        if src.has_attr(attr):
            val = src[attr]
            if isinstance(val, list):
                val = " ".join(val)
            dst[attr] = val


def clone_tag(tag: Tag, soup: BeautifulSoup) -> Tag:
    new_tag = soup.new_tag(tag.name)
    for k, v in tag.attrs.items():
        new_tag[k] = " ".join(v) if isinstance(v, list) else v
    return new_tag


def skeletonize(
    node: Tag | NavigableString, soup: BeautifulSoup, depth: int = 0, max_depth: int = DEFAULT_MAX_DEPTH
) -> Optional[Tag]:

    if isinstance(node, Comment):
        return None
    if not isinstance(node, Tag):
        return None
    if node.name in DROP_TAGS:
        return None

    new_tag = soup.new_tag(node.name)
    copy_attrs(node, new_tag)

    if node.name == "a" and node.has_attr("href"):
        new_tag["href"] = node["href"]
    if node.name == "form":
        for a in ("action", "method"):
            if node.has_attr(a):
                new_tag[a] = node[a]

    if node.name == "img":
        new_tag["src"] = "{{ image_url }}"
        new_tag["alt"] = node.get("alt", "")
        return new_tag

    if node.name in ("input", "textarea", "select"):
        for a in ("type", "name", "placeholder"):
            if node.has_attr(a):
                new_tag[a] = node[a]
        return new_tag

    if node.name == "button":
        for a in ("type", "name"):
            if node.has_attr(a):
                new_tag[a] = node[a]
        new_tag.string = "{{ button_text }}"
        return new_tag

    if depth >= max_depth:
        return new_tag

    child_count = 0
    for child in node.children:
        sk = skeletonize(cast("Tag | NavigableString", child), soup, depth + 1, max_depth)
        if sk is not None:
            new_tag.append(sk)
            child_count += 1

    if child_count == 0 and node.get_text(strip=True):
        new_tag.string = "{{ " + node.name + "_content }}"

    return new_tag


def build_template(html: str, source_label: str, max_depth: int = DEFAULT_MAX_DEPTH) -> str:

    src = BeautifulSoup(html, "html.parser")
    out = BeautifulSoup("", "html.parser")

    html_tag = out.new_tag("html")
    if src.html:
        for a in ("lang", "dir", "class"):
            if src.html.has_attr(a):
                v = src.html[a]
                html_tag[a] = " ".join(v) if isinstance(v, list) else v
    if "lang" not in html_tag.attrs:
        html_tag["lang"] = "en"

    head = out.new_tag("head")
    charset = out.new_tag("meta")
    charset["charset"] = "utf-8"
    head.append(charset)

    viewport = out.new_tag("meta")
    viewport["name"] = "viewport"
    viewport["content"] = "width=device-width, initial-scale=1"
    head.append(viewport)

    title = out.new_tag("title")
    title.string = "{{ page_title }}"
    head.append(title)

    if src.head:
        for base in src.head.find_all("base"):
            head.append(clone_tag(base, out))

        for link in src.head.find_all("link"):
            rel = link.get("rel") or []
            if isinstance(rel, str):
                rel = [rel]
            rel_lower = [r.lower() for r in rel]
            if "stylesheet" not in rel_lower:
                continue
            head.append(clone_tag(link, out))

        for style in src.head.find_all("style"):
            st = out.new_tag("style")
            for k, v in style.attrs.items():
                st[k] = " ".join(v) if isinstance(v, list) else v
            st.string = style.get_text()
            head.append(st)

    html_tag.append(head)

    body = out.new_tag("body")
    if src.body:
        copy_attrs(src.body, body)
        for child in src.body.children:
            sk = skeletonize(cast("Tag | NavigableString", child), out, depth=1, max_depth=max_depth)
            if sk is not None:
                body.append(sk)

    html_tag.append(body)
    out.append(html_tag)

    header = f"<!-- Skeleton generated from {source_label} on {datetime.now(timezone.utc).isoformat()} -->\n"
    return "<!DOCTYPE html>\n" + header + out.prettify()


def slugify_url(url: str) -> str:

    p = urlparse(url)
    host = p.netloc or "site"
    path = p.path.strip("/") or "index"
    slug = f"{host}_{path}".replace("/", "_")
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", slug)
    slug = re.sub(r"_+", "_", slug).strip("_")
    return slug or "template"


def slugify_path(path: Path) -> str:

    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", path.stem)
    return slug.strip("_") or "template"


def unique_path(directory: Path, base_name: str, ext: str = ".html") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / (base_name + ext)
    if not candidate.exists():
        return candidate
    i = 1
    while True:
        candidate = directory / f"{base_name}_{i}{ext}"
        if not candidate.exists():
            return candidate
        i += 1


def resolve_source(source: str) -> tuple[str, str, str]:

    if re.match(r"^https?://", source):
        return "url", source, slugify_url(source)
    p = Path(source)
    if p.is_file():
        return "file", str(p.resolve()), slugify_path(p)
    if re.match(r"^[\w.-]+\.[a-zA-Z]{2,}(/|$)", source):
        url = "https://" + source
        return "url", url, slugify_url(url)
    msg = f"Neither a URL nor an existing file: {source}"
    raise ValueError(msg)


def main() -> int:

    ap = argparse.ArgumentParser(
        description=(
            "Generate a structural HTML skeleton template from a URL "
            "or a local HTML file, preserving head CSS for visual fidelity."
        )
    )
    ap.add_argument("source", help="Website URL or path to a local HTML file")
    ap.add_argument("-o", "--out-dir", default=TEMPLATES_DIR, help=f"Output directory (default: {TEMPLATES_DIR})")
    ap.add_argument("-n", "--name", help="Base filename (no extension)")
    ap.add_argument(
        "-d",
        "--max-depth",
        type=int,
        default=DEFAULT_MAX_DEPTH,
        help=f"Max DOM depth to preserve (default: {DEFAULT_MAX_DEPTH})",
    )
    ap.add_argument(
        "-p", "--print", dest="print_only", action="store_true", help="Print to stdout instead of writing a file"
    )
    args = ap.parse_args()

    try:
        kind, label, base_name = resolve_source(args.source)
    except ValueError as e:
        print(f"[!] {e}", file=sys.stderr)
        return 1

    try:
        if kind == "url":
            print(f"[+] Fetching {label}", file=sys.stderr)
            html = fetch_url(label)
        else:
            print(f"[+] Reading {label}", file=sys.stderr)
            html = read_local_file(Path(label))
    except Exception as e:
        print(f"[!] Load failed: {e}", file=sys.stderr)
        return 1

    template = build_template(html, label, max_depth=args.max_depth)

    if args.print_only:
        print(template)
        return 0

    final_base = args.name or base_name
    path = unique_path(Path(args.out_dir), final_base)
    atomic_write(path, template, encoding="utf-8")
    print(f"[+] Template saved: {path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
