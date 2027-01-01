#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement dedup_tool, a Termux CLI with four subcommands (const, ast, ts, refactor) that finds duplicate top-level Python declarations and either strips them from source files while archiving what was removed, reports content-identical duplicates into a representative file, or extracts every def, class, and assignment into a fresh output package.

## Goal
Runs on Termux/Android over local Python source trees. Subcommand behavior:
- const: regex-based duplicate-constant removal inside one file, in place, with removed lines appended to an archive file next to it.
- ast: AST-based dedup across files and directories: the first occurrence of a top-level assignment/function/class (by name or by normalized content hash) is kept, later duplicates are stripped from the file and archived to a stem + suffix file next to it.
- ts: tree-sitter content dedup across roots: sources are never modified; content-identical top-level items are reported once (the first-seen representative) into an output file.
- refactor: extracts every function, class, and simple assignment from a directory tree into an output package (func.py, classes.py, const.py, plus a star-import __init__.py).
Exit codes: 0 on success (including "no duplicates"); 1 when the const target file is missing; 2 when the ts subcommand lacks its tree-sitter dependencies; unhandled exceptions surface as normal tracebacks.

## Interface
Shared helpers:
- rglob(root, pattern="*", skip_dirs=None): recursive fnmatch glob over os.scandir; never follows symlinks; skips directory names in skip_dirs (default _RGLIB_SKIP_DIRS: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); unreadable directories are skipped silently; slashed patterns delegate to pathlib rglob.
- iter_py_files(root: Path, *, exclude_names: set[str] | None = None) -> Iterator[Path]: rglob(root, "*.py") minus basenames in exclude_names.
- read_text_safe(path: Path) -> str | None: utf-8 read; UnicodeDecodeError and OSError yield None.
- sha256_hex(text: str) -> str: sha256 of the utf-8 encoding, hexdigest.
- slice_lines(lines: Sequence[str], start: int, end: int) -> str: joins the 1-based inclusive line range.
- Declaration dataclass: kind: str (assign, function, class, or const), name: str, lineno: int, end_lineno: int, source: str, content_hash: str.
- ast_hash(node: ast.AST) -> str: deep-copies the node, renames every FunctionDef/AsyncFunctionDef/ClassDef name to a placeholder (via the ast.NodeTransformer subclass _NameStripper), fixes missing locations, and hashes the ast.dump (annotate_fields True, include_attributes False).
- is_simple_assign(node) -> bool: ast.Assign whose targets are all ast.Name; assign_names(node: ast.Assign) -> list[str]: those target ids.
- collect_ast_declarations(tree: ast.Module, lines: Sequence[str]) -> list[Declaration]: top-level statements only; simple assigns produce one Declaration per target name (kind assign, shared source and hash); function and async function defs produce kind function; class defs kind class; source from slice_lines, hash from ast_hash.
Subcommand functions: cmd_const(args) -> int; cmd_ast(args) -> int; cmd_ts(args) -> int; cmd_refactor(args) -> int; internal workers _ast_process_file(job: tuple[str, str]) -> tuple[str, int, str | None], _ts_make_parser(), _ts_node_text(src_bytes: bytes, node) -> str, _ts_collect(path: Path, parser) -> list[Declaration], _ts_write_output(representatives: dict[str, Declaration], out_path: Path) -> None, _append(path: Path, text: str) -> None.
CLI (prog dedup_tool, description is the module docstring, RawDescriptionHelpFormatter; the docstring must present the merged-tool story: which legacy scripts each subcommand replaces, that const/ast/refactor need only the standard library while ts needs tree_sitter plus tspack or tree_sitter_python, and the four usage examples). Subparsers (dest command, required):
- const: positional file (type Path); --dup-file (default dup_const.py), archive file name written next to FILE.
- ast: positional paths (nargs *, type Path, empty means walk the cwd); --suffix (default _dups.py) for per-file archives; --workers (int, default 0 = auto).
- ts: positional paths (nargs *, type Path, default cwd); --output (default utils.py); --exclude (append, default [], metavar NAME) basenames to skip, repeatable; --exclude-self (store_true) skips the running script's own file.
- refactor: --input-dir (type Path, default the current directory); --output-dir (type Path, default output).
main(argv: Sequence[str] | None = None) -> int parses and returns args.func(args); entry if __name__ == "__main__": raise SystemExit(main()).

## Behavior & Invariants
const: the target must exist ("File not found: {target}", exit 1). Lines are scanned with a pattern that matches any line which, after optional leading whitespace, starts with a Python identifier followed by an equals sign; the first occurrence of each name is kept, every later matching line is a duplicate. With no duplicates: "No duplicates found.", exit 0. Otherwise the file is rewritten without the duplicate lines, and the archive file (target.parent / dup-file) is appended with a header comment naming the source file and the removed lines verbatim. Prints "Kept the first declaration of each constant.", "Moved {n} duplicate declarations to {path}", "Updated {target} in place.".
ast: per file job (_ast_process_file): read utf-8; syntax errors return the error string "Syntax error in {path}: {e}" and skip the file. Duplicate detection is per kind: a later top-level item whose (kind, name) pair was already seen is a name duplicate; otherwise a repeated (kind, content_hash) pair is a content duplicate; the first occurrence is always kept. Duplicate line ranges are stripped (inclusive) and the file rewritten utf-8; removed blocks are appended to parent / (stem + suffix) with a header and per-block reason comments like "duplicate function name: foo @ lines 10-20" followed by the original source. Returns the moved count.
Orchestration: explicit file paths are used directly, directories are expanded via iter_py_files, missing paths warn "Skipping (not found): {p}" on stderr; no targets prints "No Python files to process." and exits 0. Workers: --workers <= 0 means min(job count, cpu count); a ProcessPoolExecutor is used only when more than one worker and more than one job, with ordered ex.map; per-file errors go to stderr and counting continues. Per updated file print "Updated {path} (moved {n} block(s))"; final line "Total duplicate block(s) moved: {n}" or "No duplicate top-level assignments/functions/classes found.".
ts: parser acquisition tries tspack.get_parser("python") and falls back to a tree_sitter Parser configured with tree_sitter_python's language; ImportError exits 2 with a stderr message naming the required packages. Collection is read-only: per file, utf-8-safe text is parsed and only root-level nodes are considered. Functions and classes are captured with their full node text as source and the sha256 of that text as hash; assignments are captured only when the statement is a plain identifier assignment (an expression statement wrapping an assignment counts, the left side must be a bare identifier) and the name is fully uppercase (kind const). A content hash seen again marks a duplicate; the duplicate map stores the first-seen representative per hash. No duplicates: "No duplicates found.", exit 0. Otherwise the output file (cwd-relative outputs resolve against the cwd; absolute paths are honored) is written utf-8 with header comments, one "# Duplicate {kind}: {name}" block per representative, and prints "Found {n} duplicate items." and "Wrote them to: {path}". Exclusions: the output file's own basename is always excluded; --exclude-self adds the running script's basename; --exclude names extend the set.
refactor: creates the output directory (parents allowed) and always starts the four output files fresh (existing ones are removed). Every .py file under the input dir except anything inside the output directory itself (skipped both by basename exclusion and relative-part check) is parsed; unreadable or unparsable files warn "Skipping {path}: {e}" on stderr and are skipped. ast.walk visits the whole tree (nested definitions included): each FunctionDef segment goes to func.py, each ClassDef to classes.py, each simple assignment to const.py, appended with blank-line separation (missing segments append an empty string). __init__.py is written with star imports from .func, .classes, and .const. Prints "Wrote refactor output to {dir}/".

## Constraints

- Stdlib: argparse, ast, copy, dataclasses, fnmatch.fnmatchcase, hashlib, os, pathlib.Path, re, sys, typing (Iterable, Iterator, Sequence), concurrent.futures.ProcessPoolExecutor (imported inside cmd_ast).
- Third-party as used, for the ts subcommand only: tspack.get_parser("python") returning a tree-sitter Parser configured for Python; tree_sitter (Language, Parser); tree_sitter_python.language(). const, ast, and refactor are stdlib-only.
- Keep: the os.scandir rglob walker, name-stripped AST hashing so renamed duplicates still match by content, first-occurrence-wins semantics in every dedup path, append-mode archives, and the destructive rewrite only in const and ast (ts and refactor never modify scanned sources).

## Known Issues
- The const subcommand reads and rewrites its target without an explicit encoding (locale default) while every other path uses utf-8; correct behavior: read and write utf-8.
- _ast_process_file reads the file outside its error handling, so an undecodable or unreadable file raises and aborts the whole ast run (worker exceptions propagate through the executor). Correct behavior: skip such files with a stderr warning, matching the refactor subcommand's tolerance.
- The ts output writer conditionally prints a "# Source: {path}" comment only when a declaration carries a path attribute; the stock Declaration has no such field, so that line never appears. Keep the guard or extend Declaration with an optional path field.
"""

from __future__ import annotations
import argparse
import ast
import copy
from dataclasses import dataclass
from fnmatch import fnmatchcase
import hashlib
import os
from pathlib import Path
import re
import sys
from typing import Iterable, Iterator, Sequence

import tspack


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


def iter_py_files(root: Path, *, exclude_names: set[str] | None = None) -> Iterator[Path]:
    excl = exclude_names or set()
    for p in rglob(root, "*.py"):
        if p.name in excl:
            continue
        yield p


def read_text_safe(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def slice_lines(lines: Sequence[str], start: int, end: int) -> str:
    return "".join(lines[start - 1 : end])


@dataclass
class Declaration:
    kind: str  # 'assign' | 'function' | 'class' | 'const'
    name: str
    lineno: int
    end_lineno: int
    source: str
    content_hash: str


class _NameStripper(ast.NodeTransformer):
    def _rename(self, node: ast.AST) -> ast.AST:
        node.name = "__NAME__"  # type: ignore[attr-defined]
        self.generic_visit(node)
        return node

    visit_FunctionDef = _rename
    visit_AsyncFunctionDef = _rename
    visit_ClassDef = _rename


def ast_hash(node: ast.AST) -> str:
    clone = copy.deepcopy(node)
    clone = _NameStripper().visit(clone)
    ast.fix_missing_locations(clone)
    dumped = ast.dump(clone, annotate_fields=True, include_attributes=False)
    return sha256_hex(dumped)


def is_simple_assign(node: ast.AST) -> bool:
    if not isinstance(node, ast.Assign):
        return False
    return all(isinstance(t, ast.Name) for t in node.targets)


def assign_names(node: ast.Assign) -> list[str]:
    return [t.id for t in node.targets if isinstance(t, ast.Name)]


def collect_ast_declarations(tree: ast.Module, lines: Sequence[str]) -> list[Declaration]:
    out: list[Declaration] = []
    for node in tree.body:
        if is_simple_assign(node):
            src = slice_lines(lines, node.lineno, node.end_lineno)
            h = ast_hash(node)
            for name in assign_names(node):
                out.append(Declaration("assign", name, node.lineno, node.end_lineno, src, h))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append(
                Declaration(
                    "function",
                    node.name,
                    node.lineno,
                    node.end_lineno,
                    slice_lines(lines, node.lineno, node.end_lineno),
                    ast_hash(node),
                )
            )
        elif isinstance(node, ast.ClassDef):
            out.append(
                Declaration(
                    "class",
                    node.name,
                    node.lineno,
                    node.end_lineno,
                    slice_lines(lines, node.lineno, node.end_lineno),
                    ast_hash(node),
                )
            )
    return out


def cmd_const(args: argparse.Namespace) -> int:
    target: Path = args.file
    if not target.exists():
        print(f"File not found: {target}")
        return 1

    pattern = re.compile(r"^\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*=")
    lines = target.read_text().splitlines(keepends=True)

    first_seen: set[str] = set()
    dup_lines: list[str] = []
    dup_idx: set[int] = set()

    for idx, line in enumerate(lines):
        m = pattern.match(line)
        if not m:
            continue
        name = m.group(1)
        if name in first_seen:
            dup_lines.append(line)
            dup_idx.add(idx)
        else:
            first_seen.add(name)

    if not dup_lines:
        print("No duplicates found.")
        return 0

    kept = [ln for i, ln in enumerate(lines) if i not in dup_idx]
    target.write_text("".join(kept))

    out_path = target.parent / args.dup_file
    with out_path.open("a") as f:
        f.write(f"\n# Duplicate declarations from {target.name}\n")
        for ln in dup_lines:
            f.write(ln)

    print("Kept the first declaration of each constant.")
    print(f"Moved {len(dup_lines)} duplicate declarations to {out_path}")
    print(f"Updated {target} in place.")
    return 0


def _ast_process_file(job: tuple[str, str]) -> tuple[str, int, str | None]:
    path_str, suffix = job
    path = Path(path_str)
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    try:
        tree = ast.parse(text)
    except SyntaxError as e:
        return path_str, 0, f"Syntax error in {path}: {e}"

    decls = collect_ast_declarations(tree, lines)

    seen_keys: set[tuple[str, str]] = set()  # (kind, name)
    seen_hashes: set[tuple[str, str]] = set()  # (kind, content_hash)
    dup_ranges: list[tuple[int, int]] = []
    dup_records: list[tuple[Declaration, str]] = []
    ranges_seen: set[tuple[int, int]] = set()

    for d in decls:
        key_name = (d.kind, d.name)
        key_hash = (d.kind, d.content_hash)
        rng = (d.lineno, d.end_lineno)

        reason: str | None = None
        if key_name in seen_keys:
            reason = f"duplicate {d.kind} name: {d.name}"
        elif key_hash in seen_hashes:
            reason = f"duplicate {d.kind} content hash: {d.name}"
        else:
            seen_keys.add(key_name)
            seen_hashes.add(key_hash)

        if reason and rng not in ranges_seen:
            dup_ranges.append(rng)
            dup_records.append((d, reason))
            ranges_seen.add(rng)

    if not dup_ranges:
        return path_str, 0, None

    to_strip: set[int] = set()
    for start, end in dup_ranges:
        to_strip.update(range(start, end + 1))

    kept = [ln for i, ln in enumerate(lines, start=1) if i not in to_strip]
    path.write_text("".join(kept), encoding="utf-8")

    out_path = path.parent / f"{path.stem}{suffix}"
    buf: list[str] = [f"\n# Duplicates moved from {path.name}\n"]
    for d, reason in dup_records:
        buf.append(f"\n# {reason} @ lines {d.lineno}-{d.end_lineno}\n")
        buf.append(d.source)
        if not d.source.endswith("\n"):
            buf.append("\n")
    with out_path.open("a", encoding="utf-8") as f:
        f.write("".join(buf))

    return path_str, len(dup_ranges), None


def cmd_ast(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor

    targets: list[Path] = []
    if args.paths:
        for p in args.paths:
            if p.is_file():
                targets.append(p)
            elif p.is_dir():
                targets.extend(iter_py_files(p))
            else:
                print(f"Skipping (not found): {p}", file=sys.stderr)
    else:
        targets = list(iter_py_files(Path.cwd()))

    if not targets:
        print("No Python files to process.")
        return 0

    jobs = [(str(p), args.suffix) for p in targets]

    workers = args.workers
    if workers <= 0:
        workers = min(len(jobs), os.cpu_count() or 1)

    moved_total = 0
    if workers > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for path_str, count, err in ex.map(_ast_process_file, jobs):
                if err:
                    print(err, file=sys.stderr)
                    continue
                if count:
                    moved_total += count
                    print(f"Updated {path_str} (moved {count} block(s))")
    else:
        for job in jobs:
            path_str, count, err = _ast_process_file(job)
            if err:
                print(err, file=sys.stderr)
                continue
            if count:
                moved_total += count
                print(f"Updated {path_str} (moved {count} block(s))")

    if moved_total == 0:
        print("No duplicate top-level assignments/functions/classes found.")
    else:
        print(f"Total duplicate block(s) moved: {moved_total}")
    return 0


def _ts_make_parser():
    from tree_sitter import Language, Parser
    import tree_sitter_python as tsp

    try:
        return tspack.get_parser("python")
    except (ImportError, LookupError):
        parser = Parser()
        parser.language = Language(tsp.language())
        return parser


def _ts_node_text(src_bytes: bytes, node) -> str:
    return src_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _ts_collect(path: Path, parser) -> list[Declaration]:
    text = read_text_safe(path)
    if text is None:
        return []
    src_bytes = text.encode("utf-8", errors="replace")
    tree = parser.parse(src_bytes)
    root = tree.root_node
    out: list[Declaration] = []

    for node in root.children:
        if node.type in ("function_definition", "class_definition"):
            name_node = node.child_by_field_name("name")
            if name_node is None:
                continue
            name = _ts_node_text(src_bytes, name_node)
            source = _ts_node_text(src_bytes, node)
            kind = "function" if node.type == "function_definition" else "class"
            out.append(
                Declaration(kind, name, node.start_point[0] + 1, node.end_point[0] + 1, source, sha256_hex(source))
            )
        elif node.type in {"expression_statement", "assignment"}:
            assign = node
            if node.type == "expression_statement" and node.children:
                assign = node.children[0]
            if assign.type != "assignment" or len(assign.children) < 3:
                continue
            lhs = assign.children[0]
            if lhs.type != "identifier":
                continue
            name = _ts_node_text(src_bytes, lhs)
            if not name.isupper():
                continue
            source = _ts_node_text(src_bytes, node)
            out.append(
                Declaration("const", name, node.start_point[0] + 1, node.end_point[0] + 1, source, sha256_hex(source))
            )
    return out


def _ts_write_output(representatives: dict[str, Declaration], out_path: Path) -> None:
    parts = ["# Auto-generated file", "# Contains duplicate top-level constants, functions, and classes.", ""]
    emitted: set[str] = set()
    for h, d in representatives.items():
        if h in emitted:
            continue
        emitted.add(h)
        parts.append(f"# Duplicate {d.kind}: {d.name}")
        if getattr(d, "path", None):
            parts.append(f"# Source: {d.path}")
        parts.append(d.source)
        parts.append("")
    out_path.write_text("\n".join(parts), encoding="utf-8")


def cmd_ts(args: argparse.Namespace) -> int:
    try:
        parser = _ts_make_parser()
    except ImportError as e:
        print(f"`ts` subcommand requires tree_sitter + (tspack or tree_sitter_python): {e}", file=sys.stderr)
        return 2

    roots = args.paths or [Path.cwd()]
    output_path = (Path.cwd() / args.output).resolve() if not Path(args.output).is_absolute() else Path(args.output)

    exclude_names: set[str] = set(args.exclude or [])
    exclude_names.add(output_path.name)
    if args.exclude_self:
        exclude_names.add(Path(sys.argv[0]).name)

    seen: dict[str, Declaration] = {}
    dups: dict[str, Declaration] = {}

    for root in roots:
        for file in iter_py_files(root, exclude_names=exclude_names):
            for d in _ts_collect(file, parser):
                if d.content_hash in seen:
                    dups[d.content_hash] = seen[d.content_hash]
                else:
                    seen[d.content_hash] = d

    if not dups:
        print("No duplicates found.")
        return 0

    _ts_write_output(dups, output_path)
    print(f"Found {len(dups)} duplicate items.")
    print(f"Wrote them to: {output_path}")
    return 0


def _append(path: Path, text: str) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(text + "\n\n")


def cmd_refactor(args: argparse.Namespace) -> int:
    input_dir: Path = args.input_dir.resolve()
    out_dir: Path = args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    func_file = out_dir / "func.py"
    cls_file = out_dir / "classes.py"
    const_file = out_dir / "const.py"
    init_file = out_dir / "__init__.py"

    for f in (func_file, cls_file, const_file, init_file):
        if f.exists():
            f.unlink()

    for path in iter_py_files(input_dir, exclude_names={out_dir.name}):
        try:
            rel = path.relative_to(input_dir)
        except ValueError:
            rel = path
        if out_dir.name in rel.parts:
            continue
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except (OSError, UnicodeDecodeError, SyntaxError) as e:
            print(f"Skipping {path}: {e}", file=sys.stderr)
            continue

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                seg = ast.get_source_segment(source, node) or ""
                _append(func_file, seg)
            elif isinstance(node, ast.ClassDef):
                seg = ast.get_source_segment(source, node) or ""
                _append(cls_file, seg)
            elif is_simple_assign(node):
                seg = ast.get_source_segment(source, node) or ""
                _append(const_file, seg)

    # __init__.py
    with init_file.open("w", encoding="utf-8") as f:
        f.write("from .func import *\n")
        f.write("from .classes import *\n")
        f.write("from .const import *\n")

    print(f"Wrote refactor output to {out_dir}/")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dedup_tool", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_const = sub.add_parser("const", help="Regex-based duplicate-constant removal in a single file.")
    p_const.add_argument("file", type=Path, help="Python file to dedup in place.")
    p_const.add_argument(
        "--dup-file",
        default="dup_const.py",
        help="Name of the archive file written next to FILE (default: dup_const.py).",
    )
    p_const.set_defaults(func=cmd_const)

    p_ast = sub.add_parser("ast", help="AST-based dedup across one or more paths (default: cwd).")
    p_ast.add_argument("paths", nargs="*", type=Path, help="Files or directories. Empty = walk cwd.")
    p_ast.add_argument("--suffix", default="_dups.py", help="Suffix for per-file archive (default: _dups.py).")
    p_ast.add_argument("--workers", type=int, default=0, help="Parallel workers (0 = auto).")
    p_ast.set_defaults(func=cmd_ast)

    p_ts = sub.add_parser("ts", help="Tree-sitter content dedup (diduper/tsdeduper).")
    p_ts.add_argument("paths", nargs="*", type=Path, help="Roots to scan (default: cwd).")
    p_ts.add_argument(
        "--output", default="utils.py", help="File to write representative duplicates to (default: utils.py)."
    )
    p_ts.add_argument("--exclude", action="append", default=[], metavar="NAME", help="Basename to skip (repeatable).")
    p_ts.add_argument(
        "--exclude-self", action="store_true", help="Skip the running script's own file (diduper default)."
    )
    p_ts.set_defaults(func=cmd_ts)

    p_ref = sub.add_parser("refactor", help="Extract top-level defs/classes/consts into a package.")
    p_ref.add_argument("--input-dir", type=Path, default=Path("."), help="Directory to scan (default: .).")
    p_ref.add_argument(
        "--output-dir", type=Path, default=Path("output"), help="Output package directory (default: output)."
    )
    p_ref.set_defaults(func=cmd_refactor)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
