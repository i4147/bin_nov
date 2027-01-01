#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement eximports2.py, a Termux script that extracts top-level import statements from Python files into per-folder imports.py files under output/.

## Goal
Parse every .py file in the current tree with tree-sitter, collect its top-level import and import-from statements verbatim, and write one imports.py per source folder gathering those statements under per-file comment headers.

## Interface
Language setup: try tspack.get_language("python"); on ImportError or LookupError fall back to tree_sitter_python via Language(tsp.language()). A Parser is created with its language attribute set; OUT_DIR = Path("output") is created at import time; VALID = {"import_statement", "import_from_statement"}.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips the fixed set of VCS/cache/venv/node_modules/build dirs; slashed patterns delegate to Path.rglob.
- extract_file(src: bytes, tree: Tree) -> list[str]: the decoded source slices of the root node's direct children whose type is in VALID.
- get_relative_path(path: Path, base_path: Path) -> Path: path.relative_to(base_path), falling back to the path itself on ValueError.

## Behavior & Invariants
- The scan executes at import time (no main guard); module-level state: folder_imports (defaultdict of folder to entry list), processed_files_count, folders_found (set of folder strings).
- Skipped files: any path containing a dot-prefixed part, any path with a site-packages part, and anything inside OUT_DIR.
- Each parsed file contributing imports gets the header "# === <file name> ===" plus a newline and its newline-joined imports, appended under its parent folder key (relative to the base path); read or parse failures print a warning line with the path and error and continue.
- Output: for each folder, write OUT_DIR/<folder>/imports.py (creating parents) containing "# Auto-generated imports file for folder: <folder>" followed by the entries joined with blank lines; print "✅ saved: <path> (<n> files)" per folder.
- Finish by printing the processed file and folder counts and the sorted folder names.

## Constraints
Termux shebang; from __future__ import annotations; stdlib (collections, fnmatch, os, pathlib) plus tree_sitter (Language, Parser, Tree) with tspack preferred and tree_sitter_python as fallback.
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
VALID = {"import_statement", "import_from_statement"}


def extract_file(src: bytes, tree: Tree) -> list[str]:
    root = tree.root_node
    return [src[node.start_byte : node.end_byte].decode() for node in root.children if node.type in VALID]


def get_relative_path(path: Path, base_path: Path) -> Path:
    try:
        return path.relative_to(base_path)
    except ValueError:
        return path


folder_imports = defaultdict(list)
processed_files_count = 0
folders_found = set()
for py in rglob(Path(), "*.py"):
    if any(part.startswith(".") for part in py.parts) or "site-packages" in py.parts:
        continue
    if OUT_DIR in py.parents:
        continue
    try:
        src = py.read_bytes()
        tree = parser.parse(src)
        imports = extract_file(src, tree)
        if imports:
            folder_path = py.parent
            relative_folder = get_relative_path(folder_path, Path())
            folders_found.add(str(relative_folder))
            file_header = f"# === {py.name} ===\n"
            folder_imports[relative_folder].append(file_header + "\n".join(imports))
            processed_files_count += 1
    except Exception as e:
        print(f"⚠️  Error processing {py}: {e}")
for folder, imports_list in folder_imports.items():
    if not imports_list:
        continue
    out_file = OUT_DIR / folder / "imports.py"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    content = "\n\n".join(imports_list)
    header = f"# Auto-generated imports file for folder: {folder}\n"
    out_file.write_text(header + content)
    print(f"✅ saved: {out_file} ({len(imports_list)} files)")
print(f"""
✨ Done! Processed {processed_files_count} files in {len(folder_imports)} folder(s)""")
print(f"📁 Folders: {', '.join(sorted(folders_found))}")
