#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a docstring-to-Markdown extractor that writes a {cwdname}_doc tree of .md files for a project's Python files, using a bounded spawn-based process pool.

## Goal
Collect module, function, and class docstrings from Python files and write one Markdown file per module under BASE_DIR = "<current-directory-name>_doc" inside the current directory. Command-line arguments are explicit file paths; with none, all .py, .pyi, .pyx, and .pxd files below the current directory are used (dh.get_files with that extension list).

## Interface
Module level: cwd = Path.cwd(), cwdname = cwd.name, BASE_DIR = Path(f"{cwdname}_doc").
- format_markdown(module_name: str, module_doc: str, functions, classes) -> str: "# Module `{name}`", then when present "## Module Doc" with the doc, "## Functions" with "### `{fn}()`" plus each doc, "## Classes" with "### `{cls}`" plus each doc; parts joined by newlines, stripped, exactly one trailing newline; empty sections omitted.
- extract_ast_docs(src: str) -> (module_doc, functions, classes): ast.parse failure returns ("", [], []); docstrings come from ast.get_docstring, dedented (textwrap.dedent) and stripped; functions (FunctionDef and AsyncFunctionDef) and classes (ClassDef) are listed in ast.walk order only when their docstring is non-empty.
- extract_from_file(py_path: str) -> tuple or None: an unreadable file or a module with no documentation at all returns None; otherwise the 3-tuple. (Its annotation claims a 5-tuple; the real contract is the 3-tuple or None.)
- extract_from_importable(name: str) -> tuple or None: import via importlib and run extract_ast_docs on inspect.getsource; when that fails, fall back to inspect.getdoc(module) as the module doc with empty lists; None when nothing is obtainable.
- module_to_md_paths(name: str) -> (folder, file): BASE_DIR joined with the dotted name's parent parts; the last part becomes .md.
- file_to_md_paths(py_file: str, root: str) -> (folder, file): the path relative to root with .py replaced by .md, placed under BASE_DIR; prints the outfile and blocks on input("press any key to continue...") for every file.
- save_markdown(folder: str, path: str, content: str) -> None: mkdir parents as needed; an existing target is set aside via dh.unique_path; write UTF-8.
- process_importable_task(name) and process_file_task(py_file): print progress, extract, compute paths, format, save; process_file_task derives the dotted module name from the path relative to the current directory.
- main() -> None. Entry: raise SystemExit(main()).

## CLI contract
No argparse: sys.argv[1:] entries become candidate paths, otherwise the auto-discovered set. Prints "processing {n} files". BASE_DIR is created if missing first. multiprocessing.get_context("spawn").Pool(8): apply_async per file with a sliding deque window holding at most 32 outstanding results (the oldest result's .get() runs when the window exceeds 32), then drains the rest.

## Constraints
; from __future__ import annotations. Stdlib: ast, collections (deque), importlib, pathlib, sys, textwrap (dedent), plus lazy imports of inspect and multiprocessing. Third-party: dh (get_files(cwd, ext=[...]) returning the extension-filtered file list; unique_path(path)).
"""

from __future__ import annotations
import ast
from collections import deque
import importlib
from pathlib import Path
import sys
from textwrap import dedent

from dh import get_files, unique_path


cwd = Path.cwd()
cwdname = cwd.name
BASE_DIR = Path(f"{cwdname}_doc")


def format_markdown(module_name: str, module_doc: str, functions, classes) -> str:
    parts = [f"# Module `{module_name}`\n"]
    if module_doc:
        parts.extend(("## Module Doc\n", module_doc + "\n"))
    if functions:
        parts.append("## Functions\n")
        for name, doc in functions:
            parts.extend((f"### `{name}()`\n", doc + "\n"))
    if classes:
        parts.append("## Classes\n")
        for name, doc in classes:
            parts.extend((f"### `{name}`\n", doc + "\n"))
    return "\n".join(parts).strip() + "\n"


def extract_ast_docs(src: str) -> tuple[str, list, list]:
    try:
        tree = ast.parse(src)
    except Exception:
        return ("", [], [])
    module_doc = dedent(ast.get_docstring(tree) or "").strip()
    functions = []
    classes = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            doc = ast.get_docstring(node) or ""
            doc = dedent(doc).strip()
            if doc:
                functions.append((node.name, doc))
        elif isinstance(node, ast.ClassDef):
            doc = ast.get_docstring(node) or ""
            doc = dedent(doc).strip()
            if doc:
                classes.append((node.name, doc))
    return (module_doc, functions, classes)


def extract_from_file(py_path: str) -> tuple[str, str, str, list, list]:
    try:
        src = Path(py_path).read_text(encoding="utf-8")
    except Exception:
        return None
    module_doc, functions, classes = extract_ast_docs(src)
    if not module_doc and not functions and not classes:
        return None
    return (module_doc, functions, classes)


def extract_from_importable(name: str):
    import inspect

    try:
        module = importlib.import_module(name)
    except Exception:
        return None
    try:
        src = inspect.getsource(module)
        return extract_ast_docs(src)
    except Exception:
        doc = dedent(inspect.getdoc(module) or "").strip()
        if not doc:
            return None
        return (doc, [], [])


def module_to_md_paths(name: str) -> tuple[str, str]:
    parts = name.split(".")
    folder = BASE_DIR.joinpath(*parts[:-1])
    filename = f"{parts[-1]}.md"
    return (str(folder), str(folder / filename))


def file_to_md_paths(py_file: str, root: str) -> tuple[str, str]:
    rel = Path(py_file).relative_to(root)
    parts = list(rel.parts)
    parts[-1] = parts[-1].replace(".py", ".md")
    outfile = BASE_DIR.joinpath(*parts)
    print(outfile)
    input("press any key to continue...")
    return (str(outfile.parent), str(outfile))


def save_markdown(folder: str, path: str, content: str) -> None:
    folderpath = Path(folder)
    if not folderpath.exists():
        folderpath.mkdir(parents=True, exist_ok=True)
    outpath = Path(path)
    if outpath.exists():
        outpath = unique_path(outpath)
    outpath.write_text(content, encoding="utf-8")


def process_importable_task(name: str) -> None:
    print(f"processing module {name}")
    result = extract_from_importable(name)
    if not result:
        return
    module_doc, functions, classes = result
    folder, out_path = module_to_md_paths(name)
    md = format_markdown(name, module_doc, functions, classes)
    save_markdown(folder, out_path, md)


def process_file_task(py_file) -> None:
    path = Path(py_file)
    root = str(path.parent)
    print(f"processing file {path.name} from {path.parent.name}")
    result = extract_from_file(str(py_file))
    if not result:
        return
    module_doc, functions, classes = result
    rel = path.resolve().relative_to(Path.cwd().resolve())
    module_name = ".".join(rel.with_suffix("").parts)
    folder, out_path = file_to_md_paths(py_file, root)
    md = format_markdown(module_name, module_doc, functions, classes)
    save_markdown(folder, out_path, md)


def main() -> None:
    from multiprocessing import get_context

    if not BASE_DIR.exists():
        BASE_DIR.mkdir(exist_ok=True)
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = [Path(arg) for arg in args] if args else get_files(cwd, ext=[".py", ".pyi", ".pyx", ".pxd"])
    print(f"processing {len(files)} files")
    with get_context("spawn").Pool(8) as pool:
        pending = deque()
        for f in files:
            pending.append(pool.apply_async(process_file_task, (f,)))
            if len(pending) > 32:
                pending.popleft().get()
        while pending:
            pending.popleft().get()


if __name__ == "__main__":
    raise SystemExit(main())
