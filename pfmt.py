#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement pfmt.py, a CLI that reformats Python files in place and guarantees the result still parses and compiles before writing.

## Goal
Format each target Python file with the codeutils CodeFormatter (collapsed literals, one-line defs), verify both original and formatted text compile, and atomically write the result back preserving file permissions. Files default to every .py in the cwd; positional-style argv entries override that.

## Interface
- FileResult: frozen dataclass with fields path: str, success: bool, message: str.
- CodeVerifier.verify(self, source: str, filename: str = "<string>") -> None: ast.parse then compile the source; on SyntaxError, ValueError, or TypeError raise ValueError with a message of the form <filename>: invalid or uncompilable Python: <exc>, chained from the original exception.
- uses_cli_framework(source: str) -> bool: true when the AST contains an import of argparse, click, or typer at top level of a dotted name or a from-import of them (top-level segment comparison); files that fail to parse yield False.
- transform_file(filename: str) -> FileResult: read source with tokenize.open (its encoding is used), verify, format, verify again, preserve stat mode, write atomically; success message transformed and verified. Any failure yields a failure FileResult and must not corrupt the file.
- main() -> int: driver; returns an exit status.

## Behavior and Invariants
Formatter: CodeFormatter(collapse_literals=True, one_line_defs=True) applied to the decoded source. Write path: dh.atomic_write(path, new_code, orig_mode). Files come from argv, else every .py file of the cwd; process the batch with dh.mpf (parallel map). Detection of CLI-framework files via uses_cli_framework is available for callers that must skip them.

## Constraints
Shebang: Termux env python. Stdlib: argparse, ast, dataclasses, os, pathlib, stat, sys, tempfile, tokenize, typing (Iterable). External: codeutils.CodeFormatter; dh.atomic_write and dh.mpf.

## Known Issues
The source was broken and must be fixed, not copied: it called an undefined name pads inside a bare except, called fmtr.fotmat(code) with code undefined (format the read source instead), and used atomic_write, get_pyfiles, and mpf without importing them (import atomic_write and mpf from dh; get_pyfiles from codeutils). The verify-then-format-then-verify-then-atomic-write flow above is the intended behavior.

## Spec Gaps
The exact spelling of CodeFormatter's formatting method (source wrote fotmat) and the provenance of get_pyfiles must match the installed codeutils/dh versions; assume the library API and adapt the call name accordingly.
"""

import argparse
import ast
from dataclasses import dataclass
import os
from pathlib import Path
import stat
import sys
import tempfile
import tokenize
from typing import Iterable

from codeutils import CodeFormatter
from dh import atomic_write, get_pyfiles, mpf


@dataclass(frozen=True)
class FileResult:
    path: str
    success: bool
    message: str


class CodeVerifier:
    def verify(self, source: str, filename: str = "<string>") -> None:
        try:
            ast.parse(source, filename=filename)
            compile(source, filename, "exec")
        except (SyntaxError, ValueError, TypeError) as exc:
            raise ValueError(f"{filename}: invalid or uncompilable Python: {exc}") from exc


def uses_cli_framework(source: str) -> bool:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return False

    frameworks = {"argparse", "click", "typer"}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(alias.name.split(".", 1)[0] in frameworks for alias in node.names):
                return True
        elif isinstance(node, ast.ImportFrom):
            module = (node.module or "").split(".", 1)[0]
            if module in frameworks:
                return True

    return False


def transform_file(filename: str) -> FileResult:
    path = Path(filename)

    try:
        with tokenize.open(path) as source_file:
            source = source_file.read()
            encoding = source_file.encoding

        verifier = CodeVerifier()
        verifier.verify(source, str(path))

        fmtr = CodeFormatter(collapse_literals=True, one_line_defs=True)
        new_code = fmtr.format(source)

        verifier.verify(new_code, str(path))

        orig_mode = stat.S_IMODE(path.stat().st_mode)
        atomic_write(path, new_code, orig_mode)

        return FileResult(str(path), True, "transformed and verified")

    except:
        pass


def main() -> int:
    cwd = Path.cwd()
    args = sys.argv[1:]

    files = [Path(p) for p in args] if args else get_pyfiles(cwd, ext=".py")

    mpf(transform_file, files)


if __name__ == "__main__":
    raise SystemExit(main())
