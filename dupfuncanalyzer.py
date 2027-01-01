#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an analyzer that detects top-level Python functions duplicated across files by name and identical normalized body, dumps their sources into a shared module file, and can optionally strip every duplicate while inserting a shared import.

## Goal
Scan directories (default: current directory) for .py files, group top-level FunctionDef nodes by (name, normalized source), report functions that appear with identical bodies in two or more files, write their sources to repeated_functions.py, and, with --write, remove those duplicates from every affected file and add a shared import line at the top.

## Interface
- rglob(root, pattern="*", skip_dirs=None): os.scandir-based recursive matcher; never follows or matches symlinks; prunes skip_dirs names (default _RGLIB_SKIP_DIRS: .git .hg .svn __pycache__ .mypy_cache .pytest_cache .ruff_cache .tox .nox .venv venv env .env node_modules site-packages dist build target .idea .vscode .cache __pypackages__ .gradle); patterns containing a slash delegate to Path.rglob; OSError silently ends a branch.
- Constants: POOL_SIZE = 8; DEFAULT_OUTPUT_NAME = "repeated_functions.py"; IMPORT_MODULE_NAME = "dh".
- Type aliases: DefinitionKey = tuple[str, str]; DefinitionMap = dict[DefinitionKey, list[str]]; SourceMap = dict[DefinitionKey, str]; RepeatedItem = dict[str, Any].
- get_source(node: ast.AST, content: str) -> str: ast.get_source_segment(content, node) or "".
- normalize_source(source: str) -> str: strip outer whitespace and drop trailing whitespace on every line; empty input -> "".
- analyze_file(path: Path) -> dict[str, Any] with keys "definitions" and "source_map"; analyze_files(target_dirs: list[Path] | None = None) -> list[RepeatedItem]; save_dh_module(repeated: list[RepeatedItem], output_path: Path = Path(DEFAULT_OUTPUT_NAME)) -> None; refactor_file(path: Path, repeated: list[RepeatedItem]) -> None; apply_refactoring(repeated: list[RepeatedItem], target_dirs: list[Path] | None = None) -> None; main() -> None.
- CLI (description "Detect and refactor duplicate functions"): -w/--write (store_true, "Apply refactoring: remove duplicates and add imports"); positional paths (nargs "*", "Directories or files to process (default: current directory)").

## Behavior & Invariants
- analyze_file: read utf-8 and ast.parse; every failure yields an empty result (never raises). Only top-level FunctionDef nodes in the module body are considered (nested functions ignored). The key is (function name, normalized source); the path string is appended to that key's list, and the raw source is recorded once per key.
- analyze_files: rglob("*.py") per target directory, dropping any path containing a .git part; analysis fans out over a multiprocessing.Pool of 8 via apply_async and the per-file maps merge into shared maps. A function is repeated when its key maps to two or more distinct files; each RepeatedItem carries name, the raw source, the distinct-file count, and the deduplicated file list (set-derived, so member order is not deterministic). Items sort by count descending.
- save_dh_module writes each item's source followed by a blank line, joined and written utf-8 to repeated_functions.py; it runs even when nothing is repeated (producing an empty file).
- refactor_file: unreadable or unparsable files are skipped. For each top-level FunctionDef whose name matches a repeated item's name and whose normalized source equals the item's normalized source, the function is marked for removal and its name collected for the import. Marked functions are deleted by whole-line span (from lineno-1 through end_lineno), and a single line "from dh import name1, name2" (names sorted, comma-separated) is inserted immediately before the first non-blank, non-comment line (position 0 when the file has none). The file is rewritten only when at least one duplicate matched.
- apply_refactoring: the same file collection but excluding the dump file name and .git parts; removals fan out over a Pool of 8 with apply_async and all results are consumed before returning.
- main: analyze (cwd when no paths given), always save the dump, then either apply the refactoring and print "Saved {n} functions to repeated_functions.py", or print "Found {n} repeated functions. Saved to repeated_functions.py".

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Stdlib only: argparse, ast, collections (defaultdict), fnmatch, os, pathlib, typing; multiprocessing.Pool imported at point of use.

## Known Issues
The dump file is named repeated_functions.py while the inserted import references module dh; this mismatch is intentional in the surrounding toolchain and both names must be kept exactly as specified.
"""

from __future__ import annotations
import argparse
import ast
from collections import defaultdict
from fnmatch import fnmatchcase
import os
from pathlib import Path
from typing import Any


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


POOL_SIZE: int = 8
DEFAULT_OUTPUT_NAME: str = "repeated_functions.py"
IMPORT_MODULE_NAME: str = "dh"
DefinitionKey = tuple[str, str]
DefinitionMap = dict[DefinitionKey, list[str]]
SourceMap = dict[DefinitionKey, str]
RepeatedItem = dict[str, Any]


def get_source(node: ast.AST, content: str) -> str:
    return ast.get_source_segment(content, node) or ""


def normalize_source(source: str) -> str:
    if not source:
        return ""
    return "\n".join(line.rstrip() for line in source.strip().splitlines())


def analyze_file(path: Path) -> dict[str, Any]:
    definitions: defaultdict[DefinitionKey, list[str]] = defaultdict(list)
    source_map: SourceMap = {}
    try:
        content: str = path.read_text(encoding="utf-8")
        tree: ast.Module = ast.parse(content)
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                source: str = get_source(node, content)
                norm: str = normalize_source(source)
                key: DefinitionKey = (node.name, norm)
                definitions[key].append(str(path))
                if key not in source_map:
                    source_map[key] = source
    except Exception:
        pass
    return {"definitions": dict(definitions), "source_map": dict(source_map)}


def analyze_files(target_dirs: list[Path] | None = None) -> list[RepeatedItem]:
    from multiprocessing import Pool

    resolved_dirs: list[Path] = target_dirs if target_dirs else [Path.cwd()]
    py_files: list[Path] = []
    for target_dir in resolved_dirs:
        py_files.extend(rglob(target_dir, "*.py"))
    py_files = [f for f in py_files if ".git" not in f.parts]

    definitions: defaultdict[DefinitionKey, list[str]] = defaultdict(list)
    source_map: SourceMap = {}

    with Pool(processes=POOL_SIZE) as pool:
        async_results = [pool.apply_async(analyze_file, (f,)) for f in py_files]
        results: list[dict[str, Any]] = [r.get() for r in async_results]

    for result in results:
        result_defs: DefinitionMap = result["definitions"]
        result_sources: SourceMap = result["source_map"]
        for key, paths in result_defs.items():
            definitions[key].extend(paths)
        source_map.update(result_sources)

    repeated: list[RepeatedItem] = []
    for key, paths in definitions.items():
        unique_paths: list[str] = list(set(paths))
        if len(unique_paths) >= 2:
            repeated.append({
                "name": key[0],
                "source": source_map.get(key, ""),
                "count": len(unique_paths),
                "files": unique_paths,
            })
    repeated.sort(key=lambda x: x["count"], reverse=True)
    return repeated


def save_dh_module(repeated: list[RepeatedItem], output_path: Path = Path(DEFAULT_OUTPUT_NAME)) -> None:
    lines: list[str] = []
    for item in repeated:
        source: str = item["source"]
        lines.append(source)
        lines.append("")
    output_path.write_text("\n".join(lines), encoding="utf-8")


def refactor_file(path: Path, repeated: list[RepeatedItem]) -> None:
    try:
        content: str = path.read_text(encoding="utf-8")
        tree: ast.Module = ast.parse(content)
    except Exception:
        return

    imports_to_add: set[str] = set()
    lines: list[str] = content.splitlines(keepends=True)
    nodes_to_remove: list[ast.FunctionDef] = []

    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            for item in repeated:
                if node.name == item["name"]:
                    source: str = get_source(node, content)
                    if normalize_source(source) == normalize_source(item["source"]):
                        imports_to_add.add(item["name"])
                        nodes_to_remove.append(node)

    if not imports_to_add:
        return

    lines_to_keep: list[str] = []
    for i, line in enumerate(lines):
        skip: bool = False
        for node in nodes_to_remove:
            if node.lineno is not None and node.end_lineno is not None and node.lineno - 1 <= i < node.end_lineno:
                skip = True
                break
        if not skip:
            lines_to_keep.append(line)

    import_stmt: str = f"from {IMPORT_MODULE_NAME} import " + ", ".join(sorted(imports_to_add)) + "\n"
    insert_pos: int = 0
    for i, line in enumerate(lines_to_keep):
        if line.strip() and not line.strip().startswith("#"):
            insert_pos = i
            break
    lines_to_keep.insert(insert_pos, import_stmt)
    path.write_text("".join(lines_to_keep), encoding="utf-8")


def apply_refactoring(repeated: list[RepeatedItem], target_dirs: list[Path] | None = None) -> None:
    from multiprocessing import Pool

    resolved_dirs: list[Path] = target_dirs if target_dirs else [Path.cwd()]
    py_files: list[Path] = []
    for target_dir in resolved_dirs:
        py_files.extend(rglob(target_dir, "*.py"))
    py_files = [f for f in py_files if ".git" not in f.parts and f.name != DEFAULT_OUTPUT_NAME]

    with Pool(processes=POOL_SIZE) as pool:
        async_results = [pool.apply_async(refactor_file, (f, repeated)) for f in py_files]
        for r in async_results:
            r.get()


def main() -> None:
    parser = argparse.ArgumentParser(description="Detect and refactor duplicate functions")
    parser.add_argument(
        "-w", "--write", action="store_true", help="Apply refactoring: remove duplicates and add imports"
    )
    parser.add_argument("paths", nargs="*", help="Directories or files to process (default: current directory)")
    args = parser.parse_args()

    target_dirs: list[Path] | None = [Path(p) for p in args.paths] if args.paths else None
    repeated: list[RepeatedItem] = analyze_files(target_dirs)
    save_dh_module(repeated)

    if args.write:
        apply_refactoring(repeated, target_dirs)
        print(f"Saved {len(repeated)} functions to {DEFAULT_OUTPUT_NAME}")
    else:
        print(f"Found {len(repeated)} repeated functions. Saved to {DEFAULT_OUTPUT_NAME}")


if __name__ == "__main__":
    raise SystemExit(main())
