#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a web-page downloader that rewrites collapsed HTML markup (details elements, hidden attributes, aria-expanded values, display:none styles) into expanded form and saves the result locally.

## Interface
- EPILOG: a module-level multi-line help epilog with example commands (a basic fetch, an -o output run, a -t timeout with -u user-agent run) and notes stating that details elements are expanded, hidden attributes removed, aria-expanded false becomes true, inline display:none becomes display:block, and content built by JavaScript is not rendered.
- DISPLAY_NONE: compiled case-insensitive regex matching "display", optional whitespace, a colon, optional whitespace, "none".
- class Expander(html.parser.HTMLParser): __init__ calls the parent constructor with convert_charrefs=False; public attributes out (a list of output chunks) and changes (an int counter).
- add_base_tag(page, url): inserts a <base href="..."> tag (URL html-escaped including quotes) right after the first <head ...> open tag found case-insensitively, or prepends it when no head tag exists.
- fetch(url, timeout, user_agent) -> str: a urllib request carrying the given User-Agent header; the body is decoded using the response charset header or utf-8, replacing undecodable bytes.
- main() -> None (no return value).

CLI: positional url (help: http or https address of the page); -o/--output (default "expanded.html"); -t/--timeout (type int, default 20; network timeout seconds); -u/--user-agent (default "Mozilla/5.0 (Linux; Android) expand_page/1.0"). Uses RawDescriptionHelpFormatter with EPILOG; description "Download a web page and save it with collapsed elements expanded."

## Behavior & Invariants - Expander
- Start and start-end tags: run the transform; when nothing changed, re-emit the ORIGINAL raw tag text; when changed, rebuild from the tag name and the new attribute list: valueless attributes are emitted bare, values are double-quoted and html-escaped including quotes; start-end tags end with a space-slash before the closing bracket.
- Transform rules: drop any "hidden" attribute; rewrite an aria-expanded value of "false" (case-insensitive) to "true"; in style attribute values replace every display:none match with display:block; for a details tag lacking an open attribute append the bare attribute ("open", None); a transformed tag increments changes exactly once.
- Everything else is re-emitted in its original textual form: end tags as a closing tag, data as-is, entity references as &name;, character references as &#name;, comments wrapped in <!-- -->, declarations, processing instructions, and unknown declarations likewise reconstructed.
- feed(page) then close(); the joined chunks pass through add_base_tag with the original URL.

## Behavior & Invariants - main
- The URL scheme must be http or https, else exit with "error: URL must start with http:// or https://".
- Fetch failures (urllib.error.URLError, OSError, ValueError) exit with "error: could not fetch page: <exc>".
- The expanded page is written UTF-8 to the output path; prints "Saved <output>: <N> element(s) expanded."

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python. IMPORTANT: this module has NO from __future__ import annotations; keep it absent.
- Stdlib only: argparse, html, re, sys, urllib.error, urllib.parse, urllib.request, and html.parser.HTMLParser. The main guard calls main() directly.
"""

import argparse
import html
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

EPILOG = """\
examples:
  python3 expand_page.py https://example.com/faq
  python3 expand_page.py https://example.com/faq -o faq_expanded.html
  python3 expand_page.py https://example.com -t 30 -u "MyBot/1.0"

notes:
  Expands <details> elements, removes 'hidden' attributes, sets
  aria-expanded="false" to "true", and turns display:none inline
  styles into display:block. Content built by JavaScript is not
  rendered; see the browser-based approach for that.
"""

DISPLAY_NONE = re.compile(r"display\s*:\s*none", re.IGNORECASE)


class Expander(HTMLParser):
    """Re-emits the document token by token, modifying only collapsed markup."""

    def __init__(self):
        # convert_charrefs=False keeps entities and raw text untouched.
        super().__init__(convert_charrefs=False)
        self.out = []
        self.changes = 0

    def _transform(self, tag, attrs):
        """Return new attribute list if something changed, otherwise None."""
        changed = False
        new = []
        names = {name for name, _ in attrs}
        for name, value in attrs:
            if name == "hidden":
                changed = True
                continue
            if name == "aria-expanded" and (value or "").lower() == "false":
                value, changed = "true", True
            if name == "style" and value and DISPLAY_NONE.search(value):
                value = DISPLAY_NONE.sub("display:block", value)
                changed = True
            new.append((name, value))
        if tag == "details" and "open" not in names:
            new.append(("open", None))
            changed = True
        if changed:
            self.changes += 1
            return new
        return None

    @staticmethod
    def _build(tag, attrs, selfclose=False):
        parts = [tag]
        for name, value in attrs:
            if value is None:
                parts.append(name)
            else:
                parts.append(f'{name}="{html.escape(value, quote=True)}"')
        end = " /" if selfclose else ""
        return f"<{' '.join(parts)}{end}>"

    def handle_starttag(self, tag, attrs):
        raw = self.get_starttag_text()
        new = self._transform(tag, attrs)
        self.out.append(raw if new is None else self._build(tag, new))

    def handle_startendtag(self, tag, attrs):
        raw = self.get_starttag_text()
        new = self._transform(tag, attrs)
        self.out.append(raw if new is None else self._build(tag, new, selfclose=True))

    def handle_endtag(self, tag):
        self.out.append(f"</{tag}>")

    def handle_data(self, data):
        self.out.append(data)

    def handle_entityref(self, name):
        self.out.append(f"&{name};")

    def handle_charref(self, name):
        self.out.append(f"&#{name};")

    def handle_comment(self, data):
        self.out.append(f"<!--{data}-->")

    def handle_decl(self, decl):
        self.out.append(f"<!{decl}>")

    def handle_pi(self, data):
        self.out.append(f"<?{data}>")

    def unknown_decl(self, data):
        self.out.append(f"<![{data}]>")


def add_base_tag(page, url):
    """Insert <base> so relative links resolve against the original site."""
    base = f'<base href="{html.escape(url, quote=True)}">'
    new_page, n = re.subn(r"(?i)<head[^>]*>", lambda m: m.group(0) + base, page, count=1)
    return new_page if n else base + page


def fetch(url, timeout, user_agent):
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.read().decode(charset, errors="replace")


def main():
    parser = argparse.ArgumentParser(
        description="Download a web page and save it with collapsed elements expanded.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("url", help="http or https address of the page")
    parser.add_argument("-o", "--output", default="expanded.html", help="output file (default: expanded.html)")
    parser.add_argument("-t", "--timeout", type=int, default=20, help="network timeout in seconds (default: 20)")
    parser.add_argument(
        "-u", "--user-agent", default="Mozilla/5.0 (Linux; Android) expand_page/1.0", help="User-Agent header to send"
    )
    args = parser.parse_args()

    if urllib.parse.urlparse(args.url).scheme not in ("http", "https"):
        sys.exit("error: URL must start with http:// or https://")

    try:
        page = fetch(args.url, args.timeout, args.user_agent)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        sys.exit(f"error: could not fetch page: {exc}")

    expander = Expander()
    expander.feed(page)
    expander.close()
    result = add_base_tag("".join(expander.out), args.url)

    with open(args.output, "w", encoding="utf-8") as fh:
        fh.write(result)
    print(f"Saved {args.output}: {expander.changes} element(s) expanded.")


if __name__ == "__main__":
    main()
