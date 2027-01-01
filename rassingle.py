#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement refactor_single_file.py, a stdlib-only Termux CLI that consolidates a small multi-file Python package (or a merged file with section headers) into one modernized single-file module via AST transformations: dropping Python 2 and six compatibility, migrating os.path to pathlib, converting executor with-blocks to multiprocessing.Pool, converting stdlib logging to loguru, and emitting docstring-free, comment-free code.

## Goal
Input is a package directory, a single .py file (recursively collected), or a merged file containing hash-prefixed File section headers. Output is one self-contained Python file: all modules merged in collection order, duplicate imports removed, compat shims rewritten to modern equivalents, a generated WORKERS constant injected. Annotations are preserved but never inferred; unannotated code stays unannotated.

## Interface
Constants: WORKERS = 6 (also the value injected into generated code); LOGURU_LOGFORMAT, a loguru format string with time, level, file.name, line, message fields; MERGED_FILE_HEADER_RE matching lines of the form hash, whitespace, File, colon, path (multiline).

Functions (exact signatures):
- rglob(root, pattern="*", skip_dirs=None): scandir-based recursive matcher, never follows symlinks, skips default heavy-directory names (VCS, caches, venvs, node_modules, build dirs), matches fnmatch on entry names, delegates to pathlib rglob only for patterns containing a slash.
- collect_python_files(root: Path) -> list[Path]: a single file must have the .py suffix (else SystemExit); a directory yields sorted .py paths from rglob excluding any path with a __pycache__ or dot-prefixed component; empty result raises SystemExit.
- parse_file(path: Path) -> ast.Module: utf-8 read, ast.parse; SyntaxError becomes SystemExit naming the file.
- parse_merged_file(path: Path) -> list[tuple[str, ast.Module]]: split text on File header matches; missing headers raises SystemExit with guidance; each section body has its leading newline stripped and parses with the header path as filename; SyntaxError names file and section.
- is_relative_import, is_future_import, is_six_import, is_logging_import (AST predicates); _is_named_assign(node, name); _make_assign(name, value); _module_has_import_from_src(module, src_fragment) comparing stripped ast.unparse text.
- merge_modules(modules: list[tuple[str, ast.Module]]) -> list[ast.stmt].
- SixImportRewriter, SixTransformer, OsPathTransformer(bare_path: bool = False), ExecutorTransformer, LoggingTransformer (ast.NodeTransformer subclasses); _ExecutorMethodRenamer(var: str); _wrap_path(arg) building a Path call; strip_docstrings(tree) -> None; inject_standard_imports(module) -> ast.Module; _module_imports_path_bare(module) -> bool.
- refactor(modules: list[tuple[str, ast.Module]], output: Path, source_label: str) -> None; main(argv: Optional[list[str]] = None) -> int.

Mapping tables (behavior-critical): SIX_ATTR_MAP maps text_type to str, binary_type to bytes, class_types to type, integer_types to int, string_types to str. SIX_MOVES_MAP rewrites six.moves modules: urllib request, error, parse, response to their urllib equivalents, http_client to http.client, cPickle to pickle, copyreg to copyreg, queue to queue, and range, map, zip, input plus bare six.moves to builtins. OSPATH_PROPERTY_MAP maps exists, isdir, isfile, islink, dirname, basename to exists, is_dir, is_file, is_symlink, parent, name. OSPATH_METHOD_MAP maps abspath and realpath to resolve, expanduser to expanduser, remove and unlink to unlink, stat to stat, mkdir to mkdir. OSPATH_MAKEDIRS is makedirs; OSPATH_GETSIZE is getsize.

CLI (prog defaults to the script name): positional input (nargs ?, Path, default None meaning cwd); -f/--merged-file (Path); -o/--output (Path, default <source_name>_single.py in the cwd, source_name being the merged file stem, the input stem for files, or the directory name). Errors raise SystemExit with a message (exit code 1): both input and -f given, missing input, non-.py single file, no .py files found, missing headers, syntax errors, and refusing to overwrite the input (output resolving equal to either input path).

## Behavior & Invariants
- Merging: module-level string expressions (docstrings), __future__ imports, six and logging imports, relative imports, and single-target __all__ assignments are dropped; imports deduplicate by AST dump preserving first-seen order; other statements keep source order.
- six rewriting: import rewriters drop six imports and re-point six.moves imports per the moves map (builtins targets are removed as no-ops). Expressions: six.PY2 becomes constant False, six.PY3 becomes True, mapped attributes become plain built-in names; six.iteritems/iterkeys/itervalues(x) become x.items/x.keys/x.values calls; six.u(x) becomes x; six.string_types() becomes str.
- os.path rewriting: calls become pathlib idioms by wrapping the first argument in Path: join becomes Path(a).joinpath(rest); one-argument property calls become attribute accesses (basename becomes Path(p).name); one-argument method calls become method calls (abspath to resolve); makedirs becomes mkdir(parents=True); getsize becomes Path(p).stat().st_size. The subscript os.path.splitext(x)[1] becomes Path(x).suffix. Unmatched os.path calls stay untouched; when the source used a bare path (from os import path), bare path references are recognized too.
- Executor rewriting: a with-statement whose single item is a ProcessPoolExecutor or ThreadPoolExecutor call bound to a plain name becomes an assignment _pool = mp.Pool(WORKERS) followed by a try/finally where every var.map(...) call in the body is rewritten to _pool.imap_unordered(...) and the finally closes and joins the pool.
- Logging rewriting: assignments of logging.getLogger(...) are deleted; uppercase logging attributes (level constants) become their string values; logging.basicConfig(...) becomes logger.remove() plus logger.add(sys.stderr, format=...), reusing a format keyword argument when present, else LOGURU_LOGFORMAT; logger.setLevel(x) becomes logger.add(sys.stderr, level=x).
- Pipeline: any pre-existing single-target WORKERS assignment is removed and WORKERS = 6 inserted at the top; the standard header imports (import sys, import multiprocessing as mp, from pathlib import Path, from loguru import logger) are prepended, each only when an identical import statement is absent; docstrings are stripped from modules, functions, async functions, and classes (an emptied body gets a pass); missing AST locations are fixed.
- Emission: the module is unparsed, runs of three or more consecutive newlines collapse to two blank lines, and the result is re-parsed for validity; on failure the partial source is written beside the output with a .check.py suffix and SystemExit raised for manual fixing; on success the output is written with a trailing newline and a summary prints module count, source label, output path, byte size, and a reminder that PEP 484 annotations were preserved but not inferred.
- Purity: transformers are deterministic, side-effect free apart from tree mutation; the tool never imports or executes the analyzed code; parse failures abort with clear messages (except the intentional .check.py diagnostic).

## Constraints
- ; from __future__ import annotations at top.
- Strictly stdlib: argparse, ast, fnmatch, os, pathlib, re, sys, typing. No third-party imports anywhere; loguru appears only as emitted text inside generated code.
- Keep the AST approach (parse, transform, unparse) with pipeline order six imports, six expressions, logging, os.path, executors; keep merge dedup via AST dump and the final re-parse safety check.
"""

from __future__ import annotations
import argparse
import ast
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import Optional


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


WORKERS = 6
LOGURU_LOGFORMAT = "{time:YYYY-MM-DD HH:mm:ss.SSS} {level} {file.name}:{line} {message}"

MERGED_FILE_HEADER_RE = re.compile(r"^#\s*File:\s*(.+?)\s*$", re.MULTILINE)


def collect_python_files(root: Path) -> list[Path]:
    if root.is_file():
        if root.suffix != ".py":
            raise SystemExit(f"{root} is not a .py file")
        return [root]
    files = [
        p
        for p in rglob(root, "*.py")
        if "__pycache__" not in p.parts and not any(part.startswith(".") for part in p.parts)
    ]
    if not files:
        raise SystemExit(f"No .py files found under {root}")
    return sorted(files)


def parse_file(path: Path) -> ast.Module:
    src = path.read_text(encoding="utf-8")
    try:
        return ast.parse(src, filename=str(path))
    except SyntaxError as exc:
        raise SystemExit(f"Syntax error in {path}: {exc}")


def parse_merged_file(path: Path) -> list[tuple[str, ast.Module]]:
    text = path.read_text(encoding="utf-8")
    matches = list(MERGED_FILE_HEADER_RE.finditer(text))
    if not matches:
        raise SystemExit(
            f"No '# File: <path>' headers found in {path}; "
            "expected a merged file such as:\n"
            "  # File: __init__.py\n"
            "  ...\n"
            "  # File: sub/mod.py\n"
            "  ...\n"
            "Use directory mode instead if you have loose .py files."
        )
    modules: list[tuple[str, ast.Module]] = []
    for i, m in enumerate(matches):
        header_path = m.group(1)
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[start:end]
        if body.startswith("\r\n"):
            body = body[2:]
        elif body.startswith("\n"):
            body = body[1:]
        try:
            tree = ast.parse(body, filename=header_path)
        except SyntaxError as exc:
            raise SystemExit(f"Syntax error in {path} section '{header_path}': {exc}")
        modules.append((header_path, tree))
    return modules


def is_relative_import(node: ast.AST) -> bool:
    return isinstance(node, ast.ImportFrom) and bool(node.level)


def is_future_import(node: ast.AST) -> bool:
    return isinstance(node, ast.ImportFrom) and node.module == "__future__"


def is_six_import(node: ast.AST) -> bool:
    if isinstance(node, ast.Import):
        return any(a.name == "six" or a.name.startswith("six.") for a in node.names)
    if isinstance(node, ast.ImportFrom):
        m = node.module or ""
        return m == "six" or m.startswith("six.")
    return False


def is_logging_import(node: ast.AST) -> bool:
    if isinstance(node, ast.Import):
        return any(a.name == "logging" for a in node.names)
    if isinstance(node, ast.ImportFrom):
        m = node.module or ""
        return m == "logging" or m.startswith("logging.")
    return False


def _is_named_assign(node: ast.AST, name: str) -> bool:
    return (
        isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name)
        and node.targets[0].id == name
    )


def _make_assign(name: str, value: ast.expr) -> ast.Assign:
    return ast.Assign(targets=[ast.Name(id=name, ctx=ast.Store())], value=value)


def _module_has_import_from_src(module: ast.Module, src_fragment: str) -> bool:
    target = src_fragment.strip()
    for node in module.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            try:
                if ast.unparse(node).strip() == target:
                    return True
            except Exception:
                continue
    return False


def merge_modules(modules: list[tuple[str, ast.Module]]) -> list[ast.stmt]:
    merged: list[ast.stmt] = []
    seen_imports: set[str] = set()
    for _name, tree in modules:
        for node in tree.body:
            if (
                isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)
            ):
                continue
            if is_future_import(node):
                continue
            if is_six_import(node) or is_logging_import(node):
                continue
            if is_relative_import(node):
                continue
            if _is_named_assign(node, "__all__"):
                continue
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                key = ast.dump(node)
                if key in seen_imports:
                    continue
                seen_imports.add(key)
            merged.append(node)
    return merged


SIX_ATTR_MAP: dict[str, str] = {
    "text_type": "str",
    "binary_type": "bytes",
    "class_types": "type",
    "integer_types": "int",
    "string_types": "str",
}

SIX_MOVES_MAP: dict[str, str] = {
    "six.moves.urllib.request": "urllib.request",
    "six.moves.urllib.error": "urllib.error",
    "six.moves.urllib.parse": "urllib.parse",
    "six.moves.urllib.response": "urllib.response",
    "six.moves.urllib": "urllib",
    "six.moves.http_client": "http.client",
    "six.moves.cPickle": "pickle",
    "six.moves.copyreg": "copyreg",
    "six.moves.queue": "queue",
    "six.moves.range": "builtins",
    "six.moves.map": "builtins",
    "six.moves.zip": "builtins",
    "six.moves.input": "builtins",
    "six.moves": "builtins",
}


class SixImportRewriter(ast.NodeTransformer):
    def visit_ImportFrom(self, node: ast.ImportFrom) -> Optional[ast.AST]:
        self.generic_visit(node)
        m = node.module or ""
        if m in SIX_MOVES_MAP:
            mapped = SIX_MOVES_MAP[m]
            if mapped == "builtins":
                return None
            node.module = mapped
            return node
        if m == "six":
            return None
        return node

    def visit_Import(self, node: ast.Import) -> Optional[ast.AST]:
        self.generic_visit(node)
        kept = [a for a in node.names if a.name != "six"]
        if not kept:
            return None
        node.names = kept
        return node


class SixTransformer(ast.NodeTransformer):
    def visit_Attribute(self, node: ast.Attribute) -> ast.AST:
        self.generic_visit(node)
        if isinstance(node.value, ast.Name) and node.value.id == "six":
            if node.attr == "PY2":
                return ast.Constant(value=False)
            if node.attr == "PY3":
                return ast.Constant(value=True)
            if node.attr in SIX_ATTR_MAP:
                return ast.Name(id=SIX_ATTR_MAP[node.attr], ctx=node.ctx)
        return node

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)
        func = node.func
        if not (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "six"):
            return node
        method = func.attr
        if method in ("iteritems", "iterkeys", "itervalues") and len(node.args) == 1:
            mapped = {"iteritems": "items", "iterkeys": "keys", "itervalues": "values"}[method]
            return ast.Call(func=ast.Attribute(value=node.args[0], attr=mapped, ctx=ast.Load()), args=[], keywords=[])
        if method == "u" and len(node.args) == 1:
            return node.args[0]
        if method == "string_types" and not node.args:
            return ast.Name(id="str", ctx=ast.Load())
        return node


OSPATH_PROPERTY_MAP: dict[str, str] = {
    "exists": "exists",
    "isdir": "is_dir",
    "isfile": "is_file",
    "islink": "is_symlink",
    "dirname": "parent",
    "basename": "name",
}

OSPATH_METHOD_MAP: dict[str, str] = {
    "abspath": "resolve",
    "realpath": "resolve",
    "expanduser": "expanduser",
    "remove": "unlink",
    "unlink": "unlink",
    "stat": "stat",
    "mkdir": "mkdir",
}

OSPATH_MAKEDIRS = "makedirs"
OSPATH_GETSIZE = "getsize"


def _wrap_path(arg: ast.expr) -> ast.Call:
    return ast.Call(func=ast.Name(id="Path", ctx=ast.Load()), args=[arg], keywords=[])


class OsPathTransformer(ast.NodeTransformer):
    def __init__(self, bare_path: bool = False) -> None:
        super().__init__()
        self.bare_path = bare_path

    def _is_ospath(self, node: ast.expr) -> bool:
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id == "os" and node.attr == "path":
                return True
            if self.bare_path and node.value.id == "path":
                return True
        return False

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)
        func = node.func
        if not isinstance(func, ast.Attribute) or not self._is_ospath(func.value):
            return node
        method = func.attr
        args = node.args

        if method == "join" and len(args) >= 1:
            base = _wrap_path(args[0])
            if len(args) == 1:
                return base
            return ast.Call(
                func=ast.Attribute(value=base, attr="joinpath", ctx=ast.Load()), args=list(args[1:]), keywords=[]
            )

        if method in OSPATH_PROPERTY_MAP and len(args) == 1:
            return ast.Attribute(value=_wrap_path(args[0]), attr=OSPATH_PROPERTY_MAP[method], ctx=ast.Load())

        if method in OSPATH_METHOD_MAP and len(args) == 1:
            return ast.Call(
                func=ast.Attribute(value=_wrap_path(args[0]), attr=OSPATH_METHOD_MAP[method], ctx=ast.Load()),
                args=[],
                keywords=[],
            )

        if method == OSPATH_MAKEDIRS and len(args) == 1:
            return ast.Call(
                func=ast.Attribute(value=_wrap_path(args[0]), attr="mkdir", ctx=ast.Load()),
                args=[],
                keywords=[ast.keyword(arg="parents", value=ast.Constant(value=True))],
            )

        if method == OSPATH_GETSIZE and len(args) == 1:
            stat_call = ast.Call(
                func=ast.Attribute(value=_wrap_path(args[0]), attr="stat", ctx=ast.Load()), args=[], keywords=[]
            )
            return ast.Attribute(value=stat_call, attr="st_size", ctx=ast.Load())

        return node

    def visit_Subscript(self, node: ast.Subscript) -> ast.AST:
        self.generic_visit(node)
        slice_ = node.slice
        if not (isinstance(slice_, ast.Constant) and slice_.value == 1):
            return node
        call = node.value
        if not (isinstance(call, ast.Call) and len(call.args) == 1):
            return node
        if not (
            isinstance(call.func, ast.Attribute) and call.func.attr == "splitext" and self._is_ospath(call.func.value)
        ):
            return node
        return ast.Attribute(value=_wrap_path(call.args[0]), attr="suffix", ctx=ast.Load())


_EXECUTOR_NAMES = {"ProcessPoolExecutor", "ThreadPoolExecutor"}


class _ExecutorMethodRenamer(ast.NodeTransformer):
    def __init__(self, var: str) -> None:
        super().__init__()
        self.var = var

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)
        f = node.func
        if (
            isinstance(f, ast.Attribute)
            and isinstance(f.value, ast.Name)
            and f.value.id == self.var
            and f.attr == "map"
        ):
            f.attr = "imap_unordered"
            f.value = ast.Name(id="_pool", ctx=ast.Load())
        return node


def _is_executor_ref(node: ast.expr) -> bool:
    if isinstance(node, ast.Name):
        return node.id in _EXECUTOR_NAMES
    if isinstance(node, ast.Attribute):
        return node.attr in _EXECUTOR_NAMES
    return False


class ExecutorTransformer(ast.NodeTransformer):
    def visit_With(self, node: ast.With) -> ast.AST:
        self.generic_visit(node)
        if len(node.items) != 1:
            return node
        item = node.items[0]
        ctx = item.context_expr
        if not (isinstance(ctx, ast.Call) and _is_executor_ref(ctx.func)):
            return node
        var = item.optional_vars
        if not isinstance(var, ast.Name):
            return node

        pool_assign = ast.Assign(
            targets=[ast.Name(id="_pool", ctx=ast.Store())],
            value=ast.Call(
                func=ast.Attribute(value=ast.Name(id="mp", ctx=ast.Load()), attr="Pool", ctx=ast.Load()),
                args=[ast.Name(id="WORKERS", ctx=ast.Load())],
                keywords=[],
            ),
        )

        renamer = _ExecutorMethodRenamer(var.id)
        new_body = [renamer.visit(stmt) for stmt in node.body]

        cleanup = [
            ast.Expr(
                ast.Call(
                    func=ast.Attribute(value=ast.Name(id="_pool", ctx=ast.Load()), attr="close", ctx=ast.Load()),
                    args=[],
                    keywords=[],
                )
            ),
            ast.Expr(
                ast.Call(
                    func=ast.Attribute(value=ast.Name(id="_pool", ctx=ast.Load()), attr="join", ctx=ast.Load()),
                    args=[],
                    keywords=[],
                )
            ),
        ]

        try_node = ast.Try(body=new_body, handlers=[], orelse=[], finalbody=cleanup)
        return [pool_assign, try_node]


class LoggingTransformer(ast.NodeTransformer):
    def visit_Assign(self, node: ast.Assign) -> Optional[ast.AST]:
        self.generic_visit(node)
        v = node.value
        if (
            isinstance(v, ast.Call)
            and isinstance(v.func, ast.Attribute)
            and isinstance(v.func.value, ast.Name)
            and v.func.value.id == "logging"
            and v.func.attr == "getLogger"
        ):
            return None
        return node

    def visit_Attribute(self, node: ast.Attribute) -> ast.AST:
        self.generic_visit(node)
        if isinstance(node.value, ast.Name) and node.value.id == "logging":
            if node.attr.isupper():
                return ast.Constant(value=node.attr)
        return node

    def visit_Expr(self, node: ast.Expr) -> ast.AST:
        self.generic_visit(node)
        call = node.value
        if not isinstance(call, ast.Call):
            return node
        f = call.func

        if (
            isinstance(f, ast.Attribute)
            and isinstance(f.value, ast.Name)
            and f.value.id == "logging"
            and f.attr == "basicConfig"
        ):
            fmt = ast.Constant(value=LOGURU_LOGFORMAT)
            for kw in call.keywords:
                if kw.arg == "format":
                    fmt = kw.value
                    break
            return [
                ast.Expr(
                    ast.Call(
                        func=ast.Attribute(value=ast.Name(id="logger", ctx=ast.Load()), attr="remove", ctx=ast.Load()),
                        args=[],
                        keywords=[],
                    )
                ),
                ast.Expr(
                    ast.Call(
                        func=ast.Attribute(value=ast.Name(id="logger", ctx=ast.Load()), attr="add", ctx=ast.Load()),
                        args=[ast.Attribute(value=ast.Name(id="sys", ctx=ast.Load()), attr="stderr", ctx=ast.Load())],
                        keywords=[ast.keyword(arg="format", value=fmt)],
                    )
                ),
            ]

        if (
            isinstance(f, ast.Attribute)
            and isinstance(f.value, ast.Name)
            and f.value.id == "logger"
            and f.attr == "setLevel"
            and call.args
        ):
            return ast.Expr(
                ast.Call(
                    func=ast.Attribute(value=ast.Name(id="logger", ctx=ast.Load()), attr="add", ctx=ast.Load()),
                    args=[ast.Attribute(value=ast.Name(id="sys", ctx=ast.Load()), attr="stderr", ctx=ast.Load())],
                    keywords=[ast.keyword(arg="level", value=call.args[0])],
                )
            )

        return node


_DEF_NODES = (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def strip_docstrings(tree: ast.AST) -> None:
    for node in ast.walk(tree):
        if isinstance(node, _DEF_NODES):
            body = getattr(node, "body", None)
            if not body:
                continue
            first = body[0]
            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            ):
                node.body = body[1:] or [ast.Pass()]


_STANDARD_HEADER = [
    "import sys",
    "import multiprocessing as mp",
    "from pathlib import Path",
    "from loguru import logger",
]


def inject_standard_imports(module: ast.Module) -> ast.Module:
    prefix: list[ast.stmt] = []
    for line in _STANDARD_HEADER:
        if not _module_has_import_from_src(module, line):
            prefix.extend(ast.parse(line).body)
    module.body = prefix + module.body
    return module


def _module_imports_path_bare(module: ast.Module) -> bool:
    for node in module.body:
        if isinstance(node, ast.ImportFrom) and node.module == "os":
            for a in node.names:
                if a.name == "path":
                    return True
    return False


def refactor(modules: list[tuple[str, ast.Module]], output: Path, source_label: str) -> None:
    merged = merge_modules(modules)
    module = ast.Module(body=merged, type_ignores=[])

    bare_path = _module_imports_path_bare(module)

    for T in (SixImportRewriter, SixTransformer, LoggingTransformer):
        module = T().visit(module)
    module = OsPathTransformer(bare_path=bare_path).visit(module)
    module = ExecutorTransformer().visit(module)

    module.body = [n for n in module.body if not _is_named_assign(n, "WORKERS")]
    module.body.insert(0, _make_assign("WORKERS", ast.Constant(value=WORKERS)))

    module = inject_standard_imports(module)

    strip_docstrings(module)
    ast.fix_missing_locations(module)

    src = ast.unparse(module)
    src = re.sub(r"\n{3,}", "\n\n\n", src)

    try:
        ast.parse(src)
    except SyntaxError as exc:
        check_path = output.with_suffix(".check.py")
        check_path.write_text(src + "\n", encoding="utf-8")
        raise SystemExit(
            f"Generated code failed to parse: {exc}\nPartial output written to {check_path} for manual fixing."
        )

    output.write_text(src + "\n", encoding="utf-8")
    print(
        f"Refactored {len(modules)} module(s) from {source_label} into {output} "
        f"({len(src)} bytes).\n"
        "Note: PEP 484 annotations were preserved but not inferred; "
        "add missing ones by hand."
    )


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Consolidate a multi-file Python package into one module.")
    parser.add_argument(
        "input", nargs="?", type=Path, default=None, help="package directory or .py file (default: current directory)"
    )
    parser.add_argument(
        "-f",
        "--merged-file",
        type=Path,
        default=None,
        help="read source from a single merged file containing '# File: <path>' section headers",
    )
    parser.add_argument(
        "-o", "--output", type=Path, default=None, help="output file (default: <source_name>_single.py in cwd)"
    )
    args = parser.parse_args(argv)

    if args.merged_file is not None and args.input is not None:
        raise SystemExit("Provide either a positional INPUT or -f/--merged-file, not both")

    if args.merged_file is not None:
        merged_path: Path = args.merged_file
        if not merged_path.exists():
            raise SystemExit(f"{merged_path} does not exist")
        if not merged_path.is_file():
            raise SystemExit(f"{merged_path} is not a file")
        modules = parse_merged_file(merged_path)
        source_label = str(merged_path)
        source_default = merged_path.stem
    else:
        input_path: Path = args.input if args.input is not None else Path(".")
        if not input_path.exists():
            raise SystemExit(f"{input_path} does not exist")
        files = collect_python_files(input_path)
        modules = [(str(p), parse_file(p)) for p in files]
        source_label = str(input_path)
        source_default = input_path.stem if input_path.is_file() else input_path.name

    output: Optional[Path] = args.output
    if output is None:
        output = Path.cwd() / f"{source_default}_single.py"

    if args.merged_file is not None and output.resolve() == args.merged_file.resolve():
        raise SystemExit("Refusing to overwrite the input merged file")
    if args.input is not None and output.resolve() == args.input.resolve():
        raise SystemExit("Refusing to overwrite the input path")

    refactor(modules, output, source_label)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
