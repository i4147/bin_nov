#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement py3migrate.py, a Termux Python 2 to 3 migration CLI with five subcommands (detect, refactor, fixprint, run2to3, strip-tag) covering version detection, lib2to3 refactoring, line-based print fixes, the external 2to3 binary, and py2 tag stripping from wheel archives.

## Goal

Classify files as Python 2 or 3, rewrite Python 2 code (dry-run by default), fix print statements line-by-line, shell out to an external 2to3 binary, and remove a tag line (default "Tag:py2-none-any") from WHEEL members inside zip/whl/tar archives. Runs on Android/Termux with a process pool for file work; only the standard library is required, with loguru for logging and an optional ruff/2to3 on PATH.

## Interface

argparse: prog "py3migrate", a description naming the toolbox, global `-v/--verbose` (debug logging), required subparsers (dest "command"). Common options on every subcommand via one helper: positional `paths` (nargs="*", type=Path, default [current directory]) and `--workers` (int, default 8). Expose `build_parser() -> argparse.ArgumentParser`, `rglob(root, pattern="*", skip_dirs=None) -> list[Path]` (os.scandir walk that never follows symlinks, prunes a VCS/cache/venv skip table, fnmatchcase matching, pathlib rglob delegation for slashed patterns), `iter_files(paths, exts=DEFAULT_EXT, *, skip=frozenset()) -> list[Path]` (files must have a listed suffix, directories are rglobbed per suffix, deduplicated), `read_text(path) -> str` (utf-8, latin-1 fallback, OSError re-raised with context), `describe_diff(original, new_text, mode, max_lines, ctx_chars) -> str`, `discover_fixers(fixer_module) -> list[str]`, `resolve_fixers(spec, fixer_module) -> list[str]`, `fixprint_text(text, do_all) -> tuple[str, bool]`, `detect_file(path) -> tuple[Path, int | None, str]`.

Subcommands:
- `detect [--ext .py]`: ext nargs="+" default [".py"]; ProcessPoolExecutor over files; no files prints "No Python files found." and returns 1; per file prints "name arrow-Python N" plus an indented reason line, or a warning line for read errors.
- `refactor [-w/--write] [--fixers auto] [--fixer-module lib2to3.fixes] [--print-function] [--diff-mode compact|full|none] [--max-diff-lines 50] [--context-chars 80] [--backup default off | --no-backup] [--show-errors]`: dry-run by default; fixers "auto" discovers non-package modules under the fixer module via pkgutil, falling back to the embedded full lib2to3 fixer list when the module cannot be imported; an empty fixer list errors and returns 1. Each file is refactored with a RefactoringTool built from the fixer list and optional print_function option; outputs a per-file status line ("would change" when dry-run, "changed" when writing, "no changes needed", or a failure marker for read/syntax/refactor errors); --show-errors captures the tool's error/message log into a "[refactor log]" block; --backup copies the original to a ".bak" sibling before writing. Summary line plus exit 1 when any file failed, else 0.
- `fixprint [-w] [--all] [--with-ruff] [--backup default on | --no-backup]`: line-based conversions; --all adds legacy rewrites; --with-ruff runs the ruff UP010 fixer after writing. Always exits 0.
- `run2to3`: runs the external "2to3 -w -n -f all" on each file; missing binary or command failure yields an error line; always exits 0.
- `strip-tag [--tag "Tag:py2-none-any"] [--target WHEEL] [--no-recursive]`: target appendable default ["WHEEL"]; directories are walked recursively (or top-level only with --no-recursive); archives and bare target files are processed; prints per-file "stripped"/"no change" messages and a final "Modified N file(s)."; always exits 0.

Constants: DEFAULT_EXT (".py",), DEFAULT_WORKERS 8, DEFAULT_FIXER_MODULE "lib2to3.fixes", DEFAULT_MAX_DIFF_LINES 50, DEFAULT_CONTEXT_CHARS 80, DEFAULT_TAG "Tag:py2-none-any", DEFAULT_TARGETS ("WHEEL",), ARCHIVE_EXTS (.zip .whl .tar.gz .tgz .tar), FALLBACK_FIXERS (the full lib2to3.fixes.fix_* module list).

## Behavior and Invariants

- Detection scoring: a Python 3 syntax error immediately reports Python 2 with High confidence; a clean parse scores 1 for Python 3; "print " without any "print(" scores 2 for Python 2; a __future__ print_function import scores 2 for Python 3; async/await constructs score 3 for Python 3; annotated parameters score 2 for Python 3. Higher score wins; margin over 2 is High confidence, otherwise Medium; a tie defaults to Python 3 with Low confidence and a "no strong indicators" reason.
- Refactor diff rendering: compact mode prints minus/plus line pairs, full mode prints "Line N: old arrow new" lines, none prints nothing; changed lines are counted even beyond max-diff-lines, capped chunks are summarized with a "... and N more change(s)" tail, and a line-count change note is appended when line counts differ. Unchanged files report "no changes needed" without any write.
- Print conversions (preserving indentation): bare "print" becomes "print()"; "print >> stream, expr" becomes "print(expr, file=stream)"; "print expr" (not followed by an opening parenthesis) becomes "print(expr)"; trailing same-line comments are tolerated. With --all: "xrange(" becomes "range(", "raw_input(" becomes "input(", and "except EXC, name:" becomes "except EXC as name:". A line is only rewritten when a rule matched; files without matches report "no changes needed".
- Archive tag stripping: zip/whl handled by rewriting into a temp zip preserving every ZipInfo, replacing target members' text when any line starts with the tag, moving the temp over the original only when changed, temp always cleaned; tar archives are extracted to a temp directory, target files stripped in place, and repacked (gzip compression for .tar.gz/.tgz names, uncompressed otherwise) then moved over the original; a bare file whose name matches a target is stripped in place; strip means dropping every line beginning with the tag while preserving a trailing newline. Any per-file exception becomes a failure message, not a crash.
- Backups use copy2 to "originalsuffix.bak" before overwriting; all rewrites are utf-8 text.
- main configures loguru with a stderr sink (DEBUG when --verbose else INFO, level-prefixed format) then dispatches; every subcommand executes its pool with max_workers.

## Constraints

- Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`.
- Stdlib: argparse, ast, fnmatch (fnmatchcase), functools (partial), importlib, os, pathlib, pkgutil, re, shutil, subprocess, sys, tempfile, typing; lazily concurrent.futures (ProcessPoolExecutor per subcommand), zipfile/tarfile (strip-tag), loguru (main).
- Third parties as used: loguru (stderr logging sink), lib2to3 (RefactoringTool with refactor_string; guarded availability), external binaries ruff ("check --fix --select UP010", detected via PATH, result noted in the status message) and 2to3 ("-w -n -f all"). No other third-party deps; requires a Python where lib2to3 exists (3.9-3.12) for refactor.

## Known Issues

The source imports RefactoringTool from lib2to3 at module top level while enclosing a no-op try/except that is meant to raise a friendly RuntimeError ("lib2to3 is not available in this Python (removed in 3.13)..."). Because the real import precedes the guard, a Python without lib2to3 dies at import time and even strip-tag/detect/run2to3 become unusable. Corrected behavior: perform the lib2to3 import lazily inside the guarded factory so the factory raises that RuntimeError when lib2to3 is absent, per-file refactor reports it as a failure line, and subcommands not needing lib2to3 keep working on newer Pythons.
"""

from __future__ import annotations
import argparse
import ast
from fnmatch import fnmatchcase
from functools import partial
import importlib
from lib2to3.refactor import RefactoringTool
import os
from pathlib import Path
import pkgutil
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Iterable, Sequence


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


DEFAULT_EXT: tuple[str, ...] = (".py",)
DEFAULT_WORKERS: int = 8
DEFAULT_FIXER_MODULE: str = "lib2to3.fixes"
DEFAULT_MAX_DIFF_LINES: int = 50
DEFAULT_CONTEXT_CHARS: int = 80
DEFAULT_TAG: str = "Tag:py2-none-any"
DEFAULT_TARGETS: tuple[str, ...] = ("WHEEL",)
ARCHIVE_EXTS: tuple[str, ...] = (".zip", ".whl", ".tar.gz", ".tgz", ".tar")

FALLBACK_FIXERS: tuple[str, ...] = (
    "lib2to3.fixes.fix_apply",
    "lib2to3.fixes.fix_asserts",
    "lib2to3.fixes.fix_basestring",
    "lib2to3.fixes.fix_buffer",
    "lib2to3.fixes.fix_dict",
    "lib2to3.fixes.fix_except",
    "lib2to3.fixes.fix_exec",
    "lib2to3.fixes.fix_execfile",
    "lib2to3.fixes.fix_exitfunc",
    "lib2to3.fixes.fix_filter",
    "lib2to3.fixes.fix_funcattrs",
    "lib2to3.fixes.fix_future",
    "lib2to3.fixes.fix_getcwdu",
    "lib2to3.fixes.fix_has_key",
    "lib2to3.fixes.fix_idioms",
    "lib2to3.fixes.fix_import",
    "lib2to3.fixes.fix_imports",
    "lib2to3.fixes.fix_imports2",
    "lib2to3.fixes.fix_input",
    "lib2to3.fixes.fix_itertools",
    "lib2to3.fixes.fix_itertools_imports",
    "lib2to3.fixes.fix_long",
    "lib2to3.fixes.fix_map",
    "lib2to3.fixes.fix_metaclass",
    "lib2to3.fixes.fix_methodattrs",
    "lib2to3.fixes.fix_ne",
    "lib2to3.fixes.fix_next",
    "lib2to3.fixes.fix_nonzero",
    "lib2to3.fixes.fix_numliterals",
    "lib2to3.fixes.fix_operator",
    "lib2to3.fixes.fix_paren",
    "lib2to3.fixes.fix_print",
    "lib2to3.fixes.fix_raise",
    "lib2to3.fixes.fix_raw_input",
    "lib2to3.fixes.fix_reduce",
    "lib2to3.fixes.fix_reload",
    "lib2to3.fixes.fix_renames",
    "lib2to3.fixes.fix_repr",
    "lib2to3.fixes.fix_set_literal",
    "lib2to3.fixes.fix_standarderror",
    "lib2to3.fixes.fix_sys_exc",
    "lib2to3.fixes.fix_throw",
    "lib2to3.fixes.fix_tuple_params",
    "lib2to3.fixes.fix_types",
    "lib2to3.fixes.fix_unicode",
    "lib2to3.fixes.fix_urllib",
    "lib2to3.fixes.fix_ws_comma",
    "lib2to3.fixes.fix_xrange",
    "lib2to3.fixes.fix_xreadlines",
    "lib2to3.fixes.fix_zip",
)


def iter_files(
    paths: Iterable[Path], exts: Sequence[str] = DEFAULT_EXT, *, skip: frozenset[str] = frozenset()
) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for p in paths:
        p = Path(p)
        candidates: list[Path] = []
        if p.is_file():
            if p.suffix in exts:
                candidates.append(p)
        elif p.is_dir():
            for ext in exts:
                candidates.extend(rglob(p, f"*{ext}"))
        for f in candidates:
            if f.name in skip or f in seen:
                continue
            seen.add(f)
            out.append(f)
    return out


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="latin-1")
    except OSError as e:
        raise OSError(f"cannot read {path}: {e}") from e


def _make_backup(path: Path) -> None:
    shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))


def _write(path: Path, text: str, *, backup: bool) -> None:
    if backup:
        _make_backup(path)
    path.write_text(text, encoding="utf-8")


def discover_fixers(fixer_module: str = DEFAULT_FIXER_MODULE) -> list[str]:
    try:
        mod = importlib.import_module(fixer_module)
    except ImportError:
        return list(FALLBACK_FIXERS)
    return [
        name for _finder, name, is_pkg in pkgutil.iter_modules(mod.__path__, prefix=fixer_module + ".") if not is_pkg
    ]


def resolve_fixers(spec: str, fixer_module: str) -> list[str]:
    if spec == "auto":
        return discover_fixers(fixer_module)
    return [f.strip() for f in spec.split(",") if f.strip()]


def _import_refactoring_tool():
    try:
        pass
    except ImportError as e:  # pragma: no cover
        raise RuntimeError(
            "lib2to3 is not available in this Python (removed in 3.13). "
            "Use Python 3.12 or install `2to3` from PyPI for the CLI path."
        ) from e
    return RefactoringTool


class _CapturingTool:
    @staticmethod
    def build(fixers: list[str], options: dict) -> tuple[object, list[str], list[str]]:
        base = _import_refactoring_tool()

        class _Tool(base):  # type: ignore[misc, valid-type]
            def __init__(self, *a, **kw):
                self.captured_errors: list[str] = []
                self.captured_output: list[str] = []
                super().__init__(*a, **kw)

            def log_error(self, msg, *args, **kwargs):  # type: ignore[override]
                self.captured_errors.append(msg % args if args else msg)

            def log_message(self, msg, *args, **kwargs):  # type: ignore[override]
                if args:
                    msg = msg % args
                self.captured_output.append(msg)

        tool = _Tool(fixers, options)
        return tool, tool.captured_errors, tool.captured_output


def describe_diff(original: str, new_text: str, mode: str, max_lines: int, ctx_chars: int) -> str:
    if mode == "none" or original == new_text:
        return ""
    old = original.splitlines()
    new = new_text.splitlines()
    chunks: list[str] = []
    changed = 0
    for i, (a, b) in enumerate(zip(old, new)):
        if a == b:
            continue
        changed += 1
        if len(chunks) >= max_lines:
            continue
        if mode == "full":
            chunks.append(f"  Line {i + 1}: {a[:ctx_chars]} -> {b[:ctx_chars]}")
        else:
            chunks.append(f"-{a[:ctx_chars]}")
            chunks.append(f"+{b[:ctx_chars]}")
    if len(old) != len(new):
        chunks.append(f"  (line count: {len(old)} -> {len(new)})")
    header = f"Changed {changed} line(s)"
    if not chunks:
        return header
    body = "\n".join(chunks)
    if changed > max_lines:
        body += f"\n  ... and {changed - max_lines} more change(s)"
    return f"{header}\n{body}"


def _refactor_file(
    path: Path,
    fixers: list[str],
    print_function: bool,
    apply: bool,
    diff_mode: str,
    max_diff_lines: int,
    ctx_chars: int,
    backup: bool,
    show_errors: bool,
) -> tuple[Path, bool, str]:
    try:
        original = read_text(path)
    except OSError as e:
        return (path, False, f"✗ {path.name}: {e}")

    options = {"print_function": True} if print_function else {}

    try:
        if show_errors:
            tool, captured_errors, captured_output = _CapturingTool.build(fixers, options)
        else:
            tool = _import_refactoring_tool()(fixers, options)
            captured_errors, captured_output = [], []
    except RuntimeError as e:
        return (path, False, f"✗ {path.name}: {e}")

    try:
        new_tree = tool.refactor_string(original, str(path))  # type: ignore[attr-defined]
    except SyntaxError as e:
        return (path, False, f"✗ {path.name}: syntax error: {e}")
    except Exception as e:  # noqa: BLE001 — surface any lib2to3 failure
        return (path, False, f"✗ {path.name}: refactor error: {e}")

    new_text = str(new_tree)
    log_block = ""
    if show_errors and (captured_errors or captured_output):
        joined = "\n".join(f"  {line}" for line in (captured_errors + captured_output))
        log_block = f"\n  [refactor log]\n{joined}"

    if new_text == original:
        return (path, False, f"○ {path.name}: no changes needed{log_block}")

    diff = describe_diff(original, new_text, diff_mode, max_diff_lines, ctx_chars)
    detail = f"\n{diff}" if diff else ""

    if not apply:
        return (path, True, f"📝 {path.name}: would change{detail}{log_block}")

    _write(path, new_text, backup=backup)
    return (path, True, f"✓ {path.name}: changed{detail}{log_block}")


def detect_file(path: Path) -> tuple[Path, int | None, str]:
    try:
        text = read_text(path)
    except OSError as e:
        return (path, None, f"read error: {e}")

    py2_score = 0
    py3_score = 0
    reasons: list[str] = []

    try:
        tree = ast.parse(text)
        py3_score += 1
        reasons.append("Parses cleanly under Python 3 grammar.")
    except SyntaxError as e:
        return (path, 2, f"High (Python 3 syntax error: {e})")

    if "print " in text and "print(" not in text:
        py2_score += 2
        reasons.append("Uses `print` statement without parentheses.")
    if "__future__" in text and "print_function" in text:
        py3_score += 2
        reasons.append("Uses `from __future__ import print_function`.")

    for node in ast.walk(tree):
        if isinstance(node, (ast.AsyncFunctionDef, ast.Await)):
            py3_score += 3
            reasons.append("Uses async / await syntax.")
        if isinstance(node, ast.FunctionDef):
            for arg in node.args.args:
                if getattr(arg, "annotation", None) is not None:
                    py3_score += 2
                    reasons.append("Uses function argument annotations.")
                    break

    if py2_score > py3_score:
        version = 2
        confidence = "High" if py2_score - py3_score > 2 else "Medium"
    elif py3_score > py2_score:
        version = 3
        confidence = "High" if py3_score - py2_score > 2 else "Medium"
    else:
        version = 3
        confidence = "Low"
        reasons.append("No strong indicators; defaulting to Python 3.")

    return (path, version, f"{confidence}: {'; '.join(reasons)}")


def cmd_detect(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor

    files = iter_files(args.paths, args.ext)
    if not files:
        print("No Python files found.")
        return 1
    print(f"Scanning {len(files)} file(s) with {args.workers} worker(s).\n")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for path, version, reason in pool.map(detect_file, files):
            if version is None:
                print(f"⚠️  {path.name}: {reason}")
            else:
                print(f"{path.name} → Python {version}\n  {reason}")
    return 0


def cmd_refactor(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor
    from loguru import logger

    fixers = resolve_fixers(args.fixers, args.fixer_module)
    if not fixers:
        logger.error("No fixers selected.")
        return 1
    print(f"Using {len(fixers)} fixer(s).")
    if not args.write:
        print("Mode: DRY RUN (pass --apply to write)\n")
    else:
        print("Mode: APPLY\n")

    files = iter_files(args.paths)
    if not files:
        print("No Python files found to process.")
        return 0

    worker = partial(
        _refactor_file,
        fixers=fixers,
        print_function=args.print_function,
        apply=args.write,
        diff_mode=args.diff_mode,
        max_diff_lines=args.max_diff_lines,
        ctx_chars=args.context_chars,
        backup=args.backup,
        show_errors=args.show_errors,
    )

    changed = 0
    failed = 0
    print(f"Processing {len(files)} file(s) with {args.workers} workers.\n")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, (path, was_changed, msg) in enumerate(pool.map(worker, files), 1):
            if msg:
                print(f"[{i}/{len(files)}] {msg}")
            if was_changed:
                changed += 1
            if msg.startswith("✗"):
                failed += 1

    print("=" * 40)
    if args.write:
        print(f"Updated {changed} file(s); {failed} failure(s).")
    else:
        print(f"Would update {changed} file(s); {failed} failure(s).")
    return 0 if failed == 0 else 1


PRINT_BARE_RE = re.compile(r"^(\s*)print\s*$")
PRINT_REDIRECT_RE = re.compile(r"^(\s*)print\s+>>\s*(\w+)\s*,\s*(.+?)(\s*#.*)?$")
PRINT_PLAIN_RE = re.compile(r"^(\s*)print\s+(?!\()(.+?)(\s*#.*)?$")
EXCEPT_RE = re.compile(r"^(\s*)except\s+(\S+)\s*,\s*(\S+)\s*:")


def _convert_print_line(line: str) -> tuple[str, bool]:
    if PRINT_BARE_RE.match(line):
        indent = line[: len(line) - len(line.lstrip())]
        return (f"{indent}print()\n", True)
    m = PRINT_REDIRECT_RE.match(line)
    if m:
        indent, stream, expr, _ = m.groups()
        return (f"{indent}print({expr}, file={stream})\n", True)
    m = PRINT_PLAIN_RE.match(line)
    if m:
        indent, expr, _ = m.groups()
        return (f"{indent}print({expr})\n", True)
    return (line, False)


def _convert_legacy_line(line: str) -> tuple[str, bool]:
    original = line
    line = line.replace("xrange(", "range(")
    line = line.replace("raw_input(", "input(")
    m = EXCEPT_RE.match(line.strip())
    if m:
        indent = line[: len(line) - len(line.lstrip())]
        exc, name = m.group(2), m.group(3)
        line = f"{indent}except {exc} as {name}:\n"
    return (line, line != original)


def fixprint_text(text: str, do_all: bool) -> tuple[str, bool]:
    out_lines: list[str] = []
    changed = False
    for line in text.splitlines(keepends=True):
        new_line, c1 = _convert_print_line(line)
        if do_all:
            new_line, c2 = _convert_legacy_line(new_line)
            c1 = c1 or c2
        out_lines.append(new_line)
        changed = changed or c1
    return ("".join(out_lines), changed)


def _fixprint_file(path: Path, do_all: bool, apply: bool, backup: bool, with_ruff: bool) -> tuple[Path, bool, str]:
    try:
        original = read_text(path)
    except OSError as e:
        return (path, False, f"✗ {path.name}: {e}")

    new_text, changed = fixprint_text(original, do_all)
    if not changed:
        return (path, False, f"○ {path.name}: no changes needed")

    if not apply:
        return (path, True, f"📝 {path.name}: would rewrite print/legacy syntax")

    _write(path, new_text, backup=backup)
    extra = ""
    if with_ruff:
        extra = _run_ruff_up010(path)
    return (path, True, f"✓ {path.name}: rewritten{extra}")


def _run_ruff_up010(path: Path) -> str:
    if shutil.which("ruff") is None:
        return " (ruff not found; skipped)"
    try:
        proc = subprocess.run(
            ["ruff", "check", "--fix", "--select", "UP010", str(path)], capture_output=True, text=True, check=False
        )
    except OSError as e:
        return f" (ruff failed: {e})"
    if proc.returncode == 0:
        return " (+ ruff applied fixes)"
    return " (ruff reported remaining issues)"


def cmd_fixprint(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor

    files = iter_files(args.paths)
    if not files:
        print("No Python files found to process.")
        return 0

    if not args.write:
        print("Mode: DRY RUN (pass --apply to write)\n")
    else:
        print("Mode: APPLY\n")

    worker = partial(_fixprint_file, do_all=args.all, apply=args.write, backup=args.backup, with_ruff=args.with_ruff)

    changed = 0
    print(f"Processing {len(files)} file(s) with {args.workers} workers.\n")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, (path, was_changed, msg) in enumerate(pool.map(worker, files), 1):
            if msg:
                print(f"[{i}/{len(files)}] {msg}")
            if was_changed:
                changed += 1

    print("=" * 40)
    print(f"{'Updated' if args.write else 'Would update'} {changed} file(s).")
    return 0


def _run_2to3_cli(path: Path) -> tuple[Path, bool, str]:
    if not path.is_file():
        return (path, False, f"✗ {path.name}: file not found")
    if shutil.which("2to3") is None:
        return (path, False, "✗ 2to3 CLI not found on PATH")
    try:
        subprocess.run(["2to3", "-w", "-n", "-f", "all", str(path)], check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as e:
        return (path, False, f"✗ {path.name}: {e.stderr.strip() or e}")
    return (path, True, f"✓ {path.name}: 2to3 CLI ran")


def cmd_run2to3(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor

    files = iter_files(args.paths)
    if not files:
        print("No Python files found.")
        return 0
    print(f"Running external 2to3 on {len(files)} file(s).\n")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for path, _changed, msg in pool.map(_run_2to3_cli, files):
            if msg:
                print(msg)
    return 0


def _strip_tag_from_text(text: str, tag: str) -> str:
    out = "\n".join(l for l in text.splitlines() if not l.startswith(tag))
    if text.endswith("\n"):
        out += "\n"
    return out


def _process_zip(path: Path, targets: frozenset[str], tag: str) -> bool:
    import zipfile

    tmp_fd, tmp_name = tempfile.mkstemp(suffix=".zip")
    tmp = Path(tmp_name)
    try:
        changed = False
        with zipfile.ZipFile(path, "r") as zin, zipfile.ZipFile(tmp, "w") as zout:
            for info in zin.infolist():
                data = zin.read(info.filename)
                if Path(info.filename).name in targets:
                    try:
                        txt = data.decode("utf-8", errors="ignore")
                        new_txt = _strip_tag_from_text(txt, tag)
                        if new_txt != txt:
                            data = new_txt.encode("utf-8")
                            changed = True
                    except Exception:  # noqa: BLE001
                        pass
                zout.writestr(info, data)
        if changed:
            shutil.move(str(tmp), str(path))
        return changed
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def _process_tar(path: Path, targets: frozenset[str], tag: str) -> bool:
    import tarfile

    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_p = Path(tmpdir)
        with tarfile.open(path, "r:*") as tin:
            tin.extractall(tmpdir_p)
        changed = False
        for root, _dirs, files in tmpdir_p.walk():
            for name in files:
                if name not in targets:
                    continue
                f = root / name
                try:
                    txt = f.read_text(encoding="utf-8", errors="ignore")
                    new_txt = _strip_tag_from_text(txt, tag)
                    if new_txt != txt:
                        f.write_text(new_txt, encoding="utf-8")
                        changed = True
                except OSError:
                    pass
        if not changed:
            return False
        tmp_archive = Path(tempfile.mktemp(suffix=path.suffix))
        mode = "w:gz" if path.name.lower().endswith((".tar.gz", ".tgz")) else "w"
        with tarfile.open(tmp_archive, mode) as tout:
            for entry in sorted(rglob(tmpdir_p, "*")):
                arcname = entry.relative_to(tmpdir_p)
                tout.add(entry, arcname=str(arcname), recursive=False)
        shutil.move(str(tmp_archive), str(path))
        return True


def _strip_tag_file(path: Path, targets: frozenset[str], tag: str) -> tuple[Path, bool, str]:
    import tarfile
    import zipfile

    low = path.name.lower()
    try:
        if low.endswith((".zip", ".whl")) or zipfile.is_zipfile(path):
            changed = _process_zip(path, targets, tag)
            return (path, changed, f"📦 {path.name}: {'stripped' if changed else 'no change'}")
        if low.endswith((".tar.gz", ".tgz", ".tar")) or tarfile.is_tarfile(path):
            changed = _process_tar(path, targets, tag)
            return (path, changed, f"📦 {path.name}: {'stripped' if changed else 'no change'}")
        if path.name in targets:
            txt = read_text(path)
            new_txt = _strip_tag_from_text(txt, tag)
            if new_txt != txt:
                path.write_text(new_txt, encoding="utf-8")
                return (path, True, f"✓ {path.name}: stripped")
            return (path, False, f"○ {path.name}: no change")
        return (path, False, "")
    except Exception as e:  # noqa: BLE001
        return (path, False, f"✗ {path.name}: {e}")


def cmd_strip_tag(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor

    targets = frozenset(args.target)
    paths: list[Path] = []
    for p in args.paths:
        p = Path(p)
        if p.is_dir():
            if args.recursive:
                paths.extend(f for f in rglob(p, "*") if f.is_file())
            else:
                paths.extend(f for f in p.iterdir() if f.is_file())
        else:
            paths.append(p)

    if not paths:
        print("Nothing to scan.")
        return 0

    worker = partial(_strip_tag_file, targets=targets, tag=args.tag)
    total = 0
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for path, changed, msg in pool.map(worker, paths):
            if msg:
                print(msg)
            if changed:
                total += 1
    print("=" * 40)
    print(f"Modified {total} file(s).")
    return 0


def _add_common_opts(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "paths",
        nargs="*",
        type=Path,
        default=[Path.cwd()],
        help="Files or directories to process (default: current directory).",
    )
    p.add_argument(
        "--workers", type=int, default=DEFAULT_WORKERS, help=f"Worker processes (default: {DEFAULT_WORKERS})."
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="py3migrate",
        description=(
            "Unified Python 2 → 3 migration toolbox: detect version, "
            "refactor with lib2to3, fix print statements, run external "
            "2to3, and strip py2 tags from wheels."
        ),
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging.")
    sub = parser.add_subparsers(dest="command", required=True)

    d = sub.add_parser("detect", help="Detect Py2 vs Py3 in source files.")
    _add_common_opts(d)
    d.add_argument(
        "--ext", nargs="+", default=list(DEFAULT_EXT), help=f"File extensions to scan (default: {list(DEFAULT_EXT)})."
    )

    r = sub.add_parser("refactor", help="Rewrite Py2 → Py3 using lib2to3 fixers (dry-run by default).")
    _add_common_opts(r)
    r.add_argument("-w", "--write", action="store_true", help="Write changes in place (default: dry-run).")
    r.add_argument(
        "--fixers",
        default="auto",
        help=("'auto' (discover from --fixer-module) or comma-separated list of fixer module names."),
    )
    r.add_argument(
        "--fixer-module",
        default=DEFAULT_FIXER_MODULE,
        help=f"Module to scan for fixers (default: {DEFAULT_FIXER_MODULE}).",
    )
    r.add_argument(
        "--print-function",
        action="store_true",
        help="Pass ``{'print_function': True}`` to RefactoringTool (my2to3.py).",
    )
    r.add_argument(
        "--diff-mode",
        choices=["compact", "full", "none"],
        default="compact",
        help="Diff style: 'compact' (f23.py), 'full' (2232.py), 'none'.",
    )
    r.add_argument(
        "--max-diff-lines",
        type=int,
        default=DEFAULT_MAX_DIFF_LINES,
        help=f"Max diff lines to print per file (default: {DEFAULT_MAX_DIFF_LINES}).",
    )
    r.add_argument(
        "--context-chars",
        type=int,
        default=DEFAULT_CONTEXT_CHARS,
        help=f"Chars of context per diff line (default: {DEFAULT_CONTEXT_CHARS}).",
    )
    r.add_argument(
        "--backup",
        dest="backup",
        action="store_true",
        default=False,
        help="Write a ``.bak`` next to each modified file.",
    )
    r.add_argument("--no-backup", dest="backup", action="store_false", help="Do not write backups (default).")
    r.add_argument("--show-errors", action="store_true", help="Capture and print the RefactoringTool log (2232.py).")

    f = sub.add_parser("fixprint", help="Line-based fixes for `print x` and (with --all) `except X, e:` etc.")
    _add_common_opts(f)
    f.add_argument("-w", "--write", action="store_true", help="Write changes in place (default: dry-run).")
    f.add_argument(
        "--all", action="store_true", help="Also rewrite `except X, e:`, `xrange(`, `raw_input(` (f23.py -a)."
    )
    f.add_argument(
        "--with-ruff", action="store_true", help="After writing, run `ruff check --fix --select UP010` (2to3ruff.py)."
    )
    f.add_argument(
        "--backup",
        dest="backup",
        action="store_true",
        default=True,
        help="Write a ``.bak`` next to each modified file (default).",
    )
    f.add_argument("--no-backup", dest="backup", action="store_false", help="Do not write backups (f23.py -f).")

    r2 = sub.add_parser("run2to3", help="Shell out to the external `2to3 -w -n -f all` CLI (run223.py).")
    _add_common_opts(r2)

    s = sub.add_parser("strip-tag", help="Strip a `Tag:py2-none-any` line from WHEEL members in archives.")
    _add_common_opts(s)
    s.add_argument("--tag", default=DEFAULT_TAG, help=f"Line prefix to strip (default: {DEFAULT_TAG!r}).")
    s.add_argument(
        "--target",
        action="append",
        default=list(DEFAULT_TARGETS),
        help=(f"Filename to look for inside archives (repeatable, default: {list(DEFAULT_TARGETS)})."),
    )
    s.add_argument(
        "--no-recursive",
        dest="recursive",
        action="store_false",
        default=True,
        help="Only scan top level of any directory argument.",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    from loguru import logger

    parser = build_parser()
    args = parser.parse_args(argv)
    logger.remove()
    logger.add(sys.stderr, level="DEBUG" if getattr(args, "verbose", False) else "INFO", format="{level}: {message}")

    dispatch = {
        "detect": cmd_detect,
        "refactor": cmd_refactor,
        "fixprint": cmd_fixprint,
        "run2to3": cmd_run2to3,
        "strip-tag": cmd_strip_tag,
    }
    return dispatch[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
