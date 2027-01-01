#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement rmall.py, a LibCST-based Termux script that removes every __all__ assignment statement from Python files under the current directory tree.

## Goal
For each .py file below the current directory, parse it with LibCST, delete any statement whose assignment target is (or includes) the name __all__, and rewrite the file only when the code actually changed, printing "Updated {path}" for each rewritten file. The driver runs at import time: there is no main guard, main() function, or CLI arguments. Parse or read failures propagate as exceptions.

## Interface
- rglob(root, pattern="*", skip_dirs=None): recursive fnmatch matcher built on os.scandir; returns a list of Path; never follows or returns symlinks; silently ignores unreadable directories (OSError); does not descend into names in the skip-dir set (default _RGLIB_SKIP_DIRS: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); entries inside skipped dirs still match if their name fits the pattern; patterns containing a slash delegate to pathlib root.rglob(pattern).
- assigns_all(target: cst.BaseExpression) -> bool: True when the target is a Name with value "__all__"; for a Tuple or List target, True when any contained element's value satisfies the same rule; anything else False.
- class RemoveAll(cst.CSTTransformer) with three leave methods, each returning cst.RemoveFromParent() when the whole statement assigns __all__ and otherwise the node unchanged: leave_Assign (checks every target of the assignment), leave_AnnAssign (checks the annotated target), leave_AugAssign (checks the augmented-assignment target). Return type of each is cst.BaseSmallStatement or cst.RemovalSentinel.

## Behavior and Invariants
Iterate rglob(Path("."), "*.py"), read each file as utf-8, run cst.parse_module(source).visit(RemoveAll()).code, and compare against the original source; write back only on a difference, so untouched files keep their exact bytes (formatting and comments are otherwise preserved by the round-trip). Every assignment form counts: plain assignment, annotated assignment, and augmented assignment, including multi-target assignments where any target is __all__ or a tuple/list element named __all__.

## Constraints
. No __future__ import in this module. Stdlib: fnmatch (fnmatchcase), os, pathlib. Third-party: libcst as cst - parse_module(str) -> Module, .visit(transformer) -> Module, .code -> source string, CSTTransformer leave_<NodeType> hooks, RemoveFromParent sentinel, node types Assign (with .targets each having .target), AnnAssign (.target), AugAssign (.target), Name (.value), Tuple and List (with .elements each having .value).
"""

from fnmatch import fnmatchcase
import os
from pathlib import Path

import libcst as cst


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


def assigns_all(target: cst.BaseExpression) -> bool:
    if isinstance(target, cst.Name):
        return target.value == "__all__"
    if isinstance(target, (cst.Tuple, cst.List)):
        return any(assigns_all(element.value) for element in target.elements)
    return False


class RemoveAll(cst.CSTTransformer):
    def leave_Assign(
        self, original_node: cst.Assign, updated_node: cst.Assign
    ) -> cst.BaseSmallStatement | cst.RemovalSentinel:
        if any(assigns_all(target.target) for target in updated_node.targets):
            return cst.RemoveFromParent()
        return updated_node

    def leave_AnnAssign(
        self, original_node: cst.AnnAssign, updated_node: cst.AnnAssign
    ) -> cst.BaseSmallStatement | cst.RemovalSentinel:
        if assigns_all(updated_node.target):
            return cst.RemoveFromParent()
        return updated_node

    def leave_AugAssign(
        self, original_node: cst.AugAssign, updated_node: cst.AugAssign
    ) -> cst.BaseSmallStatement | cst.RemovalSentinel:
        if assigns_all(updated_node.target):
            return cst.RemoveFromParent()
        return updated_node


for path in rglob(Path("."), "*.py"):
    source = path.read_text(encoding="utf-8")
    updated = cst.parse_module(source).visit(RemoveAll()).code
    if updated != source:
        path.write_text(updated, encoding="utf-8")
        print(f"Updated {path}")
