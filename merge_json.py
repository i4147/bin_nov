#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement merge_json.py, a Termux CLI that merges JSON files from given paths or directories into one array-valued output file.

## Goal
Collect .json files (explicitly or by walking directories), parse them in parallel, concatenate their contents into a single list, and dump it to merged.json (or a unique variant when that name exists).

## Interface
argparse (Russian help text; description "Объединение JSON-файлов."): positional input_paths, nargs="*", help describing that omitted paths mean the current directory; --output/-o, default "merged.json", help "output file name".
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips the fixed set of VCS/cache/venv/node_modules/build dirs; slashed patterns delegate to Path.rglob.
- load_json_file(path) -> list: parses UTF-8 JSON; a top-level list passes through, any other value is wrapped in a single-element list; a JSONDecodeError or any other exception yields an empty list.
- merge_json_files(input_paths) -> list; main() (no annotations); entry under the main guard via raise SystemExit(main()).

## Behavior & Invariants
- Collection: an input path that is a file with a .json suffix is taken directly; a directory contributes every walked *.json file; anything else prints "no json file".
- With no collected files, merge returns an empty list.
- Parsing runs in a multiprocessing Pool of 8 workers mapping load_json_file; the result lists are concatenated in input order.
- main() defaults input_paths to ["."] when none were given. With merged data, the output path is written with json.dump(merged, ensure_ascii=False, indent=4); when it already exists, dh.unique_path(out_path) supplies a fresh non-colliding name; write failures print "error". With no data, print "There is no data to write to the output file."

## Constraints
Termux shebang; from __future__ import annotations; stdlib (argparse, fnmatch, json, os, pathlib, multiprocessing imported inside merge_json_files) plus dh.unique_path (returns a non-existent variant of a taken path, e.g. name_1.ext).
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path

from dh import unique_path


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


def load_json_file(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
            else:
                return [data]
    except json.JSONDecodeError:
        return []
    except Exception:
        return []


def merge_json_files(input_paths):
    import multiprocessing

    json_files = []
    for path_str in input_paths:
        path = Path(path_str)
        if path.is_file() and path.suffix == ".json":
            json_files.append(path)
        elif path.is_dir():
            for file in rglob(path, "*.json"):
                json_files.append(file)
        else:
            print("no json file")
    if not json_files:
        return []
    with multiprocessing.Pool(8) as pool:
        list_of_data_lists = pool.map(load_json_file, json_files)
    merged_data = []
    for data_list in list_of_data_lists:
        merged_data.extend(data_list)
    return merged_data


def main():
    parser = argparse.ArgumentParser(description="Объединение JSON-файлов.")
    parser.add_argument(
        "input_paths",
        nargs="*",
        help="Пути к файлам или директориям для обработки. Если не указаны, обрабатывается текущая директория.",
    )
    parser.add_argument("--output", "-o", default="merged.json", help="output file name")
    args = parser.parse_args()
    if not args.input_paths:
        input_paths = ["."]
    else:
        input_paths = args.input_paths
    merged_result = merge_json_files(input_paths)
    if merged_result:
        out_path = Path(args.output)
        if out_path.exists():
            out_path = unique_path(out_path)
        try:
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(merged_result, f, ensure_ascii=False, indent=4)
        except Exception:
            print("error")
    else:
        print("There is no data to write to the output file.")


if __name__ == "__main__":
    raise SystemExit(main())
