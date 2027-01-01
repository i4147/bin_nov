#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement fixcode.py, a Termux CLI tool that converts a mixed prose-and-code text file into an indented Python file in place, commenting out prose and validating the result with the ast module.

## Goal
Input: one file path (the only CLI argument). The tool reads it, comments out non-code prose lines, normalizes indentation to 4 spaces per block level, rewrites the file in place, and reports whether the cleaned text parses as Python. Both valid and invalid results are written back (invalid output is kept "for inspection").

## Interface
- INDENT = 4 spaces; DEF_CLASS: regex matching a line starting with optional whitespace then "def " or "class "; MAIN_GUARD: regex matching the standard if __name__ == main guard in either quote style; BLOCK_START: verbose regex matching a statement opening a block (if, elif, else with colon, for, while, try with colon, except, finally with colon, with).
- is_code_line(line: str) -> bool: blank lines count as code. Otherwise True when the stripped line starts with def, class, if, elif, else:, for, while, try:, except, finally:, with, return, import, from, an at-sign decorator, or a hash comment, or when it contains an equals sign, an opening parenthesis, or ends with a colon; anything else is prose.
- clean_text(text: str) -> str: returns the converted text, lines joined by newlines.
- ast_validate(code: str) -> tuple[bool, str | None]: ast.parse; success gives (True, None); SyntaxError gives (False, "{msg} (line {lineno}, col {offset})").
- main() -> None. Entry: raise SystemExit(main()) under the main guard.

## Behavior and Invariants
Read the argument path as utf-8 with errors ignored; write the cleaned text back to the same path. Per line: rstrip; blank lines stay blank. Once a def or class line is seen the file is considered code. Prose lines (before the first def or class, failing the code test) become "# " plus their stripped text. A def or class line resets the indent to zero, is emitted bare, and opens one indent level. The main-guard line is normalized to the double-quoted form and emits at indent level 1. A return/pass/break/continue/raise line emits at the current indent and then closes one level (floor zero). A block-starting line emits at the current indent and opens one level. All other code lines emit at the current indent with their stripped text. Console output: on valid parse print a check-mark line naming the destination; on failure print a cross-mark "AST validation failed" line, the error detail, and "Wrote for inspection".

## Constraints
; from __future__ import annotations. Stdlib only: ast, pathlib, re, sys.

## Known Issues
The original reads sys.argv[1] with no argument check, so running it bare raises IndexError; the correct behavior is a usage message plus a nonzero exit when the argument is missing.
"""

from __future__ import annotations
import ast
from pathlib import Path
import re
import sys


INDENT = " " * 4
DEF_CLASS = re.compile(r"^\s*(def|class)\s+")
MAIN_GUARD = re.compile(r"^\s*if\s+__name__\s*==\s*['\"]__main__['\"]\s*:")
BLOCK_START = re.compile(
    r"""
    ^\s*
    (
        if\s+|
        elif\s+|
        else\s*:|
        for\s+|
        while\s+|
        try\s*:|
        except\s+|
        finally\s*:|
        with\s+
    )
    """,
    re.VERBOSE,
)


def is_code_line(line: str) -> bool:
    s = line.strip()
    if not s:
        return True
    return (
        s.startswith((
            "def ",
            "class ",
            "if ",
            "elif ",
            "else:",
            "for ",
            "while ",
            "try:",
            "except ",
            "finally:",
            "with ",
            "return",
            "import ",
            "from ",
            "@",
            "#",
        ))
        or "=" in s
        or "(" in s
        or s.endswith(":")
    )


def clean_text(text: str) -> str:
    out = []
    indent_level = 0
    in_code = False
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            out.append("")
            continue
        if DEF_CLASS.match(line):
            in_code = True
        if not in_code and not is_code_line(line):
            out.append("# " + line.strip())
            continue
        stripped = line.strip()
        if DEF_CLASS.match(stripped):
            indent_level = 0
            out.append(stripped)
            indent_level = 1
            continue
        if MAIN_GUARD.match(stripped):
            indent_level = 1
            out.append('if __name__ == "__main__":')
            continue
        if stripped.startswith(("return", "pass", "break", "continue", "raise")):
            out.append(INDENT * indent_level + stripped)
            indent_level = max(indent_level - 1, 0)
            continue
        if BLOCK_START.match(stripped):
            out.append(INDENT * indent_level + stripped)
            indent_level += 1
            continue
        out.append(INDENT * indent_level + stripped)
    return "\n".join(out)


def ast_validate(code: str) -> tuple[bool, str | None]:
    try:
        ast.parse(code)
        return True, None
    except SyntaxError as e:
        return False, f"{e.msg} (line {e.lineno}, col {e.offset})"


def main() -> None:

    src = Path(sys.argv[1])
    dst = Path(sys.argv[1])
    cleaned = clean_text(src.read_text(encoding="utf-8", errors="ignore"))
    ok, err = ast_validate(cleaned)
    if ok:
        dst.write_text(cleaned, encoding="utf-8")
        print(f"✔ AST valid → {dst}")
    else:
        dst.write_text(cleaned, encoding="utf-8")
        print("✘ AST validation failed")
        print(err)
        print("Wrote for inspection")


if __name__ == "__main__":
    raise SystemExit(main())
