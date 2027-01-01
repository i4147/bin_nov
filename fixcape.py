#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a source-tree fixer that rewrites invalid escape sequences in Python string literals.

## Goal
Scan every .py file under the current working directory, find string literals containing invalid escape sequences (the source of SyntaxWarning "invalid escape sequence"), and rewrite the offending literals either as raw strings or by doubling the offending backslash characters. Write files back only when something changed. Runs as a script in the directory it should act on; also importable.

## Interface
- _RGLIB_SKIP_DIRS: shared prune set (VCS dirs, caches, virtualenvs, node_modules, build dirs, IDE dirs).
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive fnmatchcase name match on os.scandir; never follows or yields symlinks; no traversal into skip_dirs names (default above) though they are still listed; OSError swallowed; patterns containing a slash delegate to Path.rglob; scandir order, root excluded.
- get_python_files(root_dir: Path) -> Iterator[Path]: yields rglob(root_dir, "*.py") entries that are files.
- fix_source_code(source_bytes: bytes) -> tuple[bytes, bool]: pure byte transformation. Tokenize the input; on TokenError return it unchanged with False. For each STRING token, parse an optional prefix (r/u/b/f, any case, any combination) and quoting style; leave raw strings untouched. Scan escapes: every backslash-plus-one-character occurrence. The valid escape set is: n r t b f v a, a literal backslash, single and double quote, x, u, U, N, octal digits 0 through 7, and literal newline and carriage return. When the literal contains at least one invalid escape: if it has no valid escapes and is not an f-string, convert it to a raw string by appending r to the prefix (R when the prefix is all-uppercase); otherwise keep the prefix and double the backslash of only the invalid escapes. Rebuild via untokenize, encode to utf-8 when untokenize returns str, and return (new_bytes, True) only when a change occurred.
- main() -> None.

## Behavior & Invariants
- Scan the current working directory recursively for .py files.
- Validation gate: after rewriting, ast.parse the new bytes; if the rewrite introduced a SyntaxError, print a warning line (warning emoji, relative path, error) and record the file as an error; the original stays untouched.
- Successful fix: print a check-mark line with the relative path and record it. Any other per-file exception: print an error line with the relative path and record it.
- Summary block: a separator, "Execution Summary", "Successfully fixed: N files."; when errors occurred also "Encountered errors: M files." and exit 1, otherwise exit 0.
- Unreadable or untokenizable files are skipped without modification.

## Constraints
; from __future__ import annotations. Stdlib: ast, fnmatch, io, os, pathlib, re, sys, tokenize, typing. External: dh.atomic_write(path, data) writes data to a temporary file and atomically replaces the target; used for writing fixed files.
"""

from __future__ import annotations
import ast
from fnmatch import fnmatchcase
import io
import os
from pathlib import Path
import re
import sys
import tokenize
from typing import TYPE_CHECKING, Iterator

from dh import atomic_write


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


def get_python_files(root_dir: Path) -> Iterator[Path]:
    for path in rglob(root_dir, "*.py"):
        if path.is_file():
            yield path


def fix_source_code(source_bytes: bytes) -> tuple[bytes, bool]:

    try:
        tokens = list(tokenize.tokenize(io.BytesIO(source_bytes).readline))
    except tokenize.TokenError:
        return source_bytes, False
    out_tokens = []
    changed = False
    string_pattern = re.compile(r'^([rRuUbBfF]*)([\'"]{1,3})(.*)(\2)$', re.DOTALL)
    valid_escape_chars = set("nrtbfva\\'\"xuUN01234567\n\r")
    for tok in tokens:
        if tok.type == tokenize.STRING:
            m = string_pattern.match(tok.string)
            if m:
                prefix, quote, content, end_quote = m.groups()
                if "r" in prefix.lower():
                    out_tokens.append(tok)
                    continue
                has_valid_escape = False
                has_invalid_escape = False
                for escape_match in re.finditer(r"\\.", content):
                    char = escape_match.group()[1]
                    if char in valid_escape_chars:
                        has_valid_escape = True
                    else:
                        has_invalid_escape = True
                if has_invalid_escape:
                    changed = True
                    if not has_valid_escape and "f" not in prefix.lower():
                        new_prefix = prefix + ("R" if prefix.isupper() else "r")
                        new_string = new_prefix + quote + content + end_quote
                    else:

                        def replacer(match: re.Match[str]) -> str:
                            char = match.group(1)
                            if char in valid_escape_chars:
                                return match.group(0)
                            return "\\\\" + char

                        new_content = re.sub(r"\\(.)", replacer, content)
                        new_string = prefix + quote + new_content + end_quote
                    out_tokens.append(tokenize.TokenInfo(tok.type, new_string, tok.start, tok.end, tok.line))
                    continue
        out_tokens.append(tok)
    if changed:
        new_source = tokenize.untokenize(out_tokens)
        if isinstance(new_source, str):
            new_source = new_source.encode("utf-8")
        return new_source, True
    return source_bytes, False


def main() -> None:

    root = Path.cwd()
    print(f"Scanning for Python files in: {root}")
    changed_files = []
    error_files = []
    for py_file in get_python_files(root):
        try:
            original_bytes = py_file.read_bytes()
            new_bytes, changed = fix_source_code(original_bytes)
            if changed:
                try:
                    ast.parse(new_bytes)
                except SyntaxError as e:
                    rel_path = py_file.relative_to(root)
                    print(f"⚠️  Skipping {rel_path} - Syntax error introduced during fix: {e}")
                    error_files.append(rel_path)
                    continue
                atomic_write(py_file, new_bytes)
                rel_path = py_file.relative_to(root)
                print(f"✅ Fixed: {rel_path}")
                changed_files.append(rel_path)
        except Exception as e:
            rel_path = py_file.relative_to(root)
            print(f"❌ Error processing {rel_path}: {e}")
            error_files.append(rel_path)
    print("\n" + "=" * 40)
    print("Execution Summary")
    print("=" * 40)
    print(f"Successfully fixed: {len(changed_files)} files.")
    if error_files:
        print(f"Encountered errors: {len(error_files)} files.")
        sys.exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
