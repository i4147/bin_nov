#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a dry-run-first Termux CLI that detects top-level Python functions duplicated from a reference file and deletes them only on request.

## Goal

A Termux/Android command-line tool for deduplicating Python code. Given one reference .py file and zero or more target files/directories, it parses every target with the ast module, hashes each top-level function (argument and return annotations plus a dedented, blank-stripped body), and flags functions whose hash exists in the reference. The default mode is a scan-only report; a flag applies the removal by deleting duplicate function blocks bottom-up so line numbers stay valid. Typical use is scanning a project directory on-device.

## Interface

Module functions (exact signatures):
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]
- normalize_function_body(lines: Sequence[str], start_idx: int, end_idx: int) -> str
- compute_function_hash(path: Path, func_node: ast.FunctionDef) -> str | None
- extract_top_level_functions(path: Path) -> dict[str, dict[str, Any]] | None
- process_target_file(target_path: Path, ref_hashes: dict[str, str], apply: bool = False) -> dict[str, Any]
- expand_input_paths(inputs: Sequence[str]) -> list[Path]
- parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace
- main(argv: Sequence[str] | None = None) -> int

Constants: POOL_SIZE: int = 8; a module-level _RGLIB_SKIP_DIRS set of heavy directory names (.git, .hg, .svn, __pycache__, caches, venvs, env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

CLI (prog is the script name, RawDescriptionHelpFormatter with an examples epilog):
- positional reference: reference .py file (help: functions to keep).
- positional inputs, nargs="*": target files/directories (default: current directory).
- -w / --write, action store_true: apply changes (default dry-run).
Entry point: under the main guard, exit with main()'s return code. Exit 0 on success, 1 on reference validation failures.

## Behavior & Invariants

rglob: scandir-based recursive walk matching the fnmatch pattern case-sensitively; never follows symlinks (files or directories); silently ignores unreadable directories; skips directory names in the skip set; patterns containing a slash delegate to Path.rglob.

Hashing: the hash input is the ast.dump of the function's arguments, plus the dump of the return annotation when present, then a newline, then the body text starting after the first def line that contains a colon and is not a decorator line. Body normalization: blank lines are ignored for indentation measurement, every line is dedented by the minimal indentation of the non-blank lines, blank lines are emitted empty; an empty or all-blank body is the empty string. Any file-read error yields None (function unhashable). Only ast.FunctionDef nodes that are direct children of the module count (no methods, no nested functions). Extraction returns None on any parse failure. process_target_file returns a dict with keys file, status, duplicates (and error when applicable); statuses: "skipped" (parse failed or no functions), "ok" (no duplicates), "found" (dry-run; duplicates carry name, lineno, end_lineno, ref_name), "updated" (apply mode; duplicates is the list of removed names), "error" (apply failed; message string).

Removal: duplicates are sorted by descending start line; each deletion start is walked upward past immediately preceding decorator lines and blank lines; the line range is deleted and the file rewritten from the remaining lines. Matching is by hash, not by name; the reference hash map maps each hash to the reference function name (later duplicates overwrite earlier ones).

Input expansion: no inputs means all *.py under the current directory; a .py file argument is taken directly; non-.py file arguments are ignored; directories are walked recursively; the result is a sorted set with the reference file itself excluded.

Parallelism: a multiprocessing.Pool of POOL_SIZE workers with one apply_async per target; results are consumed in submission order.

Reporting and validation: skipped targets print a skip marker, ok targets a check marker, found duplicates are logged as warnings with comma-joined names, updated files print removed names, errors are logged with the message. Reference validation: missing file, non-.py suffix, unparseable file, or zero functions each log an error or warning and return 1. No target files -> warning, return 0. A separator line of dashes brackets the scan; the final summary counts duplicates found or removed and, in dry-run mode, reminds the user how to apply.

## Constraints

; from __future__ import annotations. Stdlib only plus loguru (logger error/warning calls); multiprocessing.Pool and loguru are imported inside main() to keep module import light. pathlib for all path handling; complete type annotations suitable for strict checking.

## Known Issues

The help epilog and module docstring reference an -a/--apply flag, but the real flag is -w/--write. Implement -w/--write and correct the example text to use it.
"""

from __future__ import annotations
import argparse
import ast
from collections.abc import Sequence
from fnmatch import fnmatchcase
import hashlib
import os
from pathlib import Path
import sys
from typing import Any, Optional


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


POOL_SIZE: int = 8


def normalize_function_body(lines: Sequence[str], start_idx: int, end_idx: int) -> str:
    body_lines: list[str] = list(lines[start_idx:end_idx])
    if not body_lines:
        return ""
    stripped: list[str] = [line for line in body_lines if line.strip()]
    if not stripped:
        return ""
    min_indent: int = min(len(line) - len(line.lstrip()) for line in stripped)
    return "\n".join(line[min_indent:] if line.strip() else "" for line in body_lines)


def compute_function_hash(path: Path, func_node: ast.FunctionDef) -> str | None:
    try:
        lines: list[str] = path.read_text().splitlines(keepends=True)
    except Exception:
        return None

    start_line: int = func_node.lineno - 1
    end_line: int = func_node.end_lineno if func_node.end_lineno is not None else start_line + 1
    func_lines: list[str] = lines[start_line:end_line]

    body_start: int = 0
    for i, line in enumerate(func_lines):
        if ":" in line and not line.strip().startswith("@"):
            body_start = i + 1
            break

    sig: str = ast.dump(func_node.args)
    if func_node.returns:
        sig += ast.dump(func_node.returns)

    body: str = normalize_function_body(func_lines, body_start, len(func_lines))
    content: str = f"{sig}\n{body}"
    return hashlib.md5(content.encode()).hexdigest()


def extract_top_level_functions(path: Path) -> dict[str, dict[str, Any]] | None:
    try:
        tree: ast.Module = ast.parse(path.read_text(), filename=str(path))
    except SyntaxError:
        return None
    except Exception:
        return None

    functions: dict[str, dict[str, Any]] = {}
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.FunctionDef):
            content_hash: str | None = compute_function_hash(path, node)
            if content_hash:
                functions[node.name] = {
                    "name": node.name,
                    "hash": content_hash,
                    "lineno": node.lineno,
                    "end_lineno": node.end_lineno,
                }
    return functions


def process_target_file(target_path: Path, ref_hashes: dict[str, str], apply: bool = False) -> dict[str, Any]:
    funcs: dict[str, dict[str, Any]] | None = extract_top_level_functions(target_path)
    if funcs is None or not funcs:
        return {"file": target_path, "status": "skipped", "duplicates": []}

    duplicates: list[dict[str, Any]] = []
    for func_name, func_info in funcs.items():
        if func_info["hash"] in ref_hashes:
            duplicates.append({
                "name": func_name,
                "lineno": func_info["lineno"],
                "end_lineno": func_info["end_lineno"],
                "ref_name": ref_hashes[func_info["hash"]],
            })

    if not duplicates:
        return {"file": target_path, "status": "ok", "duplicates": []}

    if apply:
        try:
            lines: list[str] = target_path.read_text().splitlines(keepends=True)
            duplicates.sort(key=lambda x: x["lineno"], reverse=True)
            removed: list[str] = []
            for dup in duplicates:
                start: int = dup["lineno"] - 1
                end: int = dup["end_lineno"]
                while start > 0 and (lines[start - 1].strip().startswith("@") or lines[start - 1].strip() == ""):
                    start -= 1
                del lines[start:end]
                removed.append(dup["name"])
            target_path.write_text("".join(lines))
            return {"file": target_path, "status": "updated", "duplicates": removed}
        except Exception as e:
            return {"file": target_path, "status": "error", "error": str(e), "duplicates": []}

    return {"file": target_path, "status": "found", "duplicates": duplicates}


def expand_input_paths(inputs: Sequence[str]) -> list[Path]:
    py_files: set[Path] = set()
    if not inputs:
        py_files.update(rglob(Path("."), "*.py"))
    else:
        for item in inputs:
            path: Path = Path(item)
            if path.is_file() and path.suffix == ".py":
                py_files.add(path)
            elif path.is_dir():
                py_files.update(rglob(path, "*.py"))
    return sorted(py_files)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Remove duplicate functions from Python files",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  %(prog)s ref.py module.py\n"
            "  %(prog)s ref.py src/\n"
            "  %(prog)s ref.py  # scan current dir\n"
            "  %(prog)s -a ref.py target.py  # actually remove"
        ),
    )
    parser.add_argument("reference", help="Reference file (functions to keep)")
    parser.add_argument("inputs", nargs="*", help="Target files/directories (default: .)")
    parser.add_argument("-w", "--write", action="store_true", help="Apply changes (default: dry-run)")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    from multiprocessing import Pool
    from loguru import logger

    args: argparse.Namespace = parse_args(argv)

    ref_path: Path = Path(args.reference)
    if not ref_path.exists():
        logger.error(f"❌ Reference file not found: {ref_path}")
        return 1
    if ref_path.suffix != ".py":
        logger.error("❌ Reference must be a .py file")
        return 1

    print(f"📖 Analyzing reference: {ref_path}")
    ref_funcs: dict[str, dict[str, Any]] | None = extract_top_level_functions(ref_path)
    if ref_funcs is None:
        logger.error("❌ Failed to parse reference file")
        return 1
    if not ref_funcs:
        logger.warning("⚠️  No functions found in reference")
        return 1

    ref_hashes: dict[str, str] = {info["hash"]: info["name"] for info in ref_funcs.values()}
    print(f"  Found {len(ref_hashes)} functions")

    target_files: list[Path] = expand_input_paths(args.inputs)
    target_files = [f for f in target_files if f != ref_path]
    if not target_files:
        logger.warning("⚠️  No target files found")
        return 0

    mode: str = "applying" if args.write else "scanning"
    print(f"\n🔍 {mode} {len(target_files)} file(s)...")
    print("-" * 40)

    total_duplicates: int = 0
    total_updated: int = 0

    with Pool(processes=POOL_SIZE) as pool:
        async_results: list[Any] = [
            pool.apply_async(process_target_file, (f, ref_hashes, args.write)) for f in target_files
        ]
        for async_result in async_results:
            result: dict[str, Any] = async_result.get()
            status: str = result["status"]
            if status == "skipped":
                print(f"⊘  {result['file']}")
            elif status == "ok":
                print(f"✅ {result['file']}")
            elif status == "found":
                total_duplicates += len(result["duplicates"])
                names: str = ", ".join(d["name"] for d in result["duplicates"])
                logger.warning(f"⚠️  {result['file']}: {names}")
            elif status == "updated":
                total_updated += len(result["duplicates"])
                names = ", ".join(result["duplicates"])
                print(f"✂️  {result['file']}: removed {names}")
            elif status == "error":
                logger.error(f"❌ {result['file']}: {result['error']}")

    print("-" * 40)
    if args.write:
        print(f"✅ Removed {total_updated} duplicate(s)")
    else:
        print(f"ℹ️  Found {total_duplicates} duplicate function(s)")
        print("   Run with -a/--apply to remove")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
