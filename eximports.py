#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a scanner that parses every Python file under the cwd with tree-sitter, extracts top-level imports, filters out stdlib and installed packages, and writes the sorted third-party module names to importz.txt.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list of Path: os.scandir-based recursive walk matching fnmatchcase on entry names; never follows symlinks; skips skip_dirs (default _RGLIB_SKIP_DIRS = .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); patterns containing a slash delegate to Path.rglob; matching directories are included in the result (callers filter with is_file()); OSError on a directory silently aborts that subtree.
- Constants: POOL_SIZE = 8; OUTPUT_FILE = "importz.txt"; VALID_NODE_TYPES = frozenset of "import_statement" and "import_from_statement"; STDLIB = frozenset(sys.stdlib_module_names).
- _make_parser() -> tree_sitter.Parser: prefer tspack.get_parser("python"); on ImportError or LookupError build Parser() with parser.language = Language(tree_sitter_python.language()).
- process_file(path: Path) -> list of str: read bytes, parse, return the decoded source text of every top-level child node whose type is in VALID_NODE_TYPES (imports nested in functions or classes are ignored).
- normalize_import(import_line: str) -> str or None: lowercase and strip; "import x..." -> module up to " as ", then up to the first dot; "from x ..." -> same slicing after rejecting relative (dot-prefixed) modules; empty or underscore-leading names -> None; anything else -> None.
- _get_installed_pkgs() -> set of str: importlib.metadata distributions; Name metadata (failure -> skip) normalized by replacing hyphens with underscores and lowercasing.
- process_files_parallel(files: list of Path) -> set of str: empty input -> empty set; multiprocessing.Pool(8) imap_unordered of process_file, union of results.
- filter_imports(imports: set of str) -> list of str: normalize each, drop stdlib and installed matches, append one newline to each kept name, return a sorted unique list.
- get_pyfiles(root) -> list of Path: rglob "*.py" filtered to files.
- main(argv=None) -> int.

## Behavior & Invariants
- No CLI options: any argv is accepted and ignored; the scan root is always the current working directory.
- Loguru logs "{n} python files found"; after processing, writes "".join(filtered_imports) utf-8 to importz.txt in the cwd and logs each kept import (stripped) via loguru; returns 0.
- An empty project still yields an empty importz.txt.

## Constraints
Stdlib: collections.abc.Iterable, fnmatch.fnmatchcase, os, pathlib, sys, typing.Final, importlib.metadata, multiprocessing (imported in functions). Third-party: tree_sitter (Language, Parser), tree_sitter_python, tspack (get_parser(name) -> configured Parser, raising ImportError or LookupError when unavailable), loguru. Shebang + from __future__ import annotations.
"""

from __future__ import annotations
from collections.abc import Iterable
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
from typing import Final, Optional

from tree_sitter import Language, Parser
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


POOL_SIZE: Final[int] = 8
OUTPUT_FILE: Final[str] = "importz.txt"
VALID_NODE_TYPES: Final[frozenset[str]] = frozenset({"import_statement", "import_from_statement"})
STDLIB: Final[frozenset[str]] = frozenset(getattr(sys, "stdlib_module_names", ()))


def _make_parser() -> Parser:
    import tree_sitter_python as tsp

    try:
        return tspack.get_parser("python")
    except (ImportError, LookupError):
        parser: Parser = Parser()
        parser.language = Language(tsp.language())
        return parser


def process_file(path: Path) -> list[str]:
    file_path: Path = Path(path)
    src: bytes = file_path.read_bytes()
    parser: Parser = _make_parser()
    tree = parser.parse(src)
    root = tree.root_node
    results: list[str] = []
    child = None
    for child in root.children:
        if child.type in VALID_NODE_TYPES:
            results.append(src[child.start_byte : child.end_byte].decode())
    return results


def normalize_import(import_line: str) -> str | None:
    line: str = import_line.lower().strip()
    if line.startswith("import "):
        module: str = line[7:]
        if " as " in module:
            module = module[: module.index(" as ")]
        if "." in module:
            module = module[: module.index(".")]
        return module if module and not module.startswith("_") else None
    if line.startswith("from "):
        module = line[5:]
        if module.startswith("."):
            return None
        if " import" in module:
            module = module[: module.index(" import")]
        if " as " in module:
            module = module[: module.index(" as ")]
        if "." in module:
            module = module[: module.index(".")]
        return module if module and not module.startswith("_") else None
    return None


def _get_installed_pkgs() -> set[str]:
    from importlib.metadata import distributions

    pkgs: set[str] = set()
    dist = None
    for dist in distributions():
        name: str | None = None
        try:
            name = dist.metadata["Name"]
        except Exception:  # noqa: BLE001
            name = None
        if name:
            pkgs.add(name.replace("-", "_").lower())
    return pkgs


def process_files_parallel(files: list[Path]) -> set[str]:
    from multiprocessing import Pool

    all_imports: set[str] = set()
    if not files:
        return all_imports
    with Pool(processes=POOL_SIZE) as pool:
        result: list[str]
        for result in pool.imap_unordered(process_file, files):
            all_imports.update(result)
    return all_imports


def filter_imports(imports: set[str]) -> list[str]:
    installed_pkgs: set[str] = _get_installed_pkgs()
    excluded: set[str] = set(STDLIB) | installed_pkgs
    filtered: list[str] = []
    imp: str
    for imp in imports:
        normalized: str | None = normalize_import(imp)
        if normalized and normalized not in excluded:
            filtered.append(normalized + "\n")
    return sorted(set(filtered))


def get_pyfiles(root: Path) -> list[Path]:
    return [p for p in rglob(root, "*.py") if p.is_file()]


def main(argv: Iterable[str] | None = None) -> int:
    from loguru import logger

    _ = list(argv) if argv is not None else sys.argv[1:]

    outfile: Path = Path(OUTPUT_FILE)
    cwd: Path = Path.cwd()
    pyfiles: list[Path] = get_pyfiles(cwd)
    logger.info("{} python files found", len(pyfiles))

    all_imports: set[str] = process_files_parallel(pyfiles)
    filtered_imports: list[str] = filter_imports(all_imports)

    outfile.write_text("".join(filtered_imports), encoding="utf-8")
    imp: str
    for imp in filtered_imports:
        logger.info("{}", imp.strip())

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
