#!/data/data/com.termux/files/usr/bin/env python

"""
Find .py files in the current directory (recursively) that: - compile
successfully with Python 3.14 (current interpreter) - fail to compile
with Python 3.11

Requires: python3.14 (as current interpreter) and python3.11 binary on
PATH.

"""

from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import subprocess
import sys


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


HERE = Path.cwd()
PY311: str = "python3.11"
# Compile in-process without writing __pycache__ / .pyc files.
PY311_CHECK: str = "import sys; compile(open(sys.argv[1], 'rb').read(), sys.argv[1], 'exec')"


def compiles_with_current(path: Path) -> bool:
    """Return True if the file compiles with the current interpreter (py3.14)."""
    try:
        compile(path.read_bytes(), str(path), "exec")
        return True
    except (SyntaxError, ValueError, OSError):
        return False


def compiles_with_py311(path: Path) -> bool:
    """Return True if the file compiles with python3.11."""

    try:
        result = subprocess.run([PY311, "-c", PY311_CHECK, str(path)], capture_output=True, timeout=30)
        return result.returncode == 0
    except subprocess.TimeoutExpired:
        return False


def check_file(path: Path) -> str | None:
    """Return the relative path if it's py3.14-valid but py3.11-invalid."""
    if compiles_with_current(path) and not compiles_with_py311(path):
        return path.relative_to(HERE).as_posix()
    return None


def main() -> None:

    from concurrent.futures import ThreadPoolExecutor, as_completed

    if sys.version_info[:2] != (3, 14):
        print(
            f"warning: running under Python {sys.version.split()[0]}, not 3.14. Results may be inaccurate.",
            file=sys.stderr,
        )

    if shutil.which(PY311) is None:
        sys.exit(f"error: {PY311} not found on PATH")

    py_files = [p for p in rglob(HERE, "*.py") if p.is_file()]
    matches: list[str] = []

    with ThreadPoolExecutor() as pool:
        futures = {pool.submit(check_file, p): p for p in py_files}
        for fut in as_completed(futures):
            rel = fut.result()
            if rel is not None:
                matches.append(rel)
                print(f"match: {rel}")

    if not matches:
        print("No matches found; errors.txt not created.")
        return

    matches.sort()
    (HERE / "errors.txt").write_text("\n".join(matches) + "\n", encoding="utf-8")
    print(f"\nDone. {len(matches)} file(s) written to errors.txt")


if __name__ == "__main__":
    raise SystemExit(main())
