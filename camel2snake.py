#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement camel2snake.py, a LibCST-based refactoring CLI that converts camelCase Python identifiers to snake_case (and camelCase class names to PascalCase) across a file tree, with symbol collection, rename application, optional .py filename renames, a change cache, an undo snapshot, and dry-run/diff/exclude support.

## Goal
Refactor a Python source tree in place: collect function, class, variable, and parameter names matching camelCase, agree on one mapping across the whole tree (conflicts dropped), rewrite every identifier occurrence plus string literals used as dynamic attribute names in __all__ assignments and getattr-family calls, optionally rename camelCase module files and update import references, and record enough state to undo the run. Exit codes: 0 on success or nothing to do, 1 when any per-file error occurred.

## Interface
Constants: CAMEL_RE — anchored pattern with groups pre (leading underscores), body (a lowercase-starting camel hump sequence), post (trailing underscores); PARTIAL_RE — a lowercase letter immediately followed by an uppercase letter anywhere; SNAKE_BOUNDARY_RE — zero-width boundary inserting underscores between a lowercase letter or digit and an uppercase letter, and inside an uppercase run followed by an uppercase-plus-lowercase pair; DUNDER_RE — names fully wrapped in double underscores; CACHE_FILE ".camel_cache.json"; UNDO_FILE ".camel_undo.json"; GETATTR_FUNCS frozenset({"getattr", "setattr", "delattr", "hasattr"}); ALLOWED_TARGETS ("function", "class", "variable", "param").

Functions: to_snake(name) -> Optional[str] (None for empty/dunder/no-camel; preserves leading and trailing underscores; None when unchanged). to_pascal(name) -> Optional[str] (None for names starting with "__" or dunder or already capitalized; snake-converts the underscore-trimmed core and capitalizes each part, preserving surrounding underscores). read_bytes(path) -> bytes (mmap fast path, empty-file and fallback handling). detect_encoding(data) -> str (utf-8-sig on BOM, else tokenize.detect_encoding, else utf-8). load_json(path) -> dict and save_json(path, obj) (atomic_write json.dumps sort_keys=True, loguru warning on OSError); load_cache filters string values; load_undo returns the raw dict. snapshot_undo(store, path, data, encoding) — keyed by resolved path, first snapshot wins. restore_undo(store) -> int — base64-decode and atomic_write each entry, raising on invalid entries. iter_py_files(root) -> Iterator[Path] — single .py file root (non-symlink) or an iterative stack walk deduplicating directories by (st_dev, st_ino), skipping symlinks and dh.SKIP_DIRS, yielding *.py. unified_diff(path, old, new) -> str. collect_symbols(path, targets) -> dict[str, str]; collect_worker(payload) -> tuple[Path, dict]. detect_module_renames(files) -> dict[str, str] (stem-based to_snake, skip __init__, conflicting stems warn and are dropped). apply_module_file_renames(files, module_renames, apply) -> list[tuple[Path, Path]] (skip existing targets; rename when apply, raising on OSError). gather(targets) -> list[Path] (resolve, missing path exits 1, dedupe by resolved path). parse_targets(value) -> set[str] (comma split, validated against ALLOWED_TARGETS, ArgumentTypeError listing invalid entries). process_file(payload) -> FileResult; _handle_result(res, apply, no_undo, cache, undo_store, diff_requested) -> int; main() -> int.

Classes: SymbolCollector(cst.CSTVisitor) with __init__(targets: set[str]) and renames dict; visits FunctionDef (function target, to_snake), ClassDef (class target, to_pascal), Param (param target, to_snake), and for the variable target the name position of AssignTarget, AnnAssign, AugAssign, For, and WithItem asname; first mapping wins per name; only when the computed new name differs. RenameTransformer(cst.CSTTransformer) with __init__(renames, module_renames) and a count of applied edits; tracks a string-context counter incremented inside any Assign targeting "__all__", any AugAssign to "__all__", and any Call to a GETATTR_FUNCS member, plus an import-depth counter spanning Import and ImportFrom; leave_Name renames identifiers not inside import statements; while in a string context, leave_SimpleString rewrites string literals whose evaluated value is a rename key, preserving quote style, only when the literal has no prefix, no embedded backslash or newline, and the quote character does not occur in the new value; leave_Import/leave_ImportFrom rewrite module references through module_renames (Name or Attribute chains) and from-import alias names through renames, counting each edit. FileResult(NamedTuple): path: Path, count: int, new_hash: Optional[str], undo_entry: Optional[tuple[Path, bytes, str]], error: Optional[str], diff: str.

CLI (argparse, default prog): positional paths (nargs "*", type Path, default [Path.cwd()]); -t/--targets type parse_targets default all four targets; -d/--dry-run; -D/--diff; -n/--no-cache; -N/--no-undo; -u/--undo (restore and exit); -r/--rename-modules; -c/--cache-file Path default None; -U/--undo-file Path default None; -e/--exclude action append default [] (regex matched against the full path string). main() parses sys.argv.

## Behavior and Invariants
Logging: loguru configured in main with logger.remove() then a stderr sink at INFO level with the format level-colon-space-message; all progress and errors go through logger (info/warning/error with brace placeholders). A missing target path raises SystemExit(1).

Pipeline: resolve cache and undo file paths next to the first target (its parent when it is a file). --undo loads the undo store, logs "no undo entries" and returns 0 when empty, otherwise restores every file atomically, logs the count, deletes the undo file, returns 0. Symbol collection runs per file and merges into one mapping; a name mapping to two different values warns and the name is excluded entirely. With --rename-modules compute stem renames. When neither symbol renames nor module renames exist, log "nothing to rename" and return 0. Processing payloads carry (file, renames, module_renames, cached sha256 or None, apply flag, dry_run, want_diff); process_file skips unchanged files whose hash matches the cache (non-dry-run), skips files with no applicable renames, and returns error results for read, decode, parse (cst.ParserSyntaxError), transform, and write failures with messages prefixed "read failed:", "decode failed:", "parse error:", "transform failed:", "write failed:". New content is encoded with the detected encoding; apply writes via atomic_write; every applied file yields an undo entry carrying the original bytes and encoding (snapshot only if not already stored). _handle_result logs per-file rename counts, prints diffs to stdout when --diff, updates the cache with the new hash, and snapshots undo entries; it returns 1 for error results. Parallel path: when at least 64 files and MAX_WORKERS > 1 use multiprocessing.Pool(MAX_WORKERS) with imap_unordered (chunksize 16 for collection, 8 for processing); otherwise serial map. After processing, module file renames are applied when requested and applying; cache and undo stores are saved (non-dry-run, unless disabled, undo only when non-empty). Final log reports files modified, total renames, errors.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations". Stdlib: argparse, base64, difflib, hashlib, io, json, mmap, os, pathlib, re, sys, tokenize, typing, multiprocessing (imported in main). Third-party as used: libcst (parse_module, CSTVisitor, CSTTransformer, node types Name, Attribute, Assign, AugAssign, Call, Import, ImportFrom, ImportStar, AsName, FunctionDef, ClassDef, Param, AssignTarget, AnnAssign, For, WithItem, SimpleString with evaluated_value and quote); loguru logger; dh exporting MAX_WORKERS (int pool size), SKIP_DIRS (set of directory names), and atomic_write(path, data, encoding="utf-8") accepting bytes or str.
"""

from __future__ import annotations
import argparse
import base64
import difflib
import hashlib
import io
import json
import mmap
import os
from pathlib import Path
import re
import re as _re
import sys
import tokenize
from typing import TYPE_CHECKING, Iterator, NamedTuple

from dh import MAX_WORKERS, SKIP_DIRS, atomic_write
import libcst as cst


CAMEL_RE = re.compile(r"^(?P<pre>_*)(?P<body>[a-z][a-z0-9]*(?:[A-Z][a-z0-9]*)+)(?P<post>_*)$")
PARTIAL_RE = re.compile(r"[a-z][A-Z]")
SNAKE_BOUNDARY_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
CACHE_FILE: str = ".camel_cache.json"
UNDO_FILE: str = ".camel_undo.json"
DUNDER_RE = re.compile(r"^__.*__$")
GETATTR_FUNCS = frozenset({"getattr", "setattr", "delattr", "hasattr"})
ALLOWED_TARGETS: tuple[str, str, str, str] = ("function", "class", "variable", "param")


def to_snake(name: str) -> str | None:
    if not name or DUNDER_RE.match(name):
        return None
    m = CAMEL_RE.match(name)
    if m:
        pre, body, post = m.group("pre"), m.group("body"), m.group("post")
    else:
        if not PARTIAL_RE.search(name):
            return None
        pre = ""
        post = ""
        body = name
        while body and body[0] == "_":
            pre += "_"
            body = body[1:]
        while body and body[-1] == "_":
            post = "_" + post
            body = body[:-1]
        if not body:
            return None
    snake = SNAKE_BOUNDARY_RE.sub("_", body).lower()
    if snake == name:
        return None
    return f"{pre}{snake}{post}"


def to_pascal(name: str) -> str | None:
    if not name or name.startswith("__") or DUNDER_RE.match(name):
        return None
    leading = len(name) - len(name.lstrip("_"))
    trailing = len(name) - len(name.rstrip("_"))
    core = name[leading : len(name) - trailing] if trailing else name[leading:]
    if not core or core[0].isupper():
        return None
    s = to_snake(core)
    if s is None:
        return None
    parts = [p for p in s.split("_") if p]
    if not parts:
        return None
    pascal = "".join(p.capitalize() for p in parts)
    if pascal == core:
        return None
    return "_" * leading + pascal + "_" * trailing


def read_bytes(path: Path) -> bytes:

    with path.open("rb") as f:
        if os.fstat(f.fileno()).st_size == 0:
            return b""
        try:
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                return mm[:]
        except (ValueError, OSError):
            return f.read()


def detect_encoding(data: bytes) -> str:

    if data.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    try:
        enc, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
        return enc
    except (SyntaxError, LookupError):
        return "utf-8"


def load_json(path: Path) -> dict:

    if not path.exists():
        return {}
    try:
        obj = json.loads(path.read_text("utf-8"))
        return obj if isinstance(obj, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_json(path: Path, obj: dict) -> None:

    from loguru import logger

    try:
        atomic_write(path, json.dumps(obj, sort_keys=True), "utf-8")
    except OSError as exc:
        logger.warning("state write failed {}: {}", path, exc)


def load_cache(path: Path) -> dict[str, str]:
    return {k: v for k, v in load_json(path).items() if isinstance(v, str)}


def load_undo(path: Path) -> dict[str, dict]:
    return load_json(path)


def snapshot_undo(store: dict[str, dict], path: Path, data: bytes, encoding: str) -> None:

    key = str(path.resolve())
    if key in store:
        return
    store[key] = {"encoding": encoding, "data": base64.b64encode(data).decode("ascii")}


def restore_undo(store: dict[str, dict]) -> int:

    from loguru import logger

    count = 0
    for key, entry in store.items():
        p = Path(key)
        try:
            data = base64.b64decode(entry["data"])
        except (KeyError, ValueError) as exc:
            logger.error("undo entry invalid {}: {}", key, exc)
            raise
        atomic_write(p, data)
        count += 1
    return count


def iter_py_files(root: Path) -> Iterator[Path]:

    from loguru import logger

    if root.is_file():
        if root.suffix == ".py" and not root.is_symlink():
            yield root
        return
    seen: set[tuple[int, int]] = set()
    stack: list[Path] = [root]
    while stack:
        cur = stack.pop()
        try:
            st = cur.stat()
        except OSError:
            continue
        key = (st.st_dev, st.st_ino)
        if key in seen:
            continue
        seen.add(key)
        try:
            entries = list(cur.iterdir())
        except OSError as exc:
            logger.warning("skip {}: {}", cur, exc)
            continue
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir():
                if entry.name in SKIP_DIRS:
                    continue
                stack.append(entry)
            elif entry.suffix == ".py":
                yield entry


def unified_diff(path: Path, old: str, new: str) -> str:

    return "".join(
        difflib.unified_diff(
            old.splitlines(keepends=True), new.splitlines(keepends=True), fromfile=str(path), tofile=str(path)
        )
    )


class SymbolCollector(cst.CSTVisitor):
    def __init__(self, targets: set[str]) -> None:
        self.targets = targets
        self.renames: dict[str, str] = {}

    def _add(self, name: str, new: str | None) -> None:
        if new and new != name and name not in self.renames:
            self.renames[name] = new

    def visit_FunctionDef(self, node: cst.FunctionDef) -> bool:
        if "function" in self.targets:
            self._add(node.name.value, to_snake(node.name.value))
        return True

    def visit_ClassDef(self, node: cst.ClassDef) -> bool:
        if "class" in self.targets:
            self._add(node.name.value, to_pascal(node.name.value))
        return True

    def visit_Param(self, node: cst.Param) -> bool:
        if "param" in self.targets and node.name is not None:
            self._add(node.name.value, to_snake(node.name.value))
        return True

    def visit_AssignTarget(self, node: cst.AssignTarget) -> bool:
        if "variable" in self.targets and isinstance(node.target, cst.Name):
            self._add(node.target.value, to_snake(node.target.value))
        return True

    def visit_AnnAssign(self, node: cst.AnnAssign) -> bool:
        if "variable" in self.targets and isinstance(node.target, cst.Name):
            self._add(node.target.value, to_snake(node.target.value))
        return True

    def visit_AugAssign(self, node: cst.AugAssign) -> bool:
        if "variable" in self.targets and isinstance(node.target, cst.Name):
            self._add(node.target.value, to_snake(node.target.value))
        return True

    def visit_For(self, node: cst.For) -> bool:
        if "variable" in self.targets and isinstance(node.target, cst.Name):
            self._add(node.target.value, to_snake(node.target.value))
        return True

    def visit_WithItem(self, node: cst.WithItem) -> bool:
        if "variable" in self.targets and isinstance(node.asname, cst.AsName):
            if isinstance(node.asname.name, cst.Name):
                self._add(node.asname.name.value, to_snake(node.asname.name.value))
        return True


class RenameTransformer(cst.CSTTransformer):
    def __init__(self, renames: dict[str, str], module_renames: dict[str, str]) -> None:
        self.renames = renames
        self.module_renames = module_renames
        self.count = 0
        self._str_ctx = 0
        self._in_import = 0

    def _in_all_assign(self, node: cst.Assign) -> bool:
        return any(isinstance(tgt.target, cst.Name) and tgt.target.value == "__all__" for tgt in node.targets)

    def visit_Assign(self, node: cst.Assign) -> bool:
        if self._in_all_assign(node):
            self._str_ctx += 1
        return True

    def leave_Assign(self, original_node: cst.Assign, updated_node: cst.Assign) -> cst.Assign:
        if self._in_all_assign(original_node):
            self._str_ctx -= 1
        return updated_node

    def visit_AugAssign(self, node: cst.AugAssign) -> bool:
        if isinstance(node.target, cst.Name) and node.target.value == "__all__":
            self._str_ctx += 1
        return True

    def leave_AugAssign(self, original_node: cst.AugAssign, updated_node: cst.AugAssign) -> cst.AugAssign:
        if isinstance(original_node.target, cst.Name) and original_node.target.value == "__all__":
            self._str_ctx -= 1
        return updated_node

    def visit_Call(self, node: cst.Call) -> bool:
        if isinstance(node.func, cst.Name) and node.func.value in GETATTR_FUNCS:
            self._str_ctx += 1
        return True

    def leave_Call(self, original_node: cst.Call, updated_node: cst.Call) -> cst.Call:
        if isinstance(original_node.func, cst.Name) and original_node.func.value in GETATTR_FUNCS:
            self._str_ctx -= 1
        return updated_node

    def visit_Import(self, node: cst.Import) -> bool:
        self._in_import += 1
        return True

    def leave_Import(self, original_node: cst.Import, updated_node: cst.Import) -> cst.Import:
        self._in_import -= 1
        new_names = []
        changed = False
        for alias in updated_node.names:
            new_name = self._rename_module_ref(alias.name)
            if new_name is not alias.name:
                new_names.append(alias.with_changes(name=new_name))
                changed = True
            else:
                new_names.append(alias)
        if changed:
            return updated_node.with_changes(names=new_names)
        return updated_node

    def visit_ImportFrom(self, node: cst.ImportFrom) -> bool:
        self._in_import += 1
        return True

    def leave_ImportFrom(self, original_node: cst.ImportFrom, updated_node: cst.ImportFrom) -> cst.ImportFrom:
        self._in_import -= 1
        if updated_node.module is not None:
            new_module = self._rename_module_ref(updated_node.module)
            if new_module is not updated_node.module:
                updated_node = updated_node.with_changes(module=new_module)
        if isinstance(updated_node.names, cst.ImportStar):
            return updated_node
        new_names = []
        changed = False
        for alias in updated_node.names:
            if isinstance(alias.name, cst.Name) and alias.name.value in self.renames:
                new_alias = alias.with_changes(name=alias.name.with_changes(value=self.renames[alias.name.value]))
                new_names.append(new_alias)
                changed = True
                self.count += 1
            else:
                new_names.append(alias)
        if changed:
            return updated_node.with_changes(names=new_names)
        return updated_node

    def _rename_module_ref(self, node: cst.BaseExpression) -> cst.BaseExpression:
        if isinstance(node, cst.Name):
            if node.value in self.module_renames:
                self.count += 1
                return node.with_changes(value=self.module_renames[node.value])
            return node
        if isinstance(node, cst.Attribute):
            new_value = self._rename_module_ref(node.value)
            new_attr = node.attr
            if node.attr.value in self.module_renames:
                new_attr = node.attr.with_changes(value=self.module_renames[node.attr.value])
            if new_value is not node.value or new_attr is not node.attr:
                self.count += 1
                return node.with_changes(value=new_value, attr=new_attr)
            return node
        return node

    def leave_Name(self, original_node: cst.Name, updated_node: cst.Name) -> cst.Name:
        if self._in_import > 0:
            return updated_node
        if updated_node.value in self.renames:
            self.count += 1
            return updated_node.with_changes(value=self.renames[updated_node.value])
        return updated_node

    def leave_SimpleString(self, original_node: cst.SimpleString, updated_node: cst.SimpleString) -> cst.SimpleString:
        if self._str_ctx <= 0:
            return updated_node
        try:
            val = updated_node.evaluated_value
        except Exception:
            return updated_node
        if not isinstance(val, str) or val not in self.renames:
            return updated_node
        new_val = self.renames[val]
        q = updated_node.quote
        if updated_node.prefix or "\\" in new_val or "\n" in new_val or q in new_val:
            return updated_node
        self.count += 1
        return updated_node.with_changes(value=f"{q}{new_val}{q}")


class FileResult(NamedTuple):
    path: Path
    count: int
    new_hash: str | None
    undo_entry: tuple[Path, bytes, str] | None
    error: str | None
    diff: str


def process_file(payload: tuple[Path, dict[str, str], dict[str, str], str | None, bool, bool, bool]) -> FileResult:

    path, renames, module_renames, cached_hash, apply, dry_run, want_diff = payload
    try:
        data = read_bytes(path)
    except OSError as exc:
        return FileResult(path, 0, None, None, f"read failed: {exc}", "")
    h = hashlib.sha256(data).hexdigest()
    if not dry_run and cached_hash is not None and cached_hash == h:
        return FileResult(path, 0, h, None, None, "")
    if not renames and not module_renames:
        return FileResult(path, 0, h, None, None, "")
    encoding = detect_encoding(data)
    try:
        source = data.decode(encoding)
    except UnicodeDecodeError as exc:
        return FileResult(path, 0, None, None, f"decode failed: {exc}", "")
    try:
        module = cst.parse_module(source)
    except cst.ParserSyntaxError as exc:
        return FileResult(path, 0, None, None, f"parse error: {exc}", "")
    transformer = RenameTransformer(renames, module_renames)
    try:
        new_module = module.visit(transformer)
    except Exception as exc:
        return FileResult(path, 0, None, None, f"transform failed: {exc}", "")
    new_source = new_module.code
    if new_source == source:
        return FileResult(path, 0, h, None, None, "")
    count = transformer.count
    diff = unified_diff(path, source, new_source) if want_diff else ""
    if dry_run:
        return FileResult(path, count, None, None, None, diff)
    new_data = new_source.encode(encoding)
    new_hash = hashlib.sha256(new_data).hexdigest()
    if apply:
        try:
            atomic_write(path, new_data)
        except OSError as exc:
            return FileResult(path, 0, None, None, f"write failed: {exc}", "")
    return FileResult(path, count, new_hash, (path, data, encoding), None, "")


def collect_symbols(path: Path, targets: set[str]) -> dict[str, str]:
    try:
        data = read_bytes(path)
    except OSError:
        return {}
    encoding = detect_encoding(data)
    try:
        source = data.decode(encoding)
    except UnicodeDecodeError:
        return {}
    try:
        module = cst.parse_module(source)
    except cst.ParserSyntaxError:
        return {}
    c = SymbolCollector(targets)
    try:
        module.visit(c)
    except Exception:
        return {}
    return c.renames


def collect_worker(payload: tuple[Path, set[str]]) -> tuple[Path, dict[str, str]]:
    path, targets = payload
    return path, collect_symbols(path, targets)


def detect_module_renames(files: list[Path]) -> dict[str, str]:

    from loguru import logger

    renames: dict[str, str] = {}
    for f in files:
        stem = f.stem
        if stem == "__init__":
            continue
        new = to_snake(stem)
        if not new:
            continue
        if stem in renames and renames[stem] != new:
            logger.warning("module rename conflict for {}: {} vs {}", stem, renames[stem], new)
            continue
        renames[stem] = new
    return renames


def apply_module_file_renames(
    files: list[Path], module_renames: dict[str, str], apply: bool
) -> list[tuple[Path, Path]]:

    from loguru import logger

    moves: list[tuple[Path, Path]] = []
    for f in files:
        stem = f.stem
        if stem not in module_renames:
            continue
        new_path = f.with_name(module_renames[stem] + f.suffix)
        if new_path == f:
            continue
        if new_path.exists():
            logger.warning("module rename target exists, skip: {} -> {}", f, new_path)
            continue
        moves.append((f, new_path))
    if apply:
        for old, new in moves:
            try:
                old.rename(new)
            except OSError as exc:
                logger.error("module rename failed {} -> {}: {}", old, new, exc)
                raise
    return moves


def gather(targets: list[Path]) -> list[Path]:

    from loguru import logger

    seen: set[Path] = set()
    out: list[Path] = []
    for t in targets:
        p = t.resolve()
        if not p.exists():
            logger.error("path does not exist: {}", t)
            raise SystemExit(1)
        for f in iter_py_files(p):
            rp = f.resolve()
            if rp in seen:
                continue
            seen.add(rp)
            out.append(f)
    return out


def parse_targets(value: str) -> set[str]:

    parts = {p.strip() for p in value.split(",") if p.strip()}
    invalid = parts - set(ALLOWED_TARGETS)
    if invalid:
        msg = f"invalid targets: {sorted(invalid)}"
        raise argparse.ArgumentTypeError(msg)
    return parts


def main() -> int:

    from multiprocessing import Pool
    from loguru import logger

    logger.remove()
    logger.add(sys.stderr, level="INFO", format="<level>{level}</level>: {message}")
    parser = argparse.ArgumentParser(description="Refactor camelCase identifiers to snake_case.")
    parser.add_argument("paths", nargs="*", type=Path, default=[Path.cwd()])
    parser.add_argument("-t", "--targets", type=parse_targets, default=set(ALLOWED_TARGETS))
    parser.add_argument("-d", "--dry-run", action="store_true")
    parser.add_argument("-D", "--diff", action="store_true")
    parser.add_argument("-n", "--no-cache", action="store_true")
    parser.add_argument("-N", "--no-undo", action="store_true")
    parser.add_argument("-u", "--undo", action="store_true", help="restore from undo file and exit")
    parser.add_argument("-r", "--rename-modules", action="store_true", help="rename camelCase .py filenames")
    parser.add_argument("-c", "--cache-file", type=Path, default=None)
    parser.add_argument("-U", "--undo-file", type=Path, default=None)
    parser.add_argument("-e", "--exclude", action="append", default=[], help="regex to exclude paths")
    args = parser.parse_args()
    root = args.paths[0].resolve() if args.paths else Path.cwd().resolve()
    cache_path = args.cache_file or (root if root.is_dir() else root.parent) / CACHE_FILE
    undo_path = args.undo_file or (root if root.is_dir() else root.parent) / UNDO_FILE
    if args.undo:
        store = load_undo(undo_path)
        if not store:
            logger.info("no undo entries at {}", undo_path)
            return 0
        n = restore_undo(store)
        logger.info("restored {} file(s) from {}", n, undo_path)
        undo_path.unlink(missing_ok=True)
        return 0
    files = gather(args.paths)
    if args.exclude:
        pats = [_re.compile(p) for p in args.exclude]
        files = [f for f in files if not any(p.search(str(f)) for p in pats)]
    if not files:
        logger.info("no python files found")
        return 0
    cache = {} if args.no_cache else load_cache(cache_path)
    undo_store = {} if args.no_undo else load_undo(undo_path)
    logger.info("collecting symbols from {} file(s)", len(files))
    combined: dict[str, str] = {}
    conflicts: set[str] = set()
    payloads = [(f, args.targets) for f in files]
    if len(files) >= 64 and MAX_WORKERS > 1:
        with Pool(processes=MAX_WORKERS) as pool:
            for path, mapping in pool.imap_unordered(collect_worker, payloads, chunksize=16):
                for k, v in mapping.items():
                    if k in combined and combined[k] != v and k not in conflicts:
                        logger.warning("rename conflict for {}: {} vs {}", k, combined[k], v)
                        conflicts.add(k)
                        continue
                    combined.setdefault(k, v)
    else:
        for path, mapping in (collect_worker(p) for p in payloads):
            for k, v in mapping.items():
                if k in combined and combined[k] != v and k not in conflicts:
                    logger.warning("rename conflict for {}: {} vs {}", k, combined[k], v)
                    conflicts.add(k)
                    continue
                combined.setdefault(k, v)
    for k in conflicts:
        combined.pop(k, None)
    module_renames = detect_module_renames(files) if args.rename_modules else {}
    if not combined and not module_renames:
        logger.info("nothing to rename")
        return 0
    logger.info("applying {} symbol rename(s), {} module rename(s)", len(combined), len(module_renames))
    apply = not args.dry_run
    payloads = [(f, combined, module_renames, cache.get(str(f)), apply, args.dry_run, args.diff) for f in files]
    total_files = 0
    total_edits = 0
    errors = 0
    if len(files) >= 64 and MAX_WORKERS > 1:
        with Pool(processes=MAX_WORKERS) as pool:
            results = pool.imap_unordered(process_file, payloads, chunksize=8)
            for res in results:
                errors += _handle_result(res, apply, args.no_undo, cache, undo_store, args.diff)
                if res.count:
                    total_files += 1
                    total_edits += res.count
    else:
        for res in map(process_file, payloads):
            errors += _handle_result(res, apply, args.no_undo, cache, undo_store, args.diff)
            if res.count:
                total_files += 1
                total_edits += res.count
    if module_renames and apply:
        moves = apply_module_file_renames(files, module_renames, apply)
        for old, new in moves:
            logger.info("module renamed {} -> {}", old, new)
    if not args.dry_run and not args.no_cache:
        save_json(cache_path, cache)
    if not args.dry_run and not args.no_undo and undo_store:
        save_json(undo_path, undo_store)
    logger.info("done: {} file(s) modified, {} rename(s), {} error(s)", total_files, total_edits, errors)
    return 1 if errors else 0


def _handle_result(
    res: FileResult,
    apply: bool,
    no_undo: bool,
    cache: dict[str, str],
    undo_store: dict[str, dict],
    diff_requested: bool,
) -> int:

    from loguru import logger

    if res.error:
        logger.error("{}: {}", res.path, res.error)
        return 1
    if res.diff and diff_requested:
        sys.stdout.write(res.diff)
    if res.count:
        logger.info("{}: {} rename(s)", res.path, res.count)
    if apply and res.new_hash is not None:
        cache[str(res.path)] = res.new_hash
    if apply and not no_undo and res.undo_entry is not None:
        p, data, enc = res.undo_entry
        snapshot_undo(undo_store, p, data, enc)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
