#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that recursively scans the current working directory for Python files and adds or corrects their shebang lines to the Termux interpreter path, using a fixed pool of 8 worker processes and printing an emoji-decorated summary report.

## Goal
Every detected Python file under the current directory must end up with the shebang line "#!/data/data/com.termux/files/home/.local/bin/python" as its first line: files with no shebang get one prepended, files with a Python shebang pointing elsewhere get their first line replaced, and files that are already correct are left alone. Symlinks are never touched. Exit 0 when no errors, 1 when any file errored.

## Interface
Constants: _RGLIB_SKIP_DIRS, the standard skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); NEW_SHEBANG12 = "#!/data/data/com.termux/files/home/.local/bin/python" (the target shebang); PYTHON_EXTENSIONS = {".py"}; COMMON_PYTHON_NAMES = {"setup", "setup.py", "manage", "manage.py", "app", "app.py", "wsgi", "wsgi.py", "asgi", "asgi.py", "test", "test.py", "conftest", "conftest.py", "requirements", "main", "main.py", "cli", "cli.py", "run", "run.py"}.

- rglob(root, pattern="*", skip_dirs=None): recursive os.scandir walk matching an fnmatch pattern, never following symlinks, pruning skip_dirs names (defaults to _RGLIB_SKIP_DIRS), silently skipping unreadable directories; slash-containing patterns delegate to Path.rglob; returns list[Path].
- get_shebang(content: str) -> str: returns the target shebang for the file content.
- is_symlink(path: Path) -> bool: path.is_symlink().
- is_likely_python_file(path: Path) -> bool: read the first 512 bytes; if the file starts with a hash-bang and the first line mentions python (case-insensitive) it is Python; otherwise decode the sample ignoring errors and return True when any of these multi-line patterns match: a line starting with from or import, a line starting with def plus a name and open parenthesis, a line starting with class plus a name, a line starting with the if __name__ main guard, or a python shebang. Read errors of any kind return False.
- find_python_files(directory: Path) -> list[Path]: walk everything with rglob(directory, "*"); skip paths under a .git directory, symlinks, and non-files; include anything with a .py suffix; for other files skip known non-Python extensions by suffix family (documents, web, images, media, office, archives, binaries and shared objects, compiled Python); then include stem names from COMMON_PYTHON_NAMES only when is_likely_python_file says so; finally include extensionless files (no dot in the name) that look like Python.
- process_file(path: Path, root_dir: Path) -> tuple[Path, bool, str | None, str, str]: returns (path, changed, error or None, path relative to root_dir as str, action string).
- _process_file_star(args: tuple[Path, Path]) -> tuple[Path, bool, str | None, str, str]: tuple-unpacking adapter for pool dispatch.
- main() -> int: the driver.

CLI: no arguments, no flags; the scan root is always Path.cwd().

## Behavior and Invariants
- process_file rules: symlinks return the error string "Symlink skipped" (not changed); unreadable or unwriteable files return the exception text as the error with action "error"; a file with no shebang gets the target shebang plus a newline prepended and reports changed with action "added"; a file whose first line does not contain python (case-insensitive) returns "Not a Python shebang" and is skipped; a first line that already equals the target shebang returns "Already correct" (unchanged); otherwise the first line is replaced with the target shebang and the file is rewritten as UTF-8 with action "updated". Reads and writes use UTF-8 text mode; rewrites are plain write_text (no atomic rename).
- main: print the scan directory and a separator; find files; none found prints "No Python files found." and returns 0; otherwise print the count. Dispatch all files to a multiprocessing.Pool of exactly 8 processes using apply_async with _process_file_star, then collect results via get() in submission order.
- Classification: results whose error mentions Symlink, Not a Python shebang, or Already correct increment the skipped, not-python, and already-correct counters respectively; real errors are collected as (relative path, message) pairs; changed results land in the updated or added lists by action type.
- Output: an "Updated existing shebangs in N files" section listing relative paths (with an emoji pencil bullet, appending "(no extension)" when the filename has no dot); an "Added new shebang to N files" section with the same format; when both lists are empty print "No files needed updating."; then a summary block with separator rules and counts for updated, added, skipped symlinks, not-Python shebang, already correct, and total processed, plus an error count when nonzero; finally list each error as "- <rel_path>: <message>" and return 1, else return 0.
- No exception may escape; all per-file failures come back through the result tuple.

## Constraints
- . No from __future__ import annotations. Type annotations expected despite that (plain annotations).
- Stdlib only: fnmatch (fnmatchcase), os, pathlib, re, typing (Any, Final), multiprocessing (imported lazily in main). No third-party packages; output uses print, not loguru.
- Keep the design: heuristics-based Python detection (extension plus content sniffing), deterministic skip tables, Pool(8) with apply_async, emoji-decorated report.
- Entrypoint: under if __name__ == "__main__", raise SystemExit(main()).

## Known Issues
- SHEBANG_PATTERN and NEW_SHEBANG14 ("#!/data/data/com.termux/files/usr/bin/python") were defined but never used; get_shebang contained a cv2-import detection branch that returned the same value as the default. The fixed contract: exactly one target shebang, NEW_SHEBANG12, returned for every file; the dead constants and vestigial branch are not required.
"""

from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
from typing import Any, Final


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


SHEBANG_PATTERN: Final[re.Pattern[str]] = re.compile(r"^#!.*python[23]?(?:\.\d+)?(?:[ \t]+.*)?$", re.MULTILINE)
NEW_SHEBANG12: Final[str] = "#!/data/data/com.termux/files/home/.local/bin/python"
NEW_SHEBANG14: Final[str] = "#!/data/data/com.termux/files/usr/bin/python"
PYTHON_EXTENSIONS: Final[set[str]] = {".py"}
COMMON_PYTHON_NAMES: Final[set[str]] = {
    "setup",
    "setup.py",
    "manage",
    "manage.py",
    "app",
    "app.py",
    "wsgi",
    "wsgi.py",
    "asgi",
    "asgi.py",
    "test",
    "test.py",
    "conftest",
    "conftest.py",
    "requirements",
    "main",
    "main.py",
    "cli",
    "cli.py",
    "run",
    "run.py",
}


def get_shebang(content: str) -> str:
    if re.search(r"^\s*(?:import\s+cv2\b|from\s+cv2\b)", content, re.MULTILINE):
        return NEW_SHEBANG12
    return NEW_SHEBANG12


def is_symlink(path: Path) -> bool:
    return path.is_symlink()


def is_likely_python_file(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            content = f.read(512)
            if content.startswith(b"#!"):
                first_line = content.split(b"\n")[0] if b"\n" in content else content
                if b"python" in first_line.lower():
                    return True
            text_sample = content.decode("utf-8", errors="ignore")
            python_patterns = [
                r"^(from|import)\s+",
                r"^def\s+\w+\s*\(",
                r"^class\s+\w+[:\(]",
                r"^if\s+__name__\s*==\s*['\"]__main__['\"]",
                r"^#!.*python",
            ]
            return any(re.search(pattern, text_sample, re.MULTILINE) for pattern in python_patterns)
    except (OSError, UnicodeDecodeError, PermissionError):
        return False


def find_python_files(directory: Path) -> list[Path]:
    python_files: list[Path] = []
    for path in rglob(directory, "*"):
        if any(part.startswith(".") and part != "." for part in path.parts) and ".git" in path.parts:
            continue
        if is_symlink(path):
            continue
        if not path.is_file():
            continue
        if path.suffix in PYTHON_EXTENSIONS:
            python_files.append(path)
            continue
        skip_patterns = [
            r"\.(md|txt|rst|json|yaml|yml|toml|ini|cfg|conf|log|lock|gitignore|dockerignore)$",
            r"\.(css|html|js|ts|jsx|tsx|vue|svelte)$",
            r"\.(jpg|jpeg|png|gif|svg|ico|webp)$",
            r"\.(mp4|mp3|avi|mkv|mov)$",
            r"\.(pdf|doc|docx|xls|xlsx|ppt|pptx)$",
            r"\.(zip|tar|gz|rar|7z)$",
            r"\.(so|dll|dylib|exe|o|a|lib)$",
            r"\.(pyc|pyo|pyd)$",
        ]
        if any(re.search(pattern, str(path), re.IGNORECASE) for pattern in skip_patterns):
            continue
        if path.stem in COMMON_PYTHON_NAMES:
            if is_likely_python_file(path):
                python_files.append(path)
            continue
        if "." not in path.name and is_likely_python_file(path):
            python_files.append(path)
    return python_files


def process_file(path: Path, root_dir: Path) -> tuple[Path, bool, str | None, str, str]:
    rel_path = str(path.relative_to(root_dir))
    if is_symlink(path):
        return (path, False, "Symlink skipped", rel_path, "skipped")
    try:
        content = path.read_text(encoding="utf-8")
        new_shebang = get_shebang(content)
        has_shebang = content.startswith("#!")
        if not has_shebang:
            path.write_text(f"{new_shebang}\n{content}", encoding="utf-8")
            return (path, True, None, rel_path, "added")
        first_line = content.split("\n", 1)[0]
        if "python" not in first_line.lower():
            return (path, False, "Not a Python shebang", rel_path, "skipped")
        if first_line.strip() == new_shebang:
            return (path, False, "Already correct", rel_path, "unchanged")
        lines = content.split("\n")
        lines[0] = new_shebang
        path.write_text("\n".join(lines), encoding="utf-8")
        return (path, True, None, rel_path, "updated")
    except Exception as e:
        return (path, False, str(e), rel_path, "error")


def _process_file_star(args: tuple[Path, Path]) -> tuple[Path, bool, str | None, str, str]:
    return process_file(*args)


def main() -> int:
    from multiprocessing import Pool

    current_dir = Path.cwd()
    print(f"📁 Scanning directory: {current_dir}")
    print("-" * 40)
    python_files = find_python_files(current_dir)
    if not python_files:
        print("No Python files found.")
        return 0
    print(f"Found {len(python_files)} Python files to check.")
    print("-" * 40)
    updated_files: list[tuple[Path, str]] = []
    added_shebang_files: list[tuple[Path, str]] = []
    errors: list[tuple[str, str]] = []
    skipped_count = 0
    already_correct_count = 0
    not_python_count = 0
    with Pool(processes=8) as pool:
        async_results: list[Any] = []
        for path in python_files:
            async_results.append(pool.apply_async(_process_file_star, ((path, current_dir),)))
        for async_result in async_results:
            path, was_changed, error, rel_path, action_type = async_result.get()
            if error:
                if "Symlink" in error:
                    skipped_count += 1
                elif "Not a Python shebang" in error:
                    not_python_count += 1
                elif "Already correct" in error:
                    already_correct_count += 1
                else:
                    errors.append((rel_path, error))
            elif was_changed and action_type == "updated":
                updated_files.append((path, rel_path))
            elif was_changed and action_type == "added":
                added_shebang_files.append((path, rel_path))
            else:
                skipped_count += 1
    if updated_files:
        print(f"\n✅ Updated existing shebangs in {len(updated_files)} files:")
        print("-" * 40)
        for path, rel_path in updated_files:
            file_info = rel_path
            if "." not in Path(rel_path).name:
                file_info += " (no extension)"
            print(f"  ✏️  {file_info}")
    if added_shebang_files:
        print(f"\n➕ Added new shebang to {len(added_shebang_files)} files:")
        print("-" * 40)
        for path, rel_path in added_shebang_files:
            file_info = rel_path
            if "." not in Path(rel_path).name:
                file_info += " (no extension)"
            print(f"  ➕ {file_info}")
    if not updated_files and not added_shebang_files:
        print("\n✅ No files needed updating.")
    print("\n" + "=" * 40)
    print("📊 Summary:")
    print(f"  ✏️  Updated existing shebangs: {len(updated_files)} files")
    print(f"  ➕ Added new shebangs: {len(added_shebang_files)} files")
    print(f"  ⏭️  Skipped (symlinks): {skipped_count} files")
    print(f"  ⏭️  Not Python shebang: {not_python_count} files")
    print(f"  ⏭️  Already correct: {already_correct_count} files")
    print(f"  📝 Total processed: {len(python_files)} files")
    if errors:
        print(f"  ❌ Errors: {len(errors)} files")
    if errors:
        print("\n❌ Errors:")
        for rel_path, error in errors:
            print(f"  - {rel_path}: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
