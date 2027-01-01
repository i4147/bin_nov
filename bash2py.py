#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a bash-to-python extractor: pull every Python heredoc out of a bash script and save each as a standalone .py file in the current working directory.

## Interface
- HEREDOC_START_RE: compiled multiline regex matching heredoc start lines: optional leading spaces or tabs; a command token python, python3 or py at a word boundary followed by arbitrary non-newline command text; the heredoc operator << with an optional single dash; an optional single or double quote; a delimiter word starting with a letter or underscore; then the same closing quote. Compose this regex yourself anchored to whole lines via re.MULTILINE.
- extract_python_heredocs(bash_text: str) -> list[str]: scan line by line keeping line endings; on each start line collect the following raw lines until a terminator line equal to the delimiter; with the dash variant leading whitespace is stripped before comparing, otherwise the line must match exactly. Bodies are returned as joined strings preserving their newlines. An unterminated heredoc yields everything through end of file; scanning resumes after each terminator.
- main(): plain sys.argv CLI, no argparse.

## Behavior & Invariants
argv[1] is the bash script. No argument: "Usage: python bash2py.py <bash_script_path>" on stderr, exit 1. Not a file: "Error: file not found: <path>" on stderr, exit 1. No heredocs found: "No python heredocs found in the given script." on stderr, exit 1. One block is written as <stem>.py in the cwd; several blocks are written as <stem>_1.py, <stem>_2.py and so on in order. All output files are utf-8 and each written path is printed as "Wrote: <path>".

## Constraints
 (no future import in this module); stdlib only: pathlib, re, sys.
"""

from pathlib import Path
import re
import sys


HEREDOC_START_RE = re.compile(
    r"^(?P<indent>[ \t]*)(?P<cmd>(?:python3?|py)\b[^\n]*?)"
    r"<<(?P<dash>-)?[ \t]*"
    r'(?P<quote>["\']?)(?P<delim>[A-Za-z_][A-Za-z0-9_]*)(?P=quote)[ \t]*$',
    re.MULTILINE,
)


def extract_python_heredocs(bash_text: str):
    blocks = []
    lines = bash_text.splitlines(keepends=True)

    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        m = HEREDOC_START_RE.match(line.rstrip("\n"))
        if not m:
            i += 1
            continue

        delim = m.group("delim")
        dash = m.group("dash") is not None

        body_lines = []
        j = i + 1
        terminator_found = False
        while j < n:
            raw = lines[j]
            stripped = raw.rstrip("\n")
            candidate = stripped.strip() if dash else stripped
            if candidate == delim:
                terminator_found = True
                break
            body_lines.append(raw)
            j += 1

        if terminator_found:
            blocks.append("".join(body_lines))
            i = j + 1
        else:
            blocks.append("".join(lines[i + 1 :]))
            i = n

    return blocks


def main():
    if len(sys.argv) < 2:
        print("Usage: python bash2py.py <bash_script_path>", file=sys.stderr)
        sys.exit(1)

    input_path = Path(sys.argv[1])
    if not input_path.is_file():
        print(f"Error: file not found: {input_path}", file=sys.stderr)
        sys.exit(1)

    bash_text = input_path.read_text(encoding="utf-8")
    blocks = extract_python_heredocs(bash_text)

    if not blocks:
        print("No python heredocs found in the given script.", file=sys.stderr)
        sys.exit(1)

    base_name = input_path.stem
    out_dir = Path.cwd()
    written = []

    if len(blocks) == 1:
        out_path = out_dir / f"{base_name}.py"
        out_path.write_text(blocks[0], encoding="utf-8")
        written.append(out_path)
    else:
        for idx, code in enumerate(blocks, start=1):
            out_path = out_dir / f"{base_name}_{idx}.py"
            out_path.write_text(code, encoding="utf-8")
            written.append(out_path)

    for p in written:
        print(f"Wrote: {p}")


if __name__ == "__main__":
    raise SystemExit(main())
