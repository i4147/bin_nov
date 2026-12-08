#!/data/data/com.termux/files/usr/bin/env python
# File: text_reformatter.py

"""Reflow long lines in Python module docstrings or plain text files."""

from __future__ import annotations

import argparse
import ast
import re
from pathlib import Path
from typing import Callable


MAX_LINE: int = 80
SKIP_DIRS: frozenset[str] = frozenset({
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    "node_modules",
    ".mypy_cache",
    ".pytest_cache",
    ".tox",
    "build",
    "dist",
})
MODES: dict[str, str] = {"docstring": ".py", "text": ".txt"}

_BEFORE_MARKER = re.compile(r"[ \t\n]+(?=(?:\d+[.)]|\(\d+\)|[-*•]|\*\*[^*\n]+\*\*)\s)")
_COMMA_SPLIT = re.compile(r",[ \t]+")
_SEMICOLON_SPLIT = re.compile(r";[ \t]+")
_LEAD = re.compile(r"^([ \t]*(?:\r?\n[ \t]*)*)")
_TRAIL = re.compile(r"([ \t]*(?:\r?\n[ \t]*)*)\Z")
_STRING_HEAD = re.compile(r'^([rRbBuUfF]*)("""|\'\'\'|"|\')')

EPILOG: str = """\
examples:
  python text_reformatter.py docstring ~/projects/mylib
  python text_reformatter.py text notes/ --max-line 100
  python text_reformatter.py docstring . --max-line 0
"""


def reformat_text(text: str, max_line: int = MAX_LINE) -> str:
    """Break lines after list markers and commas, and split long lines at semicolons."""
    if not text.strip():
        return text
    lead_match = _LEAD.match(text)
    leading = lead_match.group(1) if lead_match else ""
    trail_match = _TRAIL.search(text, len(leading))
    trailing = trail_match.group(1) if trail_match else ""
    core = text[len(leading) : len(text) - len(trailing)]
    indent = leading.rsplit("\n", 1)[-1] if "\n" in leading else ""

    core = _BEFORE_MARKER.sub("\n" + indent, core)
    core = _COMMA_SPLIT.sub(",\n" + indent, core)
    if max_line > 0:
        rebuilt = []
        for line in core.split("\n"):
            if len(line) > max_line and ";" in line:
                line = _SEMICOLON_SPLIT.sub(";\n" + indent, line)
            rebuilt.append(line)
        core = "\n".join(rebuilt)
    return leading + core + trailing


def _read_bytes(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write to a temp file in the same directory, then rename it into place."""
    import os
    import tempfile

    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def _module_docstring_node(tree: ast.Module) -> ast.Constant | None:
    if not tree.body:
        return None
    first = tree.body[0]
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
        return first.value
    return None


def _byte_offset(lines: list[bytes], lineno: int, col: int) -> int:
    # ast column offsets are UTF-8 byte offsets, so slice the raw bytes.
    return sum(len(line) for line in lines[: lineno - 1]) + col


def format_docstring_file(path: Path, max_line: int) -> bool:
    data = _read_bytes(path)
    if data is None:
        return False
    try:
        source = data.decode("utf-8")
        tree = ast.parse(source)
    except (UnicodeDecodeError, SyntaxError, ValueError):
        return False

    node = _module_docstring_node(tree)
    if node is None or node.end_lineno is None or node.end_col_offset is None:
        return False

    lines = data.splitlines(keepends=True)
    start = _byte_offset(lines, node.lineno, node.col_offset)
    end = _byte_offset(lines, node.end_lineno, node.end_col_offset)
    try:
        raw = data[start:end].decode("utf-8")
    except UnicodeDecodeError:
        return False

    head = _STRING_HEAD.match(raw)
    if not head or not raw.endswith(head.group(2)):
        return False
    prefix, quote = head.group(1), head.group(2)
    inner = raw[len(prefix) + len(quote) : -len(quote)]
    new_inner = reformat_text(inner, max_line)
    if new_inner == inner:
        return False

    if len(quote) == 1:
        # A single-quoted string cannot span lines, so promote it to triple quotes.
        if '"""' in new_inner or new_inner.endswith('"'):
            return False
        new_raw = f'{prefix}"""{new_inner}"""'
    else:
        new_raw = prefix + quote + new_inner + quote

    new_data = data[:start] + new_raw.encode("utf-8") + data[end:]
    try:
        new_tree = ast.parse(new_data.decode("utf-8"))
    except (UnicodeDecodeError, SyntaxError, ValueError):
        return False
    if _module_docstring_node(new_tree) is None:
        return False

    atomic_write_bytes(path, new_data)
    return True


def format_text_file(path: Path, max_line: int) -> bool:
    data = _read_bytes(path)
    if data is None:
        return False
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    new_text = reformat_text(text, max_line)
    if new_text == text:
        return False
    atomic_write_bytes(path, new_text.encode("utf-8"))
    return True


FORMATTERS: dict[str, Callable[[Path, int], bool]] = {
    "docstring": format_docstring_file,
    "text": format_text_file,
}


def iter_files(root: Path, suffix: str):
    """Walk the tree, pruning skipped directories before descending into them."""
    import os

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if name.endswith(suffix):
                yield Path(dirpath) / name


def run(root: Path, mode: str, max_line: int) -> int:
    formatter = FORMATTERS[mode]
    changed = 0
    for path in iter_files(root, MODES[mode]):
        if formatter(path, max_line):
            print(f"formatted: {path.relative_to(root)}")
            changed += 1
    print(f"{changed} file(s) updated")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Reflow long lines in Python module docstrings or plain text files.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "mode",
        choices=sorted(MODES),
        help="'docstring' formats module docstrings in *.py files; 'text' formats whole *.txt files.",
    )
    parser.add_argument(
        "directory",
        nargs="?",
        type=Path,
        default=Path("."),
        help="Root folder to search recursively (default: current directory).",
    )
    parser.add_argument(
        "-m",
        "--max-line",
        type=int,
        default=MAX_LINE,
        help=f"Line length that triggers semicolon splitting (default: {MAX_LINE}; 0 disables semicolon splitting).",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    root = args.directory.resolve()
    if not root.is_dir():
        parser.error(f"'{args.directory}' is not a directory")
    return run(root, args.mode, args.max_line)


if __name__ == "__main__":
    raise SystemExit(main())
