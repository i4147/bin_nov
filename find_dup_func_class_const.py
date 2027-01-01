#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a recursive duplicate-definition detector for top-level functions, classes, and constants across a Python tree, with an optional consolidation mode that moves duplicates into dh.py and replaces them with a from-dh import.

## Goal
Scan *.py files under the current directory (excluding the script itself and dh.py), parse each in a CPU-count-sized process pool, and key definitions by kind, name, and exact source text via ast.unparse. Report definitions occurring verbatim in more than one file. Without -m this is analysis only. With -m, each duplicated source block is appended to dh.py (validated by ast.parse before writing) and every affected file is rewritten with the duplicate removed and an import of that name from dh inserted.

## Interface
- _RGLIB_SKIP_DIRS standard skip set; rglob(root, pattern="*", skip_dirs=None) scandir-based recursive matcher (no symlink following, prune skip_dirs, swallow OSError, delegate slashed patterns).
- parse_file_definitions(path: Path) -> dict: empty dict on any read or parse failure; otherwise maps key -> (str(path), {"name", "type", "node"}) for top-level FunctionDef and AsyncFunctionDef (type "function"), ClassDef ("class"), and Assign nodes with a single Name target ("constant").
- modify_affected_file(path_str: str, obj_name: str, obj_type: str, raw_obj_code: str) -> str: parse the file; drop the first top-level node of the matching kind whose name and unparsed source equal the arguments; when nothing matched return the original source unchanged; otherwise insert an ast.ImportFrom of module "dh" importing obj_name at the head of the module body, unparse, and re-parse the result as validation before returning it.
- main() -> None.

CLI: -m/--move store_true with help text about consolidating duplicate code blocks into dh.py and updating files with the required imports.

## Behavior & Invariants
- Progress lines: "No Python files found to scan." when the tree yields nothing; "Scanning {n} files concurrently..."; ProcessPoolExecutor sized by os.cpu_count() (fallback 1); results merged into a registry keyed by definition key.
- No duplicates -> a celebratory "Success! No repeated functions, classes, or constants were detected." line and stop.
- Duplicates -> "Detected {n} repeated structural definitions:" then per key "[{KIND}] '{name}' is repeated in {k} files:" with "   -> {file}" lines.
- Consolidation (-m): print "Processing Consolidation (-m flag active)..."; new dh.py content is the existing content plus two newlines plus the duplicate blocks joined by blank lines; a parse failure aborts with "Aborted: Merged definitions inside dh.py failed AST parsing logic: {e}" and exit 1, otherwise "Extracted duplicate definitions safely written to: {dh_path}". Each affected file is then rewritten for every duplicate object it contains, printing "In-place code updated & verified: {file}" per success or "Failed to parse or modify file safely {file}: {e}. Skipping structural changes." per failure; the run ends with "Refactor complete. Adjusted and verified {n} files."

## Known Issues
- The source's per-file rewrite loop re-reads the file from disk on every call while deferring the write until after the loop, so when one file contains several duplicated objects only the last removal survived. Specified behavior: every removal for a file must be applied cumulatively (thread the updated source through successive calls or persist between them) so all duplicated objects in a file are replaced and each gets its import.
- Inserting the import at body index 0 can precede a module docstring; acceptable, but the rewritten source must still parse (validated).

## Constraints
Stdlib argparse, ast, collections, fnmatch, os, pathlib, sys, concurrent.futures. No third-party modules.  and from __future__ import annotations required.
"""

from __future__ import annotations
import argparse
import ast
from collections import defaultdict
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys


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


def parse_file_definitions(path: Path) -> dict:
    definitions = {}
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
    except Exception:
        return {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            node_key = ("function", node.name, ast.unparse(node))
            definitions[node_key] = {"name": node.name, "type": "function", "node": node}
        elif isinstance(node, ast.ClassDef):
            node_key = ("class", node.name, ast.unparse(node))
            definitions[node_key] = {"name": node.name, "type": "class", "node": node}
        elif isinstance(node, ast.Assign):
            if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
                node_key = ("constant", name, ast.unparse(node))
                definitions[node_key] = {"name": name, "type": "constant", "node": node}
    return {node_key: (str(path), data) for node_key, data in definitions.items()}


def modify_affected_file(path_str: str, obj_name: str, obj_type: str, raw_obj_code: str) -> str:
    path = Path(path_str)
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    new_body = []
    removed = False
    for node in tree.body:
        if obj_type in ("function", "class") and isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
        ):
            if node.name == obj_name and ast.unparse(node) == raw_obj_code:
                removed = True
                continue
        elif obj_type == "constant" and isinstance(node, ast.Assign):
            if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                if node.targets[0].id == obj_name and ast.unparse(node) == raw_obj_code:
                    removed = True
                    continue
        new_body.append(node)
    if not removed:
        return source
    import_node = ast.ImportFrom(module="dh", names=[ast.alias(name=obj_name, asname=None)], level=0)
    new_body.insert(0, import_node)
    tree.body = new_body
    modified_source = ast.unparse(tree)
    ast.parse(modified_source)
    return modified_source


def main():
    import concurrent.futures

    parser = argparse.ArgumentParser(
        description="Recursively find and consolidate duplicate functions, classes, and constants."
    )
    parser.add_argument(
        "-m",
        "--move",
        action="store_true",
        help="Consolidate duplicate code blocks into dh.py and update files with required imports.",
    )
    args = parser.parse_args()
    current_dir = Path(".")
    dh_path = current_dir / "dh.py"
    script_path = Path(__file__).resolve()
    py_files = [
        f for f in rglob(current_dir, "*.py") if f.resolve() != script_path and f.resolve() != dh_path.resolve()
    ]
    if not py_files:
        print("🔍 No Python files found to scan.")
        return
    print(f"🔍 Scanning {len(py_files)} files concurrently...")
    global_registry = defaultdict(list)
    cpu_cores = os.cpu_count() or 1
    with concurrent.futures.ProcessPoolExecutor(max_workers=cpu_cores) as executor:
        futures = {executor.submit(parse_file_definitions, f): f for f in py_files}
        for future in concurrent.futures.as_completed(futures):
            file_defs = future.result()
            for node_key, (path_str, data) in file_defs.items():
                global_registry[node_key].append((path_str, data))
    duplicates = {k: v for k, v in global_registry.items() if len(v) > 1}
    if not duplicates:
        print("🎉 Success! No repeated functions, classes, or constants were detected.")
        return
    print(f"⚠️  Detected {len(duplicates)} repeated structural definitions:\n")
    dh_additions = []
    files_to_update = defaultdict(list)
    for (obj_type, obj_name, raw_code), occurrences in duplicates.items():
        files_listed = [occ[0] for occ in occurrences]
        print(f"[{obj_type.upper()}] '{obj_name}' is repeated in {len(files_listed)} files:")
        for f in files_listed:
            print(f"   -> {f}")
        print()
        if args.move:
            dh_additions.append(raw_code)
            for f_str, _ in occurrences:
                files_to_update[f_str].append((obj_name, obj_type, raw_code))
    if args.move:
        print("🛠️  Processing Consolidation (-m flag active)...")
        existing_dh_content = ""
        if dh_path.exists():
            existing_dh_content = dh_path.read_text(encoding="utf-8")
        new_dh_content = existing_dh_content + "\n\n" + "\n\n".join(dh_additions)
        try:
            ast.parse(new_dh_content)
            dh_path.write_text(new_dh_content, encoding="utf-8")
            print(f"✅ Extracted duplicate definitions safely written to: {dh_path}")
        except Exception as e:
            print(f"❌ Aborted: Merged definitions inside dh.py failed AST parsing logic: {e}")
            sys.exit(1)
        updated_count = 0
        for file_str, objects in files_to_update.items():
            try:
                current_path = Path(file_str)
                updated_source = current_path.read_text(encoding="utf-8")
                for obj_name, obj_type, raw_code in objects:
                    updated_source = modify_affected_file(file_str, obj_name, obj_type, raw_code)
                current_path.write_text(updated_source, encoding="utf-8")
                print(f"✅ In-place code updated & verified: {file_str}")
                updated_count += 1
            except Exception as e:
                print(f"❌ Failed to parse or modify file safely {file_str}: {e}. Skipping structural changes.")
        print(f"\n📊 Refactor complete. Adjusted and verified {updated_count} files.")


if __name__ == "__main__":
    raise SystemExit(main())
