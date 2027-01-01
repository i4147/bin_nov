#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement normalize_text_lines.py, a stdlib-only tool that normalizes every line of a text file in place through a temp-file-and-replace write.

## Interface
- def normalize_line(line: str) -> str: NFKC-normalize; drop non-printable characters; drop every character whose Unicode general category starts with P (punctuation); casefold; split on whitespace and join with underscores.
- def normalize_file_in_place(path: Path) -> None: rewrite the file through a sibling temp file.
- def main() -> None; wrapped in raise SystemExit(main()).

## Behavior and invariants
normalize_file_in_place opens the source with newline preservation (newline given as an empty string) and writes a NamedTemporaryFile in the same directory with prefix "." plus the file name, suffix ".tmp", LF line endings, delete=False. Each input line has its CR and LF endings stripped, is normalized, and is written back with a single trailing newline. After closing, the temp file replaces the original via Path.replace, which is atomic on the same filesystem; the result carries the temp file's permissions.
CLI: exactly one argument, else print "Usage: SCRIPTNAME INPUT_FILE" to stderr and exit 2. A non-file path: print "Error: not a file: PATH" to stderr, exit 1. A UnicodeDecodeError during processing: print "Error: PATH is not valid UTF-8." to stderr, exit 1.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; NO from __future__ import annotations; stdlib pathlib, sys, tempfile, unicodedata. The exact pipeline order (NFKC, printable filter, punctuation filter, casefold, underscore join) must be preserved.
"""

from pathlib import Path
import sys
import tempfile
import unicodedata


def normalize_line(line: str) -> str:
    text = unicodedata.normalize("NFKC", line)
    text = "".join(char for char in text if char.isprintable())
    text = "".join(char for char in text if not unicodedata.category(char).startswith("P"))
    text = text.casefold()
    text = "_".join(text.split())
    return text


def normalize_file_in_place(path: Path) -> None:
    with (
        path.open("r", encoding="utf-8", newline="") as source,
        tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", newline="\n", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
        ) as temporary,
    ):
        temporary_path = Path(temporary.name)
        for line in source:
            content = line.rstrip("\r\n")
            temporary.write(normalize_line(content) + "\n")
    temporary_path.replace(path)


def main() -> None:
    if len(sys.argv) != 2:
        print(f"Usage: {Path(sys.argv[0]).name} INPUT_FILE", file=sys.stderr)
        raise SystemExit(2)
    input_path = Path(sys.argv[1])
    if not input_path.is_file():
        print(f"Error: not a file: {input_path}", file=sys.stderr)
        raise SystemExit(1)
    try:
        normalize_file_in_place(input_path)
    except UnicodeDecodeError:
        print(f"Error: {input_path} is not valid UTF-8.", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    raise SystemExit(main())
