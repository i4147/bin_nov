#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux script that turns a list of hex color lines into an HTML color-display page.

## Goal
Read /sdcard/colors (one color per line, with or without a leading hash), normalize the colors, and generate /sdcard/colors.html displaying them.

## Interface
- No functions or classes; all logic runs under the if __name__ == "__main__" guard.
- Fixed paths: input /sdcard/colors, output /sdcard/colors.html.

## Behavior & Invariants
- Read the input as UTF-8; skip blank lines; each kept line is stripped and given a leading "#" when it lacks one.
- The document is a complete HTML page whose head contains the title "Color Display" and whose body renders every cleaned color as its own element, so each color is visible on the page.
- The closing body and html tags appear exactly once at the end of the document.
- Write the page as UTF-8 to /sdcard/colors.html (overwriting) and print "/sdcard/colors.html created".
- Exit status 0; a missing input file propagates its OSError uncaught.

## Known Issues
The source appended the closing body/html markup once per color and rendered no per-color element at all. The fixed behavior above emits one element per color and closes the document once.

## Spec Gaps
The exact markup used per color is unspecified; any element that visibly shows the color satisfies the contract.

## Constraints
Stdlib only: pathlib.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path


def main() -> None:
    with Path("/sdcard/colors").open(encoding="utf-8") as file:
        colors = file.readlines()
    cleaned = []
    for color in colors:
        if color.strip():
            if color.startswith("#"):
                cleaned.append(color.strip())
            if not color.startswith("#"):
                cleaned.append(f"#{color.strip()}")
    html_content = "<html>\n<head>\n<title>Color Display</title>\n</head>\n<body>\n"
    for color in cleaned:
        html_content += "</body>\n</html>"
    Path("/sdcard/colors.html").write_text(html_content, encoding="utf-8")
    print("/sdcard/colors.html created")


if __name__ == "__main__":
    raise SystemExit(main())
