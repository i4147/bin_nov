#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement url2pdf2.py, a Termux script that saves a web page as a PDF named after the site.

## Goal
Take a URL on the command line, derive a safe file name from the host, and write that name plus ".pdf" in the current directory via pdfkit.

## Interface
- Module docstring stating the purpose and "Usage: url2pdf2 URL" with an example.
- get_site_name(url: str) -> str: if the URL contains no "://", prefix "http://". Take urlparse(url).hostname, falling back to "website"; strip a leading "www."; replace every character outside A-Z, a-z, 0-9, underscore and hyphen with "_"; return the sanitized host.
- main() -> None: with fewer than two argv items print "Usage: python script.py <url>" and exit 1. Otherwise target_url = sys.argv[1], output_pdf = "{site name}.pdf", call pdfkit.from_url(target_url, output_pdf), then print "Saved: {output_pdf}".
- Entry: raise SystemExit(main()).

## Behavior
The PDF lands in the current working directory. pdfkit failures (network, missing backend) propagate uncaught, producing a nonzero exit.

## Constraints
; from __future__ import annotations; stdlib re, sys and urllib.parse; third-party pdfkit imported inside main, which requires the wkhtmltopdf binary present on the device.
"""

from __future__ import annotations
import re
import sys
from urllib.parse import urlparse


def get_site_name(url: str) -> str:

    if "://" not in url:
        url = "http://" + url
    host = urlparse(url).hostname or "website"
    host = re.sub(r"^www\.", "", host)
    return re.sub(r"[^A-Za-z0-9_-]", "_", host)


def main() -> None:

    import pdfkit

    if len(sys.argv) < 2:
        print("Usage: python script.py <url>")
        sys.exit(1)
    target_url = sys.argv[1]
    output_pdf = f"{get_site_name(target_url)}.pdf"
    pdfkit.from_url(target_url, output_pdf)
    print(f"Saved: {output_pdf}")


if __name__ == "__main__":
    raise SystemExit(main())
