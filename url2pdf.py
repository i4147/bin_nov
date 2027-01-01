#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement url2pdf.py, a Termux script that renders a web page to PDF with WeasyPrint.

## Goal
Render a web page to PDF by passing the URL straight to WeasyPrint's HTML API. The script entry converts the fixed demo URL https://example.com to website_snapshot.pdf; importing the module allows converting any page.

## Interface
- Module docstring: states that the page is rendered with WeasyPrint, that the entry point uses fixed demo values, and gives "Usage: python url2pdf.py" plus an example.
- convert_url_to_pdf(url: str, output_filename: str) -> None: import weasyprint's HTML inside; print "Fetching and converting: {url}..."; call HTML(url).write_pdf(output_filename); print "Success! PDF saved as '{output_filename}'". Any exception prints "An error occurred during conversion: {e}" to stderr and is swallowed, so the process still exits 0.
- "__main__": convert_url_to_pdf("https://example.com", "website_snapshot.pdf"); takes no CLI arguments.
- ; from __future__ import annotations; stdlib sys only; third-party weasyprint (HTML class with write_pdf).

## Constraints
Requires WeasyPrint's system libraries on the device. The PDF is written to the current working directory; conversion errors never change the exit status.
"""

from __future__ import annotations
import sys


def convert_url_to_pdf(url: str, output_filename: str) -> None:

    from weasyprint import HTML

    print(f"Fetching and converting: {url}...")
    try:
        HTML(url).write_pdf(output_filename)
        print(f"Success! PDF saved as '{output_filename}'")
    except Exception as e:
        print(f"An error occurred during conversion: {e}", file=sys.stderr)


if __name__ == "__main__":
    target_url = "https://example.com"
    output_pdf = "website_snapshot.pdf"
    convert_url_to_pdf(target_url, output_pdf)
