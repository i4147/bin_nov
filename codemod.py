#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a libcst-based codemod that rewrites cprint calls with legacy color strings into keyword-argument form, dry-run by default with -w to write.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list of Path: scandir walk matching fnmatchcase; never follows symlinks; skips _RGLIB_SKIP_DIRS (default skip set: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); slash patterns delegate to Path.rglob; matching directories included.
- LEGACY_COLORS frozenset: black, red, green, yellow, blue, magenta, cyan, white, grey, gray, light_red, light_green, light_yellow, light_blue, light_magenta, light_cyan, dark_grey, light_grey.
- _Codemod(cst.CSTTransformer) counting changes; leave_Call rewrites only calls whose callee resolves to the name cprint (bare Name or Attribute attr) with 2 to 3 positional arguments: the second positional must be a SimpleString whose evaluated value lowercased is in LEGACY_COLORS and becomes keyword color= with the literal unchanged; a third positional must be a SimpleString whose background name is the value minus a leading "on_" (checked case-insensitively) and must be in LEGACY_COLORS (lowercased) or the whole call is left untouched, and it becomes keyword bg= with a fresh SimpleString of repr of the background name; existing keyword arguments stay at the end.
- _Result(NamedTuple): path (Path), changes (int), note (str or None, "parse error" when unparseable).
- _process(path: Path, *, write: bool) -> _Result: read utf-8; OSError or UnicodeDecodeError -> (path, 0, None) silently; cst.parse_module; ParserSyntaxError -> (path, 0, "parse error"); visit the module; zero changes -> (path, 0, None); when write and the output differs, dh.atomic_write(path, out, encoding="utf-8").
- _collect(paths: list of Path) -> list of Path: file arguments pass through, directory arguments expand to sorted rglob "*.py"; dedupe by resolved path preserving order.
- build_parser(): description "Codemod dh.cprint calls with legacy color names to keyword arguments."; positional paths nargs "+" type=Path ("Files or directories to scan."); -w/--write store_true ("Apply changes (default is dry-run).").
- main(argv: list of str or None = None) -> None.

## Behavior & Invariants
- Nothing is written unless -w is given.
- Parallelism: up to 4 workers (serial when fewer than 2 files) via ProcessPoolExecutor.map with chunksize 16, worker = partial(_process, write=args.write).
- Output: "  skip (parse error): {path}"; "{rewrote|would rewrite} {n} call(s): {path}"; final "total: {n} rewrite(s)" plus "  (dry-run)" when not writing. Entry point calls main() directly (no exit-code contract).

## Constraints
Stdlib: argparse, fnmatch.fnmatchcase, functools.partial, os, pathlib, typing (NamedTuple), concurrent.futures (imported in main). Third-party: libcst (parse_module, CSTTransformer, Name, Attribute, SimpleString, Arg, evaluated_value), dh.atomic_write(path, text, encoding kwarg). Shebang + from __future__ import annotations.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
from functools import partial
import os
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from dh import atomic_write
import libcst as cst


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


LEGACY_COLORS: frozenset[str] = frozenset({
    "black",
    "red",
    "green",
    "yellow",
    "blue",
    "magenta",
    "cyan",
    "white",
    "grey",
    "gray",
    "light_red",
    "light_green",
    "light_yellow",
    "light_blue",
    "light_magenta",
    "light_cyan",
    "dark_grey",
    "light_grey",
})


class _Codemod(cst.CSTTransformer):
    def __init__(self) -> None:
        self.changes: int = 0

    def leave_Call(self, original_node: cst.Call, updated_node: cst.Call) -> cst.Call:
        f = updated_node.func
        name = f.value if isinstance(f, cst.Name) else (f.attr.value if isinstance(f, cst.Attribute) else None)
        if name != "cprint":
            return updated_node

        pos = [a for a in updated_node.args if a.keyword is None]
        kws = [a for a in updated_node.args if a.keyword is not None]
        if not (2 <= len(pos) <= 3):
            return updated_node
        second = pos[1]
        if not isinstance(second.value, cst.SimpleString):
            return updated_node
        v2 = second.value.evaluated_value
        if not isinstance(v2, str) or v2.lower() not in LEGACY_COLORS:
            return updated_node

        new_args: list[cst.Arg] = [pos[0], second.with_changes(keyword=cst.Name("color"))]
        if len(pos) == 3:
            third = pos[2]
            if not isinstance(third.value, cst.SimpleString):
                return updated_node
            v3 = third.value.evaluated_value
            if not isinstance(v3, str):
                return updated_node
            bg_name = v3[3:] if v3.lower().startswith("on_") else v3
            if bg_name.lower() not in LEGACY_COLORS:
                return updated_node
            new_args.append(third.with_changes(keyword=cst.Name("bg"), value=cst.SimpleString(repr(bg_name))))
        new_args.extend(kws)
        self.changes += 1
        return updated_node.with_changes(args=new_args)


class _Result(NamedTuple):
    path: Path
    changes: int
    note: str | None  # e.g. "parse error"; None means processed normally


def _process(path: Path, *, write: bool) -> _Result:

    try:
        src = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return _Result(path, 0, None)
    try:
        tree = cst.parse_module(src)
    except cst.ParserSyntaxError:
        return _Result(path, 0, "parse error")
    mod = _Codemod()
    out = tree.visit(mod).code
    if mod.changes == 0:
        return _Result(path, 0, None)
    if write and out != src:
        atomic_write(path, out, encoding="utf-8")
    return _Result(path, mod.changes, None)


def _collect(paths: list[Path]) -> list[Path]:
    files: list[Path] = []
    seen: set[Path] = set()
    for root in paths:
        candidates = [root] if root.is_file() else sorted(rglob(root, "*.py"))
        for f in candidates:
            key = f.resolve()
            if key in seen:
                continue
            seen.add(key)
            files.append(f)
    return files


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Codemod dh.cprint calls with legacy color names to keyword arguments."
    )
    parser.add_argument("paths", nargs="+", type=Path, help="Files or directories to scan.")
    parser.add_argument("-w", "--write", action="store_true", help="Apply changes (default is dry-run).")
    return parser


def main(argv: list[str] | None = None) -> None:

    from concurrent.futures import ProcessPoolExecutor

    args = build_parser().parse_args(argv)

    files = _collect(args.paths)

    workers = 4
    workers = max(1, min(workers, len(files)))

    worker = partial(_process, write=args.write)
    results: list[_Result]
    if workers <= 1:
        results = [worker(f) for f in files]
    else:
        with ProcessPoolExecutor(max_workers=4) as ex:
            results = list(ex.map(worker, files, chunksize=16))

    tag = "rewrote" if args.write else "would rewrite"
    total = 0
    for r in results:
        if r.note is not None:
            print(f"  skip ({r.note}): {r.path}")
            continue
        if r.changes:
            print(f"{tag} {r.changes} call(s): {r.path}")
            total += r.changes

    suffix = "" if args.write else "  (dry-run)"
    print(f"total: {total} rewrite(s){suffix}")


if __name__ == "__main__":
    main()
