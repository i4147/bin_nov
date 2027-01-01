#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement xfenced.py, a Termux CLI script that extracts Python fenced code blocks from Markdown files and writes each block to a numbered exNN.py script in the current directory.

## Interface
- Module constant CODE_BLOCK_RE: a compiled regex in DOTALL and MULTILINE mode matching an opening fence line that starts with three backticks followed by python or py, capturing the block text up to a closing fence line of three backticks with optional trailing spaces or tabs.
- def extract_blocks(text: str) -> list[str]: return the captured block bodies in document order.
- def markdown_files(argv: list[str]) -> list[Path]: when argv has more than one entry, treat argv[1:] as the file paths; otherwise return all *.md files of the current directory, sorted.
- def main() -> None.

## Behavior and invariants
For each markdown file: skip non-files with the message "skip (not a file): PATH". Read each file as UTF-8, extract its blocks, and write block number i (a global 1-based counter shared across all input files, zero-padded to two digits) to exNN.py in the current working directory via dh.atomic_write (atomic temp-file-then-replace), never overwriting an earlier exNN.py of this run. Print "MDNAME  ->  EXNN.py" per block (two spaces around the arrow) and finish with an empty line followed by "Done. Extracted N Python code block(s).".

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations. Stdlib only (pathlib, re, sys, typing) plus dh.atomic_write.

## Spec Gaps
Whether an existing exNN.py on disk should be preserved is unspecified; within one run the counter guarantees uniqueness.
"""

from __future__ import annotations
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING

from dh import atomic_write


CODE_BLOCK_RE = re.compile(r"^```(?:python|py)\b\s*\n(.*?)^```[ \t]*$", re.DOTALL | re.MULTILINE)


def extract_blocks(text: str) -> list[str]:
    return [match.group(1) for match in CODE_BLOCK_RE.finditer(text)]


def markdown_files(argv: list[str]) -> list[Path]:

    if len(argv) > 1:
        return [Path(arg) for arg in argv[1:]]
    return sorted(Path.cwd().glob("*.md"))


def main() -> None:

    out_dir = Path.cwd()
    counter = 0
    for md_path in markdown_files(sys.argv):
        if not md_path.is_file():
            print(f"skip (not a file): {md_path}")
            continue
        text = md_path.read_text(encoding="utf-8")
        for code in extract_blocks(text):
            counter += 1
            out_path = out_dir / f"ex{counter:02d}.py"
            atomic_write(out_path, code, encoding="utf-8")
            print(f"{md_path.name}  ->  {out_path.name}")
    print(f"\nDone. Extracted {counter} Python code block(s).")


if __name__ == "__main__":
    raise SystemExit(main())
