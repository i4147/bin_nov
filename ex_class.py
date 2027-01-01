#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a tree-sitter based extractor that harvests every top-level class definition from the Python files of the current directory tree and stores them per folder under output/.

## Interface
- rglob(root, pattern="*", skip_dirs=None): standard scandir recursive matcher (fnmatchcase patterns, never follows symlinks, skips _RGLIB_SKIP_DIRS: .git, __pycache__, caches, venvs, node_modules, site-packages, build dirs; unreadable dirs ignored; slash patterns delegate to pathlib rglob).
- extract_file(src: bytes, tree: Tree) -> list[str]: given the source bytes and a parsed tree_sitter Tree, return the decoded source text of each direct child of the root node whose node.type is in VALID = {"class_definition"}.
- Module constants: parser is a tree_sitter Parser configured for Python via Language(tsp.language()); OUT_DIR = Path("output") created with exist_ok=True at import time; folder_imports is a defaultdict(list).

## Behavior & Invariants
No main guard and no CLI: the scan runs at import time. For each rglob(Path(), "*.py") result: skip files with any path part starting with a dot, files containing a site-packages part, and anything inside OUT_DIR. Parse each file with the Python parser and extract its top-level class definitions; non-empty results are appended to folder_imports[relative-folder-path] as one newline-joined block per file. Then for every folder with content create output/<folder>/ and write imports.py containing the blocks joined by blank lines. Finally print a completion summary counting the processed folders.

## Constraints
; from __future__ import annotations; stdlib collections/fnmatch/os/pathlib; third-party tree_sitter (Language, Parser, Tree) and tree_sitter_python (imported as tsp, providing tsp.language()) are required.
"""

from __future__ import annotations
from collections import defaultdict
from fnmatch import fnmatchcase
import os
from pathlib import Path

from tree_sitter import Language, Parser, Tree
import tree_sitter_python as tsp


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


parser = Parser()
parser.language = Language(tsp.language())
OUT_DIR = Path("output")
OUT_DIR.mkdir(exist_ok=True)
VALID = {"class_definition"}


def extract_file(src: bytes, tree: Tree) -> list[str]:
    root = tree.root_node
    return [src[node.start_byte : node.end_byte].decode() for node in root.children if node.type in VALID]


folder_imports = defaultdict(list)
for py in rglob(Path(), "*.py"):
    if any(part.startswith(".") for part in py.parts) or "site-packages" in py.parts:
        continue
    if OUT_DIR in py.parents:
        continue
    src = py.read_bytes()
    tree = parser.parse(src)
    imports = extract_file(src, tree)
    if imports:
        folder_path = py.parent
        relative_folder = folder_path.relative_to(".")
        folder_imports[relative_folder].append("\n".join(imports))
for folder, imports_list in folder_imports.items():
    if not imports_list:
        continue
    out_file = OUT_DIR / folder / "imports.py"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    content = "\n\n".join(imports_list)
    out_file.write_text(content)
print(f"""
✨ Done! Processed {len(folder_imports)} folder(s)""")
