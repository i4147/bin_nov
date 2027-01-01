#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pyclean.py, a unified Python source cleaner CLI with three subcommands (strip, check, clean-module-doc) that remove docstrings and comments from Python files in place using selectable engines, never writing output that fails AST validation.

## Goal
Termux/Android maintenance tool for Python source trees. Inputs are .py files or directories (default: current directory); outputs are rewritten files plus a console summary. The module merges earlier one-off scripts whose behaviors map to: strip with engine ast-rewrite / ast-unparse / text-fallback / libcst, check with optional auto-removal, and clean-module-doc for auto-generated "Module for X." docstrings. Exit codes: 0 success, 1 when any file failed processing or an unexpected error occurs, 2 when the libcst engine is selected without libcst installed.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive walk, never follows symlinks, skips heavy dirs (default _RGLIB_SKIP_DIRS), fnmatchcase name matching, patterns containing a slash delegate to Path.rglob, unreadable dirs silently skipped.
- strip_ast_rewrite(source: str, *, preserve_module_docstring: bool = True) -> tuple[str, int]: splice every bare string-expression statement out of the text using AST line/column spans, keeping all comments and formatting; returns (possibly modified source, count); unparseable input returns (source, 0).
- strip_ast_unparse(source: str, *, preserve_module_docstring: bool = True) -> tuple[Optional[str], int]: rebuild the module via the AST after removing docstrings; returns (None, 0) on parse or unparse failure; loses comments and formatting.
- strip_text_fallback(source: str, *, preserve_module_docstring: bool = True) -> tuple[str, int]: delete the whole line range of each real docstring (first statement of module/function/class, respecting the preserve flag); when the AST parse fails, fall back to a heuristic line scanner that removes triple-quoted blocks whose leading prefix is empty or ends with a colon.
- strip_libcst(source: str, *, preserve_module_docstring: bool = True, remove_comments: bool = True, preserve_shebang: bool = True, preserve_fmt_type: bool = True) -> tuple[Optional[str], int, int]: libcst-based lossless transform returning (code or None, comments removed, docstrings removed); (None, 0, 0) when libcst is missing or the transform fails; the shebang line is split off before parsing and reattached when preserve_shebang and the source starts with a hash-bang.
- cmd_strip(args: argparse.Namespace) -> int; cmd_check(args: argparse.Namespace) -> int; cmd_clean_module_doc(args: argparse.Namespace) -> int: subcommand handlers.
- build_parser() -> argparse.ArgumentParser: prog "pyclean.py", RawDescriptionHelpFormatter, epilog equal to the module docstring, subparsers dest "command" required True.
- main(argv: Optional[Sequence[str]] = None) -> int: parse, configure logging, dispatch args.func(args), convert KeyboardInterrupt to return 130 and any other exception to return 1 after logging it with a traceback.
Internal helpers with fixed contracts: _is_valid_python(source) -> bool (AST parse test); _read_source(path) -> Optional[str] (utf-8, then latin-1, else None); _collect_py_files(paths, recursive=True) -> sorted deduped list of resolved .py files, walking dirs via rglob or non-recursive glob; _default_paths(raw) -> [Path.cwd()] when empty else expanduser-ed paths; _tidy(source) -> collapse runs of blank lines to one and right-strip every line.
Constants: _RGLIB_SKIP_DIRS (heavy-dir name set: VCS, caches, venvs, node_modules, site-packages, build/dist/target, IDE dirs); DEFAULT_WORKERS = 8; DEFAULT_TOP_LINES = 5; ANSI color constants GREEN, WHITE, YELLOW, RESET (bright green 92, bright white 97, bright yellow 93, reset 0).

## CLI contract
strip: positional paths (nargs "*", default cwd); --engine {ast-rewrite, ast-unparse, text-fallback, libcst} default ast-rewrite; --preserve-module-docstring via BooleanOptionalAction default True; --remove-comments store_true (libcst engine only); --preserve-shebang BooleanOptionalAction default True; --preserve-fmt-type BooleanOptionalAction default True; --tidy store_true (text-fallback engine); -w/--workers int default DEFAULT_WORKERS.
check: positional directory (nargs "?", default "."); -a/--auto-remove store_true; -w/--workers int default 4.
clean-module-doc: positional directory (nargs "?", default "."); --top int default DEFAULT_TOP_LINES; --pattern default None (overrides the default matcher, which must match the entire stripped line: a triple-double-quoted string whose content is Module for followed by the file base name and an optional period); -w/--workers int default DEFAULT_WORKERS.

## Behavior & Invariants
- strip: collect files, warn "No Python files found to process." and return 0 when none; selecting the libcst engine without libcst installed logs an error naming pip install libcst and returns 2. Each file is processed by _process_strip: unreadable file skipped silently; engine dispatch per the signatures above (tidy applied after text-fallback when requested); a None result yields error "engine produced no output"; an unchanged file counts as not changed; modified output that fails AST validation yields error "modified source failed AST validation" and is NOT written; success writes utf-8 in place. Parallelism: ProcessPoolExecutor with max_workers = --workers and chunksize 8 when workers > 1 and more than one file, else sequential. Changed files print "path: comments=N docstrings=M" (libcst engine) or "path: docstrings=N" (other engines); a summary block wrapped in separator lines reports Files changed, Comments removed, Docstrings removed, Failures; return 0 only when failures == 0.
- libcst engine details: comments are removed only when --remove-comments is set; comments whose stripped text starts with the hash-bang, "# fmt", or "# type" prefixes survive when --preserve-fmt-type is on (default); emptied function/class bodies get a single pass statement; the module docstring is dropped only when --no-preserve-module-docstring; counters track removed comments and docstrings.
- check: a non-directory argument prints an error to stderr and returns 1. Each file is scanned with utf-8 errors-ignored reading: docstring line ranges come from the AST; comment findings are lines containing a hash whose prefix has balanced double and single quote counts (a naive string-awareness heuristic), excluding a first-line hash-bang and comment directives of the form hash, optional whitespace, type or fmt, then colon. Findings print one per line as colored "path:LINENO [docstring|comment] text" (line numbers 1-based; green path, yellow label; label "comment" is padded to fixed width). With -a, flagged lines are removed from the file (rewritten as newline-joined remaining lines) and "[REMOVED N lines]" is printed per file, findings listed in reverse line order; the run ends with "Removed N comments/docstrings."; without -a it ends with "Total findings: N" and a hint to use -a. Returns 0 (including when nothing found: "No comments or docstrings found.").
- clean-module-doc: collect files under the directory, always excluding the running script's own file name; scan at most the top --top lines per file for the module-doc pattern (custom --pattern or the default for the file's name); remove only the first matching line, then validate the result with AST parse and refuse to write (logged error "Refusing to write ... modified source failed AST validation") when invalid; success prints "Cleaned docstring at line L of: path" (1-based). Summary line "Fast cleanup complete! (N file(s) modified)"; returns 0. Read failures and pattern-absent files are skipped silently.
- All multiprocessing uses the ProcessPoolExecutor with chunksize 8 and the same sequential fallback rule.

## Constraints
Stdlib: argparse, ast, fnmatch, io, os, pathlib, re, sys, typing, plus concurrent.futures imported lazily inside handlers. Third-party as used: loguru is required at runtime (imported inside main and the strip/clean-module-doc handlers; main reconfigures it to a stderr sink, level INFO, message format "LEVEL: message") and is used for warnings/errors; libcst is optional and feature-detected at import into a HAS_LIBCST boolean, needed only for the libcst engine. Style musts: shebang exactly #!/data/data/com.termux/files/usr/bin/env python; file begins with from __future__ import annotations; end with a main guard raising SystemExit with main's return value. All file writes are utf-8. Safety invariant: no file may ever be rewritten with source that fails ast.parse.

## Spec Gaps
The exact text of the regex-fallback heuristics for pathological inputs (unterminated triple quotes, docstring-like assignments) is not fully pinned; implementers should follow the described prefix rules (empty prefix, colon-terminated prefix, or prefix without an equals sign for multi-line blocks) and keep the count of removed blocks.
"""

from __future__ import annotations
import argparse
import ast
from fnmatch import fnmatchcase
import io
import os
from pathlib import Path
import re
import sys
from typing import Iterable, Optional, Sequence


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
    import libcst as cst

    HAS_LIBCST = True
except ImportError:
    cst = None  # type: ignore[assignment]
    HAS_LIBCST = False

DEFAULT_WORKERS = 8
DEFAULT_TOP_LINES = 5

GREEN = "\x1b[92m"
WHITE = "\x1b[97m"
YELLOW = "\x1b[93m"
RESET = "\x1b[0m"


def _is_docstring_node(node: ast.AST) -> bool:
    return isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)


def _is_valid_python(source: str) -> bool:
    try:
        ast.parse(source)
        return True
    except (SyntaxError, ValueError):
        return False


def _read_source(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        try:
            return path.read_text(encoding="latin-1")
        except Exception:  # noqa: BLE001
            return None
    except Exception:  # noqa: BLE001
        return None


def _collect_py_files(paths: Sequence[Path], recursive: bool = True) -> list[Path]:
    out: list[Path] = []
    seen: set[Path] = set()
    for p in paths:
        try:
            p = p.resolve()
        except OSError:
            continue
        if p.is_file() and p.suffix == ".py":
            if p not in seen:
                seen.add(p)
                out.append(p)
        elif p.is_dir():
            it = rglob(p, "*.py") if recursive else p.glob("*.py")
            for f in it:
                if f.is_file() and f not in seen:
                    seen.add(f)
                    out.append(f)
    return sorted(out)


def _default_paths(raw: Sequence[str]) -> list[Path]:
    if not raw:
        return [Path.cwd()]
    return [Path(r).expanduser() for r in raw]


def strip_ast_rewrite(source: str, *, preserve_module_docstring: bool = True) -> tuple[str, int]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source, 0

    preserve_first = preserve_module_docstring and bool(tree.body) and _is_docstring_node(tree.body[0])

    spans: list[tuple[int, int, int, int]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Expr):
            continue
        v = getattr(node, "value", None)
        if not (isinstance(v, ast.Constant) and isinstance(v.value, str)):
            continue
        if preserve_first and tree.body and node is tree.body[0]:
            continue
        if (
            hasattr(node, "lineno")
            and hasattr(node, "end_lineno")
            and hasattr(node, "col_offset")
            and hasattr(node, "end_col_offset")
        ):
            spans.append((node.lineno, node.col_offset, node.end_lineno, node.end_col_offset))

    if not spans:
        return source, 0

    lines = source.splitlines(keepends=True)
    spans.sort(key=lambda r: (r[0], r[1]), reverse=True)
    for start_line, start_col, end_line, end_col in spans:
        si, ei = start_line - 1, end_line - 1
        if si < 0 or ei >= len(lines):
            continue
        if si == ei:
            ln = lines[si]
            lines[si] = ln[:start_col] + ln[end_col:]
        else:
            lines[si] = lines[si][:start_col]
            lines[ei] = lines[ei][end_col:]
            for k in range(si + 1, ei):
                lines[k] = ""
    return "".join(lines), len(spans)


class _DocstringStripper(ast.NodeTransformer):
    def __init__(self, preserve_module_docstring: bool = True) -> None:
        super().__init__()
        self.preserve_module_docstring = preserve_module_docstring

    def _strip_body(self, body: list[ast.stmt]) -> list[ast.stmt]:
        if body and _is_docstring_node(body[0]):
            body = body[1:]
        new = [self.visit(n) for n in body]
        if not new:
            new = [ast.Pass()]
        return new

    def visit_Module(self, node: ast.Module) -> ast.Module:
        if self.preserve_module_docstring and node.body and _is_docstring_node(node.body[0]):
            head = node.body[0]
            rest = [self.visit(n) for n in node.body[1:]]
            node.body = [head] + rest
        else:
            node.body = self._strip_body(node.body)
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.FunctionDef:
        node.body = self._strip_body(node.body)
        node.decorator_list = [self.visit(d) for d in node.decorator_list]
        return node

    visit_AsyncFunctionDef = visit_FunctionDef  # type: ignore[assignment]

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.ClassDef:
        node.body = self._strip_body(node.body)
        node.decorator_list = [self.visit(d) for d in node.decorator_list]
        return node


def _count_docstrings(tree: ast.AST, preserve_module: bool) -> int:
    n = 0
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not node.body or not _is_docstring_node(node.body[0]):
                continue
            if preserve_module and isinstance(node, ast.Module):
                continue
            n += 1
    return n


def strip_ast_unparse(source: str, *, preserve_module_docstring: bool = True) -> tuple[Optional[str], int]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None, 0

    count = _count_docstrings(tree, preserve_module_docstring)
    tr = _DocstringStripper(preserve_module_docstring)
    new_tree = tr.visit(tree)
    ast.fix_missing_locations(new_tree)
    try:
        return ast.unparse(new_tree), count
    except Exception:  # noqa: BLE001
        return None, 0


def _regex_fallback(source: str) -> tuple[str, int]:
    lines = source.split("\n")
    out: list[str] = []
    count = 0
    i = 0
    while i < len(lines):
        line = lines[i]
        quote = None
        if '"""' in line:
            quote = '"""'
        elif "'''" in line:
            quote = "'''"

        if quote is not None:
            if line.count(quote) >= 2:
                start = line.find(quote)
                end = line.find(quote, start + 3)
                prefix = line[:start].rstrip()
                if prefix.endswith(":") or not prefix:
                    out.append(line[:start] + line[end + 3 :])
                    count += 1
                    i += 1
                    continue
            prefix = line[: line.find(quote)].rstrip()
            if prefix.endswith(":") or not prefix or "=" not in prefix:
                count += 1
                if prefix:
                    out.append(prefix)
                j = i + 1
                while j < len(lines):
                    if quote in lines[j]:
                        tail = lines[j][lines[j].find(quote) + 3 :].strip()
                        if tail:
                            out.append(tail)
                        i = j + 1
                        break
                    j += 1
                else:
                    i = j
            else:
                out.append(line)
                i += 1
        else:
            out.append(line)
            i += 1
    return "\n".join(out), count


def strip_text_fallback(source: str, *, preserve_module_docstring: bool = True) -> tuple[str, int]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return _regex_fallback(source)

    spans: list[tuple[int, int]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if not node.body or not _is_docstring_node(node.body[0]):
            continue
        if preserve_module_docstring and isinstance(node, ast.Module):
            continue
        first = node.body[0]
        if getattr(first, "lineno", None) and getattr(first, "end_lineno", None):
            spans.append((first.lineno, first.end_lineno))

    lines = source.split("\n")
    for start, end in sorted(spans, reverse=True):
        del lines[start - 1 : end]
    return "\n".join(lines), len(spans)


def _tidy(source: str) -> str:
    source = re.sub(r"\n\n+", "\n", source)
    return "\n".join(line.rstrip() for line in source.split("\n"))


def _libcst_is_docstring_line(node) -> bool:  # noqa: ANN001
    if not isinstance(node, cst.SimpleStatementLine):
        return False
    if len(node.body) != 1:
        return False
    stmt = node.body[0]
    if not isinstance(stmt, cst.Expr):
        return False
    return isinstance(stmt.value, (cst.SimpleString, cst.ConcatenatedString))


class _LibCSTStripper(cst.CSTTransformer):
    def __init__(self, *, preserve_module_docstring: bool, remove_comments: bool, preserve_fmt_type: bool) -> None:
        super().__init__()
        self.preserve_module_docstring = preserve_module_docstring
        self.remove_comments = remove_comments
        self.preserve_fmt_type = preserve_fmt_type
        self.comments_removed = 0
        self.docstrings_removed = 0

    def _keep_comment(self, text: str) -> bool:
        if not self.preserve_fmt_type:
            return False
        return text.lstrip().startswith(("#!", "# fmt", "# type"))

    def leave_EmptyLine(self, orig, updated):  # noqa: ANN001
        if self.remove_comments and updated.comment is not None:
            if not self._keep_comment(updated.comment.value):
                self.comments_removed += 1
                return updated.with_changes(comment=None)
        return updated

    def leave_TrailingWhitespace(self, orig, updated):  # noqa: ANN001
        if self.remove_comments and updated.comment is not None:
            if not self._keep_comment(updated.comment.value):
                self.comments_removed += 1
                return updated.with_changes(comment=None)
        return updated

    @staticmethod
    def _fix_empty(body):
        if not body:
            return (cst.SimpleStatementLine(body=[cst.Pass()]),)
        return body

    def leave_Module(self, orig, updated):  # noqa: ANN001
        if not self.preserve_module_docstring and updated.body and _libcst_is_docstring_line(updated.body[0]):
            self.docstrings_removed += 1
            return updated.with_changes(body=updated.body[1:])
        return updated

    def _strip_suite(self, indented_block: "cst.IndentedBlock"):
        if indented_block.body and _libcst_is_docstring_line(indented_block.body[0]):
            self.docstrings_removed += 1
            new_body = self._fix_empty(indented_block.body[1:])
            return indented_block.with_changes(body=new_body)
        return indented_block

    def leave_FunctionDef(self, orig, updated):  # noqa: ANN001
        if isinstance(updated.body, cst.IndentedBlock):
            new_block = self._strip_suite(updated.body)
            if new_block is not updated.body:
                return updated.with_changes(body=new_block)
        return updated

    leave_AsyncFunctionDef = leave_FunctionDef  # type: ignore[assignment]

    def leave_ClassDef(self, orig, updated):  # noqa: ANN001
        if isinstance(updated.body, cst.IndentedBlock):
            new_block = self._strip_suite(updated.body)
            if new_block is not updated.body:
                return updated.with_changes(body=new_block)
        return updated


def strip_libcst(
    source: str,
    *,
    preserve_module_docstring: bool = True,
    remove_comments: bool = True,
    preserve_shebang: bool = True,
    preserve_fmt_type: bool = True,
) -> tuple[Optional[str], int, int]:
    if not HAS_LIBCST:
        return None, 0, 0

    shebang = ""
    body = source
    if preserve_shebang and source.startswith("#!"):
        buf = io.StringIO(source)
        shebang = buf.readline()
        body = buf.read()

    try:
        module = cst.parse_module(body)
    except Exception:  # noqa: BLE001
        return None, 0, 0

    stripper = _LibCSTStripper(
        preserve_module_docstring=preserve_module_docstring,
        remove_comments=remove_comments,
        preserve_fmt_type=preserve_fmt_type,
    )
    try:
        new_module = module.visit(stripper)
    except Exception:  # noqa: BLE001
        return None, 0, 0

    out = new_module.code
    if shebang:
        out = shebang + out.lstrip("\n")
    return out, stripper.comments_removed, stripper.docstrings_removed


def _process_strip(path_str: str, opts: dict) -> Optional[tuple[str, int, int, bool, Optional[str]]]:
    path = Path(path_str)
    src = _read_source(path)
    if src is None:
        return None

    engine = opts["engine"]
    preserve_mod = opts["preserve_module_docstring"]

    if engine == "ast-rewrite":
        new_src, docstrings = strip_ast_rewrite(src, preserve_module_docstring=preserve_mod)
        comments = 0
    elif engine == "ast-unparse":
        new_src, docstrings = strip_ast_unparse(src, preserve_module_docstring=preserve_mod)
        comments = 0
    elif engine == "text-fallback":
        new_src, docstrings = strip_text_fallback(src, preserve_module_docstring=preserve_mod)
        comments = 0
        if new_src is not None and opts.get("tidy"):
            new_src = _tidy(new_src)
    elif engine == "libcst":
        new_src, comments, docstrings = strip_libcst(
            src,
            preserve_module_docstring=preserve_mod,
            remove_comments=opts["remove_comments"],
            preserve_shebang=opts["preserve_shebang"],
            preserve_fmt_type=opts["preserve_fmt_type"],
        )
    else:
        return None

    if new_src is None:
        return (path_str, 0, 0, False, "engine produced no output")
    if new_src == src:
        return (path_str, 0, 0, False, None)
    if not _is_valid_python(new_src):
        return (path_str, 0, 0, False, "modified source failed AST validation")

    try:
        path.write_text(new_src, encoding="utf-8")
    except OSError as e:
        return (path_str, 0, 0, False, str(e))

    return (path_str, comments, docstrings, True, None)


def cmd_strip(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor
    from loguru import logger

    paths = _default_paths(args.paths)
    files = _collect_py_files(paths)
    if not files:
        logger.warning("No Python files found to process.")
        return 0

    if args.engine == "libcst" and not HAS_LIBCST:
        logger.error("The 'libcst' engine requires the libcst package (pip install libcst).")
        return 2

    opts = {
        "engine": args.engine,
        "preserve_module_docstring": args.preserve_module_docstring,
        "remove_comments": args.remove_comments,
        "preserve_shebang": args.preserve_shebang,
        "preserve_fmt_type": args.preserve_fmt_type,
        "tidy": args.tidy,
    }

    total_changed = 0
    total_comments = 0
    total_docstrings = 0
    failures = 0

    def iter_results():
        jobs = [str(p) for p in files]
        if args.workers > 1 and len(jobs) > 1:
            with ProcessPoolExecutor(max_workers=args.workers) as pool:
                yield from pool.map(_process_strip, jobs, [opts] * len(jobs), chunksize=8)
        else:
            for j in jobs:
                yield _process_strip(j, opts)

    for res in iter_results():
        if res is None:
            continue
        path_str, comments, docstrings, changed, err = res
        if err:
            logger.error("Failed: {} - {}", path_str, err)
            failures += 1
            continue
        if changed:
            total_changed += 1
            total_comments += comments
            total_docstrings += docstrings
            if args.engine == "libcst":
                print(f"{path_str}: comments={comments} docstrings={docstrings}")
            else:
                print(f"{path_str}: docstrings={docstrings}")

    print("=" * 40)
    print("Processing complete:")
    print(f"  Files changed:      {total_changed}/{len(files)}")
    print(f"  Comments removed:   {total_comments}")
    print(f"  Docstrings removed: {total_docstrings}")
    print(f"  Failures:           {failures}")
    print("=" * 40)
    return 0 if failures == 0 else 1


def _scan_file_for_findings(path_str: str) -> tuple[str, list[tuple[int, str, bool]]]:
    path = Path(path_str)
    findings: list[tuple[int, str, bool]] = []

    try:
        src = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:  # noqa: BLE001
        return path_str, findings

    doc_lines: set[int] = set()
    try:
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if node.body and _is_docstring_node(node.body[0]):
                    ds = node.body[0]
                    if hasattr(ds, "lineno"):
                        last = getattr(ds, "end_lineno", ds.lineno) or ds.lineno
                        for ln in range(ds.lineno, last + 1):
                            doc_lines.add(ln - 1)
    except SyntaxError:
        pass

    lines = src.splitlines()
    for i, line in enumerate(lines):
        if i in doc_lines:
            findings.append((i, line, True))
            continue
        if "#" not in line:
            continue
        stripped = line.strip()
        if i == 0 and stripped.startswith("#!"):
            continue
        if re.match(r"#\s*(type|fmt):", stripped):
            continue
        col = line.find("#")
        before = line[:col]
        if before.count('"') % 2 == 0 and before.count("'") % 2 == 0:
            findings.append((i, line, False))
    return path_str, findings


def cmd_check(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor

    root = Path(args.directory)
    if not root.is_dir():
        print(f"Error: {root} is not a directory.", file=sys.stderr)
        return 1

    files = _collect_py_files([root])
    if not files:
        print("No Python files found.")
        return 0

    print(f"Scanning {len(files)} Python files with {args.workers} workers...\n")

    def iter_results():
        jobs = [str(p) for p in files]
        if args.workers > 1 and len(jobs) > 1:
            with ProcessPoolExecutor(max_workers=args.workers) as pool:
                yield from pool.map(_scan_file_for_findings, jobs, chunksize=8)
        else:
            for j in jobs:
                yield _scan_file_for_findings(j)

    findings_by_file: dict[str, list[tuple[int, str, bool]]] = {}
    total = 0
    for path_str, items in iter_results():
        if items:
            findings_by_file[path_str] = items
            total += len(items)

    if not findings_by_file:
        print("No comments or docstrings found.")
        return 0

    print(f"Found {total} comments/docstrings:\n")
    print("=" * 40)

    for path_str in sorted(findings_by_file):
        items = findings_by_file[path_str]
        lines = Path(path_str).read_text(encoding="utf-8", errors="ignore").splitlines()
        for ln0, text, is_doc in sorted(items, key=lambda x: x[0], reverse=args.auto_remove):
            label = "docstring" if is_doc else "comment  "
            print(f"{GREEN}{path_str}:{ln0 + 1}{RESET} {YELLOW}[{label}]{RESET} {text.rstrip()}")

        if args.auto_remove:
            keep = [ln for i, ln in enumerate(lines) if i not in {x[0] for x in items}]
            Path(path_str).write_text("\n".join(keep), encoding="utf-8")
            print(f"  {YELLOW}[REMOVED {len(items)} lines]{RESET}")

    print("\n" + "=" * 40)
    if args.auto_remove:
        print(f"{YELLOW}Removed {total} comments/docstrings.{RESET}")
    else:
        print(f"Total findings: {total}")
        print("Use -a/--auto-remove to remove them.")
    return 0


def _default_module_pattern(name: str) -> re.Pattern[str]:
    return re.compile(rf'^\s*"""\s*Module for\s+{re.escape(name)}\s*\.?\s*"""\s*$')


def _clean_module_doc_worker(job: tuple[str, int, Optional[str]]) -> Optional[tuple[str, bool, Optional[int]]]:
    path_str, top_n, pattern_str = job
    path = Path(path_str)

    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None

    lines = text.splitlines(keepends=True)
    if not lines:
        return None

    if pattern_str:
        rx = re.compile(pattern_str)
    else:
        rx = _default_module_pattern(path.name)

    limit = min(top_n, len(lines))
    removed_at: Optional[int] = None
    for i in range(limit):
        if rx.match(lines[i].strip()):
            lines.pop(i)
            removed_at = i
            break

    if removed_at is None:
        return None

    new_src = "".join(lines)
    if not _is_valid_python(new_src):
        return (path_str, False, None)
    try:
        path.write_text(new_src, encoding="utf-8")
    except OSError:
        return None
    return (path_str, True, removed_at + 1)


def cmd_clean_module_doc(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor
    from loguru import logger

    root = Path(args.directory)
    files = _collect_py_files([root])
    self_name = Path(__file__).name
    files = [f for f in files if f.name != self_name]

    if not files:
        logger.warning("No Python files found.")
        return 0

    print(f"Scanning top {args.top} lines of {len(files)} files with {args.workers} workers...")

    jobs = [(str(f), args.top, args.pattern) for f in files]

    def iter_results():
        if args.workers > 1 and len(jobs) > 1:
            with ProcessPoolExecutor(max_workers=args.workers) as pool:
                yield from pool.map(_clean_module_doc_worker, jobs, chunksize=8)
        else:
            for j in jobs:
                yield _clean_module_doc_worker(j)

    cleaned = 0
    for res in iter_results():
        if res is None:
            continue
        path_str, ok, line_no = res
        if ok:
            cleaned += 1
            print(f"Cleaned docstring at line {line_no} of: {path_str}")
        else:
            logger.error("Refusing to write {}: modified source failed AST validation", path_str)

    print(f"Fast cleanup complete! ({cleaned} file(s) modified)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pyclean.py",
        description="Unified Python source cleaner (docstrings + comments).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("strip", help="Remove docstrings and/or comments.")
    p.add_argument("paths", nargs="*", help="Files/directories (default: cwd)")
    p.add_argument(
        "--engine",
        choices=("ast-rewrite", "ast-unparse", "text-fallback", "libcst"),
        default="ast-rewrite",
        help=(
            "ast-rewrite   = AST span splice, preserves comments/format (brmc.py)\n"
            "ast-unparse   = AST unparse, loses comments/format (brmc2.py)\n"
            "text-fallback = line-based delete + regex fallback (remc.py)\n"
            "libcst        = libcst-based, also removes comments (rmccst/rmcst)"
        ),
    )
    p.add_argument(
        "--preserve-module-docstring",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Keep the module-level docstring (default: True)",
    )
    p.add_argument("--remove-comments", action="store_true", help="Also remove comments (libcst engine only)")
    p.add_argument(
        "--preserve-shebang",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Keep '#!/usr/bin/env ...' shebang (libcst engine, default: True)",
    )
    p.add_argument(
        "--preserve-fmt-type",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Keep '#fmt:' / '#type:' comments (libcst engine, default: True)",
    )
    p.add_argument(
        "--tidy",
        action="store_true",
        help="Collapse blank-line runs and trim trailing whitespace (text-fallback engine)",
    )
    p.add_argument(
        "-w", "--workers", type=int, default=DEFAULT_WORKERS, help=f"Worker processes (default: {DEFAULT_WORKERS})"
    )
    p.set_defaults(func=cmd_strip)

    p = sub.add_parser("check", help="Find comments and docstrings (check_rmc.py).")
    p.add_argument("directory", nargs="?", default=".")
    p.add_argument("-a", "--auto-remove", action="store_true", help="Automatically remove the found lines")
    p.add_argument("-w", "--workers", type=int, default=4, help="Worker processes (default: 4)")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser(
        "clean-module-doc", help="Remove the auto-generated 'Module for X.' docstring (rm_moduledoc.py)."
    )
    p.add_argument("directory", nargs="?", default=".")
    p.add_argument(
        "--top", type=int, default=DEFAULT_TOP_LINES, help=f"Only scan the top N lines (default: {DEFAULT_TOP_LINES})"
    )
    p.add_argument(
        "--pattern",
        default=None,
        help="Override the regex; must match the entire line "
        'after stripping (default: \'^\\s*"""\\s*Module for <name>...\')',
    )
    p.add_argument("-w", "--workers", type=int, default=DEFAULT_WORKERS)
    p.set_defaults(func=cmd_clean_module_doc)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    from loguru import logger

    parser = build_parser()
    args = parser.parse_args(argv)
    logger.remove()
    logger.add(sys.stderr, level="INFO", format="{level}: {message}")

    try:
        return args.func(args)
    except KeyboardInterrupt:
        logger.warning("Operation cancelled by user")
        return 130
    except Exception as e:  # noqa: BLE001
        logger.error("Unexpected error: {}", e, exc_info=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
