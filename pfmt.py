#!/data/data/com.termux/files/usr/bin/env python

import argparse
import ast
import os
import stat
import sys
import tempfile
import tokenize
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from codeutils import CodeFormatter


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

        fmtr = CodeFormatter(
            collapse_literals=True,
            one_line_defs=True,
        )
        new_code = fmtr.fotmat(code)

        verifier.verify(new_code, str(path))

        orig_mode = stat.S_IMODE(path.stat().st_mode)
        atomic_write(path, new_code, orig_mode)

        return FileResult(str(path), True, "transformed and verified")

    except:
        pads


def main() -> int:
    cwd = Path.cwd()
    args = sys.argv[1:]

    files = [Path(p) for p in args] if args else get_pyfiles(cwd, ext=".py")

    mpf(transform_file, files)


if __name__ == "__main__":
    raise SystemExit(main())
