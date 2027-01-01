#!/data/data/com.termux/files/usr/bin/env python
"""exnodes — extract top-level nodes from Python files, per folder.

Consolidates the former ex_* extractors (ex_class, ex_func, ex_ex,
ex_comments, eximports2) with the tree-sitter engine replaced by the
stdlib `ast` + `tokenize`:

    exnodes.py class            # all top-level classes -> output/<folder>/imports.py
    exnodes.py func             # ... functions
    exnodes.py docstring        # ... module/function/class docstrings
    exnodes.py comment          # ... every comment
    exnodes.py import           # ... import statements (with --headers, eximports2 mode)

Hidden directories, site-packages trees and the output dir are skipped,
exactly like the originals.
"""

from __future__ import annotations

import argparse
import ast
import io
import sys
import tokenize
from pathlib import Path

from novutil import rglob

KINDS = ("class", "func", "docstring", "comment", "import")
OUT_DIR = Path("output")


def file_nodes(path: Path, kind: str) -> list[str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    if kind in ("class", "func", "import"):
        wanted = {
            "class": ast.ClassDef,
            "func": (ast.FunctionDef, ast.AsyncFunctionDef),
            "import": (ast.Import, ast.ImportFrom),
        }[kind]
        return [ast.get_source_segment(text, n) or "" for n in tree.body if isinstance(n, wanted)]
    if kind == "docstring":
        chunks = []
        for node in [
            tree,
            *[n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))],
        ]:
            doc = ast.get_docstring(node, clean=False)
            if doc is not None:
                chunks.append(doc)
        return chunks
    if kind == "comment":
        out = []
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT:
                out.append(tok.string)
        return out
    return []


def collect(root: Path, kind: str, headers: bool) -> dict[Path, tuple[str, int]]:
    """Return {folder: (joined_text, file_count)} for folders with matches."""
    by_folder: dict[Path, list[str]] = {}
    counts: dict[Path, int] = {}
    for py in sorted(rglob(root, "*.py")):
        rel = py.relative_to(root) if py.is_relative_to(root) else py
        if any(part.startswith(".") for part in rel.parts):
            continue
        if "site-packages" in rel.parts or "output" in rel.parts[:1]:
            continue
        try:
            chunks = file_nodes(py, kind)
        except (OSError, UnicodeDecodeError) as exc:
            if headers:
                print(f"\u26a0\ufe0f  Error processing {py}: {exc}")
            continue
        if not chunks:
            continue
        folder = py.parent
        if headers:
            block = f"# === {py.name} ===\n" + "\n".join(chunks)
        else:
            block = "\n".join(chunks)
        by_folder.setdefault(folder, []).append(block)
        counts[folder] = counts.get(folder, 0) + 1
    result = {}
    for folder, blocks in by_folder.items():
        text = "\n\n".join(blocks)
        if headers:
            text = f"# Auto-generated imports file for folder: {folder}\n" + text
        result[folder] = (text, counts[folder])
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="exnodes", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("kind", choices=KINDS, help="what to extract")
    ap.add_argument("root", nargs="?", default=".", help="root to scan (default: cwd)")
    ap.add_argument("--headers", action="store_true", help="eximports2 mode: per-file headers and verbose output")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    OUT_DIR.mkdir(exist_ok=True)
    found = collect(root, args.kind, args.headers)
    for folder, (text, count) in sorted(found.items()):
        rel_folder = folder.relative_to(root) if folder.is_relative_to(root) else folder
        out_file = OUT_DIR / rel_folder / "imports.py"
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(text, encoding="utf-8")
        if args.headers:
            print(f"\u2705 saved: {out_file} ({count} files)")
    if args.headers:
        print(f"\n\U0001f4a1 Done! Processed {sum(c for _, c in found.values())} files in {len(found)} folder(s)")
        print(f"\U0001f4c1 Folders: {', '.join(sorted(str(f) for f in found))}")
    else:
        print(f"\n\U0001f389 Done! Processed {len(found)} folder(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
