#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement cext.py, a Termux code-extraction tool that walks a directory tree, parses Python sources (plain files, sniffed extension-less files, and .py members inside zip, wheel, tar, and zstd-compressed tar archives) with ast plus a tree-sitter fallback, and writes every extracted function, class, and module-level constant into per-type output folders as standalone files with their needed imports.

## Goal

Input: a root directory (default current directory). Output: an output directory (./output/ by default, ~/tmp/output/ with the tmp flag) containing one subfolder per entity type (function, class, const), each holding one file per extracted entity with the entity's source plus an import prelude, a global_imports.py aggregating every import statement seen, and a printed extraction summary. The tool must handle unreadable files, syntax errors, and corrupt archives gracefully (log and continue, never crash the batch). Processing of individual files and archives happens in a multiprocessing worker pool.

## Interface

CLI (argparse, description "Extract Python code entities from files and archives."): -t/--tmp store_true redirects output to the user's tmp output directory; -d/--dir accepts a Path with default Path.cwd(). No positional arguments. main(argv: list[str] | None = None) -> int returns 0 in all normal paths, including the nothing-to-process case. Entry point raises SystemExit(main()).

Public API:

- Entity: a NamedTuple with fields name (str), full_name (str), entity_type (str: "function", "class", or "const"), source (str), imports (list[str]), source_path (str).
- CONST_RE: compiled pattern matching names made of an initial uppercase letter or underscore followed by uppercase letters, digits, and underscores.
- IMPORT_HINTS: dict mapping a bare name to the import statement that provides it; it must cover typing names (List, Dict, Optional, Tuple, Set, Any, Union, Callable, Type, ClassVar, Final, Literal, Generator, Iterator, Iterable, Sequence, Mapping, TypeVar, overload, cast, TYPE_CHECKING, Protocol, runtime_checkable), dataclass and field, Path, datetime/date/timedelta, common stdlib modules (re, json, os, sys, math, time, copy, abc with ABC and abstractmethod, functools with partial/wraps/lru_cache/cached_property, itertools, collections with defaultdict/OrderedDict/Counter/deque/namedtuple, contextlib with contextmanager and asynccontextmanager, enum with Enum/auto/IntEnum, logging with getLogger, traceback, threading, asyncio, subprocess, tempfile, hashlib, base64, struct, io with StringIO/BytesIO, socket, uuid, warnings, weakref, inspect, textwrap, string, random, heapq, bisect, array, pickle, shelve, sqlite3, csv, configparser, argparse, shutil, glob, fnmatch, stat, platform, signal, atexit, pprint, unittest, pytest, dataclasses, typing_extensions). The exact table is part of the contract; entries map name to a full import or from-import statement.
- detect_needed_imports(source: str) -> list[str]: returns the import statements of every hint name appearing as a whole word in source, in hint-table order, deduplicated.
- EntityVisitor(source_lines: list[str], source_path: str), an ast.NodeVisitor: collects entities and unparsed import statements. Source slices are reconstructed from the pre-split line list: from the node's first line through its end line, with the definition line's column offset removed from every included line (uniform de-indentation), lines joined with their newlines preserved. Classes are recorded as class entities (full name equals the class name) with imports detected from the class body text; each direct method (sync or async) becomes a function entity with full name ClassName_methodname; nested classes recurse with the same rules. Module-level functions (sync and async) become function entities with full name equal to the function name. Module-level assignments (plain and annotated) whose single target name matches CONST_RE become const entities with an empty imports list. Import nodes are recorded as ast.unparse strings, deduplicated in appearance order.
- extract_imports_tree_sitter(source: str) -> list[str]: when tree-sitter support is available, parses the source with the Python grammar (through the tspack bridge's get_language, falling back to tree_sitter_python, then constructing a Parser) and walks the whole tree collecting the text of import_statement and import_from_statement nodes decoded with replacement of bad bytes; any failure logs at debug level and returns an empty list.
- parse_python_source(source: str, virtual_path: str) -> tuple[list[Entity], list[str]]: ast.parse with the virtual path as filename; a SyntaxError logs a warning and returns empty results; otherwise runs the visitor and combines imports, preferring the tree-sitter result when non-empty, else the ast-collected imports.
- Constants: PYTHON_EXT = {".py"}; ARCHIVE_EXT = {".zip", ".whl", ".tar", ".gz", ".tgz", ".zst", ".xz"}; TYPE_SUBDIR mapping entity types to same-named output subfolders with a fallback of "other"; HAS_TREE_SITTER and HAS_ZSTD availability flags set at import time.
- _looks_like_python(data: bytes) -> bool: True when the first 512 bytes contain a python shebang (either the env form or the direct usr-bin-python form) or any of the keywords: import with trailing space, def with trailing space, class with trailing space, or the main-guard idiom if __name__.
- read_py_file(path) -> str | None: UTF-8 read with replacement of bad bytes; read errors log and return None.
- process_python_file(path, virtual_path=None, source_override=None): uses the override source when given, else reads the file; an unreadable or blank (whitespace-only) source yields empty results; otherwise parse_python_source with the virtual path defaulting to the string path.
- process_zip_archive(archive_path) -> list of (entities, imports) tuples: iterates zip members, skipping directory entries; .py members are read directly, other members are read and sniffed, and only python-looking content is parsed with virtual path archive-name::member-name; a bad zip or OS error logs and returns what was collected so far.
- _open_tar(archive_path) -> TarFile | None: when the joined lowercased suffixes end in .zst or .tar.zst, the zstd module decompresses the whole file and a tar is opened over the bytes in memory (zstd unavailable logs a warning and returns None); otherwise the archive opens with tarfile in transparent read-any-compression mode; failures log and return None.
- process_tar_archive: regular-file members only; extractfile bytes are sniffed when the name is not .py; python-looking members parse with virtual path archive-name::member-name.
- process_archive: .whl and .zip names go to the zip handler, everything else to the tar handler.
- _is_archive(path) -> bool: the lowercased file name ends with .whl, .zip, .tar.gz, .tgz, .tar.zst, .tar.xz, or .tar.
- discover_files(root) -> tuple[list[Path], list[Path]]: os.walk pruning directories that are in the shared SKIP_DIRS table or are symlinks; symlinked files are skipped; a .py suffix collects the file; an archive name collects it as an archive; any other file under one million bytes is read and sniffed, and python-looking ones join the Python list. Returns (python files, archives).
- _worker_py(path) -> (entities, imports, str(path)); _worker_archive(path) aggregates every member result of one archive into the same triple.
- _safe_filename(base) -> str: every character that is not a word character, hyphen, or dot becomes an underscore.
- _unique_path(directory, stem, suffix=".py") -> Path: stem plus suffix, then stem_1, stem_2, ... while the path exists.
- write_entity(entity, output_dir) -> Path | None: creates the type subfolder, builds a safe unique filename from the full name, sorts the entity's imports so plain import and from statements come first (stable for anything else), joins them with newlines followed by a blank line, concatenates the source, ensures a trailing newline, validates the content by parsing it with ast (a generated syntax error logs a warning and writes nothing), and writes it with the shared atomic_write helper; write errors log and return None, success returns the output path.
- write_global_imports(imports, output_dir) -> None: writes output_dir/global_imports.py via atomic_write containing a fixed header comment line about global imports collected from all processed files, a blank line, and the deduplicated sorted import statements one per line; write errors log.
- report(entities, all_imports, saved_count) -> None: prints an EXTRACTION SUMMARY block between separator rules with per-type counts in sorted order, then total and saved counts, then the top fifteen imported modules by descending occurrence (module path parsed out of from/import statements) when any exist.

## Behavior & Invariants

- main flow: resolve the root, create the output directory (tmp flag switches its base), print the output directory and scanned root, discover files, and bail out with "Nothing to process." (exit 0) when both lists are empty. Build one task per Python file and per archive, then run them on a multiprocessing Pool sized by the shared MAX_WORKERS constant, submitting all tasks asynchronously and collecting results in submission order; each success prints a check line with the file label and entity count, and a worker exception logs the path and continues. All entities are written sequentially afterward with a running saved count, the global imports file is written, and the summary report prints. Missing output parents are created with parents allowed; existing files are never overwritten thanks to the unique-path logic.
- Error containment rule: any single unreadable file, syntax error, bad archive member, or failed write must not abort the run; it is logged (loguru at the appropriate level) and the pipeline continues.
- Virtual paths inside archives use the archive file name, two colons, and the member name, so the output provenance is visible in logs.

## Constraints

- ; module starts with from __future__ import annotations.
- Stdlib modules: argparse, ast, collections (defaultdict), collections.abc (Callable), io, os, pathlib, re, tarfile, typing (TYPE_CHECKING, Any, NamedTuple); zipfile and multiprocessing imported locally by their consumers.
- External dependencies as used: the dh helper library providing MAX_WORKERS (int worker-process count), SKIP_DIRS (set of directory names to prune during walks), and atomic_write(path, content, encoding="utf-8") which writes the file atomically; tspack, the tree-sitter bridge, providing get_language(name) which may raise ImportError or LookupError; the optional tree_sitter plus tree_sitter_python pair (Language built from the python language callable, Parser constructed with the Language, parse over encoded bytes, nodes exposing type, text, children); the optional zstd module exposing decompress(bytes) -> bytes; loguru for logging (debug, warning, error), imported locally at each use site.
- Keep the two-parser design (ast for entities, tree-sitter preferred for import harvesting), the hint-table import inference, the archive virtual-path provenance, and the worker-pool batching.

## Known Issues

- Several summary and progress lines pass loguru-style placeholder braces to plain print, which does not interpolate them, so those lines would display literal brace pairs instead of the values. The correct intended behavior is ordinary formatted output with the described values; keep the message wording but format properly.
- ARCHIVE_EXT advertises bare .gz, .zst, and .xz extensions, but the archive gate only accepts .tar.gz, .tgz, .tar.zst, .tar.xz, .tar, .zip, and .whl; bare .gz or .zst files are therefore never processed as archives. The intended behavior is the gate's list; keep ARCHIVE_EXT consistent with it.
"""

from __future__ import annotations
import argparse
import ast
from collections import defaultdict
from collections.abc import Callable
import io
import os
from pathlib import Path
import re
import tarfile
from typing import TYPE_CHECKING, Any, NamedTuple

from dh import MAX_WORKERS, SKIP_DIRS, atomic_write
import tspack


try:
    import tree_sitter
    import tree_sitter_python as tspython

    HAS_TREE_SITTER: bool = True
except ImportError:
    try:
        import tree_sitter
        import tspack

        HAS_TREE_SITTER: bool = True
    except ImportError:
        HAS_TREE_SITTER = False
try:
    import zstd

    HAS_ZSTD: bool = True
except ImportError:
    HAS_ZSTD = False
"""Number of worker processes used for parallel extraction."""


class Entity(NamedTuple):
    name: str
    full_name: str
    entity_type: str
    source: str
    imports: list[str]
    source_path: str


CONST_RE: re.Pattern[str] = re.compile("^[A-Z_][A-Z0-9_]*$")
IMPORT_HINTS: dict[str, str] = {
    "List": "from typing import List",
    "Dict": "from typing import Dict",
    "Optional": "from typing import Optional",
    "Tuple": "from typing import Tuple",
    "Set": "from typing import Set",
    "Any": "from typing import Any",
    "Union": "from typing import Union",
    "Callable": "from typing import Callable",
    "Type": "from typing import Type",
    "ClassVar": "from typing import ClassVar",
    "Final": "from typing import Final",
    "Literal": "from typing import Literal",
    "Generator": "from typing import Generator",
    "Iterator": "from typing import Iterator",
    "Iterable": "from typing import Iterable",
    "Sequence": "from typing import Sequence",
    "Mapping": "from typing import Mapping",
    "TypeVar": "from typing import TypeVar",
    "overload": "from typing import overload",
    "cast": "from typing import cast",
    "TYPE_CHECKING": "from typing import TYPE_CHECKING",
    "dataclass": "from dataclasses import dataclass",
    "field": "from dataclasses import field",
    "Path": "from pathlib import Path",
    "datetime": "from datetime import datetime",
    "date": "from datetime import date",
    "timedelta": "from datetime import timedelta",
    "re": "import re",
    "json": "import json",
    "os": "import os",
    "sys": "import sys",
    "math": "import math",
    "time": "import time",
    "copy": "import copy",
    "abc": "import abc",
    "ABC": "from abc import ABC",
    "abstractmethod": "from abc import abstractmethod",
    "functools": "import functools",
    "itertools": "import itertools",
    "collections": "import collections",
    "defaultdict": "from collections import defaultdict",
    "OrderedDict": "from collections import OrderedDict",
    "Counter": "from collections import Counter",
    "deque": "from collections import deque",
    "namedtuple": "from collections import namedtuple",
    "contextmanager": "from contextlib import contextmanager",
    "asynccontextmanager": "from contextlib import asynccontextmanager",
    "partial": "from functools import partial",
    "wraps": "from functools import wraps",
    "lru_cache": "from functools import lru_cache",
    "cached_property": "from functools import cached_property",
    "Enum": "from enum import Enum",
    "auto": "from enum import auto",
    "IntEnum": "from enum import IntEnum",
    "logging": "import logging",
    "getLogger": "import logging",
    "traceback": "import traceback",
    "threading": "import threading",
    "asyncio": "import asyncio",
    "subprocess": "import subprocess",
    "tempfile": "import tempfile",
    "hashlib": "import hashlib",
    "base64": "import base64",
    "struct": "import struct",
    "io": "import io",
    "StringIO": "from io import StringIO",
    "BytesIO": "from io import BytesIO",
    "socket": "import socket",
    "uuid": "import uuid",
    "warnings": "import warnings",
    "weakref": "import weakref",
    "inspect": "import inspect",
    "textwrap": "import textwrap",
    "string": "import string",
    "random": "import random",
    "heapq": "import heapq",
    "bisect": "import bisect",
    "array": "import array",
    "pickle": "import pickle",
    "shelve": "import shelve",
    "sqlite3": "import sqlite3",
    "csv": "import csv",
    "configparser": "import configparser",
    "argparse": "import argparse",
    "shutil": "import shutil",
    "glob": "import glob",
    "fnmatch": "import fnmatch",
    "stat": "import stat",
    "platform": "import platform",
    "signal": "import signal",
    "atexit": "import atexit",
    "pprint": "import pprint",
    "unittest": "import unittest",
    "pytest": "import pytest",
    "dataclasses": "import dataclasses",
    "typing_extensions": "import typing_extensions",
    "Protocol": "from typing import Protocol",
    "runtime_checkable": "from typing import runtime_checkable",
}


def detect_needed_imports(source: str) -> list[str]:
    needed: list[str] = []
    seen: set[str] = set()
    for name, stmt in IMPORT_HINTS.items():
        if re.search(f"\\b{re.escape(name)}\\b", source) and stmt not in seen:
            needed.append(stmt)
            seen.add(stmt)
    return needed


class EntityVisitor(ast.NodeVisitor):
    def __init__(self, source_lines: list[str], source_path: str) -> None:
        self.source_lines: list[str] = source_lines
        self.source_path: str = source_path
        self.entities: list[Entity] = []
        self.imports: list[str] = []
        self._class_stack: list[str] = []

    def _slice(self, node: ast.stmt) -> str:
        start: int = node.lineno - 1
        end: int = node.end_lineno or node.lineno
        lines: list[str] = self.source_lines[start:end]
        col: int = node.col_offset
        stripped: list[str] = [l[col:] if len(l) > col else l for l in lines]
        return "".join(stripped)

    def _record_import(self, node: ast.Import | ast.ImportFrom) -> None:
        src: str = ast.unparse(node)
        if src not in self.imports:
            self.imports.append(src)

    def visit_Import(self, node: ast.Import) -> None:
        self._record_import(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self._record_import(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._class_stack.append(node.name)
        class_source: str = self._slice(node)
        imports_in_class: list[str] = detect_needed_imports(class_source)
        entity: Entity = Entity(
            name=node.name,
            full_name=node.name,
            entity_type="class",
            source=class_source,
            imports=imports_in_class,
            source_path=self.source_path,
        )
        self.entities.append(entity)
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self._visit_method(child, node.name)
            elif isinstance(child, ast.ClassDef):
                self.visit_ClassDef(child)
        self._class_stack.pop()

    def _visit_method(self, node: ast.FunctionDef | ast.AsyncFunctionDef, class_name: str) -> None:
        method_source: str = self._slice(node)
        full_name: str = f"{class_name}_{node.name}"
        imports_for_method: list[str] = detect_needed_imports(method_source)
        entity: Entity = Entity(
            name=node.name,
            full_name=full_name,
            entity_type="function",
            source=method_source,
            imports=imports_for_method,
            source_path=self.source_path,
        )
        self.entities.append(entity)

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        if self._class_stack:
            return
        func_source: str = self._slice(node)
        imports_for_func: list[str] = detect_needed_imports(func_source)
        entity: Entity = Entity(
            name=node.name,
            full_name=node.name,
            entity_type="function",
            source=func_source,
            imports=imports_for_func,
            source_path=self.source_path,
        )
        self.entities.append(entity)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.visit_FunctionDef(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        if self._class_stack:
            return
        for target in node.targets:
            if isinstance(target, ast.Name) and CONST_RE.match(target.id):
                const_source: str = self._slice(node)
                entity: Entity = Entity(
                    name=target.id,
                    full_name=target.id,
                    entity_type="const",
                    source=const_source,
                    imports=[],
                    source_path=self.source_path,
                )
                self.entities.append(entity)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if self._class_stack:
            return
        target = node.target
        if isinstance(target, ast.Name) and CONST_RE.match(target.id):
            const_source: str = self._slice(node)
            entity: Entity = Entity(
                name=target.id,
                full_name=target.id,
                entity_type="const",
                source=const_source,
                imports=[],
                source_path=self.source_path,
            )
            self.entities.append(entity)


def extract_imports_tree_sitter(source: str) -> list[str]:

    from loguru import logger

    if not HAS_TREE_SITTER:
        return []
    try:
        try:
            py_language = tspack.get_language("python")
        except (ImportError, LookupError):
            py_language = tree_sitter.Language(tspython.language())
        parser = tree_sitter.Parser(py_language)
        tree = parser.parse(source.encode())
        imports: list[str] = []

        def _walk(node: tree_sitter.Node) -> None:
            if node.type in ("import_statement", "import_from_statement"):
                node_text = node.text
                if node_text is not None:
                    imports.append(node_text.decode(errors="replace"))
            for child in node.children:
                _walk(child)

        _walk(tree.root_node)
        return imports
    except Exception as exc:
        logger.debug("tree-sitter parsing failed: {}", exc)
        return []


def parse_python_source(source: str, virtual_path: str) -> tuple[list[Entity], list[str]]:

    from loguru import logger

    try:
        tree: ast.AST = ast.parse(source, filename=virtual_path)
    except SyntaxError as exc:
        logger.warning("syntax error in {}: {}", virtual_path, exc)
        return ([], [])
    lines: list[str] = [l + "\n" for l in source.splitlines()]
    visitor: EntityVisitor = EntityVisitor(lines, virtual_path)
    visitor.visit(tree)
    ts_imports: list[str] = extract_imports_tree_sitter(source)
    all_imports: list[str] = ts_imports or visitor.imports
    return (visitor.entities, all_imports)


PYTHON_EXT: set[str] = {".py"}
ARCHIVE_EXT: set[str] = {".zip", ".whl", ".tar", ".gz", ".tgz", ".zst", ".xz"}


def _looks_like_python(data: bytes) -> bool:
    head: bytes = data[:512]
    if b"#!/usr/bin/env python" in head or b"#!/usr/bin/python" in head:
        return True
    return any(kw in head for kw in (b"import ", b"def ", b"class ", b"if __name__"))


def read_py_file(path: Path) -> str | None:

    from loguru import logger

    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except (OSError, PermissionError) as exc:
        logger.error("cannot read {}: {}", path, exc)
        return None


def process_python_file(
    path: Path, virtual_path: str | None = None, source_override: str | None = None
) -> tuple[list[Entity], list[str]]:
    vpath: str = virtual_path or str(path)
    source: str | None = source_override if source_override is not None else read_py_file(path)
    if source is None:
        return ([], [])
    if not source.strip():
        return ([], [])
    return parse_python_source(source, vpath)


def process_zip_archive(archive_path: Path) -> list[tuple[list[Entity], list[str]]]:

    import zipfile
    from loguru import logger

    results: list[tuple[list[Entity], list[str]]] = []
    try:
        with zipfile.ZipFile(archive_path, "r") as zf:
            for member in zf.infolist():
                name: str = member.filename
                if name.endswith("/"):
                    continue
                p: Path = Path(name)
                is_py: bool = p.suffix == ".py"
                source: str | None = None
                if not is_py:
                    try:
                        data: bytes = zf.read(member)
                        is_py = _looks_like_python(data)
                        if is_py:
                            source = data.decode("utf-8", errors="replace")
                    except Exception:
                        continue
                else:
                    try:
                        source = zf.read(member).decode("utf-8", errors="replace")
                    except Exception:
                        continue
                if is_py and source:
                    vpath: str = f"{archive_path.name}::{name}"
                    results.append(parse_python_source(source, vpath))
    except (zipfile.BadZipFile, OSError) as exc:
        logger.error("bad zip {}: {}", archive_path, exc)
    return results


def _open_tar(archive_path: Path) -> tarfile.TarFile | None:

    from loguru import logger

    suffix: str = "".join(archive_path.suffixes).lower()
    try:
        if suffix.endswith((".zst", ".tar.zst")):
            if not HAS_ZSTD:
                logger.warning("zstd not available, skipping {}", archive_path)
                return None
            raw: bytes = zstd.decompress(archive_path.read_bytes())
            return tarfile.open(fileobj=io.BytesIO(raw))
        return tarfile.open(archive_path, mode="r:*")
    except (tarfile.TarError, OSError) as exc:
        logger.error("cannot open tar {}: {}", archive_path, exc)
        return None


def process_tar_archive(archive_path: Path) -> list[tuple[list[Entity], list[str]]]:

    results: list[tuple[list[Entity], list[str]]] = []
    tf: tarfile.TarFile | None = _open_tar(archive_path)
    if tf is None:
        return results
    with tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            name: str = member.name
            p: Path = Path(name)
            is_py: bool = p.suffix == ".py"
            try:
                fobj = tf.extractfile(member)
                if fobj is None:
                    continue
                data: bytes = fobj.read()
            except Exception:
                continue
            if not is_py:
                is_py = _looks_like_python(data)
            if is_py:
                source: str = data.decode("utf-8", errors="replace")
                vpath: str = f"{archive_path.name}::{name}"
                results.append(parse_python_source(source, vpath))
    return results


def process_archive(archive_path: Path) -> list[tuple[list[Entity], list[str]]]:
    name: str = archive_path.name.lower()
    if name.endswith((".whl", ".zip")):
        return process_zip_archive(archive_path)
    return process_tar_archive(archive_path)


def _is_archive(path: Path) -> bool:
    name: str = path.name.lower()
    return any(name.endswith(ext) for ext in (".whl", ".zip", ".tar.gz", ".tgz", ".tar.zst", ".tar.xz", ".tar"))


def discover_files(root: Path) -> tuple[list[Path], list[Path]]:

    py_files: list[Path] = []
    archives: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not Path(dirpath, d).is_symlink()]
        for fname in filenames:
            fpath: Path = Path(dirpath) / fname
            if fpath.is_symlink():
                continue
            if fpath.suffix == ".py":
                py_files.append(fpath)
            elif _is_archive(fpath):
                archives.append(fpath)
            else:
                try:
                    if fpath.stat().st_size < 1_000_000:
                        data: bytes = fpath.read_bytes()
                        if _looks_like_python(data):
                            py_files.append(fpath)
                except (OSError, PermissionError):
                    pass
    return (py_files, archives)


def _worker_py(path: Path) -> tuple[list[Entity], list[str], str]:
    entities, imports = process_python_file(path)
    return (entities, imports, str(path))


def _worker_archive(path: Path) -> tuple[list[Entity], list[str], str]:
    all_entities: list[Entity] = []
    all_imports: list[str] = []
    for entities, imports in process_archive(path):
        all_entities.extend(entities)
        all_imports.extend(imports)
    return (all_entities, all_imports, str(path))


TYPE_SUBDIR: dict[str, str] = {"function": "function", "class": "class", "const": "const"}


def _safe_filename(base: str) -> str:
    return re.sub(r"[^\w\-.]", "_", base)


def _unique_path(directory: Path, stem: str, suffix: str = ".py") -> Path:

    candidate: Path = directory / f"{stem}{suffix}"
    counter: int = 1
    while candidate.exists():
        candidate = directory / f"{stem}_{counter}{suffix}"
        counter += 1
    return candidate


def write_entity(entity: Entity, output_dir: Path) -> Path | None:

    from loguru import logger

    subdir: Path = output_dir / TYPE_SUBDIR.get(entity.entity_type, "other")
    subdir.mkdir(parents=True, exist_ok=True)
    stem: str = _safe_filename(entity.full_name)
    out_path: Path = _unique_path(subdir, stem)
    all_imports: list[str] = sorted(set(entity.imports), key=lambda s: 0 if s.startswith(("import ", "from ")) else 1)
    import_block: str = "\n".join(all_imports)
    if import_block:
        import_block += "\n\n"
    content: str = import_block + entity.source
    if not content.endswith("\n"):
        content += "\n"
    try:
        ast.parse(content)
        atomic_write(out_path, content, encoding="utf-8")
        return out_path
    except OSError as exc:
        logger.error("cannot write {}: {}", out_path, exc)
        return None
    except SyntaxError as exc:
        logger.warning("generated file {} has syntax error: {}", out_path, exc)
        return None


def write_global_imports(imports: list[str], output_dir: Path) -> None:

    from loguru import logger

    unique: list[str] = sorted(set(imports))
    content: str = "# Global imports collected from all processed files\n\n"
    content += "\n".join(unique) + "\n"
    out: Path = output_dir / "global_imports.py"
    try:
        atomic_write(out, content, encoding="utf-8")
        print("Global imports saved → {}", out)
    except OSError as exc:
        logger.error("cannot write global imports: {}", exc)


def report(entities: list[Entity], all_imports: list[str], saved_count: int) -> None:

    print("=" * 40)
    print("EXTRACTION SUMMARY")
    print("-" * 40)
    by_type: dict[str, int] = defaultdict(int)
    for e in entities:
        by_type[e.entity_type] += 1
    for etype, count in sorted(by_type.items()):
        print("  {:<12}: {}", etype, count)
    print("  {:<12}: {}", "total", len(entities))
    print("  {:<12}: {}", "saved", saved_count)
    module_counts: dict[str, int] = defaultdict(int)
    for stmt in all_imports:
        m = re.match(r"(?:from|import)\s+([\w.]+)", stmt)
        if m:
            module_counts[m.group(1)] += 1
    if module_counts:
        print("Top imported modules:")
        for mod, cnt in sorted(module_counts.items(), key=lambda x: -x[1])[:15]:
            print("  {:<30} {}", mod, cnt)
    print("-" * 40)


def main(argv: list[str] | None = None) -> int:

    import multiprocessing as mp
    from loguru import logger

    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Extract Python code entities from files and archives."
    )
    parser.add_argument("-t", "--tmp", action="store_true", help="Write output to ~/tmp/output/ instead of ./output/")
    parser.add_argument(
        "-d", "--dir", type=Path, default=Path.cwd(), help="Root directory to scan (default: current directory)"
    )
    args: argparse.Namespace = parser.parse_args(argv)
    output_dir: Path = Path.home() / "tmp" / "output" if args.tmp else Path.cwd() / "output"
    output_dir.mkdir(parents=True, exist_ok=True)
    print("Output directory: {}", output_dir)
    root: Path = args.dir.resolve()
    print("Scanning: {}", root)
    print("Discovering files…")
    py_files, archives = discover_files(root)
    print("  Found {} Python files and {} archive(s).", len(py_files), len(archives))
    if not py_files and not archives:
        print("Nothing to process.")
        return 0
    all_entities: list[Entity] = []
    all_imports: list[str] = []
    tasks: list[tuple[Callable[[Path], tuple[list[Entity], list[str], str]], Path]] = [
        (_worker_py, p) for p in py_files
    ] + [(_worker_archive, p) for p in archives]
    print("Processing {} file(s) with {} worker(s)…", len(tasks), MAX_WORKERS)
    with mp.Pool(processes=MAX_WORKERS) as pool:
        async_results: list[tuple[Callable[[Path], tuple[list[Entity], list[str], str]], Path, Any]] = []
        for fn, path in tasks:
            async_results.append((fn, path, pool.apply_async(fn, (path,))))
        for fn, path, result in async_results:
            try:
                entities, imports, label = result.get()
                print("  ✓ {}  ({} entities)", label, len(entities))
                all_entities.extend(entities)
                all_imports.extend(imports)
            except Exception as exc:
                logger.error("  ✗ {}: {}", path, exc)
    print("Writing {} entities…", len(all_entities))
    saved: int = 0
    for entity in all_entities:
        if write_entity(entity, output_dir):
            saved += 1
    write_global_imports(all_imports, output_dir)
    report(all_entities, all_imports, saved)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
