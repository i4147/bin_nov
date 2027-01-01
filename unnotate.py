#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI tool that removes Python type annotations (inline annotations and trailing type comments) from .py files in place, using tree-sitter parsing, byte-precise edits, atomic writes, and a fixed pool of 8 worker processes.

## Goal
Strip type annotations from Python source files in place while preserving formatting and semantics as much as possible: parameter and variable annotations, return annotations after an arrow, and trailing "# type:" comments are deleted; everything else is untouched. Processes files or directory trees recursively, in parallel, and reports per-file outcomes plus a summary.

## Interface
Module constant _RGLIB_SKIP_DIRS: a set of heavy directory names to prune (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle). TYPE_COMMENT_RE: compiled regex matching a trailing type comment at the end of a line, case-insensitive, capturing the comment text (hash sign, optional whitespace, the word type, a colon, the rest of the line).

- rglob(root, pattern="*", skip_dirs=None): Path.rglob replacement built on os.scandir. Recursively collects paths matching the fnmatch pattern below root, never following symlinks (symlinked files and directories are skipped), descending only into directories whose names are not in skip_dirs (defaults to _RGLIB_SKIP_DIRS); unreadable directories are skipped silently; a pattern containing a slash delegates to Path.rglob. Returns a list of Path.
- Language loading at import time: try tspack.get_language("python") (a tree-sitter bridge); on ImportError or LookupError fall back to tree_sitter_languages.get_language("python"); if both fail raise RuntimeError telling the user to pip install tspack or tree_sitter_languages. If the tree_sitter import itself fails, raise RuntimeError saying tree-sitter is required. The loaded grammar is exposed as module constant PY_LANGUAGE.
- @dataclass Result: fields path (Path), changed (bool), warnings (list[str]), error (str | None).
- _prev_nonspace(buf: bytes, i: int) -> int and _next_nonspace(buf: bytes, i: int) -> int: index of the nearest preceding/following byte that is not a space, tab, or carriage return.
- _collect_annotation_nodes(root) -> list: depth-first collection of all tree-sitter nodes whose node type is "annotation".
- _remove_ranges_from_bytes(src: bytes, ranges: list[tuple[int, int]]) -> bytes: sort ranges by start, merge overlapping or adjacent ones, and delete them from the bytes in one pass (highest offsets first).
- process_file(path_str: str) -> Result: the unit of work (takes a str so it is picklable).
- gather_py_files(paths: Iterable[str]) -> list[Path]: resolve inputs to a sorted, deduplicated list of .py files (resolved paths).
- main(argv: list[str] | None = None) -> int.

CLI (argparse, prog default): positional paths, nargs "*", "Files or directories to process (default: .)"; --jobs, store_true, documented as ignored because the pool size is fixed to 8 (kept for compatibility).

## Behavior and Invariants
- gather_py_files: no paths means ["."]. A file argument is accepted only when its suffix is .py; a directory argument is searched with rglob "*.py" (symlinks and heavy dirs excluded); any other argument is treated as a glob pattern matched against the current directory (only .py files kept).
- process_file: missing file yields error "not found"; read failures yield "read error: <e>"; tree-sitter parse failures yield "parse error: <e>". For each annotation node, extend the removal range backwards over a preceding colon (variable or parameter annotation) or arrow-plus-colon context (return annotation): if the previous non-space byte pair is the arrow, start at the arrow; else if the previous non-space byte is a colon, start there; otherwise start at the node. The removal is deemed safe when the prefix is an arrow, or when the next non-space byte after the annotation is one of equals, comma, closing parenthesis, or colon. Unsafe (standalone) annotations are not removed; instead append a warning of the form: skipped standalone annotation at <path>:<line number>: "<the source line, stripped>" (line number is 1-based from the node start point).
- Trailing "# type:" comments are removed line by line: for each line that decodes, compute the byte range of the match; lines that fail to decode are skipped.
- If there is nothing to remove, or removal produces identical bytes, return a no-change result with any warnings attached. Otherwise write atomically: create a temp file in the same parent directory (prefix ".tmp_removeann_"), write the new bytes, chmod the temp file to the original file's permission bits (S_IMODE of its mode), then os.replace onto the target; on any failure remove the temp file if it exists and return "write error: <e>".
- main: if no .py files were found print "No .py files found." to stderr and return 1. Create a multiprocessing Pool of exactly 8 processes (regardless of --jobs); submit one apply_async per file with a callback collecting results; wait on each task; on KeyboardInterrupt print "Interrupted; terminating workers..." to stderr, terminate and join the pool, return 130. Report lines: "updated: <path>", "no-change: <path>", "error: <path> -> <message>"; then, if warnings exist, a "Warnings:" block with indented dash bullets; then a blank line and the summary line "Summary: processed=N updated=N no-change=N errors=N warnings=N". Return 0 when there were no errors, else 2.
- tree-sitter contracts used: Parser() with set_language(language), parser.parse(bytes) returning a tree with root_node; nodes expose type, children, start_byte, end_byte, start_point.

## Constraints

- Stdlib: argparse, collections.abc, dataclasses, fnmatch (fnmatchcase), os, pathlib, re, stat, sys, tempfile, multiprocessing (imported inside main is acceptable). Third-party pinned: tree_sitter (Parser), tspack and tree_sitter_languages (Python grammar source, one required).
- Keep the design: byte-offset editing on tree-sitter ranges (never line-based rewrites of untouched text), safety checks before deleting annotations, merged range deletion, temp-plus-replace atomic writes, fixed 8-worker pool with callbacks.
- Entrypoint: under if __name__ == "__main__", raise SystemExit(main()).
"""

from __future__ import annotations
import argparse
from collections.abc import Iterable
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import stat
import sys
import tempfile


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
    from tree_sitter import Parser

    try:
        import tspack

        PY_LANGUAGE = tspack.get_language("python")
    except (ImportError, LookupError):
        try:
            from tree_sitter_languages import get_language

            PY_LANGUAGE = get_language("python")
        except Exception as exc:
            raise RuntimeError(
                "Failed to load prebuilt Python grammar from tspack or tree_sitter_languages. "
                "Install 'tspack' (pip install tspack) or 'tree_sitter_languages' (pip install tree_sitter_languages)."
            ) from exc
except Exception as exc:
    raise RuntimeError("tree-sitter is required. Install with: pip install tree_sitter tspack") from exc
TYPE_COMMENT_RE = re.compile(r"\s*#\s*type\s*:\s*([^\n]*)$", flags=re.IGNORECASE)


@dataclass
class Result:
    path: Path
    changed: bool
    warnings: list[str]
    error: str | None


def _prev_nonspace(buf: bytes, i: int) -> int:
    j = i - 1
    while j >= 0 and buf[j] in b" \t\r":
        j -= 1
    return j


def _next_nonspace(buf: bytes, i: int) -> int:
    n = len(buf)
    j = i
    while j < n and buf[j] in b" \t\r":
        j += 1
    return min(n, j)


def _collect_annotation_nodes(root) -> list:
    stack = [root]
    ann_nodes = []
    while stack:
        node = stack.pop()
        if node.type == "annotation":
            ann_nodes.append(node)
        for c in node.children:
            stack.append(c)
    return ann_nodes


def _remove_ranges_from_bytes(src: bytes, ranges: list[tuple[int, int]]) -> bytes:
    if not ranges:
        return src
    ranges_sorted = sorted(ranges, key=lambda r: r[0])
    merged = []
    cur_s, cur_e = ranges_sorted[0]
    for s, e in ranges_sorted[1:]:
        if s <= cur_e:
            cur_e = max(cur_e, e)
        else:
            merged.append((cur_s, cur_e))
            cur_s, cur_e = s, e
    merged.append((cur_s, cur_e))
    out = bytearray(src)
    for s, e in reversed(merged):
        del out[s:e]
    return bytes(out)


def process_file(path_str: str) -> Result:
    p = Path(path_str)
    warnings: list[str] = []
    if not p.exists():
        return Result(p, False, warnings, f"not found")
    try:
        src_bytes = p.read_bytes()
    except Exception as e:
        return Result(p, False, warnings, f"read error: {e}")
    parser = Parser()
    parser.set_language(PY_LANGUAGE)
    try:
        tree = parser.parse(src_bytes)
    except Exception as e:
        return Result(p, False, warnings, f"parse error: {e}")
    root = tree.root_node
    ann_nodes = _collect_annotation_nodes(root)
    remove_ranges: list[tuple[int, int]] = []
    for node in ann_nodes:
        s = node.start_byte
        e = node.end_byte
        prev_i = _prev_nonspace(src_bytes, s)
        removed_prefix_start = s
        if prev_i >= 1 and src_bytes[prev_i - 1 : prev_i + 1] == b"->":
            removed_prefix_start = prev_i - 1
        elif prev_i >= 0 and src_bytes[prev_i] == ord(":"):
            removed_prefix_start = prev_i
        else:
            removed_prefix_start = s
        next_i = _next_nonspace(src_bytes, e)
        next_char = src_bytes[next_i : next_i + 1] if next_i < len(src_bytes) else b""
        safe_next = next_char in (b"=", b",", b")", b":")
        if src_bytes[removed_prefix_start : removed_prefix_start + 2] == b"->":
            safe = True
        else:
            safe = safe_next
        if not safe:
            line_start = src_bytes.rfind(b"\n", 0, s) + 1
            line_end = src_bytes.find(b"\n", e)
            if line_end == -1:
                line_end = len(src_bytes)
            snippet = src_bytes[line_start:line_end].decode(errors="replace").strip()
            warnings.append(f'skipped standalone annotation at {p}:{node.start_point[0] + 1}: "{snippet}"')
            continue
        remove_ranges.append((removed_prefix_start, e))
    type_comment_ranges: list[tuple[int, int]] = []
    for m in TYPE_COMMENT_RE.finditer(src_bytes.decode(errors="ignore")):
        pass
    lines = src_bytes.splitlines(keepends=True)
    offset = 0
    for ln in lines:
        try:
            text = ln.decode()
        except Exception:
            offset += len(ln)
            continue
        m = TYPE_COMMENT_RE.search(text)
        if m:
            byte_start = offset + len(text[: m.start(0)].encode())
            byte_end = offset + len(text[: m.end(0)].encode())
            type_comment_ranges.append((byte_start, byte_end))
        offset += len(ln)
    all_remove = remove_ranges + type_comment_ranges
    if not all_remove:
        return Result(p, False, warnings, None)
    new_bytes = _remove_ranges_from_bytes(src_bytes, all_remove)
    if new_bytes == src_bytes:
        return Result(p, False, warnings, None)
    try:
        parent = p.parent
        fd, tmp_path = tempfile.mkstemp(dir=str(parent), prefix=".tmp_removeann_")
        os.close(fd)
        with open(tmp_path, "wb") as f:
            f.write(new_bytes)
        st = p.stat()
        os.chmod(tmp_path, stat.S_IMODE(st.st_mode))
        os.replace(tmp_path, str(p))
        return Result(p, True, warnings, None)
    except Exception as e:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass
        return Result(p, False, warnings, f"write error: {e}")


def gather_py_files(paths: Iterable[str]) -> list[Path]:
    out: list[Path] = []
    provided = list(paths)
    if not provided:
        provided = ["."]
    for p in provided:
        path = Path(p)
        if path.is_file():
            if path.suffix == ".py":
                out.append(path.resolve())
        elif path.is_dir():
            for f in rglob(path, "*.py"):
                if f.is_file():
                    out.append(f.resolve())
        else:
            for f in Path(".").glob(p):
                if f.is_file() and f.suffix == ".py":
                    out.append(f.resolve())
    unique = sorted({p for p in out})
    return unique


def main(argv: list[str] | None = None) -> int:
    import multiprocessing as mp

    parser = argparse.ArgumentParser(description="Remove Python type annotations from .py files (in-place).")
    parser.add_argument("paths", nargs="*", help="Files or directories to process (default: .)")
    parser.add_argument(
        "--jobs", action="store_true", help="(ignored) pool size is fixed to 8 as required; flag kept for compatibility"
    )
    args = parser.parse_args(argv)
    files = gather_py_files(args.paths)
    if not files:
        print("No .py files found.", file=sys.stderr)
        return 1
    pool_size = 8
    pool = mp.Pool(processes=pool_size)
    results = []
    pending = []

    def _collect_result(res: Result):
        results.append(res)

    for f in files:
        a = pool.apply_async(process_file, args=(str(f),), callback=_collect_result)
        pending.append(a)
    for a in pending:
        try:
            a.wait()
        except KeyboardInterrupt:
            print("Interrupted; terminating workers...", file=sys.stderr)
            pool.terminate()
            pool.join()
            return 130
    pool.close()
    pool.join()
    changed = [r for r in results if r.changed and r.error is None]
    failed = [r for r in results if r.error]
    skipped = [r for r in results if (not r.changed) and (not r.error)]
    warnings = [w for r in results for w in r.warnings]
    for r in changed:
        print(f"updated: {r.path}")
    for r in skipped:
        print(f"no-change: {r.path}")
    for r in failed:
        print(f"error: {r.path} -> {r.error}")
    if warnings:
        print("\nWarnings:")
        for w in warnings:
            print("  -", w)
    print(
        f"\nSummary: processed={len(results)} updated={len(changed)} no-change={len(skipped)} errors={len(failed)} warnings={len(warnings)}"
    )
    return 0 if not failed else 2


if __name__ == "__main__":
    raise SystemExit(main())
