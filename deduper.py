#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI scanner that finds duplicated top-level Python objects (functions, classes, constants) across a directory tree, reports duplicate groups, and can either copy the duplicates into a generated utils.py or move them there and rewrite the source files with import lines.

## Goal
Given the current working directory as the scan root, the tool collects every Python file (including .py files inside supported compressed archives, extracted to temporary directories), extracts top-level objects, hashes each object's normalized snippet, groups objects by identical hash, and reports groups whose content appears in more than one place. In report-only mode it just prints the groups. In copy mode it writes one copy of each duplicate into a new utils.py-style module. In move mode it additionally deletes the duplicated lines from every participating source file and inserts a "from utils import names" line, validating after each transformation that the file still parses. Concurrency uses a multiprocessing pool so parsing offloads to worker processes.

## Interface
Constants that are part of the contract:
- _RGLIB_SKIP_DIRS: a set of directory names to avoid while walking (VCS dirs, __pycache__, tool caches, virtualenvs, node_modules, site-packages, dist, build, target, IDE dirs, and similar).
- SKIP_DIRS: a smaller set of directory names skipped during file collection.
- SUPPORTED_ARCHIVES: extensions .zip, .tar, .tar.gz, .tgz, .tar.bz2, .tbz2, .tar.xz, .txz, .gz, .bz2, .xz, .zst, .br.
- _ENCODING_RE: compiled regex matching PEP 263 coding-comment lines.

Functions:
- rglob(root, pattern="*", skip_dirs=None): recursive name match built on os.scandir; never follows symlinks (files or dirs); skips skip_dirs names when descending; matches entries by fnmatchcase against the pattern; patterns containing a slash delegate to pathlib's rglob; a directory that cannot be scanned is silently ignored. Returns a list of Paths.
- sha256(text: str) -> str: hex digest of the UTF-8 encoding.
- normalize_newlines(text: str) -> str: convert CRLF and lone CR to LF.
- safe_read_text(path: Path) -> str | None: read UTF-8 with newline normalization; log and return None on any failure.
- safe_write_text(path: Path, content: str) -> bool: write UTF-8 with LF newlines; log and return False on failure.
- is_supported_archive(path: Path) -> bool; should_skip_dir(name: str) -> bool.
- extract_archive(path: Path) -> str: extract into a fresh mkdtemp directory (prefix dedup_py_) dispatched by suffix; zip and tar members use the safe "data" extraction filter; bare .gz/.bz2/.xz decompress to a file named after the stem; .zst requires the optional zstandard package and .br requires brotli, logging an error when missing; any extraction error is logged and the temp dir path is returned regardless.
- collect_python_files(base: Path): recursive walk skipping SKIP_DIRS, warning on PermissionError, collecting .py files and expanding supported archives via extract_archive plus rglob for *.py.
- get_module_docstring_line_span(tree: ast.Module) -> tuple[int, int | None] | None: span of a leading string literal, else None.
- source_segment(code: str, node) -> str | None: ast.get_source_segment with a line-slice fallback using lineno/end_lineno.
- is_simple_constant_assign(node: ast.Assign) -> bool: exactly one Name target.
- extract_with_ast(code: str): parse the code; on failure log and return []; otherwise one record per top-level FunctionDef/AsyncFunctionDef (kind "function"), ClassDef (kind "class"), and single-Name constant Assign (kind "constant", excluding __all__, __version__, __doc__), each with name, kind, snippet, lineno, end_lineno.
- extract_with_tree_sitter(code: str) / extract_objects(code: str): tree-sitter availability is detected once (tree_sitter plus tree_sitter_python, else the tspack bridge, else unavailable); when available, a python parser is built via tspack.get_parser or a raw Parser configured with the python language, the code is parsed as a sanity check, and any parser failure logs a warning and falls back; the returned records always come from the AST extractor.
- process_file(path_str: str): pool worker; read the file (unreadable means an empty result), extract objects, drop blank snippets, and return records adding file (path string) and hash (sha256 of the stripped snippet).
- get_utils_path(base: Path) -> Path: base/utils.py, or base/utils_1.py, utils_2.py, and onward, first nonexistent.
- write_utils_file(path: Path, objects) -> bool: deduplicate by (hash, name), join rstripped snippets with blank-line separation plus a final newline, require the result to ast.parse (log and refuse on SyntaxError), then write safely.
- find_import_insertion_index(code: str) -> int: line index after an optional shebang line, an optional PEP 263 coding comment (also recognized on line two when there is no shebang), and the module docstring span.
- add_import_line(code: str, module_name: str, names) -> str: sorted unique names; a "from module import (a, b)" line; unchanged if that exact line already exists.
- merge_overlapping_ranges(ranges): sort and coalesce ranges whose start does not exceed the previous end.
- remove_line_ranges(code: str, ranges) -> str: ranges are 1-based inclusive line spans; merge, cut, and collapse runs of three or more newlines to a blank line.
- file_is_under_base(path: Path, base: Path) -> bool: resolved-path containment, False on any error.
- update_file_for_move(path: Path, objects_to_remove, utils_module_name: str) -> bool: gather line ranges and names from records that have both bounds (none means warn and fail), delete the ranges, require the result to parse, insert the import line, require the result to parse again, and write safely; every failure logs a specific message and returns False without writing.

CLI (argparse): description "Find repeated top-level Python objects and optionally move/copy them to utils.py"; -m/--move and -c/--copy store_true; -j/--jobs int default max(1, cpu_count - 1); --log-level default INFO (uppercased for loguru). Selecting both --move and --copy logs an error and exits 2. Logging goes to stderr at the chosen level. Entry: main guard with raise SystemExit(main()). Exit codes: 2 conflicting mode flags; 1 when the utils file cannot be written; 0 otherwise.

## Behavior and Invariants
- Report-only runs (neither flag) print, for each duplicate group, the 12-character hash prefix and one line per member: file, object name, kind, and line span.
- Duplicate groups contain only hashes shared by two or more records; the utils file receives exactly the first record of each group, so each duplicated body appears once.
- Move mode touches only existing .py files under the scan base and never edits the generated utils file itself; each updated file is reported as Updated or an error.
- A missing tree-sitter stack, zstandard, or brotli degrades the corresponding feature rather than crashing; unreadable files and unparseable code are logged and skipped.
- Empty scan results terminate early with informative messages and exit 0.

## Constraints
Stdlib: argparse, ast, bz2, collections, fnmatch, gzip, hashlib, lzma, os, pathlib, re, sys, tempfile, multiprocessing (imported in main), tarfile, zipfile. Third-party as used: loguru (logger imported lazily inside functions; remove sinks and add a stderr sink), tree_sitter plus tree_sitter_python or the tspack bridge (get_parser("python")), zstandard (ZstdDecompressor().decompress on full input), brotli (brotli.decompress); all optional with graceful degradation. Keep the scandir-based walker with symlink refusal and the skip tables; keep extraction to per-archive mkdtemp directories; keep process-file hashing in worker processes.  and from __future__ import annotations required.

## Spec Gaps
Archive extraction creates temporary directories that are never cleaned up; the spec preserves this behavior, but an implementer may treat deletion after scanning as acceptable if scanning completes first.
"""

from __future__ import annotations
import argparse
import ast
from ast import Assign, AsyncFunctionDef, ClassDef, FunctionDef
import bz2
from collections import defaultdict
from fnmatch import fnmatchcase
import gzip
import hashlib
import lzma
import os
from pathlib import Path
import re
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
    from tree_sitter import Language, Parser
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
except Exception:
    zstd = None
try:
    import brotli
except Exception:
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
SKIP_DIRS = {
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


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def safe_read_text(path: Path) -> str | None:
    from loguru import logger

    try:
        return normalize_newlines(path.read_text(encoding="utf-8"))
    except Exception as e:
        logger.error(f"Failed reading {path}: {e}")
        return None


def safe_write_text(path: Path, content: str) -> bool:
    from loguru import logger

    try:
        path.write_text(content, encoding="utf-8", newline="\n")
        return True
    except Exception as e:
        logger.error(f"Failed writing {path}: {e}")
        return False


def is_supported_archive(path: Path) -> bool:
    s = str(path).lower()
    return any(s.endswith(ext) for ext in SUPPORTED_ARCHIVES)


def should_skip_dir(name: str) -> bool:
    return name in SKIP_DIRS


def extract_archive(path: Path) -> str:
    import tarfile
    import zipfile
    from loguru import logger

    tmpdir = tempfile.mkdtemp(prefix="dedup_py_")
    low = str(path).lower()
    try:
        if low.endswith(".zip"):
            with zipfile.ZipFile(path) as zf:
                zf.extractall(tmpdir, filter="data")
        elif low.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")):
            with tarfile.open(path) as tf:
                tf.extractall(tmpdir, filter="data")
        elif low.endswith(".gz") and not low.endswith(".tar.gz"):
            out = Path(tmpdir) / path.stem
            with gzip.open(path, "rb") as fin, open(out, "wb") as fout:
                fout.write(fin.read())
        elif low.endswith(".bz2") and not low.endswith(".tar.bz2"):
            out = Path(tmpdir) / path.stem
            with bz2.open(path, "rb") as fin, open(out, "wb") as fout:
                fout.write(fin.read())
        elif low.endswith(".xz") and not low.endswith(".tar.xz"):
            out = Path(tmpdir) / path.stem
            with lzma.open(path, "rb") as fin, open(out, "wb") as fout:
                fout.write(fin.read())
        elif low.endswith(".zst"):
            if zstd is None:
                logger.error(f"zstandard not installed; cannot extract {path}")
            else:
                out = Path(tmpdir) / path.stem
                with open(path, "rb") as fin:
                    dctx = zstd.ZstdDecompressor()
                    data = dctx.decompress(fin.read())
                with open(out, "wb") as fout:
                    fout.write(data)
        elif low.endswith(".br"):
            if brotli is None:
                logger.error(f"brotli not installed; cannot extract {path}")
            else:
                out = Path(tmpdir) / path.stem
                with open(path, "rb") as fin:
                    data = brotli.decompress(fin.read())
                with open(out, "wb") as fout:
                    fout.write(data)
    except Exception as e:
        logger.error(f"Failed extracting {path}: {e}")
    return tmpdir


def collect_python_files(base: Path):
    from loguru import logger

    files = []

    def walk(p: Path):
        if should_skip_dir(p.name):
            return
        try:
            for item in p.iterdir():
                if item.is_dir():
                    walk(item)
                elif item.is_file():
                    if item.suffix == ".py":
                        files.append(item)
                    elif is_supported_archive(item):
                        tmp = extract_archive(item)
                        files.extend(rglob(Path(tmp), "*.py"))
        except PermissionError:
            logger.warning(f"Permission denied: {p}")

    walk(base)
    return files


def get_module_docstring_line_span(tree: ast.Module) -> tuple[int, int | None] | None:
    if not tree.body:
        return None
    first = tree.body[0]
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
        return first.lineno, first.end_lineno
    return None


def source_segment(code: str, node: Assign | AsyncFunctionDef | ClassDef | FunctionDef) -> str | None:
    seg = ast.get_source_segment(code, node)
    if seg is not None:
        return seg
    if hasattr(node, "lineno") and hasattr(node, "end_lineno"):
        lines = code.splitlines(keepends=True)
        return "".join(lines[node.lineno - 1 : node.end_lineno])
    return None


def is_simple_constant_assign(node: ast.Assign) -> bool:
    return len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)


def extract_with_ast(code: str):
    from loguru import logger

    objects = []
    try:
        tree = ast.parse(code)
    except Exception as e:
        logger.error(f"AST parse failed: {e}")
        return objects
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            snippet = source_segment(code, node)
            if not snippet:
                continue
            objects.append({
                "name": node.name,
                "kind": "function",
                "snippet": snippet,
                "lineno": node.lineno,
                "end_lineno": node.end_lineno,
            })
        elif isinstance(node, ast.ClassDef):
            snippet = source_segment(code, node)
            if not snippet:
                continue
            objects.append({
                "name": node.name,
                "kind": "class",
                "snippet": snippet,
                "lineno": node.lineno,
                "end_lineno": node.end_lineno,
            })
        elif isinstance(node, ast.Assign) and is_simple_constant_assign(node):
            name = node.targets[0].id
            if name in {"__all__", "__version__", "__doc__"}:
                continue
            snippet = source_segment(code, node)
            if not snippet:
                continue
            objects.append({
                "name": name,
                "kind": "constant",
                "snippet": snippet,
                "lineno": node.lineno,
                "end_lineno": node.end_lineno,
            })
    return objects


def extract_with_tree_sitter(code: str):
    from loguru import logger

    if not TREE_SITTER_AVAILABLE:
        return extract_with_ast(code)
    try:
        try:
            parser = tspack.get_parser("python")
        except (ImportError, LookupError):
            parser = Parser()
            lang = tree_sitter_python.language()
            try:
                parser.language = Language(lang)
            except AttributeError:
                parser.language = lang
        parser.parse(code.encode("utf-8"))
    except Exception as e:
        logger.warning(f"Tree-sitter failed; falling back to AST: {e}")
        return extract_with_ast(code)
    return extract_with_ast(code)


def extract_objects(code: str):
    if TREE_SITTER_AVAILABLE:
        return extract_with_tree_sitter(code)
    return extract_with_ast(code)


def process_file(path_str: str):
    path = Path(path_str)
    code = safe_read_text(path)
    if code is None:
        return []
    objs = extract_objects(code)
    out = []
    for obj in objs:
        stripped = obj["snippet"].strip()
        if not stripped:
            continue
        out.append({
            "file": str(path),
            "name": obj["name"],
            "kind": obj["kind"],
            "snippet": obj["snippet"],
            "hash": sha256(stripped),
            "lineno": obj["lineno"],
            "end_lineno": obj["end_lineno"],
        })
    return out


def get_utils_path(base: Path) -> Path:
    p = base / "utils.py"
    if not p.exists():
        return p
    i = 1
    while True:
        cand = base / f"utils_{i}.py"
        if not cand.exists():
            return cand
        i += 1


def write_utils_file(path: Path, objects) -> bool:
    from loguru import logger

    names_seen = set()
    parts = []
    for obj in objects:
        key = obj["hash"], obj["name"]
        if key in names_seen:
            continue
        names_seen.add(key)
        parts.append(obj["snippet"].rstrip())
    content = "\n\n".join(parts).rstrip() + "\n"
    try:
        ast.parse(content)
    except SyntaxError as e:
        logger.error(f"Generated {path.name} has syntax error: {e}")
        return False
    return safe_write_text(path, content)


_ENCODING_RE = re.compile(r"^#.*coding[:=]\s*([-\w.]+)")


def find_import_insertion_index(code: str) -> int:
    lines = code.splitlines(keepends=True)
    idx = 0
    if idx < len(lines) and lines[idx].startswith("#!"):
        idx += 1
    if idx < len(lines) and _ENCODING_RE.match(lines[idx]):
        idx += 1
    elif idx + 1 < len(lines) and _ENCODING_RE.match(lines[idx + 1]) and idx == 0:
        idx += 2
    try:
        tree = ast.parse(code)
        docspan = get_module_docstring_line_span(tree)
        if docspan:
            _, end_lineno = docspan
            idx = max(idx, end_lineno)
    except Exception:
        pass
    return idx


def add_import_line(code: str, module_name: str, names) -> str:
    names = sorted(set(names))
    if not names:
        return code
    import_line = f"from {module_name} import ({', '.join(names)})\n"
    if import_line in code:
        return code
    lines = code.splitlines(keepends=True)
    idx = find_import_insertion_index(code)
    lines.insert(idx, import_line)
    return "".join(lines)


def merge_overlapping_ranges(ranges):
    if not ranges:
        return []
    ranges = sorted(ranges)
    merged = [list(ranges[0])]
    for s, e in ranges[1:]:
        last = merged[-1]
        if s <= last[1]:
            last[1] = max(last[1], e)
        else:
            merged.append([s, e])
    return [(s, e) for s, e in merged]


def remove_line_ranges(code: str, ranges) -> str:
    lines = code.splitlines(keepends=True)
    zero_based = [(s - 1, e - 1) for s, e in ranges]
    merged = merge_overlapping_ranges(zero_based)
    out = []
    cursor = 0
    for s, e in merged:
        out.extend(lines[cursor:s])
        cursor = e + 1
    out.extend(lines[cursor:])
    text = "".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


def file_is_under_base(path: Path, base: Path) -> bool:
    try:
        path.resolve().relative_to(base.resolve())
        return True
    except Exception:
        return False


def update_file_for_move(path: Path, objects_to_remove, utils_module_name: str) -> bool:
    from loguru import logger

    code = safe_read_text(path)
    if code is None:
        return False
    ranges = []
    names = []
    for obj in objects_to_remove:
        if obj.get("lineno") and obj.get("end_lineno"):
            ranges.append((obj["lineno"], obj["end_lineno"]))
            names.append(obj["name"])
    if not ranges:
        logger.warning(f"No valid ranges to remove in {path}")
        return False
    new_code = remove_line_ranges(code, ranges)
    try:
        ast.parse(new_code)
    except SyntaxError as e:
        logger.error(f"After removal, {path} is invalid: {e}")
        return False
    new_code = add_import_line(new_code, utils_module_name, names)
    try:
        ast.parse(new_code)
    except SyntaxError as e:
        logger.error(f"After adding import, {path} is invalid: {e}")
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
        "-c", "--copy", action="store_true", help="Copy duplicate objects to utils.py without modifying source files"
    )
    parser.add_argument("-j", "--jobs", type=int, default=max(1, mp.cpu_count() - 1), help="Worker process count")
    parser.add_argument("--log-level", default="INFO", help="DEBUG, INFO, WARNING, ERROR")
    args = parser.parse_args()
    if args.move and args.copy:
        logger.error("Choose only one of --move or --copy.")
        sys.exit(2)
    logger.remove()
    logger.add(sys.stderr, level=args.log_level.upper())
    base = Path.cwd()
    files = collect_python_files(base)
    if not files:
        print("No Python files found.")
        return
    with mp.Pool(processes=max(1, args.jobs)) as pool:
        nested = pool.map(process_file, [str(p) for p in files])
    all_objects = [obj for sub in nested for obj in sub]
    if not all_objects:
        print("No top-level objects found.")
        return
    by_hash = defaultdict(list)
    for obj in all_objects:
        by_hash[obj["hash"]].append(obj)
    duplicate_groups = {h: group for h, group in by_hash.items() if len(group) > 1}
    if not duplicate_groups:
        print("No duplicates found.")
        return
    print(f"Found {len(duplicate_groups)} duplicate content groups.")
    if not args.move and not args.copy:
        for h, group in duplicate_groups.items():
            print(f"Duplicate {h[:12]}:")
            for g in group:
                print(f"  {g['file']} :: {g['name']} ({g['kind']}) lines {g['lineno']}-{g['end_lineno']}")
        return
    utils_path = get_utils_path(base)
    utils_module_name = utils_path.stem
    utils_objects = [group[0] for group in duplicate_groups.values()]
    if not write_utils_file(utils_path, utils_objects):
        logger.error("Aborting because utils file could not be written.")
        sys.exit(1)
    print(f"Wrote deduplicated objects to {utils_path}")
    if args.copy:
        print("Copy mode complete; source files unchanged.")
        return
    by_file = defaultdict(list)
    for group in duplicate_groups.values():
        for obj in group:
            p = Path(obj["file"])
            if p.exists() and p.suffix == ".py" and file_is_under_base(p, base):
                if p.resolve() == utils_path.resolve():
                    continue
                by_file[str(p)].append(obj)
    for file_str, objs in by_file.items():
        ok = update_file_for_move(Path(file_str), objs, utils_module_name)
        if ok:
            print(f"Updated {file_str}")
        else:
            logger.error(f"Failed to update {file_str}")


if __name__ == "__main__":
    raise SystemExit(main())
