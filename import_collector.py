#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement import_collector.py, a Termux tool that inventories third-party imports under the current directory and generates a pip install script for anything missing.

## Goal
Walk the current directory for Python files, collect top-level imported module names, separate genuinely third-party ones from stdlib and local code, check which are installed, write the full third-party list to importz.txt, and produce an executable install_deps.sh that pip-installs the missing ones under their real PyPI names.

## Interface
- _RGLIB_SKIP_DIRS and rglob(root, pattern="*", skip_dirs=None): the shared corpus helper contract — scandir walk, skip-set of VCS/cache/venv directories, no symlink following, unreadable directories ignored, patterns containing a slash delegated to Path.rglob.
- PACKAGE_MAPPING: import-name to PyPI-name pairs exactly: cv2 to opencv-python, PIL to Pillow, sklearn to scikit-learn, yaml to PyYAML, google to google-cloud-storage, dotenv to python-dotenv, bs4 to beautifulsoup4, fitz to pymupdf, skimage to scikit-image, telegram to python-telegram-bot, dateutil to python-dateutil, git to GitPython, jwt to PyJWT, OpenGL to PyOpenGL.
- get_imports_from_file(path) -> set[str]: ast-parse the file as UTF-8; collect the first dotted segment of every ast.Import name and of every level-0 ImportFrom module; SyntaxError and UnicodeDecodeError contribute nothing.
- check_status(module_name) -> bool: True when importlib.metadata.distribution resolves; on PackageNotFoundError, True only when importlib.util.find_spec finds the module.
- main() -> None; entry raise SystemExit(main()); no argparse.

## Behavior & Invariants
- Local names excluded from third-party: stems of top-level .py files plus names of subdirectories containing an __init__.py; sys.stdlib_module_names and the literal __future__ are also excluded.
- Scanned set: every path from rglob(cwd) for which dh.is_python_file is true, except entries named importz.txt or install_deps.sh.
- When third-party imports exist: write importz.txt as the sorted names joined by newlines, UTF-8. Print an emoji-prefixed status line with the third-party count, and a comma-separated already-installed list when any. For missing ones: write install_deps.sh containing a POSIX shell shebang line and one "pip install ..." command with the mapped names; chmod it adding all executable bits (0o111) to its existing mode; print the missing names and a hint to run the script. When nothing is missing, delete any stale install_deps.sh and print that the environment is fully satisfied.
- With no third-party imports: print an informational line and write no files.

## Constraints
 Stdlib: ast, fnmatch.fnmatchcase, importlib.metadata, importlib.util, os, pathlib, sys. External dh: is_python_file(path) -> bool. Nothing else third-party.
"""

from __future__ import annotations
import ast
from fnmatch import fnmatchcase
import importlib.metadata
import importlib.util
import os
from pathlib import Path
import sys

from dh import is_python_file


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


PACKAGE_MAPPING = {
    "cv2": "opencv-python",
    "PIL": "Pillow",
    "sklearn": "scikit-learn",
    "yaml": "PyYAML",
    "google": "google-cloud-storage",
    "dotenv": "python-dotenv",
    "bs4": "beautifulsoup4",
    "fitz": "pymupdf",
    "skimage": "scikit-image",
    "telegram": "python-telegram-bot",
    "dateutil": "python-dateutil",
    "git": "GitPython",
    "jwt": "PyJWT",
    "OpenGL": "PyOpenGL",
}


def get_imports_from_file(path: Path):
    imports = set()
    try:
        with Path(path).open(encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(n.name.split(".")[0] for n in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                imports.add(node.module.split(".")[0])
    except (SyntaxError, UnicodeDecodeError):
        pass
    return imports


def check_status(module_name) -> bool:
    try:
        importlib.metadata.distribution(module_name)
        return True
    except importlib.metadata.PackageNotFoundError:
        spec = importlib.util.find_spec(module_name)
        return spec is not None


def main() -> None:
    cwd = Path()
    output_file = cwd / "importz.txt"
    pip_script = cwd / "install_deps.sh"
    all_imports = set()
    local_names = {p.stem for p in cwd.glob("*.py")}
    local_names.update({p.name for p in cwd.iterdir() if p.is_dir() and (p / "__init__.py").exists()})
    std_libs = getattr(sys, "stdlib_module_names", set())
    for path in rglob(cwd, "*"):
        if is_python_file(path) and path.name not in {"importz.txt", "install_deps.sh"}:
            all_imports.update(get_imports_from_file(path))
    third_party = [imp for imp in all_imports if imp not in std_libs and imp not in local_names and imp != "__future__"]
    missing_for_pip = []
    already_installed = []
    for imp in sorted(third_party):
        if check_status(imp):
            already_installed.append(imp)
        else:
            pip_name = PACKAGE_MAPPING.get(imp, imp)
            missing_for_pip.append(pip_name)
    if third_party:
        output_file.write_text("\n".join(sorted(third_party)), encoding="utf-8")
        print(f"✅ Found {len(third_party)} 3rd-party dependencies.")
        if already_installed:
            print(f"📦 Already installed: {', '.join(already_installed)}")
        if missing_for_pip:
            install_cmd = f"pip install {' '.join(missing_for_pip)}"
            pip_script.write_text(f"#!/bin/sh\n{install_cmd}\n", encoding="utf-8")
            pip_script.chmod(pip_script.stat().st_mode | 73)
            print(f"⚠️  Missing: {', '.join(missing_for_pip)}")
            print(f"🚀 Run this to install missing: ./{pip_script.name}")
        else:
            if pip_script.exists():
                pip_script.unlink()
            print("✨ Environment is fully satisfied!")
    else:
        print("ℹ️ No 3rd-party imports found.")


if __name__ == "__main__":
    raise SystemExit(main())
