#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement ex_comments.py, a tree-sitter based Termux script that harvests top-level comment nodes from Python files and writes them into per-folder output files.

## Goal
Walk the current directory for .py files, parse each with tree-sitter, collect the source text of every top-level node whose node type is in the module set VALID = {"comment", "expression_statements"}, and write the collected snippets grouped by containing folder into output/{folder}/imports.py. On completion print a completion line reporting the number of folders processed. The driver runs at import time: there is no main guard or main() function.

## Interface
- rglob(root, pattern="*", skip_dirs=None): recursive fnmatch matcher built on os.scandir; returns a list of Path; never follows or returns symlinks; silently ignores unreadable directories (OSError); does not descend into names in the skip-dir set (default _RGLIB_SKIP_DIRS: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); entries inside skipped dirs still match if their name fits the pattern; patterns containing a slash delegate to pathlib root.rglob(pattern).
- extract_file(src: bytes, tree: Tree) -> list[str]: returns the decoded source slice (start byte to end byte) of each child of the tree root whose type is in VALID.
- Module-level setup: a Parser configured with the Python language, OUT_DIR = Path("output") created with exist_ok, and the VALID set.

## Behavior and Invariants
Language loading: try tspack.get_language("python"); on ImportError or LookupError fall back to Language(tree_sitter_python.language()). Driver: for each rglob(Path(), "*.py") match, skip files with any path component starting with a dot or a component equal to site-packages, and skip files inside OUT_DIR. Read bytes, parse, extract; when snippets exist, group them under the file's parent directory made relative to "." joining per-file snippet lists with newlines. Output: for each folder with content, write output/{folder}/imports.py with the folder's snippets joined by a blank line, creating parent directories as needed. Unreadable source files propagate their exception.

## Constraints
; from __future__ import annotations. Stdlib: collections (defaultdict), fnmatch (fnmatchcase), os, pathlib. Third-party: tree_sitter (Language, Parser, Tree; parser.language assignment), tree_sitter_python (language() -> language capsule), and tspack as the preferred language pack.

## Spec Gaps
The node type "expression_statements" (plural) does not occur in the standard tree-sitter-python grammar, so only genuine top-level comment nodes match reliably; keep the VALID-based filter as specified and treat unknown node types as non-matches.
"""

from __future__ import annotations
from collections import defaultdict
from fnmatch import fnmatchcase
import os
from pathlib import Path

from tree_sitter import Language, Parser, Tree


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
    import tspack

    _LANGUAGE = tspack.get_language("python")
except (ImportError, LookupError):
    import tree_sitter_python as tsp

    _LANGUAGE = Language(tsp.language())

parser = Parser()
parser.language = _LANGUAGE
OUT_DIR = Path("output")
OUT_DIR.mkdir(exist_ok=True)
VALID = {"comment", "expression_statements"}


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
