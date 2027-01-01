#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI tool that scans Python files (including those inside archives) for repeated top-level functions, classes and constants, reports duplicate groups, and optionally moves the canonical copies into a generated utils module, rewriting sources to import from it.

## Goal
Starting from the current working directory, the tool collects every .py file, extracting nested ones from supported archives (.zip, .tar and its compressed variants .tar.gz/.tgz/.tar.bz2/.tbz2/.tar.xz/.txz, plus single-file .gz, .bz2, .xz, .zst, .br). Each file is parsed into top-level objects (functions, classes, plain-name assignments treated as constants); objects are fingerprinted by the SHA-256 of their stripped source, grouped, and duplicates reported. Report mode (no flag) prints each duplicate hash with its locations. Copy mode (-c) writes the canonical objects to a generated utils module without touching sources. Move mode (-m) additionally deletes every duplicate occurrence from its source file, validates the result still parses, and inserts an import of the moved names. Exit code 0 normally, 1 on conflicting flags or utils-file failure.

## Interface
Constants: _RGLIB_SKIP_DIRS (standard prune set: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); SUPPORTED_ARCHIVES tuple listing the thirteen archive suffixes above; TREE_SITTER_AVAILABLE flag; optional zstd and brotli modules (None when the packages are missing).

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive scandir glob, never follows symlinks, prunes skip_dirs (default _RGLIB_SKIP_DIRS); patterns containing a slash delegate to Path.rglob; returns entries whose names match the fnmatch pattern.
- sha256(content: str) -> str (UTF-8 hex digest); normalize_newlines(s: str) -> str (CRLF and CR to LF).
- safe_read_text(path: Path) -> str | None and safe_write_text(path: Path, content: str) -> bool: UTF-8 text I/O that log all failures and return None/False instead of raising.
- extract_with_tree_sitter(code) and extract_with_ast(code) -> list of object dicts; extract_objects(code) dispatches on TREE_SITTER_AVAILABLE. Object dicts carry name, kind ("function", "class" or "constant"), snippet, and location data: byte spans (start_byte, end_byte) for tree-sitter results, or lineno/end_lineno (byte fields None) for AST results.
- is_supported_archive(path: Path) -> bool (case-insensitive suffix check); extract_archive(path: Path) -> str (path of a fresh temp directory with the contents extracted).
- should_skip_dir(path: Path) -> bool: name in {.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .tox, .nox, .venv, venv, env, .eggs, site-packages}.
- collect_python_files(base: Path) -> list[Path].
- process_file(path_str: str) -> list[dict] (pool worker).
- get_utils_path(base: Path) -> Path (utils.py, then utils_1.py, utils_2.py, ... first unused); build_import_line(utils_module_name: str, names) -> str; write_utils_file(path: Path, objects) -> bool; insert_import_after_shebang(code: str, import_line: str) -> str; remove_snippets_from_code(code: str, objects) -> str; update_file_for_move(path: Path, objects_to_remove, utils_module_name: str) -> bool.
- main() -> None.

CLI contract (description "Find repeated top-level Python objects and optionally move/copy them to utils.py"): -m/--move store_true (move duplicate objects to utils.py and add imports); -c/--copy store_true (copy duplicates to utils.py without changing source files); -j/--jobs type int default multiprocessing.cpu_count() (worker processes). No positionals; the scan root is always the current directory.

## Behavior & Invariants
Object extraction: with tree-sitter available, a Python parser is obtained from tspack.get_parser (falling back to a Parser configured with the tree_sitter_python language when tspack cannot supply one) and the code is parsed as UTF-8 bytes; top-level function_definition and class_definition nodes yield their name field, full snippet and byte span; top-level expression_statement nodes are re-parsed with ast and yield a constant entry only when the statement is a single assignment whose targets are all plain names. Any tree-sitter failure logs a warning and falls back to the AST extractor, which walks ast.parse output for FunctionDef, ClassDef and all-Name-target Assign nodes, using ast.get_source_segment for snippets (skipping any object whose segment is unavailable). Both extractors swallow per-file errors and return whatever was collected.

Fingerprinting: process_file reads a file (unreadable or empty yields no objects), normalizes newlines, extracts objects, and emits one record per object whose stripped snippet is non-empty: the record stores the file path string, name, kind, the unstripped snippet, and the hash computed over the stripped snippet, so deduplication ignores leading and trailing whitespace differences.

Reporting and modes: records are grouped by hash; groups with more than one member are duplicates. Move/copy mode takes the first record of each duplicate group as the canonical object. With neither flag, every group prints its 12-character hash prefix followed by one line per occurrence ("file :: name (kind)") and the program returns without writing anything. The utils file name resolves to the first unused name among utils.py, utils_1.py, utils_2.py in the scan root; its content is the canonical snippets joined by blank lines and validated with ast.parse before writing (a syntax error aborts with status 1 and no source edits). Copy mode stops after writing the utils file with an explanatory line.

Move mode: candidate source edits are grouped per file and include only duplicate occurrences that live under the scan root, carry a .py suffix, and still exist (files extracted from archives into temp directories are therefore never edited). The tool's own utils file is skipped. For each file: snippets are removed (byte-span splicing on UTF-8 bytes when every object in the file has byte spans, processing spans from the end backwards; otherwise 1-based inclusive line ranges deleted from the end backwards); the result must ast.parse cleanly or the file is skipped with an error; an import line "from utils_module import (name1, name2)" (names deduplicated and sorted, single trailing newline, always parenthesized) is inserted after a shebang line if present, or at the top, and skipped entirely when the identical import already exists; the final code must parse again or the file is skipped with an error; success rewrites the file and prints "Updated path".

Parallelism: file extraction runs in a multiprocessing.Pool sized max(1, jobs) mapping the top-level picklable process_file over path strings; results are flattened in submission order.

## Constraints
; from __future__ import annotations. Stdlib: argparse, ast, bz2, collections, fnmatch, gzip, hashlib, lzma, os, pathlib, sys, tempfile, tarfile and zipfile (imported where used), multiprocessing (imported in main). Third-party: tspack (get_parser(language) parser factory) is imported at module load and is a hard requirement; tree_sitter plus tree_sitter_python are optional (guarded by try/except setting TREE_SITTER_AVAILABLE); loguru is the logging sink (imported inside functions); zstandard and brotli are optional and only needed to extract .zst and .br archives, with a clear error when absent. All destructive edits are guarded by parse validation before and after; nothing is ever modified in report or copy mode.

## Known Issues
- Archive extraction creates a fresh mkdtemp directory per archive and never deletes it; extracted duplicates are analyzed but their temp copies are excluded from move-mode editing by the under-root filter. Keep the exclusion (it is a safety property) and note the temp directories are intentionally left for inspection.
- tspack is imported unconditionally even when tree_sitter is present, making it effectively a required dependency; the spec keeps this import structure.
"""

from __future__ import annotations
import argparse
import ast
import bz2
from collections import defaultdict
from fnmatch import fnmatchcase
import gzip
import hashlib
import lzma
import os
from pathlib import Path
import sys
import tempfile

import tspack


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


try:
    from tree_sitter import Parser
    import tree_sitter_python

    TREE_SITTER_AVAILABLE = True
except Exception:
    try:
        import tspack

        TREE_SITTER_AVAILABLE = True
    except Exception:
        TREE_SITTER_AVAILABLE = False
try:
    import zstandard as zstd
except ImportError:
    zstd = None
try:
    import brotli
except ImportError:
    brotli = None
SUPPORTED_ARCHIVES = (
    ".zip",
    ".tar",
    ".tar.gz",
    ".tgz",
    ".tar.bz2",
    ".tbz2",
    ".tar.xz",
    ".txz",
    ".gz",
    ".bz2",
    ".xz",
    ".zst",
    ".br",
)


def sha256(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def safe_read_text(path: Path) -> str | None:
    from loguru import logger

    try:
        return path.read_text(encoding="utf-8")
    except Exception as e:
        logger.error(f"Failed reading {path}: {e}")
        return None


def safe_write_text(path: Path, content: str) -> bool:
    from loguru import logger

    try:
        path.write_text(content, encoding="utf-8")
        return True
    except Exception as e:
        logger.error(f"Failed writing {path}: {e}")
        return False


def normalize_newlines(s: str) -> str:
    return s.replace("\r\n", "\n").replace("\r", "\n")


def extract_with_tree_sitter(code: str):
    from loguru import logger
    from tree_sitter import Language

    objects = []
    try:
        try:
            parser = tspack.get_parser("python")
        except (ImportError, LookupError):
            parser = Parser()
            parser.language = Language(tree_sitter_python.language())
        tree = parser.parse(code.encode("utf-8"))
        root = tree.root_node
        for node in root.children:
            if node.type in ("function_definition", "class_definition"):
                name_node = node.child_by_field_name("name")
                if not name_node:
                    continue
                name = code[name_node.start_byte : name_node.end_byte]
                snippet = code[node.start_byte : node.end_byte]
                kind = "function" if node.type == "function_definition" else "class"
                objects.append({
                    "name": name,
                    "kind": kind,
                    "snippet": snippet,
                    "start_byte": node.start_byte,
                    "end_byte": node.end_byte,
                })
            elif node.type == "expression_statement":
                text = code[node.start_byte : node.end_byte]
                try:
                    parsed = ast.parse(text)
                    if len(parsed.body) == 1 and isinstance(parsed.body[0], ast.Assign):
                        assign = parsed.body[0]
                        if all(isinstance(t, ast.Name) for t in assign.targets):
                            name = assign.targets[0].id
                            objects.append({
                                "name": name,
                                "kind": "constant",
                                "snippet": text,
                                "start_byte": node.start_byte,
                                "end_byte": node.end_byte,
                            })
                except Exception:
                    pass
    except Exception as e:
        logger.warning(f"Tree-sitter failed; falling back to ast: {e}")
        return extract_with_ast(code)
    return objects


def extract_with_ast(code: str):
    from loguru import logger

    objects = []
    try:
        tree = ast.parse(code)
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                snippet = ast.get_source_segment(code, node)
                if snippet is None:
                    continue
                objects.append({
                    "name": node.name,
                    "kind": "function",
                    "snippet": snippet,
                    "start_byte": None,
                    "end_byte": None,
                    "lineno": node.lineno,
                    "end_lineno": getattr(node, "end_lineno", None),
                })
            elif isinstance(node, ast.ClassDef):
                snippet = ast.get_source_segment(code, node)
                if snippet is None:
                    continue
                objects.append({
                    "name": node.name,
                    "kind": "class",
                    "snippet": snippet,
                    "start_byte": None,
                    "end_byte": None,
                    "lineno": node.lineno,
                    "end_lineno": getattr(node, "end_lineno", None),
                })
            elif isinstance(node, ast.Assign):
                if all(isinstance(t, ast.Name) for t in node.targets):
                    snippet = ast.get_source_segment(code, node)
                    if snippet is None:
                        continue
                    objects.append({
                        "name": node.targets[0].id,
                        "kind": "constant",
                        "snippet": snippet,
                        "start_byte": None,
                        "end_byte": None,
                        "lineno": node.lineno,
                        "end_lineno": getattr(node, "end_lineno", None),
                    })
    except Exception as e:
        logger.error(f"AST parsing failed: {e}")
    return objects


def extract_objects(code: str):
    if TREE_SITTER_AVAILABLE:
        return extract_with_tree_sitter(code)
    return extract_with_ast(code)


def is_supported_archive(path: Path) -> bool:
    s = str(path).lower()
    return any(s.endswith(ext) for ext in SUPPORTED_ARCHIVES)


def extract_archive(path: Path) -> str:
    import tarfile
    import zipfile
    from loguru import logger

    temp_dir = tempfile.mkdtemp(prefix="dedup_py_")
    lower = str(path).lower()
    try:
        if lower.endswith(".zip"):
            with zipfile.ZipFile(path) as zf:
                zf.extractall(temp_dir)
        elif lower.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")):
            with tarfile.open(path) as tf:
                tf.extractall(temp_dir)
        elif lower.endswith(".gz") and (not lower.endswith(".tar.gz")):
            out_path = Path(temp_dir) / path.stem
            with gzip.open(path, "rb") as f_in, open(out_path, "wb") as f_out:
                f_out.write(f_in.read())
        elif lower.endswith(".bz2") and (not lower.endswith(".tar.bz2")):
            out_path = Path(temp_dir) / path.stem
            with bz2.open(path, "rb") as f_in, open(out_path, "wb") as f_out:
                f_out.write(f_in.read())
        elif lower.endswith(".xz") and (not lower.endswith(".tar.xz")):
            out_path = Path(temp_dir) / path.stem
            with lzma.open(path, "rb") as f_in, open(out_path, "wb") as f_out:
                f_out.write(f_in.read())
        elif lower.endswith(".zst"):
            if zstd is None:
                logger.error(f"zstandard not installed; cannot extract {path}")
                return temp_dir
            out_path = Path(temp_dir) / path.stem
            with open(path, "rb") as f_in:
                dctx = zstd.ZstdDecompressor()
                data = dctx.decompress(f_in.read())
            with open(out_path, "wb") as f_out:
                f_out.write(data)
        elif lower.endswith(".br"):
            if brotli is None:
                logger.error(f"brotli not installed; cannot extract {path}")
                return temp_dir
            out_path = Path(temp_dir) / path.stem
            with open(path, "rb") as f_in:
                data = brotli.decompress(f_in.read())
            with open(out_path, "wb") as f_out:
                f_out.write(data)
    except Exception as e:
        logger.error(f"Failed extracting archive {path}: {e}")
    return temp_dir


def should_skip_dir(path: Path) -> bool:
    skip_names = {
        ".git",
        ".hg",
        ".svn",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".tox",
        ".nox",
        ".venv",
        "venv",
        "env",
        ".eggs",
        "site-packages",
    }
    return path.name in skip_names


def collect_python_files(base: Path):
    from loguru import logger

    files = []

    def walk(p: Path):
        if should_skip_dir(p):
            return
        try:
            for item in p.iterdir():
                if item.is_dir():
                    walk(item)
                elif item.is_file():
                    if item.suffix == ".py":
                        files.append(item)
                    elif is_supported_archive(item):
                        extracted_dir = extract_archive(item)
                        for py_file in rglob(Path(extracted_dir), "*.py"):
                            files.append(py_file)
        except PermissionError:
            logger.warning(f"Permission denied: {p}")

    walk(base)
    return files


def process_file(path_str: str):
    path = Path(path_str)
    code = safe_read_text(path)
    if not code:
        return []
    code = normalize_newlines(code)
    objs = extract_objects(code)
    result = []
    for obj in objs:
        snippet = obj["snippet"].strip()
        if not snippet:
            continue
        result.append({
            "file": str(path),
            "name": obj["name"],
            "kind": obj["kind"],
            "snippet": obj["snippet"],
            "hash": sha256(snippet),
            "start_byte": obj.get("start_byte"),
            "end_byte": obj.get("end_byte"),
            "lineno": obj.get("lineno"),
            "end_lineno": obj.get("end_lineno"),
        })
    return result


def get_utils_path(base: Path) -> Path:
    default_path = base / "utils.py"
    if not default_path.exists():
        return default_path
    i = 1
    while True:
        candidate = base / f"utils_{i}.py"
        if not candidate.exists():
            return candidate
        i += 1


def build_import_line(utils_module_name: str, names) -> str:
    names = sorted(set(names))
    return f"from {utils_module_name} import ({', '.join(names)})\n"


def write_utils_file(path: Path, objects) -> bool:
    from loguru import logger

    content = "\n\n".join(obj["snippet"].rstrip() for obj in objects).rstrip() + "\n"
    try:
        ast.parse(content)
    except SyntaxError as e:
        logger.error(f"Refusing to write {path}: generated code has syntax error: {e}")
        return False
    return safe_write_text(path, content)


def insert_import_after_shebang(code: str, import_line: str) -> str:
    lines = code.splitlines(keepends=True)
    if not lines:
        return import_line
    insert_at = 0
    if lines[0].startswith("#!"):
        insert_at = 1
    joined = "".join(lines)
    if import_line in joined:
        return joined
    lines.insert(insert_at, import_line)
    return "".join(lines)


def remove_snippets_from_code(code: str, objects) -> str:
    if not objects:
        return code
    if all(o.get("start_byte") is not None and o.get("end_byte") is not None for o in objects):
        encoded = code.encode("utf-8")
        spans = sorted([(o["start_byte"], o["end_byte"]) for o in objects], key=lambda x: x[0], reverse=True)
        for start, end in spans:
            encoded = encoded[:start] + encoded[end:]
        return encoded.decode("utf-8")
    lines = code.splitlines(keepends=True)
    ranges = []
    for o in objects:
        if o.get("lineno") is not None and o.get("end_lineno") is not None:
            ranges.append((o["lineno"] - 1, o["end_lineno"]))
    for start, end in sorted(ranges, reverse=True):
        del lines[start:end]
    return "".join(lines)


def update_file_for_move(path: Path, objects_to_remove, utils_module_name: str) -> bool:
    from loguru import logger

    code = safe_read_text(path)
    if code is None:
        return False
    code = normalize_newlines(code)
    names = [obj["name"] for obj in objects_to_remove]
    new_code = remove_snippets_from_code(code, objects_to_remove)
    try:
        ast.parse(new_code)
    except SyntaxError as e:
        logger.error(f"Skipping {path}: code after removal is invalid: {e}")
        return False
    import_line = build_import_line(utils_module_name, names)
    new_code = insert_import_after_shebang(new_code, import_line)
    try:
        ast.parse(new_code)
    except SyntaxError as e:
        logger.error(f"Skipping {path}: code after adding import is invalid: {e}")
        return False
    return safe_write_text(path, new_code)


def main() -> None:
    import multiprocessing as mp
    from loguru import logger

    parser = argparse.ArgumentParser(
        description="Find repeated top-level Python objects and optionally move/copy them to utils.py"
    )
    parser.add_argument("-m", "--move", action="store_true", help="Move duplicate objects to utils.py and add imports")
    parser.add_argument(
        "-c", "--copy", action="store_true", help="Copy duplicate objects to utils.py without changing source files"
    )
    parser.add_argument("-j", "--jobs", type=int, default=mp.cpu_count(), help="Number of worker processes")
    args = parser.parse_args()
    if args.move and args.copy:
        logger.error("Use either --move or --copy, not both.")
        sys.exit(1)
    base = Path.cwd()
    files = collect_python_files(base)
    if not files:
        print("No Python files found.")
        return
    file_args = [str(p) for p in files]
    with mp.Pool(processes=max(1, args.jobs)) as pool:
        nested_results = pool.map(process_file, file_args)
    all_objects = [obj for sub in nested_results for obj in sub]
    if not all_objects:
        print("No extractable objects found.")
        return
    by_hash = defaultdict(list)
    for obj in all_objects:
        by_hash[obj["hash"]].append(obj)
    duplicate_groups = {h: group for h, group in by_hash.items() if len(group) > 1}
    if not duplicate_groups:
        print("No duplicates found.")
        return
    utils_objects = []
    seen_hashes = set()
    for h, group in duplicate_groups.items():
        if h in seen_hashes:
            continue
        utils_objects.append(group[0])
        seen_hashes.add(h)
    print(f"Found {len(utils_objects)} unique duplicated objects.")
    if not (args.move or args.copy):
        for h, group in duplicate_groups.items():
            print(f"Duplicate hash {h[:12]} found in:")
            for item in group:
                print(f"  {item['file']} :: {item['name']} ({item['kind']})")
        return
    utils_path = get_utils_path(base)
    utils_module_name = utils_path.stem
    if not write_utils_file(utils_path, utils_objects):
        logger.error("Failed to create utils file; aborting source changes.")
        sys.exit(1)
    print(f"Wrote deduplicated objects to {utils_path}")
    if args.copy:
        print("Copy mode: source files were not modified and no imports were added.")
        return
    by_file_to_remove = defaultdict(list)
    for h, group in duplicate_groups.items():
        for obj in group:
            obj_path = Path(obj["file"])
            try:
                obj_path.relative_to(base)
                is_under_base = True
            except ValueError:
                is_under_base = False
            if is_under_base and obj_path.suffix == ".py" and obj_path.exists():
                by_file_to_remove[obj["file"]].append(obj)
    for file_str, objects in by_file_to_remove.items():
        path = Path(file_str)
        if path.resolve() == utils_path.resolve():
            continue
        ok = update_file_for_move(path, objects, utils_module_name)
        if ok:
            print(f"Updated {path}")
        else:
            logger.error(f"Failed to update {path}")


if __name__ == "__main__":
    raise SystemExit(main())
