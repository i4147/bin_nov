#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Python 2 print-statement detector with an optional autofix mode that scans Python files and rewrites legacy print-statement syntax into print() calls.

## Goal
A two-stage checker: a cheap regex pass flags candidate files, a tokenizer pass confirms genuine print statements (excluding bare print, comments and triple-quoted strings), and an --autofix pass rewrites the offending lines in place.

## Interface
- get_files(path: str | Path, ext: list[str] | None = None) -> list[Path]: breadth-first walk, skipping symlinks and the directories .git, __pycache__, .mypy_cache, .ruff_cache, .pytest_cache and lazy; unreadable directories are silently skipped; ext None accepts every file, otherwise the suffix must be listed.
- SIZE_THRESHOLD = 1048576.
- OLD_PRINT_RE: a MULTILINE regex matching lines that begin with optional spaces or tabs, then the name print, then at least one space or tab, then a character that is neither an opening parenthesis nor a newline.
- _open_source(path: str): binary handle, or a read-only mmap of the whole file when its size exceeds SIZE_THRESHOLD.
- _read_text(path: str) -> str | None: UTF-8 with errors ignored; None on any failure.
- _has_rich_print_import(text: str) -> bool: substring test for from rich import print.
- _is_in_commented_code(text: str, line_start: int) -> bool: True when the zero-based line starts (after indentation) with a # or lies inside an unterminated triple-quoted region, tracked by a naive scan toggling on triple double-quote and triple single-quote sequences.
- regex_flag(path: str) -> bool; tokenizer_confirm(path: str) -> tuple[str, int] | None; autofix_file(path: str) -> bool; process_file(path: str, autofix: bool = False) -> str | None; main() -> None.
- dh helper mpf_joblib(func, items, **kwargs): runs func over items in worker processes with the keyword arguments forwarded to every call and returns the results as a list in input order.
- CLI: argparse, description "Detect and fix Python 2 print statements"; positional path (nargs ?, default "."); -a/--autofix store_true. Entry raises SystemExit(main()).

## Behavior & Invariants
- Detection is two-stage per file: regex_flag rejects empty or unreadable text and files importing rich print, then OLD_PRINT_RE decides; only flagged files are tokenized. tokenizer_confirm finds NAME tokens spelled print whose physical line is not exactly print, skips lines inside comments or triple-quoted regions, skips a following run of NL/NEWLINE/INDENT/DEDENT tokens, and confirms only when the next token is not an opening parenthesis; it returns the rstripped line text and its 1-based number, or None on any tokenize or read failure.
- autofix_file refuses files containing the from rich import print import line; it rewrites only lines whose stripped form starts with print, then a space, and not print(, preserving indentation and the trailing newline, skipping comments, lines containing triple-quote sequences and bare print; it writes back only when something changed and returns False without partial writes on failure.
- process_file returns None for clean files, otherwise the path, a newline, and an indented "Line N: source" line; in autofix mode " (fixed)" or " (could not fix)" follows the path.
- main scans one explicit .py file directly, else walks the directory; with no files prints "No Python files found."; every non-None result is printed; the closing line is "No Python 2 print statements found." when clean, otherwise a hint to rerun with the autofix flag or a confirmation that files were fixed.

## Constraints
Shebang line: #!/data/data/com.termux/files/usr/bin/env python. Must include from __future__ import annotations. Stdlib: argparse, collections (deque), mmap, pathlib, re, tokenize. Third-party: dh, only for mpf_joblib as specified.
"""

from __future__ import annotations
import argparse
from collections import deque
import mmap
from mmap import mmap
from pathlib import Path
import re
import tokenize

from dh import mpf_joblib


def get_files(path: str | Path, ext: list[str] | None = None) -> list[Path]:
    path = Path(path)
    skip_dirs = {".git", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache", "lazy"}
    queue = deque([path])
    files = []
    while queue:
        current = queue.popleft()
        try:
            entries = current.iterdir()
        except (PermissionError, OSError):
            continue
        for item in entries:
            if item.is_symlink():
                continue
            if item.is_dir() and item.name not in skip_dirs:
                queue.append(item)
            elif item.is_file() and (ext is None or item.suffix in ext):
                files.append(item)
    return files


SIZE_THRESHOLD = 1 * 1024 * 1024
OLD_PRINT_RE = re.compile(r"(?m)^[ \t]*print[ \t]+[^(\n]")


def _open_source(path: str):
    size = Path(path).stat().st_size
    f = Path(path).open("rb")
    if size > SIZE_THRESHOLD:
        return mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    return f


def _read_text(path: str) -> str | None:
    try:
        with Path(path).open(encoding="utf-8", errors="ignore") as f:
            return f.read()
    except Exception:
        return None


def _has_rich_print_import(text: str) -> bool:
    return "from rich import print" in text


def _is_in_commented_code(text: str, line_start: int) -> bool:
    lines = text.splitlines(True)
    if line_start >= len(lines):
        return False
    in_multiline = False
    multiline_delimiter = None
    for i, line in enumerate(lines):
        if i == line_start:
            stripped = line.lstrip()
            if stripped.startswith("#"):
                return True
            break
        for quote in ['"""', "'''"]:
            pos = line.find(quote)
            if pos != -1:
                if in_multiline and multiline_delimiter == quote:
                    in_multiline = False
                    multiline_delimiter = None
                elif not in_multiline:
                    in_multiline = True
                    multiline_delimiter = quote
                break
    return in_multiline


def regex_flag(path: str) -> bool:
    text = _read_text(path)
    if not text:
        return False
    if _has_rich_print_import(text):
        return False
    return bool(OLD_PRINT_RE.search(text))


def tokenizer_confirm(path: str) -> tuple[str, int] | None:
    try:
        src = _open_source(path)
        tokens = list(tokenize.tokenize(src.readline))
    except Exception:
        return None
    text = _read_text(path)
    if not text:
        return None
    for i, tok in enumerate(tokens):
        if tok.type == tokenize.NAME and tok.string == "print":
            line = tok.line.rstrip()
            if line.strip() == "print":
                continue
            line_num = tok.start[0]
            if _is_in_commented_code(text, line_num - 1):
                continue
            j = i + 1
            while j < len(tokens) and tokens[j].type in {
                tokenize.NL,
                tokenize.NEWLINE,
                tokenize.INDENT,
                tokenize.DEDENT,
            }:
                j += 1
            if j < len(tokens) and tokens[j].string != "(":
                if line.lstrip().startswith("#"):
                    continue
                return (line, line_num)
    return None


def autofix_file(path: str) -> bool:
    try:
        with Path(path).open(encoding="utf-8") as f:
            lines = f.readlines()
        if any(l.strip() == "from rich import print" for l in lines):
            return False
        changed = False
        for i, line in enumerate(lines):
            stripped = line.lstrip()
            if stripped.startswith("#"):
                continue
            if '"""' in stripped or "'''" in stripped:
                continue
            if stripped.rstrip() == "print":
                continue
            if stripped.startswith("print ") and (not stripped.startswith("print(")):
                indent = line[: len(line) - len(stripped)]
                content = stripped[len("print ") :].rstrip()
                lines[i] = f"{indent}print({content})\n"
                changed = True
        if changed:
            with Path(path).open("w", encoding="utf-8") as f:
                f.writelines(lines)
        return changed
    except Exception:
        return False


def process_file(path: str, autofix: bool = False) -> str | None:
    if not regex_flag(path):
        return None
    confirmed = tokenizer_confirm(path)
    if not confirmed:
        return None
    line, line_num = confirmed
    if autofix:
        if autofix_file(path):
            return f"{path} (fixed)\n  Line {line_num}: {line}"
        else:
            return f"{path} (could not fix)\n  Line {line_num}: {line}"
    else:
        return f"{path}\n  Line {line_num}: {line}"


def main() -> None:

    parser = argparse.ArgumentParser(description="Detect and fix Python 2 print statements")
    parser.add_argument("path", nargs="?", default=".", help="Path to file or directory to scan")
    parser.add_argument("-a", "--autofix", action="store_true", help="Automatically fix print statements")
    args = parser.parse_args()
    path = Path(args.path)
    if path.is_file() and path.suffix == ".py":
        files = [path]
    else:
        files = get_files(path, ext=[".py"])
    if not files:
        print("No Python files found.")
        return
    results = mpf_joblib(process_file, files, autofix=args.autofix)
    found_issues = False
    for result in results:
        if result:
            print(result)
            found_issues = True
    if not found_issues:
        print("No Python 2 print statements found.")
    elif args.autofix:
        print("\n✓ Files with issues have been automatically fixed.")
    else:
        print("\nRun with --autofix to automatically fix these issues.")


if __name__ == "__main__":
    raise SystemExit(main())
