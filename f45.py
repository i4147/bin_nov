#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a text re-wrapping CLI: reflow a file's paragraphs to the terminal width (or an explicit width), writing either a sibling _wrapped file or in place.

## Interface
- wrap_text_content(content: str, width: int) -> str: split the content into paragraphs on double-newline boundaries. Within a paragraph wrap each physical line independently with textwrap.fill using width=width, break_long_words=False, break_on_hyphens=False, replace_whitespace=False, drop_whitespace=True; blank lines stay empty. Rejoin paragraph lines with newlines and paragraphs with a blank line between them.
- main() -> None: argparse description "Wrap text file content to match terminal width."; positional file (type=Path, "Path to the target file"); -i/--inplace store_true ("Modify the original file in-place"); -w/--width type=int default None ("Override target wrapping width (defaults to current terminal width)").

## Behavior & Invariants
Nonexistent file: "Error: File '<path>' not found." to stderr, exit 1. Directory: "Error: '<path>' is a directory." to stderr, exit 1. Width: an explicit -w is clamped to at least 20; otherwise shutil.get_terminal_size().columns clamped to at least 20. Read utf-8; failure prints "Error reading file: <e>" to stderr and exits 1. Output path: in-place rewrites the input file; otherwise a sibling named <stem>_wrapped<suffix>. Write the wrapped content plus one trailing newline utf-8; failure prints "Error writing file: <e>" and exits 1. Success prints "Successfully wrote wrapped text (<width> cols) to '<path>'.".

## Constraints
 (this module has no future import); stdlib only: argparse, pathlib, shutil, sys, textwrap.
"""

import argparse
from pathlib import Path
import shutil
import sys
import textwrap


def wrap_text_content(content: str, width: int) -> str:
    paragraphs = content.split("\n\n")
    wrapped_paragraphs = []

    for paragraph in paragraphs:
        lines = paragraph.splitlines()
        if not lines:
            wrapped_paragraphs.append("")
            continue

        wrapped_lines = []
        for line in lines:
            if not line.strip():
                wrapped_lines.append("")
                continue

            wrapped = textwrap.fill(
                line,
                width=width,
                break_long_words=False,
                break_on_hyphens=False,
                replace_whitespace=False,
                drop_whitespace=True,
            )
            wrapped_lines.append(wrapped)

        wrapped_paragraphs.append("\n".join(wrapped_lines))

    return "\n\n".join(wrapped_paragraphs)


def main() -> None:
    parser = argparse.ArgumentParser(description="Wrap text file content to match terminal width.")
    parser.add_argument("file", type=Path, help="Path to the target file")
    parser.add_argument("-i", "--inplace", action="store_true", help="Modify the original file in-place")
    parser.add_argument(
        "-w",
        "--width",
        type=int,
        default=None,
        help="Override target wrapping width (defaults to current terminal width)",
    )

    args = parser.parse_args()
    file_path: Path = args.file

    if not file_path.exists():
        print(f"Error: File '{file_path}' not found.", file=sys.stderr)
        sys.exit(1)
    if file_path.is_dir():
        print(f"Error: '{file_path}' is a directory.", file=sys.stderr)
        sys.exit(1)

    if args.width:
        width = max(args.width, 20)
    else:
        columns = shutil.get_terminal_size().columns
        width = max(columns, 20)

    try:
        content = file_path.read_text(encoding="utf-8")
    except Exception as e:
        print(f"Error reading file: {e}", file=sys.stderr)
        sys.exit(1)

    wrapped_content = wrap_text_content(content, width)

    if args.inplace:
        output_path = file_path
    else:
        output_path = file_path.with_name(f"{file_path.stem}_wrapped{file_path.suffix}")

    try:
        output_path.write_text(wrapped_content + "\n", encoding="utf-8")
        print(f"Successfully wrote wrapped text ({width} cols) to '{output_path}'.")
    except Exception as e:
        print(f"Error writing file: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
