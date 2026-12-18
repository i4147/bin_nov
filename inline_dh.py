#!/data/data/com.termux/files/usr/bin/env python
"""
inline_dh.py — inline names imported from a package (default: dh) into a Python file.

USAGE:
    python inline_dh.py target.py [--pkg dh] [-o out.py]

What it does:
  1. Parses target.py with `ast`.
  2. Finds `from <pkg> import a, b, c` (and `from <pkg>.sub import x`).
  3. Locates the installed package via importlib, reads its source.
  4. Extracts the top-level defs/classes/assignments for those names.
  5. Also pulls any names those defs reference from the same package (transitive
     closure) — recursively, until no new names are needed.
  6. Removes the `from <pkg> import ...` lines and inserts the extracted source
     right after the last top-level import (so stdlib imports stay on top).
  7. Writes result to stdout, or to -o if given.

Caveats:
  * Only handles top-level names (no attributes like `from dh import a.b`).
  * Assumes the package source is plain Python (not C extensions / __init__
    re-exports without source — those fall back to inspecting the module file
    via `inspect.getsource`).
  * Preserves decorators, docstrings, and multi-line signatures.
  * Does NOT rewrite internal references (e.g. `dh._helper()`); if a function
    body references `dh.foo`, it stays as-is — you'd need `--rewrite-pkg`
    for that (not implemented, noted below).
"""

import argparse
import ast
import importlib
import importlib.util
import inspect
import sys
import textwrap
from pathlib import Path


def find_pkg_source(pkg_name: str) -> Path:
    """Return path to the __init__.py (or .py file) for a top-level package."""
    spec = importlib.util.find_spec(pkg_name)
    if spec is None:
        raise SystemExit(f"error: package '{pkg_name}' not found on sys.path")
    if spec.submodule_search_locations:
        init = Path(list(spec.submodule_search_locations)[0]) / "__init__.py"
        if init.exists():
            return init
        # fallback: try any .py in the package dir
        for p in Path(list(spec.submodule_search_locations)[0]).glob("*.py"):
            return p
        raise SystemExit(f"error: no source file found for package '{pkg_name}'")
    if spec.origin and Path(spec.origin).suffix == ".py":
        return Path(spec.origin)
    raise SystemExit(f"error: '{pkg_name}' is a compiled extension; source inlining not supported")


def read_module_source(pkg_name: str, submodule: str | None = None) -> tuple[str, Path]:
    full = pkg_name if not submodule else f"{pkg_name}.{submodule}"
    spec = importlib.util.find_spec(full)
    if spec is None:
        raise SystemExit(f"error: module '{full}' not found")
    if not spec.origin or Path(spec.origin).suffix != ".py":
        # might be a package __init__ or a re-export; try to get source
        try:
            mod = importlib.import_module(full)
            return inspect.getsource(mod), Path(mod.__file__)
        except Exception as e:
            raise SystemExit(f"error: cannot read source of '{full}': {e}")
    p = Path(spec.origin)
    return p.read_text(encoding="utf-8"), p


def index_top_level(source: str) -> dict[str, tuple[str, ast.AST]]:
    """
    Return {name: (source_segment, node)} for top-level
    def / async def / class / simple assignment / annotated assignment.
    """
    tree = ast.parse(source)
    lines = source.splitlines(keepends=True)
    out: dict[str, tuple[str, ast.AST]] = {}

    def segment(node: ast.AST) -> str:
        start = node.lineno - 1
        # include decorators
        if hasattr(node, "decorator_list") and node.decorator_list:
            start = min(d.lineno for d in node.decorator_list) - 1
        end = node.end_lineno  # 1-based inclusive -> slice end is fine
        return "".join(lines[start:end])

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out[node.name] = (segment(node), node)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    out[t.id] = (segment(node), node)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            out[node.target.id] = (segment(node), node)
    return out


def referenced_names(node: ast.AST) -> set[str]:
    """Names that appear as bare Name loads inside node (excluding the def/class name)."""
    used = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
            used.add(sub.id)
    return used


def collect_imports(tree: ast.AST, pkg: str) -> list[dict]:
    """
    Find all `from <pkg>[.sub] import ...` statements at any nesting level
    (we only care about module level typically, but keep it general).
    Returns list of dicts: {node, module_full, names: [(name, asname)]}
    """
    results = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            mod = node.module
            if mod == pkg or mod.startswith(pkg + "."):
                results.append({
                    "node": node,
                    "module_full": mod,
                    "names": [(a.name, a.asname) for a in node.names],
                })
    return results


def extract_closure(pkg: str, wanted: list[tuple[str, str | None]]) -> tuple[str, set[str]]:
    """
    wanted: list of (name, submodule_or_None) where submodule is the part after pkg.
    Returns (concatenated_source, set_of_top_level_names_emitted).
    """
    # group by submodule
    by_mod: dict[str | None, list[str]] = {}
    for name, sub in wanted:
        by_mod.setdefault(sub, []).append(name)

    emitted_names: set[str] = set()
    chunks: list[str] = []

    for sub, names in by_mod.items():
        full = pkg if sub is None else f"{pkg}.{sub}"
        src, path = read_module_source(pkg, sub)
        index = index_top_level(src)

        queue = list(names)
        seen = set()
        while queue:
            name = queue.pop(0)
            if name in seen or name in emitted_names:
                continue
            seen.add(name)
            if name not in index:
                print(
                    f"warning: '{name}' not found as top-level def in {path}",
                    file=sys.stderr,
                )
                continue
            seg, node = index[name]
            # find transitive deps referenced by this node that exist in same module
            for ref in referenced_names(node):
                if ref in index and ref not in emitted_names and ref not in seen:
                    queue.append(ref)
            emitted_names.add(name)
            chunks.append(f"# --- inlined from {pkg}: {name} ({path.name}) ---\n{seg.rstrip()}\n")

    return "\n".join(chunks), emitted_names


def inline_file(target: Path, pkg: str, out_path: Path | None) -> str:
    src = target.read_text(encoding="utf-8")
    tree = ast.parse(src)
    lines = src.splitlines(keepends=True)

    imports = collect_imports(tree, pkg)
    if not imports:
        print(f"no 'from {pkg} import ...' found in {target}", file=sys.stderr)
        return src

    # Build wanted list
    wanted: list[tuple[str, str | None]] = []
    remove_line_ranges: list[tuple[int, int]] = []  # 0-based [start, end)
    for imp in imports:
        node = imp["node"]
        sub = None
        if imp["module_full"] != pkg:
            sub = imp["module_full"][len(pkg) + 1 :]
        for name, asname in imp["names"]:
            wanted.append((name, sub))
            if asname and asname != name:
                print(
                    f"warning: 'from {pkg} import {name} as {asname}' — "
                    f"alias not rewritten; inlined def keeps name '{name}'",
                    file=sys.stderr,
                )
        remove_line_ranges.append((node.lineno - 1, node.end_lineno))

    inlined, emitted = extract_closure(pkg, wanted)

    # Merge remove ranges
    remove_line_ranges.sort()
    merged: list[tuple[int, int]] = []
    for s, e in remove_line_ranges:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))

    # Find insertion point: after last top-level Import/ImportFrom in remaining lines
    keep = []
    ri = 0
    for i, line in enumerate(lines):
        while ri < len(merged) and i >= merged[ri][1]:
            ri += 1
        if ri < len(merged) and merged[ri][0] <= i < merged[ri][1]:
            continue
        keep.append(line)

    # Recompute insertion point: find last top-level import in remaining source
    try:
        kept_tree = ast.parse("".join(keep))
    except SyntaxError:
        kept_tree = None
    insert_at = 0
    if kept_tree:
        for node in kept_tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                insert_at = node.end_lineno  # 1-based, so index after this
            else:
                break

    kept_lines = keep
    header = (
        f"\n# === inlined from {pkg} (auto-generated by inline_dh.py) ===\n"
        f"{inlined}\n"
        f"# === end inlined from {pkg} ===\n\n"
    )
    result_lines = kept_lines[:insert_at] + [header] + kept_lines[insert_at:]
    result = "".join(result_lines)

    # sanity check
    try:
        ast.parse(result)
    except SyntaxError as e:
        print(f"warning: result failed to parse: {e}", file=sys.stderr)
        print("        writing anyway; inspect manually.", file=sys.stderr)

    if out_path:
        out_path.write_text(result, encoding="utf-8")
        print(f"wrote {out_path}", file=sys.stderr)
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("target", type=Path, help="Python file to inline into")
    ap.add_argument("--pkg", default="dh", help="package name to inline from (default: dh)")
    ap.add_argument("-o", "--output", type=Path, default=None, help="output file (default: stdout)")
    args = ap.parse_args()
    result = inline_file(args.target, args.pkg, args.output)
    if args.output is None:
        sys.stdout.write(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
