#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a prompt compressor for Python source: strip comments, docstrings (triple-quoted strings) and blank lines, writing a compressed sibling file for each input file.

## Interface
- remove_comments_and_docstrings(source_code: str) -> str: tokenize-based stripper running over a StringIO; drops COMMENT tokens and STRING tokens that directly follow INDENT (module, class and function docstrings), preserving the column layout of all remaining tokens.
- shorten_variable_name(name): returns name unchanged when empty or starting with an underscore; otherwise removes all ASCII vowels, upper and lower case.
- process_file(path) -> None: reads utf-8; produces the compressed content with a regex pipeline: remove triple-quoted strings of both quote styles with a DOTALL pattern, remove everything from a hash sign to end of line on every remaining line, drop blank lines, join the stripped survivors with newlines; writes it to <stem>_compressed<suffix>.
- Main guard: collect targets from argv, existing files directly and directories via dh.get_pyfiles(dir); no arguments means dh.get_pyfiles(cwd). One target: process it then exit. Several: dispatch with dh.mpf(process_file, files), the device-side parallel map helper.

## Known Issues
The tokenize-based result and a keyword-aware rename helper are computed but never used for the written output; the regex pipeline is the effective compressor. Keep both helpers exported with their contracts. In single-file mode the original exits with status 1 after a successful run; a correct implementation exits 0.

## Spec Gaps
dh.get_pyfiles recursion depth and hidden-directory handling are not observable here; assume a recursive listing of .py files for the given directory.

## Constraints
; from __future__ import annotations; stdlib io/keyword/pathlib/re/sys/tokenize; external dh.get_pyfiles(dir) and dh.mpf(func, files) as described.
"""

from __future__ import annotations
import io
import keyword
from pathlib import Path
import re
import sys
import tokenize

from dh import get_pyfiles, mpf


def remove_comments_and_docstrings(source_code: str) -> str:
    io_obj = io.StringIO(source_code)
    out = ""
    prev_toktype = tokenize.INDENT
    last_lineno = -1
    last_col = 0
    for tok in tokenize.generate_tokens(io_obj.readline):
        toktype = tok[0]
        tok_string = tok[1]
        start_lineno, start_col = tok[2]
        _end_lineno, end_col = tok[3]
        if start_lineno > last_lineno:
            last_col = 0
        if toktype == tokenize.COMMENT or (toktype == tokenize.STRING and prev_toktype == tokenize.INDENT):
            pass
        else:
            if start_col > last_col:
                out += " " * (start_col - last_col)
            out += tok_string
            prev_toktype = toktype
            last_col = end_col
            last_lineno = start_lineno
    return out


def shorten_variable_name(name):
    if not name or name.startswith("_"):
        return name
    vowels = "aeiouAEIOU"
    return "".join([char for char in name if char not in vowels])


def process_file(path) -> None:
    path = Path(path)
    content = path.read_text(encoding="utf-8")
    content_no_comments = remove_comments_and_docstrings(content)
    lines = content_no_comments.splitlines()
    non_empty_lines = [line.strip() for line in lines if line.strip()]
    "\n".join(non_empty_lines)

    keywords = set(keyword.kwlist)

    def replacer(match):
        name = match.group(0)
        if name in keywords:
            return name
        return shorten_variable_name(name)

    content_no_multiline_strings = re.sub("'''.*?'''|\\\"\\\"\\\".*?\\\"\\\"\\\"", "", content, flags=re.DOTALL)
    content_no_comments_single = re.sub("#.*", "", content_no_multiline_strings)
    lines = content_no_comments_single.splitlines()
    non_empty_lines = [line.strip() for line in lines if line.strip()]
    final_content = "\n".join(non_empty_lines)
    compressed_path = path.with_stem(path.stem + "_compressed")
    compressed_path.write_text(final_content, encoding="utf-8")


if __name__ == "__main__":
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = []
    if args:
        for arg in args:
            p = Path(arg)
            if p.is_file():
                files.append(p)
            elif p.is_dir():
                files.extend(get_pyfiles(p))
    else:
        files = get_pyfiles(cwd)
    if len(files) == 1:
        process_file(files[0])
        sys.exit(1)
    mpf(process_file, files)
