#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Save a web page as PDF with pdfkit, naming the file after the sanitized URL domain; non-zero exit on failure.

## Interface
- def url_to_filename(url: str) -> str: parse the URL; when it has no scheme prepend http:// and reparse; take the netloc lowercased and strip a leading www.; replace every character that is not alphanumeric, hyphen or underscore with _; return "{safe}.pdf".
- def main(argv: list[str]) -> int: argv is the full sys.argv. Fewer than two elements: write "Usage: python3 script.py <url>" to stderr and return 1. Otherwise render argv[1] to the derived filename with pdfkit.from_url (imported inside main), print "Saved PDF to {name}" and return 0; any exception: write "Error creating PDF: {exc}" to stderr and return 1.
Entry: sys.exit(main(sys.argv)).

## Behavior
The PDF lands in the current directory. Exit codes must be 0 on success and 1 on usage error or conversion failure; error messages go to stderr, the success message to stdout.

## Constraints
; from __future__ import annotations; stdlib sys, urllib.parse; third-party pdfkit (wkhtmltopdf wrapper; from_url(url, output_path) renders the page to a PDF file). The module keeps a short docstring describing usage (url2pdf3 URL).
"""

from __future__ import annotations
import sys
from urllib.parse import urlparse


def url_to_filename(url: str) -> str:

    parsed = urlparse(url)
    if not parsed.scheme:
        url = f"http://{url}"
        parsed = urlparse(url)
    domain = parsed.netloc.lower()
    domain = domain.removeprefix("www.")
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in domain)
    return f"{safe}.pdf"


def main(argv: list[str]) -> int:
    import pdfkit

    if len(argv) < 2:
        sys.stderr.write("Usage: python3 script.py <url>\n")
        return 1
    target_url = argv[1]
    output_pdf = url_to_filename(target_url)
    try:
        pdfkit.from_url(target_url, output_pdf)
        print(f"Saved PDF to {output_pdf}")
    except Exception as exc:
        sys.stderr.write(f"Error creating PDF: {exc}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
