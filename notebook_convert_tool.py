#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Jupyter notebook conversion CLI for Termux with five subcommands that export notebooks to scripts or Markdown, rebuild notebooks from scripts, strip notebook outputs, and turn Markdown documents into notebooks — all writes atomic and batch failures non-fatal.

## Goal

Round-trip .ipynb files with plain-text artifacts on an Android/Termux machine: notebooks become importable .py scripts (with magic handling and optional import hoisting or main-wrapping) or Markdown files; scripts become fresh nbformat 4.5 notebooks split into cells; notebook outputs and execution counts can be cleared in place; Markdown with fenced code blocks becomes a notebook.

## Interface

Type alias `Cell = dict[str, object]`. Constants: `MAGIC_PREFIXES` = tuple of "%", "!", "%%" (a line whose leading whitespace is stripped and then starts with any of these is a magic/shell line); `CELL_MARKER`, a line-anchored pattern matching cell-marker comment lines of the form "# %%" with anything following; `CODE_FENCE`, a DOTALL pattern capturing fenced code blocks labeled python, py, shell, bash or sh; `_RGLIB_SKIP_DIRS` heavy-directory skip set.

Functions:
- `load_notebook(path: Path) -> dict[str, object]`: JSON-parse UTF-8 content; raise ValueError ("not a notebook (no 'cells' list): <path>") unless the result is a dict holding a list under "cells".
- `save_notebook(notebook, path: Path) -> None`: `dh.atomic_write(path, json.dumps(notebook, indent=1, ensure_ascii=False) + newline, encoding="utf-8")`.
- `cell_source(cell: Cell) -> str`: join list-form source parts, else stringify.
- `new_notebook(cells: list[Cell]) -> dict[str, object]`: nbformat 4, nbformat_minor 5, python3 kernelspec metadata.
- `code_cell(source) / md_cell(source) -> Cell`: with an id of "cell-" plus an eight-digit zero-padded hash of the source modulo one hundred million; code cells carry null execution_count and empty outputs.
- `find_files(inputs: Sequence[Path], suffix: str) -> list[Path]`: roots default to cwd; directories are searched with the scandir-based rglob for the suffixed pattern, file inputs pass through; anything under an .ipynb_checkpoints directory is excluded; deduplicated and sorted.
- `strip_magics(source: str, mode: str) -> str`: mode "comment" prefixes magic/shell lines with a "# [MAGIC] " marker, "drop" deletes them, "keep" leaves them.
- `notebook_to_py(notebook, hoist: bool, wrap_main: bool, magic_mode: str) -> str`; `notebook_to_md(notebook) -> str`; `split_py(code: str, mode: str) -> list[str]`; `md_to_cells(text: str) -> list[Cell]`; `run_each(files, dest_of, convert) -> int`; `strip_one(job: tuple[Path, bool]) -> tuple[Path, bool, str]` (top-level, picklable); command handlers `cmd_to_py`, `cmd_to_md`, `cmd_to_ipynb`, `cmd_strip`, `cmd_meta_to_ipynb` (each -> int); `build_parser() -> argparse.ArgumentParser`; `main(argv: Sequence[str] | None = None) -> int` (dispatch via `args.handler`).

## Behavior and Invariants

CLI (subcommands required; prog default): `to-py [paths]` with `-H/--hoist-imports` and `-w/--wrap-main` (both store_true) and `-m/--magics` choices comment/drop/keep default comment; `to-md [paths]`; `to-ipynb <paths...>` (nargs "+") with `-o/--output` (single-file output name, used when exactly one input path is given) and `-s/--split` choices auto/single/blank default auto; `strip [paths] [-n/--dry-run]`; `meta-to-ipynb <input> [-o/--output]`. Destination files default to a sibling with the swapped suffix (.py, .md, .ipynb).

to-py export: markdown cells become comment blocks (each line prefixed "# ", trailing whitespace stripped) followed by a blank line; code cells are magic-processed. With hoisting, lines starting with "import " or "from " and lines starting with "os.environ" or "sys.path" are pulled to the top (order preserved, duplicates removed via an ordered-dedup), while lines containing the marker "!nb2py" are dropped; a header of the deduped imports plus two newlines precedes the body. With main-wrapping, the body (blank lines left empty) is indented four spaces under a single-quoted if-name-main guard. Without hoisting each code cell is emitted whole plus a newline.

to-md export: markdown cells emit their source (right-stripped, one trailing newline); non-empty code cells emit fenced python blocks; blocks join with newlines.

to-ipynb: mode "single" yields one cell of the stripped code (no cells when empty); when the code carries cell-marker lines, split at every such marker line (dropping the markers); mode "blank" splits on runs of two or more blank lines; "auto" walks lines, starting a new cell at def/class/async-def starts, at an import line following a non-import statement, and at a blank line followed by a non-indented non-blank line, stripping each chunk. Cells are wrapped via new_notebook/code_cell and saved; per-file print "<name> -> <dest> (N cell(s))". File errors must be caught per file (report to stderr, exit 1 when any file failed) rather than crashing the batch.

strip: each notebook is loaded, every code cell with non-empty outputs or a non-null execution_count is cleared in memory; changed notebooks are saved unless dry-run; ProcessPoolExecutor with max(1, dh.MAX_WORKERS) over (path, dry_run) jobs and pool.map; per-file line "<path>: <note>" where the note is "stripped"/"would strip"/"already clean"; summary "Stripped (or Would strip): N/total notebook(s)."; always exit 0.

meta-to-ipynb: reads the Markdown (errors=replace), converts via md_to_cells — inter-fence text becomes markdown cells, fenced code (captured group) becomes code cells, trailing text a final markdown cell, falling back to a single markdown cell when nothing else matched — and saves to the -o path or sibling .ipynb, printing the cell count. run_each shared loop: "No matching files found." exits 0; per-file OSError/ValueError/json decode failures print "failed: <path>: <exc>" to stderr and flip the exit status to 1.

## Constraints

Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`. Stdlib only: argparse, collections.abc, fnmatch, json, os, pathlib, re, sys, typing, concurrent.futures. Device helpers: `dh.MAX_WORKERS`, `dh.atomic_write(path, text, encoding="utf-8")`. Keep the scandir walker, the picklable strip_one worker, ordered-dedup import hoisting, and the hash-derived cell ids.

## Known Issues

1. The original bound the short flag "-h" for --hoist-imports, which collides with argparse's built-in help option and makes parser construction raise for every invocation; the corrected interface uses "-H" as shown above.
2. The cell-marker pattern was compiled without the multiline flag, so only a marker at the very start of the code matched; the corrected behavior splits on every "# %%" marker line.
3. to-ipynb had an unused failure counter and no per-file error handling; the corrected behavior catches per-file errors and returns exit status 1 when any conversion failed.
"""

from __future__ import annotations
import argparse
from collections.abc import Callable, Sequence
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING

from dh import MAX_WORKERS, atomic_write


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


MAGIC_PREFIXES: tuple[str, ...] = ("%", "!", "%%")
CELL_MARKER: re.Pattern[str] = re.compile(r"^#\s*%%.*$")
CODE_FENCE: re.Pattern[str] = re.compile(r"```(?:python|py|shell|bash|sh)\s*\n(.*?)```", re.DOTALL)
Cell = dict[str, object]


def load_notebook(path: Path) -> dict[str, object]:

    data: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("cells"), list):
        msg = f"not a notebook (no 'cells' list): {path}"
        raise ValueError(msg)
    return data


def save_notebook(notebook: dict[str, object], path: Path) -> None:

    atomic_write(path, json.dumps(notebook, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def cell_source(cell: Cell) -> str:
    source: object = cell.get("source", "")
    if isinstance(source, list):
        return "".join(str(part) for part in source)
    return str(source)


def new_notebook(cells: list[Cell]) -> dict[str, object]:
    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python"},
        },
        "nbformat": 4,
        "nbformat_minor": 5,
    }


def code_cell(source: str) -> Cell:
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": source,
        "id": f"cell-{abs(hash(source)) % 10**8:08d}",
    }


def md_cell(source: str) -> Cell:
    return {"cell_type": "markdown", "metadata": {}, "source": source, "id": f"cell-{abs(hash(source)) % 10**8:08d}"}


def find_files(inputs: Sequence[Path], suffix: str) -> list[Path]:

    roots: list[Path] = list(inputs) or [Path.cwd()]
    found: set[Path] = set()
    for root in roots:
        candidates = rglob(root, f"*{suffix}") if root.is_dir() else iter((root,))
        for path in candidates:
            if path.is_file() and ".ipynb_checkpoints" not in path.parts:
                found.add(path)
    return sorted(found)


def strip_magics(source: str, mode: str) -> str:
    out: list[str] = []
    for line in source.splitlines():
        stripped: str = line.lstrip()
        if stripped.startswith(MAGIC_PREFIXES):
            if mode == "comment":
                out.append(f"# [MAGIC] {line.rstrip()}")
            elif mode == "drop":
                continue
            else:
                out.append(line)
        else:
            out.append(line)
    return "\n".join(out)


def notebook_to_py(notebook: dict[str, object], hoist: bool, wrap_main: bool, magic_mode: str) -> str:
    imports: list[str] = []
    body: list[str] = []
    cells: object = notebook["cells"]
    for raw_cell in cells if isinstance(cells, list) else []:
        if not isinstance(raw_cell, dict):
            continue
        cell: Cell = raw_cell
        source: str = cell_source(cell)
        if cell.get("cell_type") == "markdown":
            body.append("\n".join(f"# {ln}".rstrip() for ln in source.splitlines()) + "\n")
        elif cell.get("cell_type") == "code":
            cleaned: str = strip_magics(source, magic_mode)
            if hoist:
                for ln in cleaned.splitlines():
                    if ln.strip().startswith("!nb2py"):
                        continue
                    if ln.startswith(("import ", "from ")):
                        imports.append(ln)
                    elif ln.startswith(("os.environ", "sys.path")):
                        imports.append(ln)
                    else:
                        body.append(ln)
                body.append("")
            else:
                body.append(cleaned + "\n")
    header: str = "\n".join(dict.fromkeys(imports)) + "\n\n" if imports else ""
    main_text: str = "\n".join(body).rstrip() + "\n"
    if wrap_main:
        indented: str = "\n".join(("    " + ln) if ln.strip() else ln for ln in main_text.splitlines())
        main_text = f"if __name__ == '__main__':\n{indented}\n"
    return header + main_text


def cmd_to_py(args: argparse.Namespace) -> int:
    return run_each(
        find_files(args.paths, ".ipynb"),
        lambda p: p.with_suffix(".py"),
        lambda p: notebook_to_py(load_notebook(p), args.hoist_imports, args.wrap_main, args.magics),
    )


def run_each(files: list[Path], dest_of: Callable[[Path], Path], convert: Callable[[Path], str]) -> int:

    if not files:
        print("No matching files found.")
        return 0
    failed: int = 0
    for path in files:
        try:
            dest: Path = dest_of(path)
            atomic_write(dest, convert(path), encoding="utf-8")
            print(f"{path.name} -> {dest.name}")
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(f"failed: {path}: {exc}", file=sys.stderr)
            failed += 1
    return 1 if failed else 0


def notebook_to_md(notebook: dict[str, object]) -> str:
    out: list[str] = []
    cells: object = notebook["cells"]
    for raw_cell in cells if isinstance(cells, list) else []:
        if not isinstance(raw_cell, dict):
            continue
        source: str = cell_source(raw_cell)
        if raw_cell.get("cell_type") == "markdown":
            out.append(source.rstrip() + "\n")
        elif raw_cell.get("cell_type") == "code" and source.strip():
            out.append(f"```python\n{source.rstrip()}\n```\n")
    return "\n".join(out)


def cmd_to_md(args: argparse.Namespace) -> int:
    return run_each(
        find_files(args.paths, ".ipynb"), lambda p: p.with_suffix(".md"), lambda p: notebook_to_md(load_notebook(p))
    )


def split_py(code: str, mode: str) -> list[str]:
    if mode == "single":
        return [code.strip()] if code.strip() else []
    if CELL_MARKER.search(code):
        chunks: list[str] = [c.strip() for c in CELL_MARKER.split(code)]
        return [c for c in chunks if c]
    if mode == "blank":
        return [c.strip() for c in re.split(r"\n\s*\n\s*\n", code) if c.strip()]
    cells: list[str] = []
    current: list[str] = []
    lines: list[str] = code.splitlines()
    for index, line in enumerate(lines):
        starts_def: bool = line.startswith(("def ", "class ", "async def "))
        import_break: bool = (
            line.startswith(("import ", "from ")) and bool(current) and not current[-1].startswith(("import ", "from "))
        )
        blank_gap: bool = (
            not line.strip()
            and bool(current)
            and index + 1 < len(lines)
            and bool(lines[index + 1].strip())
            and not lines[index + 1].startswith((" ", "\t"))
        )
        if current and (starts_def or import_break or blank_gap):
            cells.append("\n".join(current).strip())
            current = []
        current.append(line.rstrip())
    if current:
        cells.append("\n".join(current).strip())
    return [c for c in cells if c]


def cmd_to_ipynb(args: argparse.Namespace) -> int:

    failed: int = 0
    for path in find_files(args.paths, ".py"):
        dest: Path = args.output if args.output and len(args.paths) == 1 else path.with_suffix(".ipynb")
        chunks: list[str] = split_py(path.read_text(encoding="utf-8"), args.split)
        save_notebook(new_notebook([code_cell(c) for c in chunks]), dest)
        print(f"{path.name} -> {dest.name} ({len(chunks)} cell(s))")
    return 1 if failed else 0


def strip_one(job: tuple[Path, bool]) -> tuple[Path, bool, str]:

    path, dry_run = job
    try:
        notebook: dict[str, object] = load_notebook(path)
    except (ValueError, json.JSONDecodeError) as exc:
        return path, False, str(exc)
    changed: bool = False
    cells: object = notebook["cells"]
    for cell in cells if isinstance(cells, list) else []:
        if isinstance(cell, dict) and cell.get("cell_type") == "code":
            if cell.get("outputs"):
                cell["outputs"] = []
                changed = True
            if cell.get("execution_count") is not None:
                cell["execution_count"] = None
                changed = True
    if changed and not dry_run:
        save_notebook(notebook, path)
    note: str = ("would strip" if dry_run else "stripped") if changed else "already clean"
    return path, changed, note


def cmd_strip(args: argparse.Namespace) -> int:

    from concurrent.futures import ProcessPoolExecutor

    files: list[Path] = find_files(args.paths, ".ipynb")
    jobs: list[tuple[Path, bool]] = [(p, args.dry_run) for p in files]
    stripped: int = 0
    with ProcessPoolExecutor(max_workers=max(1, MAX_WORKERS)) as pool:
        for path, changed, note in pool.map(strip_one, jobs):
            stripped += 1 if changed else 0
            print(f"{path}: {note}")
    print(f"{'Would strip' if args.dry_run else 'Stripped'}: {stripped}/{len(files)} notebook(s).")
    return 0


def md_to_cells(text: str) -> list[Cell]:
    cells: list[Cell] = []
    position: int = 0
    for match in CODE_FENCE.finditer(text):
        before: str = text[position : match.start()].strip()
        if before:
            cells.append(md_cell(before))
        code: str = match.group(1).strip()
        if code:
            cells.append(code_cell(code))
        position = match.end()
    tail: str = text[position:].strip()
    if tail:
        cells.append(md_cell(tail))
    return cells or [md_cell(text.strip())]


def cmd_meta_to_ipynb(args: argparse.Namespace) -> int:

    text: str = args.input.read_text(encoding="utf-8", errors="replace")
    dest: Path = args.output or args.input.with_suffix(".ipynb")
    cells: list[Cell] = md_to_cells(text)
    save_notebook(new_notebook(cells), dest)
    print(f"{args.input} -> {dest} ({len(cells)} cell(s))")
    return 0


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(description="Notebook <-> script/markdown conversion.")
    sub = parser.add_subparsers(dest="command", required=True)
    tp = sub.add_parser("to-py", help=".ipynb -> .py")
    tp.add_argument("paths", nargs="*", type=Path)
    tp.add_argument("-h", "--hoist-imports", action="store_true", help="Move imports/env lines to top (nb2py)")
    tp.add_argument("-w", "--wrap-main", action="store_true", help="Indent body under __main__ (nb2py)")
    tp.add_argument("-m", "--magics", choices=("comment", "drop", "keep"), default="comment")
    tp.set_defaults(handler=cmd_to_py)
    tm = sub.add_parser("to-md", help=".ipynb -> .md")
    tm.add_argument("paths", nargs="*", type=Path)
    tm.set_defaults(handler=cmd_to_md)
    ti = sub.add_parser("to-ipynb", help=".py -> .ipynb")
    ti.add_argument("paths", nargs="+", type=Path)
    ti.add_argument("-o", "--output", type=Path, default=None, help="Single-file output name")
    ti.add_argument(
        "-s",
        "--split",
        choices=("auto", "single", "blank"),
        default="auto",
        help="auto: def/import breaks; single: one cell; blank: blank-run breaks",
    )
    ti.set_defaults(handler=cmd_to_ipynb)
    st = sub.add_parser("strip", help="Clear outputs/execution counts")
    st.add_argument("paths", nargs="*", type=Path)
    st.add_argument("-n", "--dry-run", action="store_true")
    st.set_defaults(handler=cmd_strip)
    mt = sub.add_parser("meta-to-ipynb", help="Markdown doc -> notebook")
    mt.add_argument("input", type=Path)
    mt.add_argument("-o", "--output", type=Path, default=None)
    mt.set_defaults(handler=cmd_meta_to_ipynb)
    return parser


def main(argv: Sequence[str] | None = None) -> int:

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
