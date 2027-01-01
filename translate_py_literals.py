#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an in-place translator that finds string literals containing non-ASCII characters in Python files, machine-translates them to English, and rewrites each literal while preserving its string prefix and quote style.

## Goal
Process .py files (explicit paths, directories walked recursively, or the current directory when no arguments are given), locate ast.Constant string nodes whose text contains characters above codepoint 127, translate them to English through one of two translation libraries, and atomically rewrite the file with the translated literals spliced back at exact source offsets.

## Interface
- rglob(root, pattern="*", skip_dirs=None): os.scandir-based recursive matcher; never follows or matches symlinks; prunes skip_dirs names (default _RGLIB_SKIP_DIRS: .git .hg .svn __pycache__ .mypy_cache .pytest_cache .ruff_cache .tox .nox .venv venv env .env node_modules site-packages dist build target .idea .vscode .cache __pypackages__ .gradle); patterns containing a slash delegate to Path.rglob; OSError silently ends a branch.
- Optional third-party imports: translate.Translator and deep_translator.GoogleTranslator, each defaulting to None when its package is missing.
- contains_non_english(text: str) -> bool: False for blank text; True when any character has a codepoint above 127.
- translate_text(text: str, target_lang: str = "en") -> str, decorated with lru_cache(maxsize=1024).
- get_node_char_offsets(source_code: str, node: ast.stmt | ast.expr) -> tuple[int, int]: converts the node's UTF-8 byte offsets (lineno/col_offset and end_lineno/end_col_offset) into character indices.
- reformat_literal(orig_slice: str, translated_text: str) -> str
- process_python_file(file_path: Path) -> bool; resolve_input_paths(inputs: list[str]) -> list[Path]; main() -> None.
- CLI (description "Translate non-English string literals in Python scripts in-place."): positional files (nargs "*", "One or more .py files or directories to process. If omitted, recursively processes current working folder.").

## Behavior & Invariants
- translate_text: when the translate package is present, Translator(to_lang=target_lang).translate(text) is tried first, and results beginning with the MYMEMORY WARNING marker are rejected; when that fails or is unavailable, GoogleTranslator(source="auto", target=target_lang).translate(text) is tried, printing "    [Warning] Fallback translation failed for '{first 20 chars}...': {e}" on error; when both fail the original text is returned unchanged. Results are cached across calls.
- Target selection: every ast.Constant string node with a non-English value and full position info; the original source slice is captured for reformatting. Replacements are applied from the end of the file backwards after sorting targets by start offset descending, so earlier offsets stay valid.
- reformat_literal: preserves the literal's prefix letters (one or two of f r b u) and its quote style (triple-double, triple-single, double, single). The translated text is escaped for that style: backslashes doubled, newlines, carriage returns, and tabs written as escape sequences, and the active quote character escaped; triple-quoted literals need only escape the triple-quote sequence. An unrecognized or empty slice falls back to a plain double-quoted literal.
- process_python_file: read failure -> "Error reading {path}: {e}" and False; SyntaxError -> "Skipping {path} (Syntax Error: {e})" and False; no candidates -> "No non-English string literals found in: {path}" and False. It prints "Processing {path} ({n} candidate string(s) found)...", then per change "  - Translated: {orig!r} -> {new!r}" (stripped texts). When at least one literal changed, the file is rewritten through dh.atomic_write (utf-8) and "Updated in-place: {path} ({n} literal(s) updated)" returns True; otherwise "No changes made to: {path}" and False.
- resolve_input_paths: directories contribute rglob("*.py") files; plain entries must have the .py suffix or print "Warning: Ignored '{item}' (not a valid .py file or directory)"; no inputs means recursively scanning the current directory; the running script itself is always excluded; the result is a sorted list of unique resolved paths.
- main: when neither translation library is installed, print "Error: Neither 'translate' nor 'deep-translator' is installed." plus install lines recommending pip install translate deep-translator, and exit 1. Empty result -> "No Python files found to process."; otherwise "Found {n} Python file(s) to inspect.", process each, and finish with "Done! Updated {k}/{n} file(s).".

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Stdlib: argparse, ast, fnmatch, functools (lru_cache), os, pathlib, re, sys, typing.
- Third-party contracts: dh.atomic_write(path, text, encoding="utf-8") replaces file content atomically (temp file plus rename); translate.Translator(to_lang=...) exposes translate(text) -> str (networked, may raise); deep_translator.GoogleTranslator(source=..., target=...) exposes translate(text) -> str.
"""

from __future__ import annotations
import argparse
import ast
from fnmatch import fnmatchcase
from functools import lru_cache
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Any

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


try:
    from translate import Translator
except ImportError:
    Translator: Any = None
try:
    from deep_translator import GoogleTranslator
except ImportError:
    GoogleTranslator: Any = None


def contains_non_english(text: str) -> bool:
    if not text or not text.strip():
        return False
    return any(ord(char) > 127 for char in text)


@lru_cache(maxsize=1024)
def translate_text(text: str, target_lang: str = "en") -> str:
    if Translator is not None:
        try:
            translator = Translator(to_lang=target_lang)
            result = translator.translate(text)
            if result and not result.startswith("MYMEMORY WARNING"):
                return result
        except Exception:
            pass
    if GoogleTranslator is not None:
        try:
            result = GoogleTranslator(source="auto", target=target_lang).translate(text)
            if result:
                return result
        except Exception as e:
            print(f"    [Warning] Fallback translation failed for '{text[:20]}...': {e}")
    return text


def get_node_char_offsets(source_code: str, node: ast.stmt | ast.expr) -> tuple[int, int]:
    source_bytes = source_code.encode("utf-8")
    lines_bytes = source_bytes.splitlines(keepends=True)
    start_byte = sum(len(lines_bytes[i]) for i in range((node.lineno or 1) - 1)) + (node.col_offset or 0)
    end_byte = sum(len(lines_bytes[i]) for i in range((node.end_lineno or 1) - 1)) + (node.end_col_offset or 0)
    start_char = len(source_bytes[:start_byte].decode("utf-8", errors="ignore"))
    end_char = len(source_bytes[:end_byte].decode("utf-8", errors="ignore"))
    return start_char, end_char


def reformat_literal(orig_slice: str, translated_text: str) -> str:

    if not orig_slice:
        return f'"{translated_text}"'
    prefix_match = re.match(r"^([fFrRbBuU]{1,2})", orig_slice)
    prefix = prefix_match.group(1) if prefix_match else ""
    rest = orig_slice[len(prefix) :]
    if rest.startswith('"""') and rest.endswith('"""'):
        quote = '"""'
    elif rest.startswith("'''") and rest.endswith("'''"):
        quote = "'''"
    elif rest.startswith('"') and rest.endswith('"'):
        quote = '"'
    elif rest.startswith("'") and rest.endswith("'"):
        quote = "'"
    else:
        return f'"{translated_text}"'
    if quote in ('"""', "'''"):
        escaped = translated_text.replace(quote, "\\" + quote[0] * 3)
    else:
        escaped = translated_text.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
        if quote == '"':
            escaped = escaped.replace('"', '\\"')
        else:
            escaped = escaped.replace("'", "\\'")
    return f"{prefix}{quote}{escaped}{quote}"


def process_python_file(file_path: Path) -> bool:

    try:
        source_code = file_path.read_text(encoding="utf-8")
    except Exception as e:
        print(f"Error reading {file_path}: {e}")
        return False
    try:
        tree = ast.parse(source_code, filename=str(file_path))
    except SyntaxError as e:
        print(f"Skipping {file_path} (Syntax Error: {e})")
        return False
    targets: list[tuple[int, int, str, str]] = []
    for node in ast.walk(tree):
        if (
            (isinstance(node, ast.Constant) and isinstance(node.value, str) and contains_non_english(node.value))
            and hasattr(node, "lineno")
            and hasattr(node, "end_lineno")
        ):
            start_idx, end_idx = get_node_char_offsets(source_code, node)
            orig_slice = source_code[start_idx:end_idx]
            targets.append((start_idx, end_idx, node.value, orig_slice))
    if not targets:
        print(f"No non-English string literals found in: {file_path}")
        return False
    targets.sort(key=lambda x: x[0], reverse=True)
    modified_code = source_code
    changes_count = 0
    print(f"\nProcessing {file_path} ({len(targets)} candidate string(s) found)...")
    for start_idx, end_idx, orig_text, orig_slice in targets:
        translated_text = translate_text(orig_text)
        if translated_text and translated_text != orig_text:
            new_literal = reformat_literal(orig_slice, translated_text)
            modified_code = modified_code[:start_idx] + new_literal + modified_code[end_idx:]
            changes_count += 1
            print(f"  - Translated: {orig_text.strip()!r} -> {translated_text.strip()!r}")
    if changes_count > 0:
        atomic_write(file_path, modified_code, encoding="utf-8")
        print(f"Updated in-place: {file_path} ({changes_count} literal(s) updated)")
        return True
    else:
        print(f"No changes made to: {file_path}")
        return False


def resolve_input_paths(inputs: list[str]) -> list[Path]:

    current_script = Path(__file__).resolve()
    target_files: list[Path] = []
    if not inputs:
        print("No input files specified. Recursively scanning current directory for .py files...")
        target_files = [p for p in rglob(Path(), "*.py") if p.is_file()]
    else:
        for item in inputs:
            p = Path(item)
            if p.is_dir():
                target_files.extend([f for f in rglob(p, "*.py") if f.is_file()])
            elif p.is_file() and p.suffix == ".py":
                target_files.append(p)
            else:
                print(f"Warning: Ignored '{item}' (not a valid .py file or directory)")
    unique_files = sorted({f.resolve() for f in target_files if f.resolve() != current_script})
    return unique_files


def main() -> None:

    parser = argparse.ArgumentParser(description="Translate non-English string literals in Python scripts in-place.")
    parser.add_argument(
        "files",
        nargs="*",
        help="One or more .py files or directories to process. If omitted, recursively processes current working folder.",
    )
    args = parser.parse_args()
    if Translator is None and GoogleTranslator is None:
        print("Error: Neither 'translate' nor 'deep-translator' is installed.")
        print("Please install at least one using:")
        print("  pip install translate deep-translator")
        sys.exit(1)
    files_to_process = resolve_input_paths(args.files)
    if not files_to_process:
        print("No Python files found to process.")
        return
    print(f"Found {len(files_to_process)} Python file(s) to inspect.")
    updated_count = 0
    for file_path in files_to_process:
        if process_python_file(file_path):
            updated_count += 1
    print(f"\nDone! Updated {updated_count}/{len(files_to_process)} file(s).")


if __name__ == "__main__":
    raise SystemExit(main())
