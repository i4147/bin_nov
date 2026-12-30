#!/data/data/com.termux/files/usr/bin/env python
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
