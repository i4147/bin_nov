#!/data/data/com.termux/files/usr/bin/env python

"""
add_short_flags.py - add one-letter aliases to argparse long options, in place.

Scans Python files recursively, finds ``add_argument("--long", ...)`` calls
that declare *only* long names, and inserts a short alias (``"-l", ``) right
before the long one — provided the alias is not already used by another flag
in the same file.  The file's original quoting style is preserved.

The tool's own flags are:

    --backup  / -b    create a ``.bak`` copy before modifying a file
    --diff    / -d    print a unified diff of the proposed change
    --write   / -w    actually write the changes (otherwise dry-run)
    --dry-run / -n    never modify anything (default behaviour)

Conflict handling
-----------------
``--diff`` gets ``-d``.  ``--dry-run`` also wants ``-d`` but it is taken, so
the script walks the name and uses ``-r``.  ``--backup`` -> ``-b``,
``--write`` -> ``-w``, ``--dry-run`` -> ``-r``.

Example
-------
Given a file ``tool.py`` containing::

    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--backup", action="store_true")
    parser.add_argument("--diff", action="store_true")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")  # already has short

Running::

    python add_short_flags.py --write --backup

rewrites it to::

    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("-b", "--backup", action="store_true")
    parser.add_argument("-d", "--diff", action="store_true")
    parser.add_argument("-w", "--write", action="store_true")
    parser.add_argument("-r", "--dry-run", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")  # untouched
"""

from __future__ import annotations

import ast
from typing import Iterator

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

SKIP_DIRS: set[str] = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    "venv",
    ".venv",
    "env",
    ".env",
    "node_modules",
    "build",
    "dist",
    ".tox",
}

# ---------------------------------------------------------------------------
# AST helpers
# ---------------------------------------------------------------------------


def uses_argparse(tree: ast.AST) -> bool:
    """Return True if the module imports argparse."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(a.name == "argparse" for a in node.names):
                return True
        elif isinstance(node, ast.ImportFrom):
            if node.module == "argparse":
                return True
    return False


def iter_add_argument_calls(tree: ast.AST) -> Iterator[ast.AST]:
    """Yield every `...add_argument(...)` / `add_argument(...)` call."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Attribute) and fn.attr == "add_argument":
                yield node
            elif isinstance(fn, ast.Name) and fn.id == "add_argument":
                yield node


def flag_string_nodes(call: ast.Call) -> list[ast.Constant]:
    """Return string-literal args that look like flags (start with '-')."""
    result = []
    for arg in call.args:
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value.startswith("-"):
            result.append(arg)
    return result


def collect_used_flags(tree: ast.AST) -> set[str]:
    """Every flag string already declared in the module (no per-parser scope)."""
    used: set[str] = set()
    for call in iter_add_argument_calls(tree):
        for node in flag_string_nodes(call):
            used.add(node.value)
    return used


def pick_short_flag(long_name: str, used: set[str]) -> str | None:
    """Pick an unused one-letter alias, preferring the first letter of the name."""
    base = long_name.lstrip("-").replace("_", "-")
    for ch in base:
        if not ch.isalpha():
            continue
        for case in (ch.lower(), ch.upper()):
            candidate = "-" + case
            if candidate not in used:
                return candidate
    return None


# ---------------------------------------------------------------------------
# Compute + apply insertions
# ---------------------------------------------------------------------------


def compute_insertions(tree: ast.AST, source: str) -> list[tuple[int, int, str]]:
    """
    Return a list of ``(lineno, byte_col, text)`` insertions.

    ``ast`` reports ``col_offset`` in UTF-8 *bytes*, so we keep everything in
    bytes until the very end.
    """
    used = collect_used_flags(tree)
    insertions: list[tuple[int, int, str]] = []

    for call in iter_add_argument_calls(tree):
        flag_nodes = flag_string_nodes(call)
        longs = [n for n in flag_nodes if n.value.startswith("--")]
        shorts = [n for n in flag_nodes if not n.value.startswith("--")]
        if not longs or shorts:
            continue  # nothing to do, or already has a short form

        for long_node in longs:
            alias = pick_short_flag(long_node.value, used)
            if alias is None:
                continue
            used.add(alias)

            # Preserve the original quote character of the long flag.
            segment = ast.get_source_segment(source, long_node) or ""
            quote = segment[0] if segment[:1] in ('"', "'") else '"'
            text = f"{quote}{alias}{quote}, "
            insertions.append((long_node.lineno, long_node.col_offset, text))

    return insertions


def apply_insertions(source: str, insertions: list[tuple[int, int, str]]) -> str:
    from collections import defaultdict

    if not insertions:
        return source

    lines = source.splitlines(keepends=True)
    per_line: dict[int, list[tuple[int, str]]] = defaultdict(list)
    for lineno, col, text in insertions:
        per_line[lineno].append((col, text))

    for lineno, items in per_line.items():
        data = lines[lineno - 1].encode("utf-8")
        # Apply right-to-left so earlier columns remain valid.
        for col, text in sorted(items, key=lambda x: x[0], reverse=True):
            data = data[:col] + text.encode("utf-8") + data[col:]
        lines[lineno - 1] = data.decode("utf-8")

    return "".join(lines)


# ---------------------------------------------------------------------------
# File processing
# ---------------------------------------------------------------------------


def process_file(
    path: str,
    *,
    write: bool,
    backup: bool,
    show_diff: bool,
) -> bool:
    """Return True if the file was (or would be) modified."""
    import difflib
    import shutil
    import sys

    try:
        with open(path, "r", encoding="utf-8") as fh:
            source = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        print(f"[skip] {path}: {exc}", file=sys.stderr)
        return False

    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as exc:
        print(f"[skip] {path}: syntax error: {exc}", file=sys.stderr)
        return False

    if not uses_argparse(tree):
        return False

    insertions = compute_insertions(tree, source)
    if not insertions:
        return False

    new_source = apply_insertions(source, insertions)
    if new_source == source:
        return False

    if show_diff:
        sys.stdout.writelines(
            difflib.unified_diff(
                source.splitlines(keepends=True),
                new_source.splitlines(keepends=True),
                fromfile=f"a/{path}",
                tofile=f"b/{path}",
            )
        )
        sys.stdout.flush()

    if write:
        if backup:
            shutil.copy2(path, path + ".bak")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(new_source)
        print(f"[updated]  {path}  (+{len(insertions)} alias)", file=sys.stderr)
    else:
        print(
            f"[dry-run]  {path}  would add {len(insertions)} alias(es)",
            file=sys.stderr,
        )
    return True


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    import argparse
    import os

    ap = argparse.ArgumentParser(
        description="Add one-letter aliases to argparse long flags in-place.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("Example\n-------", 1)[1],
    )
    ap.add_argument("-p", "--path", default=".", help="root directory (default: .)")
    ap.add_argument(
        "--backup",
        "-b",
        action="store_true",
        help="write a .bak copy before modifying each file",
    )
    ap.add_argument(
        "--diff",
        "-d",
        action="store_true",
        help="print a unified diff for each proposed change",
    )
    ap.add_argument(
        "--write",
        "-w",
        action="store_true",
        help="modify files in place (default is dry-run)",
    )
    ap.add_argument(
        "--dry-run",
        "-n",
        action="store_true",
        help="never modify anything (overrides --write)",
    )
    args = ap.parse_args(argv)

    write = args.write and not args.dry_run

    touched = 0
    for dirpath, dirnames, filenames in os.walk(args.path):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fname in filenames:
            if not fname.endswith(".py"):
                continue
            full = os.path.join(dirpath, fname)
            if os.path.abspath(full) == os.path.abspath(__file__):
                continue
            if process_file(
                full,
                write=write,
                backup=args.backup,
                show_diff=args.diff,
            ):
                touched += 1

    verb = "modified" if write else "would modify"
    print(f"\nDone. {verb} {touched} file(s).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
