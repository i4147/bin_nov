#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Python file differ that compares two files at the AST, disassembly, or compiled-opcode level, reporting equality for files that differ only in formatting, comments, or docstring whitespace.

## Goal

Given two Python source files, compare them semantically: files whose syntax trees are identical compare equal regardless of comments and layout. A non-empty unified diff of their internal representations is printed to stdout; syntax errors in either file produce a caret-pointing error report on stderr. Termux/Android CLI; fully importable with injectable streams.

## Interface

- diff_bytecode_of_files(filename_a, filename_b): read both files via open_with_encoding (encoding auto-detection, newline preservation), then delegate to diff_bytecode.
- diff_bytecode(source_a, source_b, filename_a = "", filename_b = "") -> str: if dump_ast of both sources is equal, return the empty string (semantically equal). Otherwise compile both sources, build their opcode trees via disassemble, pretty-print each tree with pprint.pformat, and return a difflib.unified_diff over the two line sequences headed by the given filenames, joined into one string.
- disassemble(source, filename = None): compile(source, filename or "<string>", mode "exec", dont_inherit=True) and return tree(code).
- dump_ast(source, filename = None) -> str: ast.dump of ast.parse(source, filename or "<string>", "exec").
- tree(code) -> dict[str, list]: flatten a code object for comparison. Keys: "co_consts" and "co_code" lists, plus every other co_* attribute except co_code, co_consts, co_lnotab, co_filename, and co_firstlineno (line numbers and filenames must not affect comparison). Each nested code object in co_consts is recursively flattened. The first two string constants (docstrings) are normalized by stripping each line and joining with single spaces, so docstring indentation and line wrapping do not affect equality. co_code is converted to the list of opcode names via opcode.opname, tolerating both int and single-byte-string opcodes.
- open_with_encoding(filename, encoding = None, mode = "r") -> IO[str]: with no encoding, detect it first; open via io.open with newline="" (universal input, preserved endings).
- detect_encoding(filename): read the declared encoding with tokenize.detect_encoding over the first line read from binary mode, then verify the whole file decodes with it by fully reading through open_with_encoding. LookupError, SyntaxError, or UnicodeDecodeError fall back to "latin-1".
- parse_args(argv): argparse with description set to the module docstring; positional "files", nargs exactly 2, help "files to compare"; parse argv[1:].
- main(argv, standard_out: TextIO, standard_error: TextIO) -> None: parse arguments, compute diff_bytecode_of_files of the two files; a non-empty diff is written to standard_out followed by a newline; an empty diff means equal files and prints nothing. A SyntaxError writes two or three lines to standard_error: "{exception.filename}:{exception.lineno} invalid syntax", the offending source line (exception.text), and a caret line whose caret column matches exception.offset (falling back to column 0 when offset is None). Entry point under the main guard: main(sys.argv, sys.stdout, sys.stderr).

CLI contract: prog "pdiff"; usage "pdiff FILE1.py FILE2.py [--mode ast|dis|bytecode]"; --mode selects the comparison: "ast" diffs the AST dumps, "dis" diffs the disassembled opcode trees, "bytecode" (default) performs the compiled-opcode comparison with the AST-equality short-circuit. Exit behavior: returns normally (status 0) for both equal and different files; syntax errors are reported on stderr without a traceback.

## Behavior & Invariants

- Equality is semantic: comments, blank lines, and docstring whitespace never cause a diff; real code changes always do.
- All comparison payloads (AST dump, opcode tree) are pure functions of the source text; no filesystem state leaks into results.
- File reading never assumes UTF-8: declared encodings and PEP 263 cookies are honored, with latin-1 as the lossless fallback.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: argparse, ast, contextlib, difflib, io, opcode, pprint, sys, tokenize, types, typing.

## Known Issues

- The source advertises the --mode option and prog "pdiff" in its docstring but implements neither: the parser used prog "pydiff" and defined only the two positional files, and main always performed the default bytecode comparison. The correct implementation provides the --mode flag with choices ast/dis/bytecode (default bytecode) under prog "pdiff" as specified above.
"""

from __future__ import annotations
import argparse
import ast
import contextlib
import difflib
import io
import opcode
import pprint
import sys
import tokenize
import types
from typing import IO, TYPE_CHECKING, Any, TextIO


def diff_bytecode_of_files(filename_a: Any, filename_b: Any):
    with open_with_encoding(filename_a) as file_a:
        source_a = file_a.read()
    with open_with_encoding(filename_b) as file_b:
        source_b = file_b.read()
    return diff_bytecode(source_a, source_b, filename_a, filename_b)


def diff_bytecode(source_a: Any, source_b: Any, filename_a: str = "", filename_b: str = "") -> str:

    if dump_ast(source_a, filename_a) == dump_ast(source_b, filename_b):
        return ""
    bytecode_a = disassemble(source_a, filename_a)
    bytecode_b = disassemble(source_b, filename_b)
    return "".join(
        difflib.unified_diff(
            pprint.pformat(bytecode_a).splitlines(True),
            pprint.pformat(bytecode_b).splitlines(True),
            filename_a,
            filename_b,
        )
    )


def disassemble(source: str, filename: str | None = None):
    return tree(compile(source, filename or "<string>", "exec", dont_inherit=True))


def dump_ast(source: str, filename: str | None = None) -> str:

    return ast.dump(ast.parse(source, filename or "<string>", "exec"))


def tree(code: Any) -> dict[str, list[Any]]:

    dictionary = {"co_consts": [], "co_code": []}
    for name in dir(code):
        if name.startswith("co_") and name not in [
            "co_code",
            "co_consts",
            "co_lnotab",
            "co_filename",
            "co_firstlineno",
        ]:
            dictionary[name] = getattr(code, name)
    for index, _object in enumerate(code.co_consts):
        if isinstance(_object, types.CodeType):
            _object = tree(_object)
        if index < 2 and isinstance(_object, str):
            _object = " ".join([line.strip() for line in _object.splitlines()])
        dictionary["co_consts"].append(_object)
    for op in code.co_code:
        with contextlib.suppress(TypeError):
            op = ord(op)
        dictionary["co_code"].append(opcode.opname[op])
    return dictionary


def open_with_encoding(filename: str, encoding: str | None = None, mode: str = "r") -> IO[str]:

    if not encoding:
        encoding = detect_encoding(filename)

    return io.open(filename, mode=mode, encoding=encoding, newline="")


def detect_encoding(filename: str):
    try:
        with open(filename, "rb") as input_file:
            encoding = tokenize.detect_encoding(input_file.readline)[0]
        with open_with_encoding(filename, encoding) as test_file:
            test_file.read()
        return encoding
    except (LookupError, SyntaxError, UnicodeDecodeError):
        return "latin-1"


def parse_args(argv: list[Any]):

    parser = argparse.ArgumentParser(description=__doc__, prog="pydiff")
    parser.add_argument("files", nargs=2, help="files to compare")
    args = parser.parse_args(argv[1:])
    return args


def main(argv: list[Any], standard_out: TextIO, standard_error: TextIO) -> None:
    args = parse_args(argv)
    try:
        diff = diff_bytecode_of_files(args.files[0], args.files[1])
        if diff:
            standard_out.write(diff + "\n")
    except SyntaxError as exception:
        standard_error.write("{0}:{1} invalid syntax\n".format(exception.filename, exception.lineno))
        standard_error.write(str(exception.text))
        indent = (exception.offset or 0) * " "
        standard_error.write(indent[:-1] + "^\n")


if __name__ == "__main__":
    main(sys.argv, sys.stdout, sys.stderr)
