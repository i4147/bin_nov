#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement rmcomdocs.py (prog rmcomdocs), a Termux CLI that strips comments and optionally docstrings from Python source trees using three selectable engines (tree-sitter query, tree-sitter cursor walk, line-based fallback) with parallel processing and dry-run support.

## Goal
Remove comments (and optionally docstrings) from Python files while keeping the code parseable, with configurable preservation rules (keep prefixes, module docstring, TODO comments), line-preserving mode, and a performance comparison mode between the tree-sitter and line-based engines.

## Interface
Dependency loading at import: first try tree_sitter (Language, Node, Parser, Query, QueryCursor) with the tspack bridge; if unavailable, retry with tree_sitter_python directly; if both fail print "error: missing dependency (...); install with: pip install tree-sitter tspack (or tree-sitter-python)" to stderr and exit with code 2. Language resolution: tspack.get_language("python") when available, else Language(tree_sitter_python.language()).

Constants: _DOCSTRING_QUERY, a tree-sitter query capturing every comment node plus string-only expression statements that are the first statement of a block or of the module; _BASE_KEEP_PREFIXES = ("#!", "# type:", "# fmt:"); _TODO_KEEP_PREFIXES = ("# TODO", "# noqa"); _RGLIB_SKIP_DIRS plus rglob(root, pattern="*", skip_dirs=None) (shared corpus walker).

Dataclasses: StripConfig(engine: str = "query", docstring_action: str = "pass", preserve_lines: bool = False, eat_trailing_newline: bool = False, remove_blank_lines: bool = False, keep_module_docstring: bool = False, keep_prefixes: tuple[str, ...] = _BASE_KEEP_PREFIXES). Edit(start: int, end: int, replacement: bytes). FileResult(path: Path, success: bool, error: str = "", comments_removed: int = 0, docstrings_removed: int = 0, original_size: int = 0, new_size: int = 0, elapsed: float = 0.0).

Functions: _make_parser() -> Parser; _comment_is_kept(text: str, keep_prefixes: Sequence[str]) -> bool; _eat_trailing_newlines(source: bytes, edits: list[Edit]) -> None; _remove_blank_lines(text: str) -> str; _edits_via_query(source: bytes, cfg: StripConfig) -> tuple[list[Edit], int, int]; _edits_via_cursor(source: bytes, cfg: StripConfig) -> tuple[list[Edit], int, int]; _strip_line_comment(line: str) -> str; _strip_via_ast_line(source: bytes) -> bytes; _apply_edits(source: bytes, edits: Iterable[Edit], cfg: StripConfig) -> bytes; _process_file(path: Path, cfg: StripConfig, write: bool = True) -> FileResult; _discover_python_files(paths: Sequence[str]) -> list[Path]; _parallel_map(files: list[Path], cfg: StripConfig, write: bool, workers: int) -> list[FileResult]; _print_summary(results: list[FileResult], label: str, total_time: float) -> None; _build_keep_prefixes(args: argparse.Namespace) -> tuple[str, ...]; cmd_strip(args) -> int; cmd_compare(args) -> int; build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int.

CLI: prog rmcomdocs, subparsers dest "command" required.
- strip: paths nargs="*" (default current directory); --engine choices (query, cursor, ast) default query; --docstring choices (pass, remove) default pass; --preserve-lines store_true; --eat-trailing-newline store_true; --remove-blank-lines store_true; --keep-module-docstring store_true; --keep-todo store_true; --keep-prefix action append default None metavar PREFIX; --workers int default os.cpu_count() or 4; --dry-run store_true; --quiet store_true; -v/--verbose store_true.
- compare: paths nargs="*"; --workers int default os.cpu_count() or 4.

## Behavior & Invariants
- Engine query: parse the bytes, run _DOCSTRING_QUERY, dedupe captures by byte span. Comments whose stripped text starts with a keep prefix are kept, others removed. Docstrings: module-level docstrings (grandparent of type module) kept when keep_module_docstring; when docstring_action is pass and the docstring is the only named child of its parent block the replacement is b"pass", else removal.
- Engine cursor: manual DFS walk with a TreeCursor (goto_first_child, goto_next_sibling, goto_parent until the root). The module docstring is identified as the first root child when it is a string-only expression_statement; comment and docstring rules as above (parent of type block, pass replacement when the parent has a single named child); the module docstring is processed at the end, kept or removed per keep_module_docstring with the same pass rule using the module named_child_count.
- Engine ast: line-based comment stripping only, no docstrings; each line is cut at the first hash sign outside a quoted span (quote state tracked with a naive backslash-escape test); comment and docstring counts stay zero.
- Edit application: edits sorted by start; preserve_lines mode blanks removed spans in place, preserving newline count and replacing other bytes with spaces so line numbers hold; the default mode splices replacements. eat_trailing_newline extends each edit by one byte when the following byte is a newline (query and cursor engines, before application); remove_blank_lines collapses consecutive blank lines to one after editing (query and cursor engines, on the decoded text).
- _process_file: read bytes (OSError gives a failed FileResult); unknown engine raises ValueError; any per-file exception produces a failed result rather than aborting the batch; byte-identical output is success with error "no changes"; the rewritten source must pass ast.parse (SyntaxError gives a failed result "syntax validation failed: ..."); write_bytes only when write is True; results carry counts, sizes, and elapsed seconds from time.perf_counter.
- Discovery: default scan root "."; explicit files accepted only with a .py suffix; directories walked recursively via rglob for *.py; results deduplicated and sorted.
- Parallelism: workers at most 1 or a single file runs sequentially; otherwise a multiprocessing spawn-context Pool starmaps _process_file over (file, cfg, write) tuples.
- Keep prefixes: base prefixes always; --keep-todo adds the TODO and noqa prefixes; --keep-prefix values appended; duplicates removed preserving order.
- strip output: unless quiet, a header with file count, engine, workers, and dry-run flag, then per-file lines: [FAIL] path: error; [SKIP] path only with -v; [OK] path comments=N docstrings=M. The summary prints total/modified/unchanged/failed counts, total time, original and new byte sizes, and the reduction in bytes with percentage. Exit 1 when any file failed, else 0; "No Python files found." on stderr with exit 0 when nothing was discovered.
- compare: dry-run only, never writes; runs the query and ast engines each with docstring_action pass and preserve_lines True, printing ok counts and timings per engine, then a performance block with both times and the speedup (ast time divided by query time, 0 when query time is 0) and a note that no files were modified; always returns 0.

## Constraints

- Stdlib: argparse, ast, dataclasses, fnmatch.fnmatchcase, os, pathlib, sys, time, typing, multiprocessing.
- Third-party pinned, tree-sitter APIs as used: Parser(language).parse(bytes) returning a Tree; Query(language, source) with QueryCursor(query).captures(root) yielding (node, capture-name) pairs; node start_byte/end_byte/parent/child()/child_count/named_child_count/type; Tree.walk() cursor navigation; tspack.get_language("python") returning a Language with tree_sitter_python.language() as fallback payload.
"""

from __future__ import annotations
import argparse
import ast
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
import time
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


try:
    from tree_sitter import Language, Node, Parser, Query, QueryCursor
    import tspack
except ImportError as _exc:  # pragma: no cover
    try:
        from tree_sitter import Language, Node, Parser, Query, QueryCursor
        import tree_sitter_python as _tspython
    except ImportError as _exc:  # pragma: no cover
        print(
            f"error: missing dependency ({_exc}); install with: pip install tree-sitter tspack (or tree-sitter-python)",
            file=sys.stderr,
        )
        raise SystemExit(2)

try:
    _LANGUAGE = tspack.get_language("python")
except (ImportError, LookupError, NameError):
    _LANGUAGE = Language(_tspython.language())

_DOCSTRING_QUERY = """
(comment) @comment
(block
  . (expression_statement
    (string)) @docstring)
(module
  . (expression_statement
    (string)) @docstring)
"""

_BASE_KEEP_PREFIXES: tuple[str, ...] = ("#!", "# type:", "# fmt:")

_TODO_KEEP_PREFIXES: tuple[str, ...] = ("# TODO", "# noqa")


@dataclass
class StripConfig:
    engine: str = "query"
    docstring_action: str = "pass"
    preserve_lines: bool = False
    eat_trailing_newline: bool = False
    remove_blank_lines: bool = False
    keep_module_docstring: bool = False
    keep_prefixes: tuple[str, ...] = _BASE_KEEP_PREFIXES


@dataclass
class Edit:
    start: int
    end: int
    replacement: bytes


@dataclass
class FileResult:
    path: Path
    success: bool
    error: str = ""
    comments_removed: int = 0
    docstrings_removed: int = 0
    original_size: int = 0
    new_size: int = 0
    elapsed: float = 0.0


def _make_parser() -> Parser:
    return Parser(_LANGUAGE)


def _comment_is_kept(text: str, keep_prefixes: Sequence[str]) -> bool:
    stripped = text.strip()
    return any(stripped.startswith(prefix) for prefix in keep_prefixes)


def _eat_trailing_newlines(source: bytes, edits: list[Edit]) -> None:
    for edit in edits:
        if edit.end < len(source) and source[edit.end : edit.end + 1] == b"\n":
            edit.end += 1


def _remove_blank_lines(text: str) -> str:
    out: list[str] = []
    prev_blank = False
    for line in text.split("\n"):
        blank = not line.strip()
        if blank and prev_blank:
            continue
        out.append(line)
        prev_blank = blank
    return "\n".join(out)


def _edits_via_query(source: bytes, cfg: StripConfig) -> tuple[list[Edit], int, int]:
    parser = _make_parser()
    tree = parser.parse(source)
    query = Query(_LANGUAGE, _DOCSTRING_QUERY)
    cursor = QueryCursor(query)
    captures = cursor.captures(tree.root_node)

    seen: set[tuple[int, int]] = set()
    edits: list[Edit] = []
    n_comments = n_docstrings = 0

    for node, tag in captures:
        key = (node.start_byte, node.end_byte)
        if key in seen:
            continue
        seen.add(key)

        if tag == "comment":
            text = source[node.start_byte : node.end_byte].decode("utf-8", "replace")
            if _comment_is_kept(text, cfg.keep_prefixes):
                continue
            edits.append(Edit(node.start_byte, node.end_byte, b""))
            n_comments += 1

        elif tag == "docstring":
            parent = node.parent
            grandparent = parent.parent if parent is not None else None
            is_module_doc = grandparent is not None and grandparent.type == "module"
            if is_module_doc and cfg.keep_module_docstring:
                continue

            if cfg.docstring_action == "pass" and parent is not None and parent.named_child_count == 1:
                edits.append(Edit(node.start_byte, node.end_byte, b"pass"))
            else:
                edits.append(Edit(node.start_byte, node.end_byte, b""))
            n_docstrings += 1

    return edits, n_comments, n_docstrings


def _edits_via_cursor(source: bytes, cfg: StripConfig) -> tuple[list[Edit], int, int]:
    parser = _make_parser()
    tree = parser.parse(source)
    root = tree.root_node

    module_doc: Node | None = None
    if root.child_count > 0:
        first = root.child(0)
        if first is not None and first.type == "expression_statement":
            inner = first.child(0)
            if inner is not None and inner.type == "string":
                module_doc = first

    edits: list[Edit] = []
    n_comments = n_docstrings = 0

    walker = tree.walk()
    done = False
    while not done:
        node = walker.node

        if node.type == "comment":
            text = source[node.start_byte : node.end_byte].decode("utf-8", "replace")
            if not _comment_is_kept(text, cfg.keep_prefixes):
                edits.append(Edit(node.start_byte, node.end_byte, b""))
                n_comments += 1

        elif node.type == "expression_statement" and node != module_doc:
            inner = node.child(0)
            if inner is not None and inner.type == "string":
                parent = node.parent
                if parent is not None and parent.type == "block":
                    if cfg.docstring_action == "pass" and parent.named_child_count == 1:
                        edits.append(Edit(node.start_byte, node.end_byte, b"pass"))
                    else:
                        edits.append(Edit(node.start_byte, node.end_byte, b""))
                    n_docstrings += 1

        # DFS
        if walker.goto_first_child():
            continue
        if walker.goto_next_sibling():
            continue
        while True:
            if not walker.goto_parent():
                done = True
                break
            if walker.goto_next_sibling():
                break

    if module_doc is not None and not cfg.keep_module_docstring:
        if cfg.docstring_action == "pass" and root.named_child_count == 1:
            edits.append(Edit(module_doc.start_byte, module_doc.end_byte, b"pass"))
        else:
            edits.append(Edit(module_doc.start_byte, module_doc.end_byte, b""))
        n_docstrings += 1

    return edits, n_comments, n_docstrings


def _strip_line_comment(line: str) -> str:
    in_string = False
    quote_char: str | None = None
    out: list[str] = []
    i = 0
    while i < len(line):
        ch = line[i]
        if ch in ("'", '"') and (i == 0 or line[i - 1] != "\\"):
            if not in_string:
                in_string = True
                quote_char = ch
            elif ch == quote_char:
                in_string = False
                quote_char = None
            out.append(ch)
        elif ch == "#" and not in_string:
            break
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _strip_via_ast_line(source: bytes) -> bytes:
    text = source.decode("utf-8", "replace")
    stripped = "\n".join(_strip_line_comment(line) for line in text.split("\n"))
    return stripped.encode("utf-8")


def _apply_edits(source: bytes, edits: Iterable[Edit], cfg: StripConfig) -> bytes:
    edits = sorted(edits, key=lambda e: e.start)
    if not edits:
        return source

    if cfg.preserve_lines:
        buf = bytearray(source)
        for edit in edits:
            chunk = source[edit.start : edit.end]
            newlines = chunk.count(b"\n")
            if newlines:
                buf[edit.start : edit.end] = b"\n" * newlines
            else:
                buf[edit.start : edit.end] = b" " * (edit.end - edit.start)
        return bytes(buf)

    out = bytearray()
    cursor = 0
    for edit in edits:
        out.extend(source[cursor : edit.start])
        out.extend(edit.replacement)
        cursor = edit.end
    out.extend(source[cursor:])
    return bytes(out)


def _process_file(path: Path, cfg: StripConfig, write: bool = True) -> FileResult:
    t0 = time.perf_counter()
    try:
        source = path.read_bytes()
    except OSError as exc:
        return FileResult(path=path, success=False, error=f"read failed: {exc}", elapsed=time.perf_counter() - t0)

    original_size = len(source)
    n_comments = n_docstrings = 0

    try:
        if cfg.engine in ("query", "cursor"):
            if cfg.engine == "query":
                edits, n_comments, n_docstrings = _edits_via_query(source, cfg)
            else:
                edits, n_comments, n_docstrings = _edits_via_cursor(source, cfg)

            if cfg.eat_trailing_newline:
                _eat_trailing_newlines(source, edits)

            new_source = _apply_edits(source, edits, cfg)

            if cfg.remove_blank_lines:
                new_source = _remove_blank_lines(new_source.decode("utf-8", "replace")).encode("utf-8")

        elif cfg.engine == "ast":
            new_source = _strip_via_ast_line(source)

        else:
            raise ValueError(f"unknown engine: {cfg.engine!r}")

    except Exception as exc:  # noqa: BLE001 — per-file robustness
        return FileResult(path=path, success=False, error=str(exc), elapsed=time.perf_counter() - t0)

    if new_source == source:
        return FileResult(
            path=path,
            success=True,
            error="no changes",
            original_size=original_size,
            new_size=original_size,
            elapsed=time.perf_counter() - t0,
        )

    try:
        ast.parse(new_source, filename=str(path))
    except SyntaxError as exc:
        return FileResult(
            path=path,
            success=False,
            error=f"syntax validation failed: {exc}",
            comments_removed=n_comments,
            docstrings_removed=n_docstrings,
            original_size=original_size,
            elapsed=time.perf_counter() - t0,
        )

    if write:
        try:
            path.write_bytes(new_source)
        except OSError as exc:
            return FileResult(path=path, success=False, error=f"write failed: {exc}", elapsed=time.perf_counter() - t0)

    return FileResult(
        path=path,
        success=True,
        comments_removed=n_comments,
        docstrings_removed=n_docstrings,
        original_size=original_size,
        new_size=len(new_source),
        elapsed=time.perf_counter() - t0,
    )


def _discover_python_files(paths: Sequence[str]) -> list[Path]:
    if not paths:
        paths = ["."]
    found: set[Path] = set()
    for raw in paths:
        p = Path(raw)
        if p.is_file() and p.suffix == ".py":
            found.add(p)
        elif p.is_dir():
            found.update(rglob(p, "*.py"))
    return sorted(found)


def _parallel_map(files: list[Path], cfg: StripConfig, write: bool, workers: int) -> list[FileResult]:
    import multiprocessing as mp

    if workers <= 1 or len(files) <= 1:
        return [_process_file(f, cfg, write) for f in files]

    ctx = mp.get_context("spawn")
    with ctx.Pool(processes=workers) as pool:
        return pool.starmap(_process_file, [(f, cfg, write) for f in files])


def _print_summary(results: list[FileResult], label: str, total_time: float) -> None:
    ok = [r for r in results if r.success and r.error != "no changes"]
    unchanged = [r for r in results if r.success and r.error == "no changes"]
    failed = [r for r in results if not r.success]

    in_size = sum(r.original_size for r in results)
    out_size = sum(r.new_size for r in results)
    saved = max(in_size - out_size, 0)
    pct = (saved / in_size * 100.0) if in_size else 0.0

    print("=" * 52)
    print(f"Results ({label})")
    print("=" * 52)
    print(f"Files total     : {len(results)}")
    print(f"  modified      : {len(ok)}")
    print(f"  unchanged     : {len(unchanged)}")
    print(f"  failed        : {len(failed)}")
    print(f"Total time      : {total_time:.3f}s")
    print(f"Original bytes  : {in_size:,}")
    print(f"New bytes       : {out_size:,}")
    print(f"Reduction       : {saved:,} bytes ({pct:.1f}%)")


def _build_keep_prefixes(args: argparse.Namespace) -> tuple[str, ...]:
    prefixes = list(_BASE_KEEP_PREFIXES)
    if getattr(args, "keep_todo", False):
        prefixes.extend(_TODO_KEEP_PREFIXES)
    if getattr(args, "keep_prefix", None):
        prefixes.extend(args.keep_prefix)

    seen: set[str] = set()
    unique: list[str] = []
    for p in prefixes:
        if p not in seen:
            seen.add(p)
            unique.append(p)
    return tuple(unique)


def cmd_strip(args: argparse.Namespace) -> int:
    cfg = StripConfig(
        engine=args.engine,
        docstring_action=args.docstring,
        preserve_lines=args.preserve_lines,
        eat_trailing_newline=args.eat_trailing_newline,
        remove_blank_lines=args.remove_blank_lines,
        keep_module_docstring=args.keep_module_docstring,
        keep_prefixes=_build_keep_prefixes(args),
    )

    files = _discover_python_files(args.paths)
    if not files:
        print("No Python files found.", file=sys.stderr)
        return 0

    if not args.quiet:
        print(f"Processing {len(files)} file(s) [engine={cfg.engine}, workers={args.workers}, dry_run={args.dry_run}]")

    t0 = time.perf_counter()
    results = _parallel_map(files, cfg, write=not args.dry_run, workers=args.workers)
    elapsed = time.perf_counter() - t0

    failed = 0
    if not args.quiet:
        for r in results:
            if not r.success:
                failed += 1
                print(f"[FAIL]  {r.path}: {r.error}")
            elif r.error == "no changes":
                if args.verbose:
                    print(f"[SKIP]  {r.path}")
            else:
                print(f"[OK]    {r.path}  comments={r.comments_removed} docstrings={r.docstrings_removed}")
        _print_summary(results, cfg.engine, elapsed)

    return 1 if failed else 0


def cmd_compare(args: argparse.Namespace) -> int:
    files = _discover_python_files(args.paths)
    if not files:
        print("No Python files found.", file=sys.stderr)
        return 0

    print(f"Comparing engines on {len(files)} file(s) (dry-run, no files will be written)")
    print("=" * 52)

    timings: dict[str, float] = {}
    for engine in ("query", "ast"):
        cfg = StripConfig(engine=engine, docstring_action="pass", preserve_lines=True)
        t0 = time.perf_counter()
        results = _parallel_map(files, cfg, write=False, workers=args.workers)
        dt = time.perf_counter() - t0
        timings[engine] = dt

        ok = sum(1 for r in results if r.success)
        print(f"[{engine:<5}] ok={ok}/{len(results)}  time={dt:.3f}s")

    print("=" * 52)
    print("Performance comparison")
    print("=" * 52)
    ts = timings["query"]
    ast_t = timings["ast"]
    print(f"tree-sitter (query) : {ts:.3f}s")
    print(f"ast (line-based)    : {ast_t:.3f}s")
    speedup = (ast_t / ts) if ts > 0 else 0.0
    print(f"Speedup             : {speedup:.2f}x")
    print("NOTE: no files were modified (dry-run mode).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rmcomdocs",
        description="Strip comments and docstrings from Python source trees.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("strip", help="Rewrite Python files to drop comments/docstrings.")
    sp.add_argument("paths", nargs="*", help="Files or directories to scan (default: current directory).")
    sp.add_argument(
        "--engine", choices=("query", "cursor", "ast"), default="query", help="Traversal strategy (default: query)."
    )
    sp.add_argument(
        "--docstring",
        choices=("pass", "remove"),
        default="pass",
        help="How to handle docstrings: replace with `pass` when "
        "they are the only statement, or remove entirely "
        "(default: pass).",
    )
    sp.add_argument(
        "--preserve-lines",
        action="store_true",
        help="Blank out removed text instead of deleting it, keeping line numbers intact.",
    )
    sp.add_argument(
        "--eat-trailing-newline",
        action="store_true",
        help="Also consume the newline that follows removed text (t5.py behaviour).",
    )
    sp.add_argument(
        "--remove-blank-lines",
        action="store_true",
        help="Collapse consecutive blank lines after stripping (t5.py behaviour).",
    )
    sp.add_argument(
        "--keep-module-docstring",
        action="store_true",
        help="Preserve the file-level module docstring (grmc_ts.py behaviour).",
    )
    sp.add_argument(
        "--keep-todo", action="store_true", help="Also preserve '# TODO' and '# noqa' comments (t5.py behaviour)."
    )
    sp.add_argument(
        "--keep-prefix",
        action="append",
        default=None,
        metavar="PREFIX",
        help="Extra comment prefix to preserve (repeatable).",
    )
    sp.add_argument(
        "--workers", type=int, default=os.cpu_count() or 4, help="Number of worker processes (default: CPU count)."
    )
    sp.add_argument("--dry-run", action="store_true", help="Parse and report, but do not write files.")
    sp.add_argument("--quiet", action="store_true", help="Suppress per-file and summary output.")
    sp.add_argument("-v", "--verbose", action="store_true", help="Also report unchanged files.")
    sp.set_defaults(func=cmd_strip)

    cp = sub.add_parser("compare", help="Dry-run: compare tree-sitter vs AST engines.")
    cp.add_argument("paths", nargs="*", help="Files or directories to scan (default: current directory).")
    cp.add_argument(
        "--workers", type=int, default=os.cpu_count() or 4, help="Number of worker processes (default: CPU count)."
    )
    cp.set_defaults(func=cmd_compare)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
