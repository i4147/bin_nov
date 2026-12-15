#!/data/data/com.termux/files/usr/bin/env python
"""Conservatively linearize multiline Python expressions and headers.

This formatter uses only the Python standard library. It is intentionally
source-preserving: it edits continuation whitespace in-place instead of
rebuilding the file from an AST, so comments, quote style, blank lines,
statement order, and suite indentation remain intact.

The formatter collapses implicit and explicit line continuations inside a
logical statement. A logical statement containing a comment is left unchanged,
because moving or deleting such a comment can change its meaning. Every
candidate result is parsed and checked for AST equivalence before it is used.
"""

from __future__ import annotations

import argparse
import ast
import concurrent.futures
import difflib
import io
import os
import sys
import time
import tokenize
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence


DEFAULT_MAX_LINE_LENGTH = 120
DEFAULT_JOBS = 4
SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    "build",
    "dist",
    ".mypy_cache",
    ".pytest_cache",
    ".tox",
}


@dataclass(frozen=True)
class Config:
    max_line_length: int = DEFAULT_MAX_LINE_LENGTH
    check: bool = False
    diff: bool = False
    warn_line_length: bool = False
    quiet: bool = False


@dataclass
class Result:
    path: str
    changed: bool = False
    elapsed_ms: float = 0.0
    error: str | None = None
    diff_text: str = ""
    long_lines: tuple[int, ...] = ()


class FormatError(RuntimeError):
    """Raised when source cannot safely be linearized."""


def _line_offsets(text: str) -> list[int]:
    """Return absolute character offsets for the start of each physical line."""
    offsets = [0]
    for i, char in enumerate(text):
        if char == "\n":
            offsets.append(i + 1)
    return offsets


def _absolute(offsets: Sequence[int], position: tuple[int, int]) -> int:
    row, column = position
    return offsets[row - 1] + column


def _logical_statement_ranges(tokens: Sequence[tokenize.TokenInfo]) -> list[list[tokenize.TokenInfo]]:
    """Group tokens through each NEWLINE, retaining NL continuation tokens."""
    groups: list[list[tokenize.TokenInfo]] = []
    current: list[tokenize.TokenInfo] = []
    for tok in tokens:
        if tok.type in (tokenize.ENCODING, tokenize.ENDMARKER):
            continue
        current.append(tok)
        if tok.type == tokenize.NEWLINE:
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return groups


def _continuation_edit(
    text: str,
    offsets: Sequence[int],
    tok: tokenize.TokenInfo,
    next_tok: tokenize.TokenInfo,
) -> tuple[int, int, str]:
    """Replace a continuation newline and following indentation with one space."""
    start = _absolute(offsets, tok.start)
    # The next token's start includes any indentation on the continued line.
    end = _absolute(offsets, next_tok.start)

    # A backslash continuation is represented in the source immediately before
    # the NL token. Remove the backslash as well as the newline.
    if start > 0 and text[start - 1] == "\\":
        start -= 1

    # NL token spans the physical newline. Include indentation before the next
    # token so that the resulting source has exactly one separating space.
    return start, end, " "


def linearize_source(source: str) -> str:
    """Collapse safe multiline continuations while preserving surrounding text."""
    try:
        token_stream = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError) as exc:
        raise FormatError(f"tokenization failed: {exc}") from exc

    offsets = _line_offsets(source)
    edits: list[tuple[int, int, str]] = []

    for group in _logical_statement_ranges(token_stream):
        continuation_tokens = [tok for tok in group if tok.type == tokenize.NL]
        if not continuation_tokens:
            continue

        # A comment on a continuation line is deliberately preserved verbatim.
        # Flattening it would require relocating it, which can alter scope or
        # comment attachment. Leave that logical statement alone instead.
        if any(tok.type == tokenize.COMMENT for tok in group):
            continue

        for index, tok in enumerate(group):
            if tok.type != tokenize.NL:
                continue
            next_tok = next(
                (
                    candidate
                    for candidate in group[index + 1 :]
                    if candidate.type not in (tokenize.NL, tokenize.COMMENT, tokenize.NEWLINE)
                ),
                None,
            )
            if next_tok is None:
                continue
            start, end, replacement = _continuation_edit(source, offsets, tok, next_tok)

            # Keep the replacement conservative: only consume whitespace and
            # the explicit continuation backslash, never actual source tokens.
            if start < 0 or end > len(source) or start > end:
                raise FormatError("internal continuation span is invalid")
            edits.append((start, end, replacement))

    result = source
    for start, end, replacement in sorted(edits, reverse=True):
        result = result[:start] + replacement + result[end:]

    # Normalize only whitespace directly adjacent to collection/call delimiters
    # and commas. Other spacing is intentionally left as authored.
    try:
        normalized_tokens = list(tokenize.generate_tokens(io.StringIO(result).readline))
    except (tokenize.TokenError, IndentationError) as exc:
        raise FormatError(f"tokenization failed after linearization: {exc}") from exc
    normalized_offsets = _line_offsets(result)
    spacing_edits: list[tuple[int, int, str]] = []
    previous: tokenize.TokenInfo | None = None
    for current in normalized_tokens:
        if current.type in (
            tokenize.ENCODING,
            tokenize.ENDMARKER,
            tokenize.NL,
            tokenize.NEWLINE,
            tokenize.INDENT,
            tokenize.DEDENT,
            tokenize.COMMENT,
        ):
            if current.type == tokenize.COMMENT:
                previous = current
            continue
        if previous is not None and previous.type not in (tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT):
            gap_start = _absolute(normalized_offsets, previous.end)
            gap_end = _absolute(normalized_offsets, current.start)
            if gap_start <= gap_end:
                if previous.type == tokenize.OP and previous.string in "([{":
                    spacing_edits.append((gap_start, gap_end, ""))
                elif current.type == tokenize.OP and current.string in ")]}":
                    spacing_edits.append((gap_start, gap_end, ""))
                elif previous.type == tokenize.OP and previous.string == ",":
                    spacing_edits.append((gap_start, gap_end, " "))
        previous = current

    for start, end, replacement in sorted(spacing_edits, reverse=True):
        result = result[:start] + replacement + result[end:]

    # AST comparison protects against accidental changes to token boundaries,
    # string literals, operators, or statement structure.
    try:
        before = ast.parse(source, type_comments=True)
        after = ast.parse(result, type_comments=True)
    except SyntaxError as exc:
        raise FormatError(f"formatted source is not valid Python: {exc}") from exc

    if ast.dump(before, include_attributes=False) != ast.dump(after, include_attributes=False):
        raise FormatError("AST changed; refusing to apply this formatting result")

    return result


def _detect_encoding(raw: bytes) -> str:
    try:
        return tokenize.detect_encoding(io.BytesIO(raw).readline)[0]
    except SyntaxError as exc:
        raise FormatError(f"cannot determine source encoding: {exc}") from exc


def format_bytes(raw: bytes) -> bytes:
    """Format source bytes, preserving its declared encoding and BOM behavior."""
    encoding = _detect_encoding(raw)
    try:
        source = raw.decode(encoding)
    except UnicodeDecodeError as exc:
        raise FormatError(f"cannot decode source as {encoding}: {exc}") from exc

    formatted = linearize_source(source)
    try:
        return formatted.encode(encoding)
    except UnicodeEncodeError as exc:
        raise FormatError(f"formatted source cannot be encoded as {encoding}: {exc}") from exc


def discover_python_files(inputs: Sequence[str]) -> list[Path]:
    targets = [Path(item) for item in inputs] if inputs else [Path(".")]
    found: dict[Path, Path] = {}

    for target in targets:
        if not target.exists():
            raise FileNotFoundError(f"input path does not exist: {target}")
        if target.is_file():
            if target.suffix == ".py":
                found[target.resolve()] = target
            continue
        if target.is_dir():
            for root, dirs, names in os.walk(target):
                dirs[:] = sorted(name for name in dirs if name not in SKIP_DIRS and not name.endswith(".dist-info"))
                for name in sorted(names):
                    if name.endswith(".py"):
                        path = Path(root) / name
                        found[path.resolve()] = path

    return sorted(found.values(), key=lambda path: str(path))


def _long_lines(text: str, limit: int) -> tuple[int, ...]:
    return tuple(number for number, line in enumerate(text.splitlines(), 1) if len(line) > limit)


def process_file(path_text: str, config: Config) -> Result:
    path = Path(path_text)
    started = time.perf_counter()
    try:
        original = path.read_bytes()
        formatted = format_bytes(original)
        encoding = _detect_encoding(original)
        original_text = original.decode(encoding)
        formatted_text = formatted.decode(encoding)
        changed = original != formatted

        diff_text = ""
        if changed and config.diff:
            diff_text = "".join(
                difflib.unified_diff(
                    original_text.splitlines(keepends=True),
                    formatted_text.splitlines(keepends=True),
                    fromfile=f"a/{path}",
                    tofile=f"b/{path}",
                )
            )

        return Result(
            path=path_text,
            changed=changed,
            elapsed_ms=(time.perf_counter() - started) * 1000,
            diff_text=diff_text,
            long_lines=_long_lines(formatted_text, config.max_line_length) if config.warn_line_length else (),
        )
    except Exception as exc:
        return Result(
            path=path_text,
            error=str(exc),
            elapsed_ms=(time.perf_counter() - started) * 1000,
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Linearize multiline Python continuations without rebuilding the AST or reformatting unrelated source."
        )
    )
    parser.add_argument("paths", nargs="*", help="Python files/directories (default: current directory)")
    parser.add_argument("-c", "--check", action="store_true", help="Report files that would change")
    parser.add_argument("--diff", action="store_true", help="Show unified diffs; do not write files")
    parser.add_argument("--warn-line-length", action="store_true", help="Report lines over the configured limit")
    parser.add_argument("--max-line-length", type=int, default=DEFAULT_MAX_LINE_LENGTH)
    parser.add_argument("-j", "--jobs", type=int, default=DEFAULT_JOBS, help="Worker processes (default: 4)")
    parser.add_argument("-q", "--quiet", action="store_true", help="Suppress normal status output")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.max_line_length < 1:
        parser.error("--max-line-length must be at least 1")
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")
    if args.check and args.diff:
        parser.error("--check and --diff cannot be used together")

    try:
        paths = discover_python_files(args.paths)
    except FileNotFoundError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2

    if not paths:
        if not args.quiet:
            print("No Python files found.")
        return 0

    config = Config(
        max_line_length=args.max_line_length,
        check=args.check,
        diff=args.diff,
        warn_line_length=args.warn_line_length,
        quiet=args.quiet,
    )
    work = [(str(path), config) for path in paths]

    if len(work) > 1 and args.jobs > 1:
        with concurrent.futures.ProcessPoolExecutor(max_workers=min(args.jobs, len(work))) as pool:
            results = list(pool.map(_process_worker, work))
    else:
        results = [process_file(*item) for item in work]

    changed: list[str] = []
    errors = 0

    for result in results:
        if result.error:
            errors += 1
            print(f"[error] {result.path}: {result.error}", file=sys.stderr)
            continue

        if result.long_lines:
            numbers = ", ".join(map(str, result.long_lines))
            print(
                f"[warn] {result.path}: lines over {config.max_line_length}: {numbers}",
                file=sys.stderr,
            )

        if result.diff_text:
            sys.stdout.write(result.diff_text)

        if result.changed:
            changed.append(result.path)
            if not args.check and not args.diff:
                try:
                    path = Path(result.path)
                    path.write_bytes(format_bytes(path.read_bytes()))
                except Exception as exc:
                    errors += 1
                    print(f"[error] {result.path}: write failed: {exc}", file=sys.stderr)
                    continue

        if not args.quiet and not args.check and not args.diff:
            status = "changed" if result.changed else "unchanged"
            print(f"{result.path} ({result.elapsed_ms:.0f} ms, {status})")

        if args.check and result.changed and not args.quiet:
            print(f"[needs-format] {result.path}")

    if args.check and not args.quiet:
        if changed:
            print(f"{len(changed)} file(s) would change.")
        elif not errors:
            print("All matched files are already linearized.")

    if errors:
        return 1
    if args.check and changed:
        return 1
    return 0


def _process_worker(item: tuple[str, Config]) -> Result:
    return process_file(*item)


if __name__ == "__main__":
    raise SystemExit(main())
