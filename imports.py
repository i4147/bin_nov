#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a requirements.txt generator that walks a Python source tree, extracts third-party top-level imports with AST parsing under a multiprocessing pool, filters out stdlib, local and installed modules, and writes cleaned requirements files.

## Goal
From the current working directory (a Termux project tree), collect every top-level module imported by .py files, subtract stdlib modules, local packages and modules, and dot-relative or future imports, then write requirements.txt listing only modules that are not installed (the gap to fill). With -s, produce one requirements.txt per qualifying subdirectory plus a combined root file. Progress and timing print to stdout.

## Interface
- Module constants: _RGLIB_SKIP_DIRS (the standard heavy-directory set: VCS dirs, caches, venvs, env dirs, node_modules, site-packages, dist, build, target, IDE dirs, __pypackages__, .gradle); NUM_WORKERS = 8; SKIP_DIRS = {.git, __pycache__, tests, test, .pytest_cache, .mypy_cache, .ruff_cache, .tox, .eggs, *.dist-info}.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive matcher; never follows symlinks; prunes directories by exact name match against skip_dirs; patterns containing a slash delegate to pathlib.rglob; entries whose name fnmatch-matches the pattern are collected.
- get_local_packages(start_path: Path) -> set[str]: names of directories owning an __init__.py at any depth, excluding paths whose parts hit SKIP_DIRS.
- ImportVisitor(ast.NodeVisitor): collects top-level module names from ast.Import (first segment of each alias) and level-0 ast.ImportFrom (first segment of the module).
- _process_file(path) -> tuple of (path, imports set, success bool, error or None): read utf-8, ast.parse, visit; SyntaxError, UnicodeDecodeError and other exceptions become the error string prefixed with their type.
- has_python_files(dir_path) -> bool: any .py outside SKIP_DIRS, False on PermissionError or OSError.
- find_imports_for_directory(dir_path, start_path, std_libs, all_local_packages) -> sorted list of third-party names: files under dir_path excluding test-named files (prefixes test_ and tests_, suffixes _test.py and _tests.py) and SKIP_DIRS parts; parsed via a multiprocessing.Pool of NUM_WORKERS mapping _process_file; local names are the directory's top-level .py stems plus its local packages plus all_local_packages; drop stdlib, local, dotted and __future__ names.
- save_requirements_file(modules, output_path, pkgz) -> bool: keep only modules whose resolved version string contains Not Installed and that do not start with an underscore; write name==version lines, then rewrite the file stripping the version markers (Not Installed, the NA and unknown variants, and the == separator), dropping empties, duplicates, underscore names and anything present in pkgz (installed distributions); when nothing remains, delete the output file if it exists and return False; otherwise write the newline-joined names and return True.
- get_version(module_name) -> str: importlib.metadata.version first; on PackageNotFoundError use importlib.util.find_spec, where None means Not Installed; otherwise import the module and return the first attribute whose name mentions a version and holds a str or number; exceptions yield the unknown variant; a spec without a usable attribute yields the NA variant.
- get_valid_subdirs(start_path) -> sorted list of immediate subdirectories that are not hidden, not dunder-prefixed, not in SKIP_DIRS and contain Python files.
- main() -> None with argparse -s/--save-separate store_true; the __main__ guard exits with status 0.

## Behavior & Invariants
- Default mode: gather all .py files under cwd whose relative parts avoid SKIP_DIRS, bucketed by first path segment (or a dot marker for top-level files); with more than 50 buckets print per-directory progress lines with file counts and timings; one Pool per bucket; print a module and version table (columns 20 and 15 wide over a 40-dash rule) for every candidate not starting with an underscore; then save_requirements_file for cwd/requirements.txt. Whenever no uninstalled modules survive, an existing requirements.txt is deleted and a friendly message printed.
- -s mode: iterate get_valid_subdirs, print indexed progress without a trailing newline per directory, write per-directory requirements via save_requirements_file, collect the created module lists, and finally build the root requirements.txt (or delete an existing one when nothing qualified). Status messages mark created, all-installed and no-imports outcomes.
- Total elapsed time is printed when it exceeds one second.
- Concurrency: multiprocessing.Pool with 8 processes, one pool per directory batch; failed parses are ignored silently (their error strings are dropped).
- An empty tree prints a no-files message after cleanup and returns.

## Constraints
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`.
- Stdlib: argparse, ast, collections (defaultdict), fnmatch, importlib.metadata, importlib.util, numbers, os, pathlib, time, typing; multiprocessing.Pool imported lazily.
- External dh: STDLIB, a collection of stdlib module names usable as a set, and get_installed_pkgs(), the names of installed distributions; both loaded once in main.
- Keep the scandir rglob, the per-directory Pool pattern, and the two-pass write-then-clean requirements writer.

## Known Issues
- SKIP_DIRS contains the *.dist-info pattern but every consumer tests membership with exact part equality, so it never matches anything. Intended behavior: match SKIP_DIRS entries against each path part with fnmatch so .dist-info directories are actually skipped.
"""

from __future__ import annotations
import argparse
import ast
from collections import defaultdict
from fnmatch import fnmatchcase
import importlib.metadata
import importlib.util
import numbers
import os
from pathlib import Path
import time
from typing import List, Set, Tuple

from dh import STDLIB, get_installed_pkgs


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


NUM_WORKERS = 8

SKIP_DIRS: set[str] = {
    ".git",
    "__pycache__",
    "tests",
    "test",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".eggs",
    "*.dist-info",
}


class ImportVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.imports: set[str] = set()

    def visit_Import(self, node: ast.Import) -> None:
        for node_name in node.names:
            self.imports.add(node_name.name.split(".")[0])
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level == 0 and node.module:
            self.imports.add(node.module.split(".")[0])
        self.generic_visit(node)


def get_local_packages(start_path: Path) -> set[str]:
    packages: set[str] = set()
    for init_file in rglob(start_path, "__init__.py"):
        if any(part in SKIP_DIRS for part in init_file.parts):
            continue
        packages.add(init_file.parent.name)
    return packages


def _process_file(path: Path) -> tuple[Path, set[str], bool, str | None]:
    imports: set[str] = set()
    error: str | None = None
    try:
        code = path.read_text(encoding="utf-8")
        tree = ast.parse(code)
        visitor = ImportVisitor()
        visitor.visit(tree)
        imports = visitor.imports
    except SyntaxError as e:
        error = f"SyntaxError: {e}"
    except UnicodeDecodeError as e:
        error = f"UnicodeDecodeError: {e}"
    except Exception as e:
        error = f"Error: {e}"
    return path, imports, error is None, error


def has_python_files(dir_path: Path) -> bool:
    try:
        for item in rglob(dir_path, "*.py"):
            if any(part in SKIP_DIRS for part in item.parts):
                continue
            return True
    except (PermissionError, OSError):
        return False
    return False


def find_imports_for_directory(
    dir_path: Path, start_path: Path, std_libs: set[str], all_local_packages: set[str]
) -> list[str]:
    from multiprocessing import Pool

    files: list[Path] = []
    for py_file in rglob(dir_path, "*.py"):
        if py_file.is_file():
            if py_file.name.startswith(("test_", "tests_")) or py_file.name.endswith(("_test.py", "_tests.py")):
                continue
            if any(part in SKIP_DIRS for part in py_file.relative_to(dir_path).parts):
                continue
            files.append(py_file)

    if not files:
        return []

    all_imports: set[str] = set()

    with Pool(processes=NUM_WORKERS) as pool:
        results = pool.map(_process_file, files)

    for _path, imports, success, _error in results:
        if success:
            all_imports.update(imports)

    local_modules: set[str] = {p.stem for p in dir_path.glob("*.py") if not any(part in SKIP_DIRS for part in p.parts)}
    local_packages: set[str] = get_local_packages(dir_path)
    local_names: set[str] = local_modules | local_packages | all_local_packages

    result: list[str] = sorted([
        imp
        for imp in all_imports
        if imp not in std_libs and imp not in local_names and not imp.startswith(".") and imp != "__future__"
    ])
    return result


def save_requirements_file(modules: list[str], output_path: Path, pkgz: set[str]) -> bool:
    modules = sorted(set(modules))
    results: list[str] = []

    for mod in modules:
        if mod.startswith("_"):
            continue
        ver = get_version(mod)
        if "Not Installed" in ver:
            results.append(f"{mod}=={ver}")

    if not results:
        return False

    output_path.write_text("\n".join(results), encoding="utf-8")
    cleaned: list[str] = []

    with output_path.open(encoding="utf-8") as fin:
        lines = fin.readlines()
        cleaned.extend(
            line
            .rstrip()
            .replace("Not Installed", "")
            .replace("==(NA)", "")
            .replace("==(unknown)", "")
            .replace("==", "")
            for line in lines
        )

    seen: set[str] = set()
    unique_cleaned: list[str] = []

    for p in cleaned:
        if p and p not in pkgz and not p.startswith("_") and p not in seen:
            seen.add(p)
            unique_cleaned.append(p)

    if not unique_cleaned:
        if output_path.exists():
            output_path.unlink()
        return False

    with output_path.open("w", encoding="utf-8") as f:
        f.write("\n".join(unique_cleaned))
    return True


def get_version(module_name: str) -> str:
    try:
        return importlib.metadata.version(module_name)
    except importlib.metadata.PackageNotFoundError:
        pass

    try:
        spec = importlib.util.find_spec(module_name)
        if spec is None:
            return "Not Installed"
        mod = importlib.import_module(module_name)
        for k, v in mod.__dict__.items():
            if ("version" in k.lower() or "ver" in k.lower()) and isinstance(v, (str, numbers.Number)):
                return str(v)
    except Exception:
        return "Not Installed(unknown)"

    return "Not Installed(NA)"


def get_valid_subdirs(start_path: Path) -> list[Path]:
    subdirs: list[Path] = []
    for d in start_path.iterdir():
        if not d.is_dir():
            continue
        if d.name.startswith("."):
            continue
        if d.name.startswith("__"):
            continue
        if d.name in SKIP_DIRS:
            continue
        if has_python_files(d):
            subdirs.append(d)
    return sorted(subdirs)


def main() -> None:
    from multiprocessing import Pool

    parser = argparse.ArgumentParser(description="Generate requirements.txt by inspecting Python files")
    parser.add_argument(
        "-s", "--save-separate", action="store_true", help="Save separate requirements.txt for each subdirectory"
    )
    args = parser.parse_args()

    overall_start = time.time()
    cwd = Path.cwd()
    output_file = cwd / "requirements.txt"
    std_libs: set[str] = set(STDLIB)
    pkgz: set[str] = set(get_installed_pkgs())
    all_local_packages: set[str] = get_local_packages(cwd)
    subdirs: list[Path] = get_valid_subdirs(cwd)

    if args.save_separate and subdirs:
        total_imports: set[str] = set()
        created_count: int = 0
        skipped_count: int = 0

        for idx, subdir in enumerate(subdirs, 1):
            dir_start = time.time()
            print(f"[{idx}/{len(subdirs)}] Processing {subdir.name}... ", end="", flush=True)
            modules = find_imports_for_directory(subdir, cwd, std_libs, all_local_packages)

            if not modules:
                elapsed = time.time() - dir_start
                print(f"⏭️  no third-party imports ({elapsed:.2f}s)")
                skipped_count += 1
                continue

            subdir_req = subdir / "requirements.txt"
            created = save_requirements_file(modules, subdir_req, pkgz)
            elapsed = time.time() - dir_start

            if created:
                print(f"✅ created ({len(modules)} packages, {elapsed:.2f}s)")
                total_imports.update(modules)
                created_count += 1
            else:
                print(f"⏭️  all installed ({elapsed:.2f}s)")
                skipped_count += 1

        if total_imports:
            print("\n📦 Generating root requirements.txt with all unique imports...")
            root_modules: list[str] = sorted(set(total_imports))
            root_created = save_requirements_file(root_modules, output_file, pkgz)

            if root_created:
                print(f"✅ {output_file} ({len(root_modules)} unique packages)")
            else:
                print("⏭️  All combined packages already installed, no root requirements.txt created")
                if output_file.exists():
                    output_file.unlink()
        else:
            print("\n⏭️  No third-party imports found in any subdirectory")
            if output_file.exists():
                output_file.unlink()
    else:
        print("\n📦 Processing entire directory...")
        files: list[Path] = []
        for py_file in rglob(cwd, "*.py"):
            if py_file.is_file():
                try:
                    rel_path = py_file.relative_to(cwd)
                    if any(part in SKIP_DIRS for part in rel_path.parts):
                        continue
                except ValueError:
                    pass
                files.append(py_file)

        if not files:
            print("No Python files found.")
            if output_file.exists():
                output_file.unlink()
            return

        files_by_dir: dict[str, list[Path]] = defaultdict(list)
        for f in files:
            try:
                rel_path = f.relative_to(cwd)
                if len(rel_path.parts) > 1:
                    subdir = rel_path.parts[0]
                else:
                    subdir = "."
            except ValueError:
                subdir = str(f.parent)
            files_by_dir[subdir].append(f)

        show_progress = len(files_by_dir) > 50
        if show_progress:
            print(f"Processing {len(files_by_dir)} directories with {len(files)} total files...")
            print("-" * 40)

        all_imports: set[str] = set()
        dir_count: int = 0

        for subdir, dir_files in sorted(files_by_dir.items()):
            dir_count += 1
            if show_progress:
                start_time = time.time()

            with Pool(processes=NUM_WORKERS) as pool:
                results = pool.map(_process_file, dir_files)

            for _path, imports, success, _error in results:
                if success:
                    all_imports.update(imports)

            if show_progress:
                elapsed = time.time() - start_time
                print(f"[{dir_count}/{len(files_by_dir)}] {subdir:<30} ({len(dir_files):>4} files, {elapsed:.2f}s)")

        if show_progress:
            print("-" * 40)

        local_modules: set[str] = {p.stem for p in cwd.glob("*.py") if not any(part in SKIP_DIRS for part in p.parts)}
        local_names: set[str] = local_modules | all_local_packages

        modules: list[str] = sorted({
            imp
            for imp in all_imports
            if imp not in std_libs and imp not in local_names and not imp.startswith(".") and imp != "__future__"
        })

        if modules:
            print(f"\n{'Module':<20} | {'Version':<15}")
            print("-" * 40)

            for mod in modules:
                if mod.startswith("_"):
                    continue
                ver = get_version(mod)
                line = f"{mod:<20} | {ver:<15}"
                print(line)

            created = save_requirements_file(modules, output_file, pkgz)

            if created:
                print(f"\n✅ Created {output_file} ({len(modules)} unique packages)")
            else:
                print("\n✅ All packages already installed, no requirements.txt created")
                if output_file.exists():
                    output_file.unlink()
        else:
            print("\n✅ No third-party imports found")
            if output_file.exists():
                output_file.unlink()

    overall_elapsed = time.time() - overall_start
    if overall_elapsed > 1.0:
        print(f"\n⏱️  Total time: {overall_elapsed:.2f}s")


if __name__ == "__main__":
    raise SystemExit(main())
