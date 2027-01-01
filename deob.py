#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Deobfuscate eval-based bash scripts by resolving variable assignments into the eval string.

## Goal
Read a bash script, collect NAME='value' and NAME="value" assignments, take the first eval "..." expression, substitute every dollar-brace and bare dollar reference with its assigned value, apply light formatting, and write the result to an output file that is never overwritten (default "{stem}.deobf{suffix}"). Exit 0 on success, 1 for a missing input file or when no eval expression exists.

## Interface
- parse_assignments(src: str) -> dict[str, str]: over a verbose, dot-matching regex for identifier assignments with single-quoted (verbatim) or double-quoted values; double-quoted values have escapes of the double quote, the backslash itself, the dollar sign and the backtick collapsed to the bare characters.
- find_eval_expr(src: str) -> str | None: regex for a word-boundary eval followed by a double-quoted string allowing escapes; returns the inner expression of the first match or None.
- substitute(expr: str, variables: dict[str, str]) -> str: replaces braced dollar references and then bare dollar references; unknown names stay as written.
- pretty(code: str) -> str: breaks the sequence "semicolon, clear, semicolon" so a newline follows the first semicolon, and appends a newline after a "semicolon, newline, closing brace" sequence.
- pick_output(inp: Path, explicit: str | None) -> Path: an explicit output wins; the default candidate is "{stem}.deobf{suffix}" with the suffix defaulting to ".sh"; when that equals the input use "{name}.deobf.sh"; existing files get "{stem}.{n}{suffix}" counting from 1.
- main() -> int.
argparse: input positional ("obfuscated bash file") and -o/--output ("output path (optional)") with default help handling.

## Behavior
The input must be an existing file else stderr "error: {inp}: not a file", return 1. Source read utf-8 with errors replaced. No eval expression → stderr error message reading: error: no eval "…" expression found, return 1. The output is the resolved text right-stripped plus one trailing newline, written utf-8, followed by "[+] wrote {out}  ({n} lines)".

## Constraints
 with the annotations future import; stdlib only: argparse, pathlib, re, sys.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import re
import sys


_ASSIGN_RE = re.compile(
    r"""
    (?P<name>[A-Za-z_][A-Za-z0-9_]*)=
    (?:
        '(?P<single>[^']*)'             # single-quoted value
      | "(?P<double>(?:[^"\\]|\\.)*)"   # double-quoted value (with escapes)
    )
    """,
    re.VERBOSE | re.DOTALL,
)


def parse_assignments(src: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in _ASSIGN_RE.finditer(src):
        name = m.group("name")
        if m.group("single") is not None:
            out[name] = m.group("single")
        else:
            out[name] = re.sub(r"\\([\"\\$`])", r"\1", m.group("double"))
    return out


_EVAL_RE = re.compile(r'\beval\s+"((?:[^"\\]|\\.)*)"')


def find_eval_expr(src: str) -> str | None:
    m = _EVAL_RE.search(src)
    return m.group(1) if m else None


def substitute(expr: str, variables: dict[str, str]) -> str:
    def repl(m: re.Match) -> str:
        name = m.group(1) or m.group(2)
        return variables.get(name, m.group(0))

    expr = re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", repl, expr)
    expr = re.sub(r"\$([A-Za-z_][A-Za-z0-9_]*)", repl, expr)
    return expr


def pretty(code: str) -> str:

    code = code.replace(";clear;", ";\nclear;")

    code = code.replace(";\n}", ";\n}\n")
    return code


def pick_output(inp: Path, explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)

    suffix = inp.suffix or ".sh"
    candidate = inp.with_name(f"{inp.stem}.deobf{suffix}")
    if candidate == inp:
        candidate = inp.with_name(f"{inp.name}.deobf.sh")

    base = candidate
    n = 1
    while candidate.exists():
        candidate = base.with_name(f"{base.stem}.{n}{base.suffix}")
        n += 1
    return candidate


def main() -> int:
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("input", help="obfuscated bash file")
    ap.add_argument("-o", "--output", help="output path (optional)")
    args = ap.parse_args()

    inp = Path(args.input)
    if not inp.is_file():
        print(f"error: {inp}: not a file", file=sys.stderr)
        return 1

    src = inp.read_text(encoding="utf-8", errors="replace")

    variables = parse_assignments(src)
    expr = find_eval_expr(src)
    if expr is None:
        print('error: no eval "…" expression found', file=sys.stderr)
        return 1

    resolved = substitute(expr, variables)
    resolved = pretty(resolved)

    out = pick_output(inp, args.output)
    out.write_text(resolved.rstrip() + "\n", encoding="utf-8")
    print(f"[+] wrote {out}  ({len(resolved.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
