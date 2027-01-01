#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement grmc, a Termux CLI that strips comments, docstrings, and/or type annotations from Python source files using a selectable LibCST, tree-sitter, or ast backend, validating every transformed file before atomically rewriting it with a multiprocessing pool.

## Goal

Given files and/or directories (default: the current directory), discover Python source files, remove from each of them what the flags request, and rewrite them in place. On Termux/Android it must run against device-side helper services; the tool is used like `grmc -c -t src/`. Nothing is removed unless a flag says so, except inline (trailing) comments, which are always removed unless they are protected comments (see Behavior). Every rewritten file must still parse as valid Python. The command never crashes on a single bad file; per-file problems become logged FAILURE entries, and the process exits 0 regardless.

## Interface

Module-level API (signatures are the contract):
- transform_ast(source: str, options: StripOptions) -> str: pure-stdlib transform (docstrings, annotations; never comments).
- transform_libcst(source: str, options: StripOptions) -> str: LibCST transform; raise RuntimeError("libcst library is not installed.") when unavailable.
- transform_tree_sitter(source: str, options: StripOptions) -> str: tree-sitter transform; raise RuntimeError("tree-sitter or tree-sitter-python library is not installed.") when unavailable.
- validate_transformed_code(code: str) -> bool: True iff ast.parse succeeds.
- read_file_safely(path: Path) -> str | None: try encodings utf-8, utf-8-sig, latin-1 in order; return None on UnicodeDecodeError or PermissionError.
- is_python_file(path: Path) -> bool: see Behavior.
- discover_files(targets: list[Path]) -> list[Path]: recursive discovery; returns a sorted set of paths.
- process_file_worker(args_tuple: tuple[str, dict[str, Any]]) -> tuple[str, str, str]: worker returning (path, status, message) with status in SUCCESS, SKIPPED, ERROR; must be picklable (top-level, StripOptions serializable via to_dict/from_dict).
- run_pipeline(paths: list[Path], options: StripOptions) -> None: orchestration plus all logging.
- build_arg_parser() -> argparse.ArgumentParser; main() -> None (parse args, build options, run_pipeline).

StripOptions: frozen, slotted dataclass with fields backend: str = "libcst", remove_comments: bool = False, inline_comments_only: bool = True, remove_docstrings: bool = False, preserve_module_docstring: bool = True, remove_types: bool = False, remove_all: bool = False; classmethods from_args(argparse.Namespace) and from_dict(dict), instance method to_dict() -> dict (dataclasses.asdict). ASTStripper(ast.NodeTransformer) implements the ast backend (constructor takes StripOptions). LibCSTStripper(cst.CSTTransformer) implements the LibCST backend. Module-level availability flags HAS_LIBCST and HAS_TREESITTER are set at import time by guarded imports (libcst; tree_sitter Parser/Language plus tspack, falling back to tree_sitter_python as the grammar provider).

CLI contract (script name grmc / grmc.py):
- paths, nargs="*", type Path — files or directories, default current directory.
- -c/--comments (store_true) — remove comments, keeping shebang, `# type:`, and `# fmt:` comments.
- -d/--docstring (store_true) — remove docstrings, keeping the module-level docstring.
- -a/--all (store_true) — remove all comments and docstrings including shebang, module docstring, `# type:`, `# fmt:`.
- -t/--type (store_true) — remove type annotations.
- -b/--backend, choices libcst | tree-sitter | ast, default libcst.

-a implies -c and -d. Exit status is 0 even when some files fail (failures are reported only through logging).

## Behavior & Invariants

Option derivation (StripOptions.from_args): remove_all comes from -a; remove_comments is -c or -a; remove_docstrings is -d or -a; preserve_module_docstring is True unless -a is given (i.e. -d alone still preserves the module docstring); inline_comments_only is True when neither -c nor -a was given; remove_types is -t.

Discovery: with no targets, use the current directory. For each target: a file is accepted only if is_python_file passes; a directory is walked with os.walk, pruning directory names that start with a dot and every name in dh.SKIP_DIRS. is_python_file rejects dot-files and suffixes .pyc, .pyo, .so, .dll, .exe; accepts suffixes .py, .pyw, .pyi; for extensionless files it accepts either a first-line shebang containing "python" or a first 4096-byte sample (decoded, errors ignored) that ast.parse accepts; everything else is rejected.

Backend selection: the requested backend is used when its dependency is importable; otherwise the worker silently falls back to the ast backend (run_pipeline additionally logs a warning that libcst / tree-sitter was requested but not installed and that it is falling back to ast). An unknown backend value also means ast.

ast backend (transform_ast): capture a leading shebang line unless remove_all; ast.parse the source; ASTStripper then: on Module, drop the first statement when it is a string-constant expression, unless it is preserved (preserve_module_docstring and not remove_all); inside function/class bodies drop leading docstrings when remove_docstrings or remove_all; when remove_types or remove_all, strip every function return annotation and every positional/keyword-only/vararg/kwarg argument annotation, and convert AnnAssign statements to plain Assign when a value exists, dropping them entirely when there is no value; a body emptied by this gets a single Pass statement. Fix missing locations, ast.unparse, and re-attach the captured shebang line. Formatting is normalized by unparse; comments are not touched by this backend.

LibCST backend: preserve whitespace/formatting. Trailing (inline) comments on code lines are always removed, except comments starting with `# type:`, `# fmt:`, or `# type :` (special) which are kept unless remove_all, and except remove_all which strips everything. Standalone comment lines are removed only when remove_comments; shebang comment lines and special comments are always kept unless remove_all. Parameter annotations are removed when remove_types or remove_all. Module and class/function bodies get the same docstring rules as the ast backend (module docstring preserved unless remove_all; other docstrings removed when remove_docstrings or remove_all; AnnAssign converted to Assign or dropped; emptied non-module bodies get `pass`).

tree-sitter backend: parse UTF-8 bytes with the Python grammar (grammar from tspack.get_language("python"), falling back to Language(tree_sitter_python.language())). Collect byte-range edits in one recursive walk: comment nodes — removed when remove_all; kept when a shebang or special comment; removed when remove_comments; otherwise removed only when code precedes them on the same line (inline). String-only expression statements are docstrings: the module docstring (first child of module) is removed only when remove_all or (remove_docstrings and not preserve_module_docstring); other docstrings are removed when remove_docstrings or remove_all, replacing with `pass` when they are the only statement of an enclosing block. When remove_types or remove_all: typed_parameter nodes are replaced by their name field text; a function_definition return type is removed together with its preceding `->` token. Edits are applied to a bytearray from the end backwards, and an edit is skipped if it would overlap an already-applied later edit. Result decoded with errors="replace".

Worker (process_file_worker): read the file with read_file_safely (None yields ERROR "Failed to read file or incompatible encoding"); run the backend transform, catching any exception as ERROR "Transformation error: {exc}"; validate with validate_transformed_code (failure yields ERROR "Validation failed: transformed source is invalid Python syntax"); unchanged output yields SKIPPED "No changes required"; otherwise dh.atomic_write(path, transformed) (atomic temp-then-replace write; failure yields ERROR "Failed to write transformed file: {exc}"), and success yields SUCCESS "Successfully stripped".

Concurrency: multiprocessing.Pool with dh.MAX_WORKERS processes; every discovered file is submitted with pool.apply_async before close/join; results are collected afterwards. Logging uses loguru configured at import time: default handler removed, stderr sink, INFO level, format "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level:<=8}</level> | <cyan>{message}</cyan>". run_pipeline logs an info line announcing the discovered file count and chosen backend, logs "SUCCESS: {path}" per success, "FAILURE: {path} - {message}" per error, and finishes with "Summary: {n} processed, {n} skipped, {n} failed." When no files are discovered it logs a warning and returns without error.

Edge cases: empty files and files needing no changes are SKIPPED; unreadable or oddly-encoded files are ERRORs; a directory containing only skipped dot/cache dirs yields the no-files warning; flags given with no effect for the ast backend (comments) still behave consistently.

## Constraints

Required stdlib: argparse, ast, dataclasses, multiprocessing (imported inside run_pipeline), os, pathlib, sys, typing (TYPE_CHECKING, Any). Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations` at top.

External dependencies as used:
- dh (device-side helper lib, not in this repo): SKIP_DIRS (collection of directory names to prune during walks), MAX_WORKERS (int worker count for the pool), atomic_write(path, text) performing an atomic write of text content to path via temp file and replace.
- loguru: logger.remove(), logger.add(stderr sink) as specified above; logger.info/warning/error for all reporting (no plain print).
- libcst: cst.parse_module, cst.CSTTransformer, node.with_changes, cst.SimpleStatementLine, cst.Expr, cst.SimpleString/ConcatenatedString/FormattedString, cst.AnnAssign, cst.Assign, cst.AssignTarget, cst.Pass, cst.IndentedBlock, transformed .code.
- tree_sitter: Parser(lang), Language(pointer); tspack.get_language("python") with tree_sitter_python.language() fallback; node fields start_byte, end_byte, children, child_by_field_name, text, type.
- libcst and tree_sitter are optional at runtime: guarded imports set HAS_LIBCST / HAS_TREESITTER, and the ast backend is the universal fallback.

Design decisions to keep: three pluggable backends behind one StripOptions value object that round-trips through a dict for pickling; edit-list + reverse-order application for tree-sitter; worker returns plain tuples rather than objects; per-file isolation (no exception escapes the pool). Script entry: `if __name__ == "__main__": raise SystemExit(main())`.

## Known Issues

The shipped from_args computed preserve_module_docstring as False whenever -d was given, so -d deleted the module docstring, contradicting the documented flag help ("Remove all docstrings except the module-level docstring"). The correct behavior, specified above, is that -d preserves the module docstring and only -a removes it; implement from_args accordingly. The ast backend cannot remove comments (they do not exist in the AST), so comment flags are no-ops there; keep this limitation. run_pipeline's info message hardcodes a worker count in its text; compute the message from the actual worker count (dh.MAX_WORKERS) instead.
"""

from __future__ import annotations
import argparse
import ast
from dataclasses import dataclass
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Any

from dh import MAX_WORKERS, SKIP_DIRS, atomic_write
from loguru import logger


try:
    import libcst as cst

    HAS_LIBCST = True
except ImportError:
    cst: Any = None
    HAS_LIBCST = False
try:
    from tree_sitter import Language, Parser

    try:
        import tspack
    except ImportError:
        import tree_sitter_python as tspython
    HAS_TREESITTER = True
except ImportError:
    Parser: Any = None
    Language: Any = None
    tspython: Any = None
    tspack: Any = None
    HAS_TREESITTER = False
logger.remove()
logger.add(
    sys.stderr,
    format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level:<=8}</level> | <cyan>{message}</cyan>",
    level="INFO",
)


@dataclass(slots=True, frozen=True)
class StripOptions:
    backend: str = "libcst"
    remove_comments: bool = False
    inline_comments_only: bool = True
    remove_docstrings: bool = False
    preserve_module_docstring: bool = True
    remove_types: bool = False
    remove_all: bool = False

    @classmethod
    def from_args(cls, args: argparse.Namespace) -> StripOptions:
        remove_all = getattr(args, "all", False)
        remove_comments = getattr(args, "comments", False) or remove_all
        remove_docstrings = getattr(args, "docstring", False) or remove_all
        preserve_module_docstring = not (getattr(args, "docstring", False) or remove_all)
        inline_comments_only = not remove_comments and not remove_all

        return cls(
            backend=getattr(args, "backend", "libcst"),
            remove_comments=remove_comments,
            inline_comments_only=inline_comments_only,
            remove_docstrings=remove_docstrings,
            preserve_module_docstring=preserve_module_docstring,
            remove_types=getattr(args, "type", False),
            remove_all=remove_all,
        )

    def to_dict(self) -> dict[str, Any]:

        import dataclasses

        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> StripOptions:
        return cls(**data)


class ASTStripper(ast.NodeTransformer):
    def __init__(self, options: StripOptions) -> None:
        super().__init__()
        self.options = options

    @staticmethod
    def _is_docstring_node(node: ast.AST) -> bool:
        return isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)

    def visit_Module(self, node: ast.Module) -> ast.Module:
        new_body: list[ast.stmt] = []
        for idx, stmt in enumerate(node.body):
            if idx == 0 and self._is_docstring_node(stmt):
                if self.options.preserve_module_docstring and not self.options.remove_all:
                    new_body.append(self.visit(stmt))
                else:
                    continue
            elif self._is_docstring_node(stmt) and (self.options.remove_docstrings or self.options.remove_all):
                continue
            else:
                visited = self.visit(stmt)
                if visited is not None:
                    new_body.append(visited)

        node.body = new_body
        return node

    def _clean_body(self, body: list[ast.stmt]) -> list[ast.stmt]:
        new_body: list[ast.stmt] = []
        for idx, stmt in enumerate(body):
            if (
                idx == 0
                and (self.options.remove_docstrings or self.options.remove_all)
                and self._is_docstring_node(stmt)
            ):
                continue

            if (self.options.remove_types or self.options.remove_all) and isinstance(stmt, ast.AnnAssign):
                if stmt.value is not None:
                    visited_target = self.visit(stmt.target)
                    visited_value = self.visit(stmt.value)
                    new_body.append(ast.Assign(targets=[visited_target], value=visited_value))
                else:
                    continue
            else:
                visited = self.visit(stmt)
                if visited is not None:
                    new_body.append(visited)

        if not new_body:
            new_body = [ast.Pass()]
        return new_body

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        if self.options.remove_types or self.options.remove_all:
            node.returns = None
            for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
                arg.annotation = None
            if node.args.vararg:
                node.args.vararg.annotation = None
            if node.args.kwarg:
                node.args.kwarg.annotation = None

        node.body = self._clean_body(node.body)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        if self.options.remove_types or self.options.remove_all:
            node.returns = None
            for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
                arg.annotation = None
            if node.args.vararg:
                node.args.vararg.annotation = None
            if node.args.kwarg:
                node.args.kwarg.annotation = None

        node.body = self._clean_body(node.body)
        return node

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.AST:
        node.body = self._clean_body(node.body)
        return node


def transform_ast(source: str, options: StripOptions) -> str:
    lines = source.splitlines()
    shebang: str | None = None
    if lines and lines[0].startswith("#!") and not options.remove_all:
        shebang = lines[0]

    tree = ast.parse(source)
    stripper = ASTStripper(options)
    transformed_tree = stripper.visit(tree)
    ast.fix_missing_locations(transformed_tree)

    result = ast.unparse(transformed_tree)
    if shebang:
        result = shebang + "\n" + result
    return result


if HAS_LIBCST:

    class LibCSTStripper(cst.CSTTransformer):
        def __init__(self, options: StripOptions) -> None:
            super().__init__()
            self.options = options

        @staticmethod
        def _is_special_comment(comment_text: str) -> bool:
            clean = comment_text.strip()
            return clean.startswith(("# type:", "# fmt:", "# type :"))

        @staticmethod
        def _is_docstring_stmt(node: cst.CSTNode) -> bool:
            if isinstance(node, cst.SimpleStatementLine) and len(node.body) == 1:
                expr = node.body[0]
                if isinstance(expr, cst.Expr):
                    val = expr.value
                    return isinstance(val, (cst.SimpleString, cst.ConcatenatedString, cst.FormattedString))
            return False

        def leave_TrailingWhitespace(
            self, original_node: cst.TrailingWhitespace, updated_node: cst.TrailingWhitespace
        ) -> cst.TrailingWhitespace:
            if updated_node.comment is not None:
                c_text = updated_node.comment.value
                if self.options.remove_all:
                    return updated_node.with_changes(comment=None)
                if self._is_special_comment(c_text):
                    return updated_node
                return updated_node.with_changes(comment=None)
            return updated_node

        def leave_EmptyLine(self, original_node: cst.EmptyLine, updated_node: cst.EmptyLine) -> cst.EmptyLine:
            if updated_node.comment is not None:
                c_text = updated_node.comment.value
                if self.options.remove_all:
                    return updated_node.with_changes(comment=None)
                if c_text.startswith("#!"):
                    return updated_node
                if self._is_special_comment(c_text):
                    return updated_node
                if self.options.remove_comments:
                    return updated_node.with_changes(comment=None)
            return updated_node

        def leave_Param(self, original_node: cst.Param, updated_node: cst.Param) -> cst.Param:
            if self.options.remove_types or self.options.remove_all:
                return updated_node.with_changes(annotation=None)
            return updated_node

        def _clean_statements(self, stmts: list[cst.CSTNode], is_module: bool = False) -> list[cst.CSTNode]:
            new_stmts: list[cst.CSTNode] = []
            for idx, stmt in enumerate(stmts):
                if idx == 0 and is_module:
                    if self._is_docstring_stmt(stmt):
                        if self.options.preserve_module_docstring and not self.options.remove_all:
                            new_stmts.append(stmt)
                            continue
                        else:
                            continue

                elif (
                    idx == 0
                    and not is_module
                    and self._is_docstring_stmt(stmt)
                    and (self.options.remove_docstrings or self.options.remove_all)
                ):
                    continue

                if (
                    idx > 0
                    and self._is_docstring_stmt(stmt)
                    and (self.options.remove_docstrings or self.options.remove_all)
                ):
                    continue

                if (
                    (self.options.remove_types or self.options.remove_all)
                    and isinstance(stmt, cst.SimpleStatementLine)
                    and len(stmt.body) == 1
                ):
                    small = stmt.body[0]
                    if isinstance(small, cst.AnnAssign):
                        if small.value is not None:
                            assign = cst.Assign(targets=[cst.AssignTarget(target=small.target)], value=small.value)
                            new_stmts.append(stmt.with_changes(body=[assign]))
                            continue
                        else:
                            continue

                new_stmts.append(stmt)

            if not new_stmts and not is_module:
                new_stmts = [cst.SimpleStatementLine(body=[cst.Pass()])]

            return new_stmts

        def leave_Module(self, original_node: cst.Module, updated_node: cst.Module) -> cst.Module:
            new_body = self._clean_statements(list(updated_node.body), is_module=True)
            return updated_node.with_changes(body=new_body)

        def leave_FunctionDef(self, original_node: cst.FunctionDef, updated_node: cst.FunctionDef) -> cst.FunctionDef:
            changes: dict[str, Any] = {}
            if self.options.remove_types or self.options.remove_all:
                changes["returns"] = None

            if isinstance(updated_node.body, cst.IndentedBlock):
                new_body = self._clean_statements(list(updated_node.body.body), is_module=False)
                changes["body"] = updated_node.body.with_changes(body=new_body)

            return updated_node.with_changes(**changes)

        def leave_ClassDef(self, original_node: cst.ClassDef, updated_node: cst.ClassDef) -> cst.ClassDef:
            if isinstance(updated_node.body, cst.IndentedBlock):
                new_body = self._clean_statements(list(updated_node.body.body), is_module=False)
                return updated_node.with_changes(body=updated_node.body.with_changes(body=new_body))
            return updated_node


def transform_libcst(source: str, options: StripOptions) -> str:
    if not HAS_LIBCST:
        msg = "libcst library is not installed."
        raise RuntimeError(msg)
    cst_tree = cst.parse_module(source)
    stripper = LibCSTStripper(options)
    transformed_tree = cst_tree.visit(stripper)
    return transformed_tree.code


def transform_tree_sitter(source: str, options: StripOptions) -> str:
    if not HAS_TREESITTER:
        msg = "tree-sitter or tree-sitter-python library is not installed."
        raise RuntimeError(msg)

    try:
        lang = tspack.get_language("python")
    except (ImportError, LookupError, NameError):
        lang = Language(tspython.language())
    parser = Parser(lang)
    source_bytes = source.encode("utf-8")
    tree = parser.parse(source_bytes)

    edits: list[tuple[int, int, bytes]] = []

    def is_special_comment(text: str) -> bool:
        s = text.strip()
        return s.startswith(("# type:", "# fmt:", "# type :"))

    def walk(node: Any, parent: Any = None, is_first: bool = False) -> None:
        if node.type == "comment":
            c_text = node.text.decode("utf-8", errors="replace")
            if options.remove_all:
                edits.append((node.start_byte, node.end_byte, b""))
            elif c_text.startswith("#!"):
                pass
            elif is_special_comment(c_text):
                pass
            elif options.remove_comments:
                edits.append((node.start_byte, node.end_byte, b""))
            else:
                line_start = source_bytes.rfind(b"\n", 0, node.start_byte)
                line_start = 0 if line_start == -1 else line_start + 1
                before_comment = source_bytes[line_start : node.start_byte].strip()
                if before_comment:
                    edits.append((node.start_byte, node.end_byte, b""))

        elif node.type == "expression_statement":
            if len(node.children) == 1 and node.children[0].type in ("string", "concatenated_string"):
                is_module_doc = parent and parent.type == "module" and is_first
                if is_module_doc:
                    if options.remove_all or (options.remove_docstrings and not options.preserve_module_docstring):
                        edits.append((node.start_byte, node.end_byte, b""))
                elif options.remove_docstrings or options.remove_all:
                    if parent and parent.type == "block" and len(parent.children) == 1:
                        edits.append((node.start_byte, node.end_byte, b"pass"))
                    else:
                        edits.append((node.start_byte, node.end_byte, b""))

        elif options.remove_types or options.remove_all:
            if node.type == "typed_parameter":
                name_node = node.child_by_field_name("name")
                if name_node:
                    edits.append((node.start_byte, node.end_byte, name_node.text))
            elif node.type == "type" and parent and parent.type == "function_definition":
                arrow = next((child for child in parent.children if child.type == "->"), None)
                start = arrow.start_byte if arrow else node.start_byte
                edits.append((start, node.end_byte, b""))

        for idx, child in enumerate(node.children):
            walk(child, parent=node, is_first=(idx == 0))

    walk(tree.root_node)

    res = bytearray(source_bytes)
    edits.sort(key=lambda x: x[0], reverse=True)
    last_start = len(res) + 1
    for start, end, repl in edits:
        if end <= last_start:
            res[start:end] = repl
            last_start = start

    return res.decode("utf-8", errors="replace")


def validate_transformed_code(code: str) -> bool:
    try:
        ast.parse(code)
        return True
    except SyntaxError:
        return False


def read_file_safely(path: Path) -> str | None:
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            return path.read_text(encoding=encoding)
        except (UnicodeDecodeError, PermissionError):
            continue
    return None


def is_python_file(path: Path) -> bool:
    if not path.is_file():
        return False

    if path.name.startswith(".") or path.suffix in (".pyc", ".pyo", ".so", ".dll", ".exe"):
        return False

    if path.suffix in (".py", ".pyw", ".pyi"):
        return True

    if path.suffix == "":
        try:
            with path.open("rb") as f:
                header = f.readline(256)
                if header.startswith(b"#!") and b"python" in header.lower():
                    return True
                f.seek(0)
                sample = f.read(4096).decode("utf-8", errors="ignore")
                ast.parse(sample)
                return True
        except Exception:
            return False

    return False


def discover_files(targets: list[Path]) -> list[Path]:

    found: list[Path] = []

    if not targets:
        targets = [Path()]

    for target in targets:
        if target.is_file():
            if is_python_file(target):
                found.append(target)
        elif target.is_dir():
            for root, dirs, files in os.walk(target):
                dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS]
                for file_name in files:
                    file_path = Path(root) / file_name
                    if is_python_file(file_path):
                        found.append(file_path)

    return sorted(set(found))


def process_file_worker(args_tuple: tuple[str, dict[str, Any]]) -> tuple[str, str, str]:

    file_path_str, options_dict = args_tuple
    path = Path(file_path_str)
    options = StripOptions.from_dict(options_dict)

    source = read_file_safely(path)
    if source is None:
        return (file_path_str, "ERROR", "Failed to read file or incompatible encoding")

    backend = options.backend.lower()

    try:
        if backend == "libcst":
            if HAS_LIBCST:
                transformed = transform_libcst(source, options)
            else:
                transformed = transform_ast(source, options)
        elif backend == "tree-sitter":
            if HAS_TREESITTER:
                transformed = transform_tree_sitter(source, options)
            else:
                transformed = transform_ast(source, options)
        else:
            transformed = transform_ast(source, options)
    except Exception as exc:
        return (file_path_str, "ERROR", f"Transformation error: {exc}")

    if not validate_transformed_code(transformed):
        return (file_path_str, "ERROR", "Validation failed: transformed source is invalid Python syntax")

    if transformed == source:
        return (file_path_str, "SKIPPED", "No changes required")

    try:
        atomic_write(path, transformed)
    except Exception as exc:
        return (file_path_str, "ERROR", f"Failed to write transformed file: {exc}")

    return (file_path_str, "SUCCESS", "Successfully stripped")


def run_pipeline(paths: list[Path], options: StripOptions) -> None:

    import multiprocessing

    actual_backend = options.backend
    if options.backend == "libcst" and not HAS_LIBCST:
        logger.warning("LibCST requested but not installed. Falling back to 'ast' backend.")
        actual_backend = "ast"
    elif options.backend == "tree-sitter" and not HAS_TREESITTER:
        logger.warning("Tree-sitter requested but not installed. Falling back to 'ast' backend.")
        actual_backend = "ast"

    files = discover_files(paths)
    if not files:
        logger.warning("No Python files found for processing.")
        return

    logger.info(
        f"Discovered {len(files)} Python file(s). Processing with 8 workers using backend '{actual_backend}'..."
    )

    options_dict = options.to_dict()
    tasks = [(str(p), options_dict) for p in files]

    async_results = []

    with multiprocessing.Pool(processes=MAX_WORKERS) as pool:
        for task in tasks:
            res = pool.apply_async(process_file_worker, (task,))
            async_results.append(res)

        pool.close()
        pool.join()

    success_count = 0
    skipped_count = 0
    error_count = 0

    for async_res in async_results:
        file_path, status, message = async_res.get()
        if status == "SUCCESS":
            success_count += 1
            logger.info(f"SUCCESS: {file_path}")
        elif status == "SKIPPED":
            skipped_count += 1
        else:
            error_count += 1
            logger.error(f"FAILURE: {file_path} - {message}")

    logger.info(f"Summary: {success_count} processed, {skipped_count} skipped, {error_count} failed.")


def build_arg_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        description="Strip comments, docstrings, and type annotations from Python source files."
    )
    parser.add_argument(
        "paths", nargs="*", type=Path, help="Files or directories to process (default: current directory)."
    )
    parser.add_argument(
        "-c", "--comments", action="store_true", help="Remove all comments except shebang, # type:, and # fmt:."
    )
    parser.add_argument(
        "-d", "--docstring", action="store_true", help="Remove all docstrings except the module-level docstring."
    )
    parser.add_argument(
        "-a",
        "--all",
        action="store_true",
        help="Remove all comments and docstrings, including shebang, module docstring, # type:, and # fmt:.",
    )
    parser.add_argument("-t", "--type", action="store_true", help="Remove type annotations.")
    parser.add_argument(
        "-b",
        "--backend",
        choices=["libcst", "tree-sitter", "ast"],
        default="libcst",
        help="Select parsing backend (default: libcst).",
    )
    return parser


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()
    options = StripOptions.from_args(args)
    run_pipeline(args.paths, options)


if __name__ == "__main__":
    raise SystemExit(main())
