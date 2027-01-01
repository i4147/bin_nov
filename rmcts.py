#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a CLI that removes non-essential comments and docstrings from .py files in place using a tree-sitter parse, validates each rewritten source with ast.parse, and processes files with a bounded pool of eight workers.

## Goal

Termux CLI. Inputs: files or directories (default "."), scanned recursively for .py files (files must have a .py suffix case-insensitively; directories are walked with the *.py pattern; paths are deduplicated by resolved form; missing paths are skipped silently). Every comment is removed except protected ones, and every docstring (module, function, class) is removed; blocks emptied entirely become "pass".

## Interface

Constants: PY_EXTS {".py"}; MAX_WORKERS 8; _PARSER module-level cache (initially None). Functions: rglob(root, pattern="*", skip_dirs=None) — the shared scandir walker (no symlinks followed, heavy-directory table skipped, fnmatchcase on names, slashed patterns delegated to pathlib). get_parser() -> Parser: tspack.get_parser("python") or Parser(Language(tree_sitter_python.language())), built once and cached. line_start(content, offset) is the byte after the last newline before offset; line_end(content, offset) is the byte after the next newline (or the end of content); node_line_start / node_line_end apply these to a node's byte span. is_keep_comment(comment bytes, start_byte) -> bool: true for a shebang (byte 0 starting with #!) and for comments whose text after the hash starts with "type:" or "fmt:" (case-insensitive) or contains "coding" and ":". first_named_child(node); is_string_expression(node) (string or concatenated_string node, or an expression_statement whose first named child is one); first_real_statement(container) (first named non-comment child); is_docstring(node) (a string expression whose parent is the module or a block owned by function_definition or class_definition and which is that container's first real statement); indent_for_block(block, content) (the first named child's indent, else the owning statement's indent plus four spaces, else four spaces); block_named_children(block); collect_actions(root, content) -> list of (start, end, replacement) byte actions; apply_actions(content, actions) -> bytes; strip_comments_and_docstrings(content) -> (new bytes, removed count), raising ValueError "Generated invalid Python source: <detail>" when ast.parse rejects the result; process_file(path, base) -> (relative path str, removed count, error str), writing with write_bytes only when the content changed (no temp file); iter_py_files(paths) -> Path iterator; _walker(root_dir) (alternate Path.walk-based iterator); main() -> int.

CLI: positional paths nargs="*" type=Path ("Files or directories. Defaults to the current directory recursively."). No other flags. Exit 1 when any error occurred, else 0.

## Behavior & Invariants

- Comment removal takes exactly the comment span; when nothing but whitespace precedes and follows it on the line, the whole line through its newline is removed. Docstring removal always takes the whole line span.
- Block emptying: when every named child of a block would be removed, the first child's action is replaced by one span from its line start to the last child's removal end containing the block indent plus "pass" and a newline, and the other children's actions are dropped.
- Actions are sorted by (start, end) and actions beginning before the previous end are discarded.
- Main flow: dh.gsz(cwd) is measured before and after the run and dh.rrs(cwd, before, after) reports the change; a multiprocessing Pool of 8 workers receives apply_async jobs with a bounded pending window (fewer than MAX_WORKERS in flight, refilled as results drain, in submission order). Per-file errors are logged through loguru and counted; changed files print "<relative path>: <N> comment(s)/docstring(s) removed"; the final line reads "Summary: <changed>/<total> file(s) changed, <N> comment(s)/docstring(s) removed, <M> error(s)." where N is the total removed action count.
- Worker exceptions and per-file error strings both count as errors.

## Constraints

Stdlib: argparse, ast, collections.abc, fnmatch, os, pathlib, multiprocessing. Third-party exactly: dh (gsz(root) -> int tree-size metric, rrs(root, before, after) -> prints the size comparison), tree_sitter (Language, Parser, Node), tspack (get_parser), tree_sitter_python, loguru (error logging). Keep the byte-offset action model, the ast validation gate, and the bounded-window pool submission.

## Spec Gaps

The module defines _walker (a Path.walk-based iterator skipping symlinks and .git paths) but the main flow never calls it; it is not part of the observable contract and may be omitted.
"""

from __future__ import annotations
import argparse
import ast
from collections.abc import Iterator
from fnmatch import fnmatchcase
import os
from pathlib import Path

from dh import gsz, rrs
from tree_sitter import Language, Node, Parser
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


PY_EXTS: set[str] = {".py"}
MAX_WORKERS: int = 8
_PARSER: Parser | None = None


def get_parser() -> Parser:
    import tree_sitter_python as tsp

    global _PARSER
    if _PARSER is None:
        try:
            _PARSER = tspack.get_parser("python")
        except (ImportError, LookupError):
            language: Language = Language(tsp.language())
            _PARSER = Parser(language)
    return _PARSER


def line_start(content: bytes, offset: int) -> int:
    return content.rfind(b"\n", 0, offset) + 1


def line_end(content: bytes, offset: int) -> int:
    newline: int = content.find(b"\n", offset)
    return len(content) if newline == -1 else newline + 1


def node_line_start(content: bytes, node: Node) -> int:
    return line_start(content, node.start_byte)


def node_line_end(content: bytes, node: Node) -> int:
    return line_end(content, node.end_byte)


def is_keep_comment(comment: bytes, start_byte: int) -> bool:
    if start_byte == 0 and comment.startswith(b"#!"):
        return True
    stripped: bytes = comment.lstrip()
    if not stripped.startswith(b"#"):
        return False
    text: bytes = stripped[1:].lstrip().lower()
    if text.startswith((b"type:", b"fmt:")):
        return True
    return bool(b"coding" in text and b":" in text)


def first_named_child(node: Node) -> Node | None:
    for child in node.children:
        if child.is_named:
            return child
    return None


def is_string_expression(node: Node) -> bool:
    if node.type in {"string", "concatenated_string"}:
        return True
    if node.type != "expression_statement":
        return False
    child: Node | None = first_named_child(node)
    return child is not None and child.type in {"string", "concatenated_string"}


def first_real_statement(container: Node) -> Node | None:
    for child in container.children:
        if child.is_named and child.type != "comment":
            return child
    return None


def is_docstring(node: Node) -> bool:
    if not is_string_expression(node):
        return False
    parent: Node | None = node.parent
    if parent is None:
        return False
    if parent.type == "module":
        return first_real_statement(parent) == node
    if parent.type != "block":
        return False
    owner: Node | None = parent.parent
    if owner is None:
        return False
    if owner.type not in {"function_definition", "class_definition"}:
        return False
    return first_real_statement(parent) == node


def indent_for_block(block: Node, content: bytes) -> bytes:
    for child in block.children:
        if not child.is_named:
            continue
        start: int = line_start(content, child.start_byte)
        indent: bytes = content[start : child.start_byte]
        if not indent.strip():
            return indent
    owner: Node | None = block.parent
    if owner is not None:
        start = line_start(content, owner.start_byte)
        parent_indent: bytes = content[start : owner.start_byte]
        if not parent_indent.strip():
            return parent_indent + b"    "
    return b"    "


def block_named_children(block: Node) -> Iterator[Node]:
    for child in block.children:
        if child.is_named:
            yield child


def collect_actions(root: Node, content: bytes) -> list[tuple[int, int, bytes]]:
    removals: dict[int, tuple[int, int, bytes]] = {}
    blocks: list[Node] = []
    stack: list[Node] = [root]
    while stack:
        node: Node = stack.pop()
        if node.type == "comment":
            raw_comment: bytes = content[node.start_byte : node.end_byte]
            if not is_keep_comment(raw_comment, node.start_byte):
                start: int = node.start_byte
                end: int = node.end_byte
                before: bytes = content[line_start(content, start) : start]
                after: bytes = content[end : line_end(content, end)]
                if not before.strip() and not after.strip():
                    start = line_start(content, start)
                    end = line_end(content, end)
                removals[node.id] = (start, end, b"")
        elif is_docstring(node):
            start = node_line_start(content, node)
            end = node_line_end(content, node)
            removals[node.id] = (start, end, b"")
        if node.type == "block":
            blocks.append(node)
        children: list[Node] = node.children
        for child in reversed(children):
            stack.append(child)
    for block in blocks:
        first: Node | None = None
        last: Node | None = None
        all_removed: bool = True
        for child in block_named_children(block):
            action: tuple[int, int, bytes] | None = removals.get(child.id)
            if action is None:
                all_removed = False
                break
            if first is None:
                first = child
            last = child
        if not all_removed or first is None or last is None:
            continue
        first_action: tuple[int, int, bytes] = removals[first.id]
        last_action: tuple[int, int, bytes] = removals[last.id]
        replacement_start: int = line_start(content, first_action[0])
        replacement_end: int = last_action[1]
        indent: bytes = indent_for_block(block, content)
        removals[first.id] = (replacement_start, replacement_end, indent + b"pass\n")
        for child in block_named_children(block):
            if child.id != first.id:
                removals.pop(child.id, None)
    actions: list[tuple[int, int, bytes]] = list(removals.values())
    actions.sort(key=lambda action: (action[0], action[1]))
    filtered: list[tuple[int, int, bytes]] = []
    previous_end: int = -1
    for action in actions:
        start, end, replacement = action
        if start < previous_end:
            continue
        filtered.append((start, end, replacement))
        previous_end = end
    return filtered


def apply_actions(content: bytes, actions: list[tuple[int, int, bytes]]) -> bytes:
    output: bytearray = bytearray()
    last_end: int = 0
    for start, end, replacement in actions:
        output.extend(content[last_end:start])
        output.extend(replacement)
        last_end = end
    output.extend(content[last_end:])
    return bytes(output)


def strip_comments_and_docstrings(content: bytes) -> tuple[bytes, int]:
    parser: Parser = get_parser()
    tree = parser.parse(content)
    actions: list[tuple[int, int, bytes]] = collect_actions(tree.root_node, content)
    if not actions:
        return content, 0
    new_content: bytes = apply_actions(content, actions)
    try:
        ast.parse(new_content)
    except SyntaxError as exc:
        raise ValueError(f"Generated invalid Python source: {exc}") from exc
    return new_content, len(actions)


def process_file(path: Path, base: Path) -> tuple[str, int, str]:
    try:
        content: bytes = path.read_bytes()
        new_content, removed_count = strip_comments_and_docstrings(content)
        if new_content != content:
            path.write_bytes(new_content)
        try:
            relative_path: str = str(path.relative_to(base))
        except ValueError:
            relative_path = str(path)
        return relative_path, removed_count, ""
    except Exception as exc:  # noqa: BLE001
        return str(path), 0, str(exc)


def iter_py_files(paths: list[Path]) -> Iterator[Path]:
    from loguru import logger

    seen: set[Path] = set()
    for path in paths:
        if path.is_file():
            if path.suffix.lower() not in PY_EXTS:
                continue
            resolved: Path = path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                yield path
            continue
        if not path.is_dir():
            continue
        try:
            for path in rglob(path, "*.py"):
                if not path.is_file():
                    continue
                resolved = path.resolve()
                if resolved in seen:
                    continue
                seen.add(resolved)
                yield path
        except OSError as exc:
            logger.error(f"{path}: ERROR walking directory: {exc}")


def _walker(root_dir: Path) -> Iterator[Path]:
    for r, _, files in root_dir.walk():
        rp: Path = Path(r)
        for f in files:
            path: Path = rp / f
            if path.is_symlink() or ".git" in path.parts:
                continue
            if path.is_file() and path.suffix == ".py":
                yield path


def main() -> int:
    from multiprocessing import Pool
    from multiprocessing.pool import AsyncResult
    from loguru import logger

    cwd: Path = Path.cwd()
    before: int = gsz(cwd)
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Remove Python comments and docstrings in-place."
    )
    parser.add_argument(
        "paths", nargs="*", type=Path, help="Files or directories. Defaults to the current directory recursively."
    )
    args: argparse.Namespace = parser.parse_args()
    inputs: list[Path] = args.paths or [Path(".")]
    base: Path = Path.cwd()
    file_iterator: Iterator[Path] = iter_py_files(inputs)
    total_files: int = 0
    changed_files: int = 0
    total_removed: int = 0
    errors: int = 0
    with Pool(processes=MAX_WORKERS) as pool:
        pending: dict[AsyncResult[tuple[str, int, str]], Path] = {}
        exhausted: bool = False

        def submit_until_full() -> bool:
            nonlocal exhausted
            while len(pending) < MAX_WORKERS:
                try:
                    path: Path = next(file_iterator)
                except StopIteration:
                    exhausted = True
                    break
                result: AsyncResult[tuple[str, int, str]] = pool.apply_async(process_file, (path, base))
                pending[result] = path
            return exhausted

        exhausted = submit_until_full()
        while pending:
            result = next(iter(pending))
            path = pending.pop(result)
            total_files += 1
            try:
                relative_path, count, error = result.get()
            except Exception as exc:  # noqa: BLE001
                errors += 1
                logger.error(f"{path}: ERROR: {exc}")
                if not exhausted:
                    exhausted = submit_until_full()
                continue
            if error:
                errors += 1
                logger.error(f"{relative_path}: ERROR: {error}")
            else:
                total_removed += count
                if count:
                    changed_files += 1
                    print(f"{relative_path}: {count} comment(s)/docstring(s) removed")
            if not exhausted:
                exhausted = submit_until_full()
    print(
        f"Summary: {changed_files}/{total_files} file(s) changed, "
        f"{total_removed} comment(s)/docstring(s) removed, "
        f"{errors} error(s)."
    )
    after: int = gsz(cwd)
    print("_" * 40)
    rrs(cwd, before, after)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
