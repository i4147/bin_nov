#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Build a MIME-type to file-extension map from all JSON files under the current directory.

## Goal
The module recursively finds *.json files, extracts MIME-type/extension pairs from freedesktop-style JSON (mime-type nodes carrying glob patterns), and writes a sorted mapping to mime_to_ext.json, printing "Saved {n} MIME entries to mime_to_ext.json". Empty input yields an empty JSON object.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive matcher; skips symlinks; prunes the standard skip set _RGLIB_SKIP_DIRS (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); entries matching the fnmatch pattern are collected even when they are directories; unreadable dirs are skipped silently; patterns containing a slash delegate to Path.rglob.
- extract_mime_and_extensions(obj) -> list[tuple[str, str]]: walks dicts and lists recursively; a dict holding key "mime-type" whose value is a dict with "@type" and "glob" (a dict or a list of dicts) yields ("@type" value, "." plus the pattern remainder) for every glob "@pattern" starting "*." and longer than two characters; recursion continues into all nested values.
- build_mime_to_ext(cwd: Path) -> dict[str, list[str]]: scans rglob(cwd, "*.json"), skips the output file itself by resolved path, silently ignores files that fail to open or parse; accumulates mime-type to a set of extensions; returns sorted keys, each with a sorted list.
- main() -> None. Constant: OUTPUT_FILE = Path("mime_to_ext.json").

## Behavior
Output is json.dump(mapping, indent=2, ensure_ascii=False) written utf-8. Individual bad files never abort the run.

## Constraints
 with the annotations future import; stdlib only: collections, fnmatch, json, os, pathlib.
"""

from __future__ import annotations
from collections import defaultdict
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path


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


OUTPUT_FILE = Path("mime_to_ext.json")


def extract_mime_and_extensions(obj):
    results = []
    if isinstance(obj, dict):
        if "mime-type" in obj:
            mt = obj["mime-type"]
            if isinstance(mt, dict):
                mime_type = mt.get("@type")
                glob = mt.get("glob")
                globs = []
                if isinstance(glob, dict):
                    globs = [glob]
                elif isinstance(glob, list):
                    globs = glob
                for g in globs:
                    if isinstance(g, dict):
                        pattern = g.get("@pattern", "")
                        if pattern.startswith("*.") and len(pattern) > 2:
                            ext = "." + pattern[2:]
                            if mime_type:
                                results.append((mime_type, ext))
        for value in obj.values():
            results.extend(extract_mime_and_extensions(value))
    elif isinstance(obj, list):
        for item in obj:
            results.extend(extract_mime_and_extensions(item))
    return results


def build_mime_to_ext(cwd: Path) -> dict[str, list[str]]:
    mime_to_ext = defaultdict(set)
    for json_file in rglob(cwd, "*.json"):
        if json_file.resolve() == OUTPUT_FILE.resolve():
            continue
        try:
            with json_file.open("r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        for mime_type, ext in extract_mime_and_extensions(data):
            mime_to_ext[mime_type].add(ext)
    return {k: sorted(v) for k, v in sorted(mime_to_ext.items())}


def main() -> None:
    cwd = Path()
    mime_to_ext = build_mime_to_ext(cwd)
    with OUTPUT_FILE.open("w", encoding="utf-8") as f:
        json.dump(mime_to_ext, f, indent=2, ensure_ascii=False)
    print(f"Saved {len(mime_to_ext)} MIME entries to {OUTPUT_FILE}")


if __name__ == "__main__":
    raise SystemExit(main())
