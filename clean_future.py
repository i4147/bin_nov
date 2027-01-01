#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a batch utility that strips every from __future__ import statement from Python files, in parallel when worthwhile, reporting per-file byte savings.

## Goal
Target Python 3.10+. The tool walks the given roots (default: current directory) for Python files, removes all __future__ import statements with AST precision, rewrites only changed files atomically, and prints a per-file savings report plus a final count line.

## Interface
- strip_future_imports(text: str) -> str: parse with ast; collect every ast.ImportFrom whose module equals __future__ together with its full line span (end_lineno falling back to lineno); delete those source lines; additionally drop leading blank lines, but only when the original first line was non-blank; raise SyntaxError for invalid Python; return the text unchanged when nothing matched. Removal is by AST line numbers, so every syntactic form (single name, comma list, parenthesized or multi-line list, aliases, trailing comments) is handled.
- _process_one(path_str: str) -> tuple[str, int, int, str | None]: returns (path, before bytes, after bytes, error or None); before == after exactly when the file was untouched; errors never leave partial writes.
- _process_batch(paths: list[str]) -> list of per-file results.
- _iter_results(paths: list[str], workers: int) -> Iterator of per-file results in walk order: sequential below _PARALLEL_THRESHOLD files or when workers <= 1; otherwise a ProcessPoolExecutor over batches of size max(8, ceiling of len divided by workers times 4), with at most one worker per batch, using ex.map so output order is preserved.
- main(argv: Sequence[str]) -> int: roots from argv[1:] else the current directory; paths from dh.get_pyfiles; iterate with workers 8; print skip lines to stderr and change lines to stdout; always return 0. Entry: sys.exit(main(sys.argv)).
- Constants: _FAST_MARKER = the byte string __future__; _PARALLEL_THRESHOLD = 100.
- dh helpers (device-side lib, not in this repo): get_pyfiles(root) yields Python source paths under root recursively; atomic_write(path, text) replaces file content atomically (temporary file plus rename).

## Behavior & Invariants
- Fast path: when the byte marker is absent the file is skipped before any decoding or parsing, reported as unchanged with equal sizes.
- Decode with UTF-8 plus BOM stripping (utf-8-sig). Failures are reported as skip lines with the prefixes read:, decode:, parse: or write: followed by the exception text, printed to stderr as "skip   {path}: {message}".
- Changed files print the path, four spaces, and the removed byte count wrapped in ANSI color 38;5;10 with a trailing reset (ESC is byte 0x1B).
- The final line is "scanned {N} python files, modified {M}"; with no files it is "scanned 0 python files, modified 0".

## Constraints
Shebang line: #!/data/data/com.termux/files/usr/bin/env python. Must include from __future__ import annotations. Stdlib: ast, pathlib, sys, typing; concurrent.futures imported lazily inside _iter_results. Third-party: dh, only get_pyfiles and atomic_write as specified.
"""

from __future__ import annotations
import ast
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Iterator, Sequence

from dh import atomic_write, get_pyfiles


# ---------------------------------------------------------------------------
# core transformer (pure, testable)
# ---------------------------------------------------------------------------


def strip_future_imports(text: str) -> str:
    """Remove every ``from __future__ import ...`` statement from *text*.

    Raises :class:`SyntaxError` if *text* is not valid Python.
    """

    tree = ast.parse(text)

    ranges: list[tuple[int, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            end = getattr(node, "end_lineno", None) or node.lineno
            ranges.append((node.lineno, end))

    if not ranges:
        return text

    ranges.sort()
    lines = text.split("\n")  # \n only: matches AST line numbering
    remove: set[int] = set()
    for start, end in ranges:
        remove.update(range(start - 1, end))
    new_lines = [ln for i, ln in enumerate(lines) if i not in remove]

    # Drop leading blank residue left by the removed import (and the blank
    # line after it), but only if the file originally started non-blank.
    if lines and lines[0].strip() and new_lines and not new_lines[0].strip():
        while new_lines and not new_lines[0].strip():
            new_lines.pop(0)

    return "\n".join(new_lines)


# ---------------------------------------------------------------------------
# per-file work (runs inside worker processes)
# ---------------------------------------------------------------------------

_FAST_MARKER: bytes = b"__future__"


def _process_one(path_str: str) -> tuple[str, int, int, str | None]:
    """Return ``(path, before_bytes, after_bytes, error_or_None)``.

    ``before == after`` iff the file was not modified.  ``error`` non-None
    means the file was skipped (never a partial write).
    """

    path = Path(path_str)
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return path_str, 0, 0, f"read: {exc}"

    # ── fast path ──────────────────────────────────────────────────────
    # Bytes, not regex: `in` is a plain Boyer-Moore-ish scan in CPython and
    # beats `re.search` for a fixed literal.  Either would work; this is
    # the cheapest possible "should I bother?" test.
    if _FAST_MARKER not in raw:
        return path_str, len(raw), len(raw), None

    try:
        text = raw.decode("utf-8-sig")  # strips BOM if present
    except UnicodeDecodeError as exc:
        return path_str, len(raw), len(raw), f"decode: {exc}"

    try:
        updated = strip_future_imports(text)
    except SyntaxError as exc:
        return path_str, len(raw), len(raw), f"parse: {exc}"

    if updated == text:
        return path_str, len(raw), len(raw), None

    try:
        atomic_write(path, updated)
    except Exception as exc:  # noqa: BLE001
        return path_str, len(raw), len(raw), f"write: {exc}"

    return path_str, len(raw), len(updated.encode("utf-8")), None


def _process_batch(paths: list[str]) -> list[tuple[str, int, int, str | None]]:
    return [_process_one(p) for p in paths]


# ---------------------------------------------------------------------------
# driver
# ---------------------------------------------------------------------------

# Below this many files the ProcessPoolExecutor startup (~150 ms on Linux,
# more on Windows) costs more than sequential processing.  Tune to taste.
_PARALLEL_THRESHOLD: int = 100


def _iter_results(paths: list[str], workers: int) -> Iterator[tuple[str, int, int, str | None]]:
    """Yield per-file results, in walk order, sequential or parallel."""

    from concurrent.futures import ProcessPoolExecutor

    if len(paths) < _PARALLEL_THRESHOLD or workers <= 1:
        for p in paths:
            yield _process_one(p)
        return

    # Aim for ~4 batches per worker so we get load-balancing without
    # drowning in IPC.  Floor of 8 amortises pickling on tiny runs.
    target_batches = workers * 4
    batch_size = max(8, (len(paths) + target_batches - 1) // target_batches)
    batches = [paths[i : i + batch_size] for i in range(0, len(paths), batch_size)]

    workers = min(workers, len(batches))
    with ProcessPoolExecutor(max_workers=workers) as ex:
        # ex.map preserves input order, so per-file output stays in walk
        # order and remains comparable across runs.
        for batch_result in ex.map(_process_batch, batches):
            yield from batch_result


def main(argv: Sequence[str]) -> int:

    roots = [Path(r) for r in argv[1:]] or [Path.cwd()]
    paths = [str(p) for root in roots for p in get_pyfiles(root)]

    if not paths:
        print("scanned 0 python files, modified 0")
        return 0

    scanned = changed = 0
    for path_str, before, after, err in _iter_results(paths, 8):
        scanned += 1
        if err is not None:
            print(f"skip   {path_str}: {err}", file=sys.stderr)
            continue
        if after != before:
            changed += 1
            print(f"{path_str}    \x1b[38;5;10m{before - after}\x1b[0m")

    print(f"scanned {scanned} python files, modified {changed}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
