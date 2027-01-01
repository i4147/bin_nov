#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement codepener.py, a CLI converter that wraps an HTML fragment file into a full standalone HTML document linking style.css and script.js (CodePen-style layout).

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`; stdlib pathlib/sys only.

Functions:
- `convert_codepen_html(html_content, title="Document", charset="UTF-8")` — returns a full document string with this exact shape: doctype html; html tag with lang en; head containing a meta charset line using the given charset, a viewport meta with width=device-width, initial-scale=1.0, the title element, and a stylesheet link to style.css; body containing the given html_content on its own line followed by an indented script tag sourcing script.js; the head/body inner lines are indented four spaces and the document ends with a newline.
- `process_file(input_file, output_file=None, title=None)` — returns True on success, False otherwise. Read the input UTF-8: missing file prints `Error: File '<input>' not found.` and other read errors print `Error reading file: <e>`, both returning False without exiting. A None title becomes the input's stem with hyphens turned into spaces and title-cased. Build the document via convert_codepen_html; a None output_file defaults to overwriting the input. Write UTF-8; write errors print `Error writing file: <e>` and return False; on success print a check-mark line `Successfully converted: <input>` and check-mark `Saved to: <output>`, return True.
- `main()`.

## Behavior
CLI: no arguments prints a usage block `Usage: python codepen_converter.py <input_file> [output_file] [--title 'Page Title']` plus an Example section with three sample invocations, then exits 1. Parse args manually: --title consumes the next argument as the title; every other extra argument sets the output file. Exit 0 when process_file succeeded, else 1. Entry: main guard `raise SystemExit(main())`.
"""

from __future__ import annotations
from pathlib import Path
import sys


def convert_codepen_html(html_content, title="Document", charset="UTF-8"):
    full_html = f'<!DOCTYPE html>\n<html lang="en">\n<head>\n    <meta charset="{
        charset
    }">\n    <meta name="viewport" content="width=device-width, initial-scale=1.0">\n    <title>{
        title
    }</title>\n    <link rel="stylesheet" href="style.css">\n</head>\n<body>\n{
        html_content
    }\n    <script src="script.js"></script>\n</body>\n</html>\n'
    return full_html


def process_file(input_file, output_file=None, title=None):
    try:
        with open(input_file, encoding="utf-8") as f:
            html_content = f.read()
    except FileNotFoundError:
        print(f"Error: File '{input_file}' not found.")
        return False
    except Exception as e:
        print(f"Error reading file: {e}")
        return False
    if title is None:
        title = Path(input_file).stem.replace("-", " ").title()
    full_html = convert_codepen_html(html_content, title)
    if output_file is None:
        output_file = input_file
    try:
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(full_html)
        print(f"✓ Successfully converted: {input_file}")
        print(f"✓ Saved to: {output_file}")
        return True
    except Exception as e:
        print(f"Error writing file: {e}")
        return False


def main():
    if len(sys.argv) < 2:
        print("Usage: python codepen_converter.py <input_file> [output_file] [--title 'Page Title']")
        print("\nExample:")
        print("  python codepen_converter.py index.html")
        print("  python codepen_converter.py codepen.html output.html")
        print("  python codepen_converter.py codepen.html --title 'My Project'")
        sys.exit(1)
    input_file = sys.argv[1]
    output_file = None
    title = None
    i = 2
    while i < len(sys.argv):
        if sys.argv[i] == "--title" and i + 1 < len(sys.argv):
            title = sys.argv[i + 1]
            i += 2
        else:
            output_file = sys.argv[i]
            i += 1
    success = process_file(input_file, output_file, title)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    raise SystemExit(main())
