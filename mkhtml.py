#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Create a starter HTML page from a built-in template.

## Goal
Writes a minimal HTML5 skeleton (linking style.css and script.js) to a named file, for quick page scaffolding in Termux.

## Interface
Module-level constant HTML_TEMPLATE (part of the contract): the template text, a complete HTML5 document structured as: doctype html; html head containing link rel=stylesheet href=style.css, script src=script.js, and title "html template"; body containing a div with an h2 "Heading2". Tags on their own lines, two-space indentation per nesting level.
Entry (main guard): output file = Path(sys.argv[1]); write HTML_TEMPLATE to it with encoding utf-8.

## Behavior & Invariants
- Always overwrites the target file with the template content.
- No argument validation: with no argument, sys.argv[1] raises an unhandled IndexError.

## Known Issues
The source's fallback expression Path(sys.argv[1]) or Path("index.html") is dead code: a Path instance is always truthy, so the intended default never applies. Corrected behavior: use "index.html" as the output name when no argument is supplied, otherwise the given argument.

## Constraints

- Stdlib only: pathlib, sys. No argparse, no third-party dependencies.
"""

from __future__ import annotations
from pathlib import Path
import sys


HTML_TEMPLATE = """<!doctype html>
<html>
  <head>
    <link rel="stylesheet" href="style.css" />
    <script src="script.js"></script>
    <title>html template</title>
  </head>
  <body>
    <div>
      <h2>Heading2</h2>
    </div>
  </body>
</html>
"""
if __name__ == "__main__":
    file_name = Path(sys.argv[1]) or Path("index.html")
    file_name.write_text(HTML_TEMPLATE, encoding="utf-8")
