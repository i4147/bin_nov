#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an in-place translator for Python comments, docstrings, and print-call string literals with pluggable backends, batched threaded translation, AST-validated rewrites, and a JSON resume state file.

## Goal

Walk Python files, translate their comments, docstrings, and the string literals inside print(...) calls to English, and rewrite the files only when the result still parses. Progress is recorded in a state file so reruns skip finished files.

## Interface

Constants: _RGLIB_SKIP_DIRS standard heavy-directory skip set; STRING_RE matching a string literal token (optional r/u/f/b/R/U/F/B prefix letters, triple or single quotes) capturing prefix, quote, and payload; COMMENT_RE capturing the hash run, following whitespace, and comment text; STATE_FILE = Path(".translation_state.json") in the current directory.

class TargetFinder(ast.NodeVisitor): collects the 1-based line numbers of string constants appearing anywhere inside print(...) calls and of module, class, function, and async-function docstrings; methods __init__, visit_Call, visit_FunctionDef, visit_AsyncFunctionDef, visit_ClassDef, visit_Module, _add_docstring.

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]
- get_translator_func(backend_name) -> callable taking text and returning translated text
- safe_translate(text, translate_func, retries=3)
- batch_translate(items, translate_func) -> None
- apply_replacements(source_code, replacements) -> str
- process_file(filepath, translate_func) -> bool
- load_state() -> dict
- save_state(state) -> None
- main() -> None

CLI: inputs nargs="*" default ["."] (files or directories to process); -b/--backend choices deep_translator, googletrans, translate, translators, default deep_translator. Entry under the main guard exits with main()'s result (None, so status 0).

Backends (translate to English, auto-detect source): deep_translator -> GoogleTranslator(source="auto", target="en").translate; googletrans -> Translator().translate(text, dest="en").text; translate -> Translator(to_lang="en").translate; translators -> ts.translate_text(text, translator="google", to_language="en"). A missing backend package prints an error and an install hint naming the dash-spelled package, then sys.exit(1).

## Behavior & Invariants

File collection: .py files taken directly, directories walked for *.py with the shared helper; paths resolved, deduplicated, sorted. No files -> print "No Python files found to process."

Per-file pipeline: UnicodeDecodeError -> print "  -> Skipping (not UTF-8 readable)" and return False; SyntaxError -> print "  -> Skipping (Original file has syntax errors)" and return False. Targets: every COMMENT token (content after the hashes via COMMENT_RE) and every STRING token whose start line is a finder line (payload via STRING_RE); prefix, spacing, and quote style are preserved around the translated content. No items -> success with no changes.

Translation: items are processed in batches of 4 through a ThreadPoolExecutor with 4 workers, results written back in batch order into each item's translated_content, with a 1 second pause between batches. safe_translate: whitespace-only text returns unchanged; up to 3 attempts sleeping 2, 4, then 6 seconds after failures; an empty result or exhausted retries return the original text.

Rewrite: replacements carry token start/end row and column plus rebuilt text (comments keep hash run and space; strings keep prefix and quote style). They are applied descending by row then column: single-line spans splice in place; multi-line spans splice the first-line head plus last-line tail and blank the middle lines. The rebuilt source must pass ast.parse before writing; on SyntaxError print "  -> Validation failed after translation: {e}. Reverting changes." and leave the file untouched; success prints "  -> Successfully translated and updated." Files whose translations all equal the originals are not rewritten.

State: load_state returns {"processed_files": [...]} parsed from STATE_FILE or a fresh dict; save_state writes JSON indented by 2. main prints "Initializing {backend}...", then "Found {n} file(s). Beginning batch translation..."; each already-processed file prints "[{name}] - Skipping (Already processed)"; each processed file prints "[{name}] - Processing..." and, only when process_file returns True, is appended to processed_files and the state saved immediately. Ends with "All tasks completed!".

## Constraints

No from __future__ import annotations in this module. . Stdlib: argparse, ast, fnmatch, io.BytesIO, json, os, pathlib, re, sys, time, tokenize; concurrent.futures imported lazily. Third parties: deep_translator, googletrans, translate, translators — network-backed translators; every call must be failure-tolerant (safe_translate), never crashing the run.

## Known Issues

The original imports googletrans.Translator and translate.Translator under the same name, so the second shadows the first and the googletrans backend calls the wrong class with an unsupported dest argument. Import them under distinct names so each backend uses its own library as specified above.
"""

import argparse
import ast
from fnmatch import fnmatchcase
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import time
import tokenize

from googletrans import Translator
from translate import Translator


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


STRING_RE = re.compile(r'^([rufbRUFB]*)([\'"]{3}|[\'"]{1})(.*)\2$', flags=re.DOTALL)

COMMENT_RE = re.compile(r"^(#+)(\s*)(.*)$", flags=re.DOTALL)

STATE_FILE = Path(".translation_state.json")


class TargetFinder(ast.NodeVisitor):
    def __init__(self):
        self.target_lines = set()

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name) and node.func.id == "print":
            for arg in ast.walk(node):
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    self.target_lines.add(arg.lineno)
        self.generic_visit(node)

    def visit_FunctionDef(self, node):
        self._add_docstring(node)
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node):
        self._add_docstring(node)
        self.generic_visit(node)

    def visit_ClassDef(self, node):
        self._add_docstring(node)
        self.generic_visit(node)

    def visit_Module(self, node):
        self._add_docstring(node)
        self.generic_visit(node)

    def _add_docstring(self, node):
        if node.body and isinstance(node.body[0], ast.Expr):
            val = node.body[0].value
            if isinstance(val, ast.Constant) and isinstance(val.value, str):
                self.target_lines.add(val.lineno)


def get_translator_func(backend_name):
    from deep_translator import GoogleTranslator
    import translators as ts

    try:
        if backend_name == "deep_translator":
            translator = GoogleTranslator(source="auto", target="en")
            return translator.translate
        elif backend_name == "googletrans":
            translator = Translator()
            return lambda text: translator.translate(text, dest="en").text
        elif backend_name == "translate":
            translator = Translator(to_lang="en")
            return translator.translate
        elif backend_name == "translators":
            return lambda text: ts.translate_text(text, translator="google", to_language="en")
        else:
            raise ValueError(f"Unknown backend: {backend_name}")
    except ImportError:
        print(f"Error: Required package for backend '{backend_name}' is missing.")
        print(f"Please install it (e.g., `pip install {backend_name.replace('_', '-')}`)")
        sys.exit(1)


def safe_translate(text, translate_func, retries=3):
    if not text.strip():
        return text

    for attempt in range(retries):
        try:
            res = translate_func(text)
            return res if res else text
        except Exception as e:
            time.sleep((attempt + 1) * 2)

    return text


def batch_translate(items, translate_func):
    from concurrent.futures import ThreadPoolExecutor, as_completed

    batch_size = 4
    for i in range(0, len(items), batch_size):
        batch = items[i : i + batch_size]
        batch_results = [None] * len(batch)

        with ThreadPoolExecutor(max_workers=batch_size) as executor:
            futures = {
                executor.submit(safe_translate, item["content"], translate_func): idx for idx, item in enumerate(batch)
            }
            for future in as_completed(futures):
                idx = futures[future]
                batch_results[idx] = future.result()

        for item, translated_content in zip(batch, batch_results):
            item["translated_content"] = translated_content

        time.sleep(1.0)


def apply_replacements(source_code, replacements):
    lines = source_code.splitlines(keepends=True)

    replacements.sort(key=lambda x: (x[0], x[1]), reverse=True)

    for start_row, start_col, end_row, end_col, new_text in replacements:
        r1, r2 = start_row - 1, end_row - 1

        if r1 == r2:
            line = lines[r1]
            lines[r1] = line[:start_col] + new_text + line[end_col:]
        else:
            start_line, end_line = lines[r1], lines[r2]
            lines[r1] = start_line[:start_col] + new_text + end_line[end_col:]

            for i in range(r1 + 1, r2 + 1):
                lines[i] = ""

    return "".join(lines)


def process_file(filepath, translate_func):
    try:
        source_code = filepath.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        print(f"  -> Skipping (not UTF-8 readable)")
        return False

    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        print(f"  -> Skipping (Original file has syntax errors)")
        return False

    finder = TargetFinder()
    finder.visit(tree)

    tokens = list(tokenize.tokenize(BytesIO(source_code.encode("utf-8")).readline))
    items = []

    for tok in tokens:
        if tok.type == tokenize.COMMENT:
            m = COMMENT_RE.match(tok.string)
            if m:
                items.append({
                    "tok": tok,
                    "type": "comment",
                    "prefix": m.group(1),
                    "space": m.group(2),
                    "content": m.group(3),
                    "quote": "",
                })
        elif tok.type == tokenize.STRING:
            if tok.start[0] in finder.target_lines:
                m = STRING_RE.match(tok.string)
                if m:
                    items.append({
                        "tok": tok,
                        "type": "string",
                        "prefix": m.group(1),
                        "space": "",
                        "quote": m.group(2),
                        "content": m.group(3),
                    })

    if not items:
        return True

    batch_translate(items, translate_func)

    replacements = []
    for item in items:
        orig = item["content"]
        trans = item.get("translated_content", orig)

        if trans and trans != orig:
            if item["type"] == "comment":
                new_text = f"{item['prefix']}{item['space']}{trans}"
            else:
                new_text = f"{item['prefix']}{item['quote']}{trans}{item['quote']}"

            replacements.append((
                item["tok"].start[0],
                item["tok"].start[1],
                item["tok"].end[0],
                item["tok"].end[1],
                new_text,
            ))

    if not replacements:
        return True

    new_source = apply_replacements(source_code, replacements)

    if new_source != source_code:
        try:
            ast.parse(new_source)
            filepath.write_text(new_source, encoding="utf-8")
            print(f"  -> Successfully translated and updated.")
        except SyntaxError as e:
            print(f"  -> Validation failed after translation: {e}. Reverting changes.")
            return False

    return True


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"processed_files": []}


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="In-place Python Comment, Docstring, and Print Statement Translator")
    parser.add_argument(
        "inputs", nargs="*", default=["."], help="Files or directories to process (default: current directory)"
    )
    parser.add_argument(
        "-b",
        "--backend",
        default="deep_translator",
        choices=["deep_translator", "googletrans", "translate", "translators"],
        help="Translation backend (default: deep_translator)",
    )

    args = parser.parse_args()

    files_to_process = []
    for inp in args.inputs:
        p = Path(inp)
        if p.is_file() and p.suffix == ".py":
            files_to_process.append(p)
        elif p.is_dir():
            files_to_process.extend(rglob(p, "*.py"))

    files_to_process = sorted(list(set(p.resolve() for p in files_to_process)))

    if not files_to_process:
        print("No Python files found to process.")
        return

    print(f"Initializing {args.backend}...")
    translate_func = get_translator_func(args.backend)

    state = load_state()

    print(f"Found {len(files_to_process)} file(s). Beginning batch translation...")

    for p in files_to_process:
        if str(p) in state["processed_files"]:
            print(f"[{p.name}] - Skipping (Already processed)")
            continue

        print(f"[{p.name}] - Processing...")
        success = process_file(p, translate_func)

        if success:
            state["processed_files"].append(str(p))
            save_state(state)

    print("\nAll tasks completed!")


if __name__ == "__main__":
    raise SystemExit(main())
