#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Scan Lua files recursively and quarantine the ones with syntax errors.

## Goal
Parse every *.lua file under the cwd (skipping anything inside a path component named "error") with a tree-sitter Lua parser; files containing error or missing nodes move into an "error" subdirectory of their parent (collision-safe), healthy files print "OK: {path}".

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: the common scandir-based matcher (symlinks skipped, _RGLIB_SKIP_DIRS pruned, unreadable dirs silent, slashed patterns delegate to Path.rglob).
- make_parser() -> Parser: lazily imports tree_sitter_lua; prefers tspack.get_parser("lua"), falling back to Language(tree_sitter_lua.language()) wrapped in Parser(language) when tspack raises ImportError or LookupError.
- has_syntax_error(parser: Parser, source: bytes) -> bool: parser.parse(source); depth-first traversal from the root; True when any node has is_error or is_missing.
- move_to_error_dir(path: Path) -> None: creates parent/"error" (exist_ok); the target is the error dir with the file name; collisions try "{stem}_{i}{suffix}" counting from i = 1; renames and prints "Moved: {path} -> {target}".
- main() -> None.

## Behavior
Unreadable file → "Could not read {path}: {e}" and continue. Files under any "error" directory are skipped entirely. All output goes to stdout; unreadable directories are silent.

## Constraints
 required; NO annotations future import. Stdlib: fnmatch, os, pathlib. Third-party: tree_sitter (Language, Parser), tree_sitter_lua (language()), tspack (helper exposing get_parser(name)).
"""

from fnmatch import fnmatchcase
import os
from pathlib import Path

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


def make_parser() -> Parser:
    import tree_sitter_lua

    try:
        return tspack.get_parser("lua")
    except (ImportError, LookupError):
        language = Language(tree_sitter_lua.language())
        return Parser(language)


def has_syntax_error(parser: Parser, source: bytes) -> bool:
    tree = parser.parse(source)

    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.is_error or node.is_missing:
            return True
        stack.extend(node.children)
    return False


def move_to_error_dir(path: Path) -> None:
    error_dir = path.parent / "error"
    error_dir.mkdir(exist_ok=True)
    target = error_dir / path.name

    if target.exists():
        i = 1
        while True:
            candidate = error_dir / f"{path.stem}_{i}{path.suffix}"
            if not candidate.exists():
                target = candidate
                break
            i += 1
    path.rename(target)
    print(f"Moved: {path} -> {target}")


def main() -> None:
    parser = make_parser()
    cwd = Path.cwd()

    for lua_file in rglob(cwd, "*.lua"):
        if "error" in lua_file.parts:
            continue
        try:
            source = lua_file.read_bytes()
        except OSError as e:
            print(f"Could not read {lua_file}: {e}")
            continue

        if has_syntax_error(parser, source):
            move_to_error_dir(lua_file)
        else:
            print(f"OK: {lua_file}")


if __name__ == "__main__":
    raise SystemExit(main())
