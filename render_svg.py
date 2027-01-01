#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement render_svg.py, a Termux CLI that wraps a Mermaid or SVG diagram in a self-contained HTML page.

## Goal
Read a .mmd or .svg file and write a standalone HTML preview next to it (same stem, .html suffix): the SVG is embedded as a base64 data URI inside a styled page; the Mermaid source is embedded in a mermaid-class pre element with the mermaid library loaded from a CDN and initialized on DOMContentLoaded with startOnLoad and the default theme.

## Interface
- render_to_html(input_path_str: str) -> None
No other public functions. Script usage: one argument required; without it print "Usage: python render_diagram.py <path_to_file.mmd_or_svg>" and exit 1.

## Behavior & Invariants
- The input path is resolved; a missing file prints "Error: File not found at '<path>'" to stderr and exits 1.
- A suffix other than .svg or .mmd (checked lowercased) prints "Error: Unsupported format '<suffix>'. Supported formats are .svg or .mmd" to stderr and exits 1.
- Both HTML documents share a minimal structure: DOCTYPE, UTF-8 charset and viewport meta, a title naming the source file, embedded CSS, and the diagram body. The SVG page centers an img tag in a card-like container on a light background; the Mermaid page shows a heading, a horizontal rule, and the diagram code inside the pre element, with the mermaid engine configured in a DOMContentLoaded listener.
- SVG content is stripped, UTF-8 encoded, base64 encoded, and embedded as "data:image/svg+xml;base64,<data>" in the img src; the SVG text is not otherwise escaped.
- The output file is written with dh.atomic_write(output_path, html_content, encoding="utf-8") and "Successfully generated standalone layout at: <path>" is printed.

## Constraints
Termux shebang; from __future__ import annotations; stdlib (base64, pathlib, sys) plus dh.atomic_write (atomic temp-file write with rename).

## Known Issues
The source's mermaid script src is a bare CDN domain without a path; the correct behavior loads an actual mermaid library URL (a full CDN script path), keeping the initialize call as described.
"""

from __future__ import annotations
import base64
from pathlib import Path
import sys

from dh import atomic_write


def render_to_html(input_path_str: str) -> None:

    input_path = Path(input_path_str).resolve()
    if not input_path.is_file():
        print(f"Error: File not found at '{input_path}'", file=sys.stderr)
        sys.exit(1)

    suffix = input_path.suffix.lower()
    output_path = input_path.with_suffix(".html")

    if suffix == ".svg":
        svg_content = input_path.read_text(encoding="utf-8").strip()

        svg_b64 = base64.b64encode(svg_content.encode("utf-8")).decode("utf-8")
        data_url = f"data:image/svg+xml;base64,{svg_b64}"

        html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>SVG Render: {input_path.name}</title>
    <style>
        body {{
            margin: 0;
            padding: 20px;
            display: flex;
            justify-content: center;
            align-items: center;
            min-height: 100vh;
            background-color: #f8f9fa;
        }}
        .container {{
            max-width: 100%;
            background: white;
            padding: 20px;
            box-shadow: 0 4px 6px rgba(0,0,0,0.1);
            border-radius: 8px;
        }}
        img {{
            max-width: 100%;
            height: auto;
            display: block;
        }}
    </style>
</head>
<body>
    <div class="container">
        <img src="{data_url}" alt="Rendered SVG Diagram">
    </div>
</body>
</html>
"""

    elif suffix == ".mmd":
        mermaid_code = input_path.read_text(encoding="utf-8").strip()

        mermaid_cdn_url = "https://jsdelivr.net"

        html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Mermaid Render: {input_path.name}</title>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            padding: 30px;
            background-color: #fdfdfd;
        }}
        .mermaid {{
            display: flex;
            justify-content: center;
            margin-top: 20px;
        }}
    </style>
    <!-- Loads engine configuration script -->
    <script src="{mermaid_cdn_url}"></script>
    <script>
        document.addEventListener("DOMContentLoaded", function() {{
            mermaid.initialize({{ startOnLoad: true, theme: 'default' }});
        }});
    </script>
</head>
<body>
    <h1>Diagram Preview ({input_path.name})</h1>
    <hr>
    <pre class="mermaid">
{mermaid_code}
    </pre>
</body>
</html>
"""
    else:
        print(f"Error: Unsupported format '{suffix}'. Supported formats are .svg or .mmd", file=sys.stderr)
        sys.exit(1)

    atomic_write(output_path, html_content, encoding="utf-8")
    print(f"Successfully generated standalone layout at: {output_path}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python render_diagram.py <path_to_file.mmd_or_svg>")
        sys.exit(1)

    render_to_html(sys.argv[1])
