#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an AST-based extractor that splits Python sources into per-entity files: every class, top-level function and module-level uppercase constant is written to its own .py file under output/.

## Goal
Given files or directories on the command line (default "."), find Python scripts, parse each, and write output/classes/NAME.py, output/functions/NAME.py and output/const/NAME.py holding the original source segment of each entity. Same-named entities from later files overwrite earlier ones. Termux batch tool.

## Interface
- Constants: OUTPUT_DIR "output"; CLASSES_DIR, FUNCTIONS_DIR, CONST_DIR = output/classes, output/functions, output/const; EXCLUDE_DIRS = {"test", "tests", "examples", "output"}; WORKERS = 8.
- is_python_script(path: str) -> bool: True for .py names; otherwise True when the first line starts with "#!" and contains "python" case-insensitively; unreadable files are False.
- collect_files(inputs: list[str]) -> list[str]: existing files filtered through is_python_script; directories walked with os.walk pruning EXCLUDE_DIRS by name; missing inputs ignored.
- mark_parents(node, parent=None): sets a "_parent" attribute on every descendant AST node.
- is_constant_name(name: str) -> bool: name.isupper().
- extract_from_file(path: str) -> (path, classes, funcs, consts): three dicts mapping entity name to source text; unparsable files return empty dicts.
- write_entity(directory: str, name: str, src: str) -> None: writes directory/{sanitized name}.py where path separators in the name become underscores; content is src.rstrip() plus one trailing newline.
- main() -> None, exit 0.

## Behavior & Invariants
- No arguments means ["."]. No files found prints "No Python files found.".
- The three output directories are created (exist_ok) before processing; entities are extracted with a multiprocessing.Pool of WORKERS using imap_unordered.
- Extraction rules: every ast.ClassDef is captured; ast.FunctionDef only when not directly inside a ClassDef (methods skipped); module-level ast.Assign with exactly one Name target, or ast.AnnAssign with a Name target, whose name is all-uppercase, is captured as a constant; sources come from ast.get_source_segment.
- Summary prints "Scanned files : {n}", "Classes       : {n}", "Functions     : {n}", "Constants     : {n}" and "Outputs saved to: output".

## Constraints
- ; no __future__ import. stdlib only: ast, os, sys; multiprocessing imported lazily in main. No third-party deps.
- Entry: raise SystemExit(main()).
"""

import ast
import os
import sys


OUTPUT_DIR = "output"
CLASSES_DIR = os.path.join(OUTPUT_DIR, "classes")
FUNCTIONS_DIR = os.path.join(OUTPUT_DIR, "functions")
CONST_DIR = os.path.join(OUTPUT_DIR, "const")
EXCLUDE_DIRS = {"test", "tests", "examples", "output"}
WORKERS = 8


def is_python_script(path: str) -> bool:
    if path.endswith(".py"):
        return True
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            line = f.readline()
        return line.startswith("#!") and "python" in line.lower()
    except Exception:
        return False


def collect_files(inputs: list[str]) -> list[str]:
    files: list[str] = []
    for inp in inputs:
        if os.path.isfile(inp):
            if is_python_script(inp):
                files.append(inp)
        elif os.path.isdir(inp):
            for root, dirs, fnames in os.walk(inp):
                dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
                for fname in fnames:
                    p = os.path.join(root, fname)
                    if is_python_script(p):
                        files.append(p)
    return files


def mark_parents(node: ast.AST, parent=None):
    for child in ast.iter_child_nodes(node):
        setattr(child, "_parent", node)
        mark_parents(child, node)


def is_constant_name(name: str) -> bool:
    return name.isupper()


def extract_from_file(path: str):
    classes: dict[str, str] = {}
    funcs: dict[str, str] = {}
    consts: dict[str, str] = {}

    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            source = f.read()
        tree = ast.parse(source)
    except Exception:
        return path, classes, funcs, consts

    mark_parents(tree)

    for node in ast.walk(tree):
        parent = getattr(node, "_parent", None)

        if isinstance(node, ast.ClassDef):
            src = ast.get_source_segment(source, node)
            if src:
                classes[node.name] = src

        elif isinstance(node, ast.FunctionDef):
            if isinstance(parent, ast.ClassDef):
                continue
            src = ast.get_source_segment(source, node)
            if src:
                funcs[node.name] = src

        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            if not isinstance(parent, ast.Module):
                continue

            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                name = node.target.id
            else:
                continue

            if not is_constant_name(name):
                continue

            src = ast.get_source_segment(source, node)
            if src:
                consts[name] = src

    return path, classes, funcs, consts


def write_entity(directory: str, name: str, src: str) -> None:
    safe = name.replace(os.sep, "_").replace("/", "_")
    fpath = os.path.join(directory, safe + ".py")
    with open(fpath, "w", encoding="utf-8") as f:
        f.write(src.rstrip() + "\n")


def main():
    import multiprocessing as mp

    inputs = sys.argv[1:]
    if not inputs:
        inputs = ["."]

    files = collect_files(inputs)
    if not files:
        print("No Python files found.")
        return

    os.makedirs(CLASSES_DIR, exist_ok=True)
    os.makedirs(FUNCTIONS_DIR, exist_ok=True)
    os.makedirs(CONST_DIR, exist_ok=True)

    all_classes: dict[str, str] = {}
    all_funcs: dict[str, str] = {}
    all_consts: dict[str, str] = {}

    with mp.Pool(WORKERS) as pool:
        for _path, classes, funcs, consts in pool.imap_unordered(extract_from_file, files):
            all_classes.update(classes)
            all_funcs.update(funcs)
            all_consts.update(consts)

    for name, src in all_classes.items():
        write_entity(CLASSES_DIR, name, src)
    for name, src in all_funcs.items():
        write_entity(FUNCTIONS_DIR, name, src)
    for name, src in all_consts.items():
        write_entity(CONST_DIR, name, src)

    print(f"Scanned files : {len(files)}")
    print(f"Classes       : {len(all_classes)}")
    print(f"Functions     : {len(all_funcs)}")
    print(f"Constants     : {len(all_consts)}")
    print("Outputs saved to:", OUTPUT_DIR)


if __name__ == "__main__":
    raise SystemExit(main())
