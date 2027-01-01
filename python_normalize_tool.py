#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a three-subcommand Python-source checker/normalizer (brackets, is-not, print-sep) that is dry-run by default and rewrites files only when asked.

## Goal

Termux utilities for small Python-source fixes: verify bracket balance using real tokenizer data, rewrite "is not" comparisons to "!=" on request, and normalize print/cprint separator calls. All commands report first; only explicit flags write files.

## Interface

Constants:
- SEPARATOR_RE: matches a print or cprint call whose first argument is exactly one character inside single or double quotes, followed by optional whitespace, an asterisk, and one or more digits, then any remaining text up to the closing parenthesis.
- DEFAULT_REPLACEMENT = "print('-'*42)"
- OPENERS maps ( to ), [ to ], { to }; CLOSERS is the inverse mapping.
- _RGLIB_SKIP_DIRS: standard heavy-directory skip set used by the walk helper.

From dh: SKIP_DIRS (collection of directory names skipped during scanning) and atomic_write(path, data, encoding=...) atomic temp-plus-rename write.

Dataclass (slots=True) ScanResult: path: Path; count: int = 0; ok: bool = True; detail: str = "".

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]
- find_py_files(inputs: Sequence[Path]) -> list[Path]
- tokens_of(path: Path) -> list[tokenize.TokenInfo]
- brackets_balanced_tokens(path: Path) -> bool
- brackets_balanced_naive(text: str) -> bool
- cmd_brackets(args: argparse.Namespace) -> int
- fix_is_not(path: Path, fix: bool) -> ScanResult
- cmd_is_not(args: argparse.Namespace) -> int
- normalize_separators(content: str, replacement: str) -> tuple[str, int]
- cmd_print_sep(args: argparse.Namespace) -> int
- build_parser() -> argparse.ArgumentParser
- main(argv: Sequence[str] | None = None) -> int

CLI (description "Python source normalizers/checks."; subcommand required, handler default per subcommand):
- brackets: paths nargs="*" type=Path; -n/--naive (original char-counting algorithm); -b/--bad-only (only list unbalanced files); -v/--verbose. Exit 1 when any file is unbalanced or errors, else 0.
- is-not: paths nargs="*" type=Path; -a/--fix (rewrite files, default report). Exit 0 always.
- print-sep: paths nargs="*" type=Path; -r/--replacement default DEFAULT_REPLACEMENT; -a/--fix. Exit 0 always.

## Behavior & Invariants

File collection: inputs or the current directory; directories walked with the helper for *.py; the running script itself is excluded by resolved-path comparison; any path part appearing in SKIP_DIRS disqualifies a file; the result is a sorted set. tokens_of opens the file in binary mode and returns the full tokenize.tokenize stream; TokenError, SyntaxError, and OSError are the expected failure modes.

brackets: token mode counts only OP tokens using a stack — a closer that mismatches the popped opener or arrives on an empty stack makes the file unbalanced, as do leftover openers at the end. The -n flag switches to the original character counter over the raw text (read UTF-8 errors="ignore"), where brackets inside strings and comments do count and a closer on an empty stack is a mismatch. Balanced files print their bare name unless -b; unbalanced files increment the failure count and print "UNBALANCED: {path}" when -b or -v is set; tokenize/parse/IO errors print "error: {path}: {exc}" and count as bad.

is-not: the token scan pairs a NAME token "is" immediately followed by the NAME token "not"; each occurrence increments the count and records its line number. With --fix the "is" token is replaced by the OP token "!=" and the "not" token is dropped, the token stream is untokenized, and the file is rewritten via atomic_write as UTF-8 bytes. Per-file report "[FIXED] {path} -> {count}x (lines a, b)" or "[FOUND] {path} -> {count}x (lines a, b)"; unreadable files print "error: {path}: {detail}". Summary line "Summary: {files} file(s), {hits} instance(s) of 'is not'" plus " (dry run; add --fix)" when not fixing. The rewrite is purely syntactic and only safe for value comparisons, which is why fixing stays opt-in.

print-sep: read each file as UTF-8 errors="ignore", run the separator substitution; a file with matches prints "{path}: {count} replacement(s)" plus " (dry run)" when not fixing, and with --fix is rewritten via atomic_write with the replacement text. Final lines "Summary: {files} file(s), {hits} replacement(s)." and, when hits exist without --fix, "Run with --fix (-a) to apply."

## Constraints

; from __future__ import annotations. Stdlib: argparse, collections.abc, dataclasses, fnmatch, os, pathlib, re, tokenize, typing; dh as above. Keep the tokenize-first strategy (strings and comments respected) with the naive counter preserved behind a flag.

## Known Issues

The merged ScanResult dataclass replaces an earlier NamedTuple that was declared without fields (it would crash); implement the dataclass.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import tokenize
from typing import TYPE_CHECKING

from dh import SKIP_DIRS, atomic_write


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


SEPARATOR_RE: re.Pattern[str] = re.compile(r"""(cprint|print)\s*\(\s*['"](.)['"](\s*\*\s*)(\d+)([^)]*)\)""")
DEFAULT_REPLACEMENT: str = "print('-'*42)"
OPENERS: dict[str, str] = {"(": ")", "[": "]", "{": "}"}
CLOSERS: dict[str, str] = {v: k for k, v in OPENERS.items()}


@dataclass(slots=True)
class ScanResult:
    """Per-file outcome shared by all three checks."""

    path: Path
    count: int = 0
    ok: bool = True
    detail: str = ""


def find_py_files(inputs: Sequence[Path]) -> list[Path]:
    """Collect .py files (excluding this script itself)."""

    roots: list[Path] = list(inputs) or [Path.cwd()]
    self_path: Path = Path(__file__).resolve()
    found: set[Path] = set()
    for root in roots:
        candidates = rglob(root, "*.py") if root.is_dir() else iter((root,))
        for path in candidates:
            if path.is_file() and not SKIP_DIRS.intersection(path.parts) and path.resolve() != self_path:
                found.add(path)
    return sorted(found)


def tokens_of(path: Path) -> list[tokenize.TokenInfo]:
    """Tokenize a Python file."""

    with path.open("rb") as handle:
        return list(tokenize.tokenize(handle.readline))


# --------------------------------------------------------------- brackets
def brackets_balanced_tokens(path: Path) -> bool:
    """Bracket balance over real OP tokens only."""

    stack: list[str] = []
    for tok in tokens_of(path):
        if tok.type != tokenize.OP:
            continue
        if tok.string in OPENERS:
            stack.append(tok.string)
        elif tok.string in CLOSERS and (not stack or stack.pop() != CLOSERS[tok.string]):
            return False
    return not stack


def brackets_balanced_naive(text: str) -> bool:
    """Original character-counting algorithm (strings included)."""
    stack: list[str] = []
    for char in text:
        if char in CLOSERS:
            top: str = stack.pop() if stack else "#"
            if CLOSERS[char] != top:
                return False
        elif char in OPENERS:
            stack.append(char)
    return not stack


def cmd_brackets(args: argparse.Namespace) -> int:
    """List files whose brackets balance (or, with --bad-only, don't)."""

    bad: int = 0
    for path in find_py_files(args.paths):
        try:
            balanced: bool = (
                brackets_balanced_naive(path.read_text(encoding="utf-8", errors="ignore"))
                if args.naive
                else brackets_balanced_tokens(path)
            )
        except (tokenize.TokenError, SyntaxError, OSError) as exc:
            print(f"error: {path}: {exc}")
            bad += 1
            continue
        if balanced and not args.bad_only:
            print(path.name)
        if not balanced:
            bad += 1
            if args.bad_only or args.verbose:
                print(f"UNBALANCED: {path}")
    return 1 if bad else 0


# ----------------------------------------------------------------- is-not
def fix_is_not(path: Path, fix: bool) -> ScanResult:
    """Find (and optionally rewrite) ``is not`` -> ``!=`` via tokens."""

    result: ScanResult = ScanResult(path)
    try:
        tokens: list[tokenize.TokenInfo] = tokens_of(path)
    except (tokenize.TokenError, SyntaxError, OSError) as exc:
        result.ok = False
        result.detail = str(exc)
        return result
    out: list[tokenize.TokenInfo] = []
    lines: list[int] = []
    index: int = 0
    while index < len(tokens):
        tok: tokenize.TokenInfo = tokens[index]
        nxt: tokenize.TokenInfo | None = tokens[index + 1] if index + 1 < len(tokens) else None
        if (
            tok.type == tokenize.NAME
            and tok.string == "is"
            and nxt is not None
            and nxt.type == tokenize.NAME
            and nxt.string == "not"
        ):
            result.count += 1
            lines.append(tok.start[0])
            if fix:
                out.append(tok._replace(type=tokenize.OP, string="!="))
                index += 2
                continue
        out.append(tok)
        index += 1
    result.detail = "lines " + ", ".join(str(n) for n in lines) if lines else ""
    if fix and result.count:
        fixed = tokenize.untokenize(out)
        atomic_write(path, fixed.encode("utf-8") if isinstance(fixed, str) else fixed)
    return result


def cmd_is_not(args: argparse.Namespace) -> int:
    """Report/fix ``is not`` usages."""
    files_total: int = 0
    hits_total: int = 0
    for path in find_py_files(args.paths):
        result: ScanResult = fix_is_not(path, args.fix)
        if not result.ok:
            print(f"error: {path}: {result.detail}")
            continue
        if result.count:
            files_total += 1
            hits_total += result.count
            state: str = "FIXED" if args.fix else "FOUND"
            print(f"[{state}] {path} -> {result.count}x ({result.detail})")
    print(
        f"Summary: {files_total} file(s), {hits_total} instance(s) of 'is not'"
        + ("" if args.fix else " (dry run; add --fix)")
    )
    return 0


# -------------------------------------------------------------- print-sep
def normalize_separators(content: str, replacement: str) -> tuple[str, int]:
    """Replace ``print('='*N)``-style calls; return (new_text, count)."""
    return SEPARATOR_RE.subn(replacement, content)


def cmd_print_sep(args: argparse.Namespace) -> int:
    """Report/fix print-separator calls."""

    files_total: int = 0
    hits_total: int = 0
    for path in find_py_files(args.paths):
        content: str = path.read_text(encoding="utf-8", errors="ignore")
        updated, count = normalize_separators(content, args.replacement)
        if count:
            files_total += 1
            hits_total += count
            print(f"{path}: {count} replacement(s)" + ("" if args.fix else " (dry run)"))
            if args.fix:
                atomic_write(path, updated, encoding="utf-8")
    print(f"Summary: {files_total} file(s), {hits_total} replacement(s).")
    if hits_total and not args.fix:
        print("Run with --fix (-a) to apply.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="Python source normalizers/checks.")
    sub = parser.add_subparsers(dest="command", required=True)
    br = sub.add_parser("brackets", help="Check bracket balance")
    br.add_argument("paths", nargs="*", type=Path)
    br.add_argument("-n", "--naive", action="store_true", help="Original char-counting algorithm")
    br.add_argument("-b", "--bad-only", action="store_true", help="Only list unbalanced files")
    br.add_argument("-v", "--verbose", action="store_true")
    br.set_defaults(handler=cmd_brackets)
    isn = sub.add_parser("is-not", help="Find/fix 'is not' -> '!='")
    isn.add_argument("paths", nargs="*", type=Path)
    isn.add_argument("-a", "--fix", action="store_true", help="Rewrite files (default: report)")
    isn.set_defaults(handler=cmd_is_not)
    ps = sub.add_parser("print-sep", help="Normalize print('='*N) separators")
    ps.add_argument("paths", nargs="*", type=Path)
    ps.add_argument("-r", "--replacement", default=DEFAULT_REPLACEMENT)
    ps.add_argument("-a", "--fix", action="store_true")
    ps.set_defaults(handler=cmd_print_sep)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
