#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a parallel fixer that rewrites Python string literals and f-string chunks whose backslash sequences raise SyntaxWarning: invalid escape sequence by doubling the offending backslashes, with dry-run and quiet modes and a warning-counting exit code.

## Goal

Given one or more file and directory paths, tokenize every Python file, find literals that compile with SyntaxWarning for invalid escape sequences, and rewrite them in place so the module compiles clean where possible. --dry-run reports without writing; --quiet hides per-file lines. Termux CLI; a process pool parallelizes over files.

## Interface

Constants and aliases: _RGLIB_SKIP_DIRS, the set of directory names pruned while walking (VCS dirs, __pycache__, caches, virtualenvs, node_modules, build and dist, IDE dirs); VALID_ESCAPES, a frozenset of the characters that may legitimately follow a backslash in a non-raw string: backslash itself, single and double quote, the letters a b f n r t v, an actual newline and carriage return, the octal digits 0 through 7, and the letters x N u U; HAS_FSTRING_TOKENS, True when tokenize has FSTRING_START (Python 3.12+); SELF_PATH, this module's resolved path; Fix = (start row and column, end row and column, replacement); Result = (path, status, warnings before, warnings after).

Functions: rglob(root, pattern="*", skip_dirs=None) (scandir walk, fnmatchcase on entry names, never follows symlinks, prunes skip_dirs, delegates patterns containing a slash to Path.rglob, silently skips unreadable directories); _fix_body(body: str) -> str | None; _fix_string_literal(tok_src: str) -> str | None; fix_source(src: str) -> str; syntax_warnings(src: str, filename: str) -> list[str] | None; _is_self(p: Path) -> bool; iter_py_files(root: Path) -> list[Path]; process_file(path_str: str, dry_run: bool, quiet: bool) -> Result; main(argv: list[str] | None = None) -> int.

CLI: positional paths nargs="+" type Path; -n/--dry-run store_true; -q/--quiet store_true.

## Behavior and Invariants

- _fix_body walks the raw body: a backslash followed by a VALID_ESCAPES character is kept; any other backslash is doubled; a trailing lone backslash is kept. Return the new text only when something changed, else None.
- _fix_string_literal splits the leading alphabetic prefix, requires the remainder to start with a quote, detects triple-quoted literals, and returns None for raw-prefixed literals (an r anywhere in the prefix, case-insensitive), malformed quoting, or a body needing no change; otherwise returns prefix plus quotes around the fixed body.
- fix_source tokenizes from an in-memory stream (TokenError, IndentationError or SyntaxError leave the source unchanged), collects fixes for STRING tokens and, when available, FSTRING_MIDDLE tokens not inside a raw f-string (raw-ness tracked per nesting level via FSTRING_START and FSTRING_END), then applies fixes in reverse source order by 1-based row and column; a fix spanning rows collapses those rows into one line (text before the start column, the replacement, text after the end column). No fixes returns the original string.
- syntax_warnings compiles with warnings captured under an always filter and returns the SyntaxWarning messages, or None when compilation raises SyntaxError.
- iter_py_files: resolved root, sorted rglob for *.py, dropping symlinks, files under any directory named in dh.SKIP_DIRS, and this file itself.
- Per file, run in a multiprocessing.Pool of dh.MAX_WORKERS workers via starmap; statuses: skipped (symlink, self, unreadable or undecodable), error (source or fixed source does not compile, or the write fails), clean (no warnings), unfixable (warnings but no textual change), fixed (rewrite leaves no warnings), partial (some remain); each result carries before and after warning counts. Writes use dh.atomic_write (temp plus rename, utf-8) and are skipped under --dry-run.
- Path expansion: directories expand via iter_py_files; plain files are taken unless symlink or self; missing paths print "error: not found: {p}" to stderr. No targets prints "no files to process" and returns 0.
- Reporting: per file (suppressed by --quiet but always counted) "fixed: {path}" on stdout; "partial: {path}  (N warning(s) remain)" on stderr; "unfixable: {path}  (N warning(s))" on stdout; "error: {path}" on stderr; clean files print nothing. Always print "summary: " plus sorted comma-space-joined status=count pairs. Exit 1 when any error, partial or unfixable count is nonzero, else 0.

## Known Issues

The module docstring also promises prefixing literals with r when they contain no valid escapes; the required behavior is doubling the offending backslashes only, and raw literals are never modified.

## Constraints


- Stdlib: argparse, fnmatch, io, os, pathlib, sys, tokenize, warnings; multiprocessing imported inside main. External dh as used: MAX_WORKERS (int pool size), SKIP_DIRS (directory-name collection), atomic_write(path, text, encoding="utf-8").
- Target files are only read and compiled, never executed; the hot path is the tokenize-and-resplice fixer.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import io
import os
from pathlib import Path
import sys
import tokenize
import warnings

from dh import MAX_WORKERS, SKIP_DIRS, atomic_write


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


VALID_ESCAPES: frozenset[str] = frozenset("\\'\"abfnrtv\n\r01234567xNuU")
HAS_FSTRING_TOKENS: bool = hasattr(tokenize, "FSTRING_START")
SELF_PATH: Path = Path(__file__).resolve()
Fix = tuple[tuple[int, int], tuple[int, int], str]
Result = tuple[str, str, int, int]


def _fix_body(body: str) -> str | None:
    out: list[str] = []
    changed = False
    i, n = 0, len(body)
    while i < n:
        c = body[i]
        if c == "\\" and i + 1 < n:
            nxt = body[i + 1]
            if nxt in VALID_ESCAPES:
                out.append(c)
                out.append(nxt)
            else:
                out.append("\\\\")
                out.append(nxt)
                changed = True
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out) if changed else None


def _fix_string_literal(tok_src: str) -> str | None:
    i = 0
    while i < len(tok_src) and tok_src[i].isalpha():
        i += 1
    prefix, rest = tok_src[:i], tok_src[i:]
    if not rest or rest[0] not in ('"', "'"):
        return None
    q = rest[0]
    quote = q * 3 if rest.startswith(q * 3) else q
    if len(rest) < 2 * len(quote) or not rest.endswith(quote):
        return None
    if "r" in prefix.lower():
        return None
    body = rest[len(quote) : -len(quote)]
    new_body = _fix_body(body)
    if new_body is None:
        return None
    return prefix + quote + new_body + quote


def fix_source(src: str) -> str:

    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(src).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return src
    fixes: list[Fix] = []
    fstring_raw: list[bool] = []
    for tok in tokens:
        t = tok.type
        if t == tokenize.STRING:
            fixed = _fix_string_literal(tok.string)
            if fixed is not None and fixed != tok.string:
                fixes.append((tok.start, tok.end, fixed))
        elif HAS_FSTRING_TOKENS and t == tokenize.FSTRING_START:
            fstring_raw.append("r" in tok.string[:-1].lower())
        elif HAS_FSTRING_TOKENS and t == tokenize.FSTRING_END:
            if fstring_raw:
                fstring_raw.pop()
        elif HAS_FSTRING_TOKENS and t == tokenize.FSTRING_MIDDLE and not (fstring_raw and fstring_raw[-1]):
            nb = _fix_body(tok.string)
            if nb is not None and nb != tok.string:
                fixes.append((tok.start, tok.end, nb))
    if not fixes:
        return src
    lines = src.splitlines(keepends=True)
    for (sr, sc), (er, ec), new in sorted(fixes, key=lambda f: f[0], reverse=True):
        if sr == er:
            line = lines[sr - 1]
            lines[sr - 1] = line[:sc] + new + line[ec:]
        else:
            first = lines[sr - 1][:sc]
            last = lines[er - 1][ec:]
            lines[sr - 1 : er] = [first + new + last]
    return "".join(lines)


def syntax_warnings(src: str, filename: str) -> list[str] | None:

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            compile(src, filename, "exec")
        except SyntaxError:
            return None
        return [str(w.message) for w in caught if issubclass(w.category, SyntaxWarning)]


def _is_self(p: Path) -> bool:
    try:
        return p.resolve() == SELF_PATH
    except OSError:
        return False


def iter_py_files(root: Path) -> list[Path]:

    root = root.resolve()
    out: list[Path] = []
    for p in sorted(rglob(root, "*.py")):
        if p.is_symlink():
            continue
        try:
            rel = p.relative_to(root)
        except ValueError:
            continue
        if any(part in SKIP_DIRS for part in rel.parts[:-1]):
            continue
        if _is_self(p):
            continue
        out.append(p)
    return out


def process_file(path_str: str, dry_run: bool, quiet: bool) -> Result:

    p = Path(path_str)
    if p.is_symlink() or _is_self(p):
        return (path_str, "skipped", 0, 0)
    try:
        src = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return (path_str, "skipped", 0, 0)
    warns = syntax_warnings(src, path_str)
    if warns is None:
        return (path_str, "error", 0, 0)
    if not warns:
        return (path_str, "clean", 0, 0)
    fixed = fix_source(src)
    if fixed == src:
        return (path_str, "unfixable", len(warns), len(warns))
    remaining = syntax_warnings(fixed, path_str)
    if remaining is None:
        return (path_str, "error", len(warns), len(warns))
    if not dry_run:
        try:
            atomic_write(p, fixed, encoding="utf-8")
        except OSError:
            return (path_str, "error", len(warns), len(warns))
    status = "fixed" if not remaining else "partial"
    return (path_str, status, len(warns), len(remaining))


def main(argv: list[str] | None = None) -> int:

    import multiprocessing as mp

    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+", type=Path)
    ap.add_argument("-n", "--dry-run", action="store_true")
    ap.add_argument("-q", "--quiet", action="store_true")
    args = ap.parse_args(argv)
    targets: list[str] = []
    for p in args.paths:
        if p.is_dir():
            targets.extend(str(x) for x in iter_py_files(p))
        elif p.is_file():
            if p.is_symlink() or _is_self(p):
                continue
            targets.append(str(p))
        else:
            print(f"error: not found: {p}", file=sys.stderr)
    if not targets:
        print("no files to process")
        return 0
    tasks: list[tuple[str, bool, bool]] = [(t, args.dry_run, args.quiet) for t in targets]
    with mp.Pool(MAX_WORKERS) as pool:
        results: list[Result] = pool.starmap(process_file, tasks)
    counts: dict[str, int] = {}
    for path, status, before, after in results:
        counts[status] = counts.get(status, 0) + 1
        if args.quiet:
            continue
        if status == "fixed":
            print(f"fixed: {path}")
        elif status == "partial":
            print(f"partial: {path}  ({after} warning(s) remain)", file=sys.stderr)
        elif status == "unfixable":
            print(f"unfixable: {path}  ({before} warning(s))")
        elif status == "error":
            print(f"error: {path}", file=sys.stderr)
    print("summary: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    bad = counts.get("error", 0) + counts.get("partial", 0) + counts.get("unfixable", 0)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
