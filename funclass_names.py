#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a code-analytics scanner that ranks Python function and class names by reference count across a directory tree, wheels and tarballs, and writes func.json and class.json sorted by usage.

## Goal
Run inside the directory it should act on (no CLI flags; the CWD is the target). It collects .py files plus .whl, .tar.gz, .tar.xz and .tar.zst archives, extracts Python sources in memory (archive members labelled "{archive path}::{member name}"), counts definitions and name/attribute usages with ast in parallel workers, and writes two JSON rankings of single-key objects {"name": count}, including zero-use definitions. Generic names such as main or run are ignored.

## Interface
Constants: SKIP_NAMES (exact set listed below), ARCHIVE_SUFFIXES = (".whl", ".tar.gz", ".tar.xz", ".tar.zst"), HAS_NATIVE_ZSTD = sys.version_info >= (3, 14).
Functions: _is_relevant(path: Path) -> bool; _iter_zip_python(path: Path, messages: list[str]) -> Iterator[tuple[str, str]]; _iter_tar_python (reads .tar.gz in r:gz mode and .tar.xz in r:xz mode); _iter_tar_zst_zstandard (zstandard.open then tarfile over the file object); _iter_tar_zst_native (tarfile mode r:zst on 3.14+, else delegates to the zstandard variant); _iter_tar_zst_python (chooses native or zstandard from HAS_NATIVE_ZSTD); _iter_sources_from_path(path: Path, messages: list[str]) -> Iterator[tuple[str, str]]; _collect_paths(directory: Path, messages: list[str]) -> list[Path]; process_path(path: Path) -> Any returning (func_defs, class_defs, name_uses, attr_uses, messages) as dicts of str to int; write_json(path: Path, data: list[dict[str, int]]) -> None; main() -> None.
dh imports: SKIP_DIRS (prune list of heavy directories), atomic_write(path, text, encoding="utf-8").

## Behavior and Invariants
- Collection: iterative stack walk of the CWD via Path.iterdir; symlinks are neither entered nor matched; directories named in SKIP_DIRS are pruned; unreadable directories append "[skip] {path}: {error}" messages; relevant paths are .py files and the four archive suffixes.
- Readers decode UTF-8 strictly; undecodable members, corrupt zip/tar containers, missing members and OS errors append "[skip] ..." messages instead of raising. .tar.zst uses tarfile native zstd support on Python 3.14+ and the third-party zstandard package otherwise; a missing zstandard package produces a skip message.
- Per source: ast.parse (SyntaxError appends a skip message); FunctionDef and AsyncFunctionDef definitions not in SKIP_NAMES increment func_defs; ClassDef likewise class_defs; every ast.Name id increments name_uses and every ast.Attribute attr increments attr_uses.
- SKIP_NAMES must contain exactly: main, app, run, start, cli, entry_point, entrypoint; the dunders __init__ __main__ __call__ __repr__ __str__ __eq__ __ne__ __lt__ __gt__ __le__ __ge__ __hash__ __len__ __iter__ __next__ __getitem__ __setitem__ __delitem__ __contains__ __enter__ __exit__ __bool__ __int__ __float__ __add__ __sub__ __mul__ __truediv__ __floordiv__ __mod__ __pow__ __and__ __or__ __xor__ __invert__ __neg__ __pos__ __abs__ __getattr__ __setattr__ __delattr__ __get__ __set__ __delete__ __new__ __init_subclass__ __class_getitem__ __format__ __reduce__ __copy__ __deepcopy__; setup, teardown, setUp, tearDown, setUpClass, tearDownClass, setUpModule, tearDownModule; get, set, put, post, delete, patch, head, options, update, create, read, write, list, add, remove, clear, load, save, parse, build, make, init, close, open, test, process, handle, execute, apply, call, invoke, reset, copy, clone, merge, split, join, filter, map, reduce, validate, check, is_valid, to_dict, from_dict, to_json, from_json, to_string, to_str, serialize, deserialize, encode, decode, format, print, log, debug, info, warn, warning, error, critical, exception; wrapper, decorator, inner, outer, callback, handler, hook, lambda_func.
- Execution: multiprocessing Pool with the default worker count, imap_unordered over the collected paths with chunksize 8; worker messages are logged through the rich Progress console; counters are merged across all workers.
- Ranking: usage(name) = name_uses plus attr_uses for that name; func.json and class.json hold one single-key dict per defined name sorted by count descending, written to the CWD via atomic_write with json.dumps indent 2; final console lines "Wrote func.json ({n} entries)" and "Wrote class.json ({n} entries)".

## Constraints
Stdlib: ast, collections, json, pathlib, sys, typing, zipfile, tarfile, multiprocessing. Third-party as used: dh (SKIP_DIRS, atomic_write); rich (Console and Progress with Text, Bar, MofNComplete, percentage, TimeElapsed, eta-text, TimeRemaining columns, transient off); zstandard only as the pre-3.14 zstd fallback. Shebang and the annotations future import required; process_path must stay module-level for pickling.
"""

from __future__ import annotations
import ast
from collections import defaultdict
import json
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Any, Iterator

from dh import SKIP_DIRS, atomic_write


SKIP_NAMES: set[str] = {
    "main",
    "app",
    "run",
    "start",
    "cli",
    "entry_point",
    "entrypoint",
    "__init__",
    "__main__",
    "__call__",
    "__repr__",
    "__str__",
    "__eq__",
    "__ne__",
    "__lt__",
    "__gt__",
    "__le__",
    "__ge__",
    "__hash__",
    "__len__",
    "__iter__",
    "__next__",
    "__getitem__",
    "__setitem__",
    "__delitem__",
    "__contains__",
    "__enter__",
    "__exit__",
    "__bool__",
    "__int__",
    "__float__",
    "__add__",
    "__sub__",
    "__mul__",
    "__truediv__",
    "__floordiv__",
    "__mod__",
    "__pow__",
    "__and__",
    "__or__",
    "__xor__",
    "__invert__",
    "__neg__",
    "__pos__",
    "__abs__",
    "__getattr__",
    "__setattr__",
    "__delattr__",
    "__get__",
    "__set__",
    "__delete__",
    "__new__",
    "__init_subclass__",
    "__class_getitem__",
    "__format__",
    "__reduce__",
    "__copy__",
    "__deepcopy__",
    "setup",
    "teardown",
    "setUp",
    "tearDown",
    "setUpClass",
    "tearDownClass",
    "setUpModule",
    "tearDownModule",
    "get",
    "set",
    "put",
    "post",
    "delete",
    "patch",
    "head",
    "options",
    "update",
    "create",
    "read",
    "write",
    "list",
    "add",
    "remove",
    "clear",
    "load",
    "save",
    "parse",
    "build",
    "make",
    "init",
    "close",
    "open",
    "test",
    "process",
    "handle",
    "execute",
    "apply",
    "call",
    "invoke",
    "reset",
    "copy",
    "clone",
    "merge",
    "split",
    "join",
    "filter",
    "map",
    "reduce",
    "validate",
    "check",
    "is_valid",
    "to_dict",
    "from_dict",
    "to_json",
    "from_json",
    "to_string",
    "to_str",
    "serialize",
    "deserialize",
    "encode",
    "decode",
    "format",
    "print",
    "log",
    "debug",
    "info",
    "warn",
    "warning",
    "error",
    "critical",
    "exception",
    "wrapper",
    "decorator",
    "inner",
    "outer",
    "callback",
    "handler",
    "hook",
    "lambda_func",
}
ARCHIVE_SUFFIXES: tuple[str, ...] = (".whl", ".tar.gz", ".tar.xz", ".tar.zst")
HAS_NATIVE_ZSTD: bool = sys.version_info >= (3, 14)


def _is_relevant(path: Path) -> bool:
    name = path.name
    return name.endswith(".py") or name.endswith(ARCHIVE_SUFFIXES)


def _iter_zip_python(path: Path, messages: list[str]) -> Iterator[tuple[str, str]]:

    import zipfile

    try:
        with zipfile.ZipFile(path, "r") as zf:
            for member in zf.namelist():
                if member.endswith(".py"):
                    try:
                        source = zf.read(member).decode("utf-8")
                        yield f"{path}::{member}", source
                    except (UnicodeDecodeError, KeyError) as e:
                        messages.append(f"[skip] {path}::{member}: {e}")
    except (zipfile.BadZipFile, OSError) as e:
        messages.append(f"[skip] {path}: {e}")


def _iter_tar_python(path: Path, messages: list[str]) -> Iterator[tuple[str, str]]:

    import tarfile

    if path.name.endswith(".tar.gz"):
        mode = "r:gz"
    elif path.name.endswith(".tar.xz"):
        mode = "r:xz"
    else:
        return
    try:
        with tarfile.open(path, mode) as tf:
            for member in tf.getmembers():
                if member.isfile() and member.name.endswith(".py"):
                    try:
                        f = tf.extractfile(member)
                        if f is None:
                            continue
                        source = f.read().decode("utf-8")
                        yield f"{path}::{member.name}", source
                    except (UnicodeDecodeError, KeyError) as e:
                        messages.append(f"[skip] {path}::{member.name}: {e}")
    except (tarfile.TarError, OSError) as e:
        messages.append(f"[skip] {path}: {e}")


def _iter_tar_zst_zstandard(path: Path, messages: list[str]) -> Iterator[tuple[str, str]]:

    import tarfile
    import zstandard

    try:
        pass
    except ImportError:
        messages.append(f"[skip] {path}: zstandard module not installed")
        return
    try:
        with zstandard.open(path, "rb") as f, tarfile.open(fileobj=f, mode="r:") as tf:
            for member in tf.getmembers():
                if member.isfile() and member.name.endswith(".py"):
                    try:
                        fobj = tf.extractfile(member)
                        if fobj is None:
                            continue
                        source = fobj.read().decode("utf-8")
                        yield f"{path}::{member.name}", source
                    except (UnicodeDecodeError, KeyError) as e:
                        messages.append(f"[skip] {path}::{member.name}: {e}")
    except (tarfile.TarError, OSError, zstandard.ZstdError) as e:
        messages.append(f"[skip] {path}: {e}")


def _iter_tar_zst_native(path: Path, messages: list[str]) -> Iterator[tuple[str, str]]:

    import tarfile

    if sys.version_info < (3, 14):
        yield from _iter_tar_zst_zstandard(path, messages)
        return
    try:
        with tarfile.open(path, "r:zst") as tf:
            for member in tf.getmembers():
                if member.isfile() and member.name.endswith(".py"):
                    try:
                        f = tf.extractfile(member)
                        if f is None:
                            continue
                        source = f.read().decode("utf-8")
                        yield f"{path}::{member.name}", source
                    except (UnicodeDecodeError, KeyError) as e:
                        messages.append(f"[skip] {path}::{member.name}: {e}")
    except (tarfile.TarError, OSError) as e:
        messages.append(f"[skip] {path}: {e}")


def _iter_tar_zst_python(path: Path, messages: list[str]) -> Iterator[tuple[str, str]]:
    if HAS_NATIVE_ZSTD:
        yield from _iter_tar_zst_native(path, messages)
    else:
        yield from _iter_tar_zst_zstandard(path, messages)


def _iter_sources_from_path(path: Path, messages: list[str]) -> Iterator[tuple[str, str]]:
    name = path.name
    if name.endswith(".py"):
        try:
            yield str(path), path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError) as e:
            messages.append(f"[skip] {path}: {e}")
    elif name.endswith(".whl"):
        yield from _iter_zip_python(path, messages)
    elif name.endswith((".tar.gz", ".tar.xz")):
        yield from _iter_tar_python(path, messages)
    elif name.endswith(".tar.zst"):
        yield from _iter_tar_zst_python(path, messages)


def _collect_paths(directory: Path, messages: list[str]) -> list[Path]:

    results: list[Path] = []
    stack: list[Path] = [directory]
    while stack:
        current = stack.pop()
        try:
            entries = list(current.iterdir())
        except OSError as e:
            messages.append(f"[skip] {current}: {e}")
            continue
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir():
                if entry.name in SKIP_DIRS:
                    continue
                stack.append(entry)
            elif entry.is_file() and _is_relevant(entry):
                results.append(entry)
    return results


def process_path(path: Path) -> Any:

    func_defs: dict[str, int] = defaultdict(int)
    class_defs: dict[str, int] = defaultdict(int)
    name_uses: dict[str, int] = defaultdict(int)
    attr_uses: dict[str, int] = defaultdict(int)
    messages: list[str] = []
    for name, source in _iter_sources_from_path(path, messages):
        try:
            tree = ast.parse(source, filename=name)
        except SyntaxError as e:
            messages.append(f"[skip] {name}: {e}")
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name not in SKIP_NAMES:
                    func_defs[node.name] += 1
            elif isinstance(node, ast.ClassDef):
                if node.name not in SKIP_NAMES:
                    class_defs[node.name] += 1
            elif isinstance(node, ast.Name):
                name_uses[node.id] += 1
            elif isinstance(node, ast.Attribute):
                attr_uses[node.attr] += 1
    return (dict(func_defs), dict(class_defs), dict(name_uses), dict(attr_uses), messages)


def write_json(path: Path, data: list[dict[str, int]]) -> None:

    atomic_write(path, json.dumps(data, indent=2), encoding="utf-8")


def main() -> None:

    import multiprocessing as mp
    from rich.console import Console
    from rich.progress import (
        BarColumn,
        MofNCompleteColumn,
        Progress,
        TextColumn,
        TimeElapsedColumn,
        TimeRemainingColumn,
    )

    directory = Path()
    console = Console()
    func_defs: dict[str, int] = defaultdict(int)
    class_defs: dict[str, int] = defaultdict(int)
    name_uses: dict[str, int] = defaultdict(int)
    attr_uses: dict[str, int] = defaultdict(int)
    with Progress(
        TextColumn("[bold blue]Scanning"),
        BarColumn(),
        MofNCompleteColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeElapsedColumn(),
        TextColumn("eta"),
        TimeRemainingColumn(),
        console=console,
        transient=False,
    ) as progress:
        task = progress.add_task("scan", total=None)
        paths = _collect_paths(directory, [])
        progress.update(task, total=len(paths))
        with mp.Pool() as pool:
            for fd, cd, nu, au, msgs in pool.imap_unordered(process_path, paths, chunksize=8):
                progress.update(task, advance=1)
                for msg in msgs:
                    progress.console.log(msg)
                for k, v in fd.items():
                    func_defs[k] += v
                for k, v in cd.items():
                    class_defs[k] += v
                for k, v in nu.items():
                    name_uses[k] += v
                for k, v in au.items():
                    attr_uses[k] += v

    def usage(n: str) -> int:
        return name_uses.get(n, 0) + attr_uses.get(n, 0)

    func_json = [{name: usage(name)} for name in func_defs]
    class_json = [{name: usage(name)} for name in class_defs]
    func_json.sort(key=lambda d: next(iter(d.values())), reverse=True)
    class_json.sort(key=lambda d: next(iter(d.values())), reverse=True)
    write_json(Path("func.json"), func_json)
    write_json(Path("class.json"), class_json)
    console.print(f"Wrote func.json ({len(func_json)} entries)")
    console.print(f"Wrote class.json ({len(class_json)} entries)")


if __name__ == "__main__":
    raise SystemExit(main())
