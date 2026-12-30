#!/data/data/com.termux/files/usr/bin/env python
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
