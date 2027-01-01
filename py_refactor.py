#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pyrefactor, a Termux CLI that consolidates a small Python package's source files by merging every top-level function, class, and uppercase constant into generated category modules (or one merged module) with deduplicated imports, an __all__ export list, optional .bak backups, optional ruff formatting, and an undo path.

## Goal

Given a package root (default the current directory), the tool AST-parses every .py file (recursively except in "small" mode), regroups the collected top-level items into fewer files per the chosen mode, rewrites __init__.py to re-export everything, and can restore the previous contents from backups. All output is UTF-8 text written with parent directories created as needed; --undo copies backups back.

## Interface

Constants: `WORKERS: int = 6` (multiprocessing pool size), `BACKUP_SUFFIX: str = ".bak"`, and the shared heavy-directory skip set `_RGLIB_SKIP_DIRS` (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

- `rglob(root, pattern="*", skip_dirs=None) -> list[Path]`: scandir-based recursive fnmatch walk; never follows symlinks, silently skips unreadable dirs and the skip set; patterns containing a slash delegate to Path.rglob.
- `list_py_files(root: str, recursive: bool = True) -> list[Path]`: sorted .py files; recursive uses rglob, otherwise iterdir of the root only; excludes names ending ".bak.py".
- `ensure_backups(paths: Iterable[Path]) -> None`: copy2 each existing path to sibling "{name}.bak" (overwrites).
- `restore_backups(paths: Iterable[Path]) -> list[Path]`: copy2 each existing "{name}.bak" back over the path; returns the restored paths.
- `overwrite_file(path: Path, content: str, dry_run: bool) -> None`: mkdir parents, write_text UTF-8; no-op when dry_run.
- `try_format(path: Path) -> None`: run `ruff format <path>` unchecked, swallowing all exceptions.
- `parse_name_from_block(block: str) -> str | None`: name of a def (text after "def " up to "("), class (after "class " up to "(" or ":"), or an ALL-UPPERCASE single-target assignment; else None.
- `extract_referenced_names(block: str) -> set[str]`: all identifier-like tokens in the block.
- `topological_sort(blocks: list[str], known_names: set[str]) -> list[str]`: Kahn topological order of def/class blocks by identifier references restricted to known_names (self excluded); falls back to the input order when names are unparseable or a cycle exists.
- `_optimize_imports(import_lines: list[str]) -> str` (see Behavior); `_parse_import_names(line: str) -> tuple[str, ...]` (lru_cache 256): for plain imports the first token of each comma-separated module, for from-imports the module name; empty tuple otherwise.
- `_extract_block(lines: list[str], node: ast.AST) -> str`: source lines from node.lineno through node.end_lineno joined with newlines plus a trailing newline.
- `parse_top_level_items(path: Path) -> tuple[list[str], list[str], list[str], list[str]]`: (funcs, consts, classes, imports) as source blocks of top-level FunctionDef, uppercase single-Name Assigns, ClassDef, and Import/ImportFrom; unreadable or unparseable file yields four empty lists.
- `collect_from_files(paths: list[Path]) -> tuple[list[str], list[str], list[str], list[str], dict[Path, dict]]`: parses via a multiprocessing.Pool of WORKERS workers (imap, preserving order); also returns per-file dict of the four block lists.
- `make_all_list(names: list[str]) -> str`: a __all__ literal with the unique sorted names, one double-quoted name per indented line, comma-separated, trailing newline.
- `build_merged_module(file_map: dict[Path, dict]) -> str`, `build_top_level_modules(file_map: dict[Path, dict]) -> tuple[str, str, str]` (funcs, consts, classes text), `build_subpkg_modules(root: str, file_map: dict[Path, dict]) -> dict[str, tuple[str, str, str, dict]]` keyed by relative parent dir ("" for the root level).
- `get_merged_module_path(opts: Options) -> Path`: root / "{resolved root basename}.py"; `get_category_paths(opts: Options) -> dict[str, Path]` mapping "funcs"/"consts"/"classes" to root / the target filenames.
- `write_init_with_reexport(imports: list[str], root: str, dry_run: bool, opts: Options) -> None`: __init__.py gets optimized imports followed by "from .{package} import *"; formatted when requested.
- Mode runners `run_single_file_mode`, `run_legacy_single_mode`, `run_small_package_mode`, `run_merge_mode`, `run_subpkg_mode` (each taking opts), `run(opts: Options) -> None`, `parse_cli_args() -> argparse.Namespace`, `main() -> None`.
- `Options` frozen dataclass fields, in order: mode: str = "single", root: str = ".", backup: bool = True, format: bool = False, verbose: bool = True, undo: bool = False, single: bool = False, target_consts: str = "", target_funcs: str = "", target_classes: str = ""; __post_init__ substitutes "funcs.py", "consts.py", "classes.py" for empty target fields.

CLI: prog "pyrefactor", description "Refactor small python packages"; optional positional `run` (nargs "?", default "run", accepted but not used); `--mode` choices small, merge, subpkg, dry-run, single, single_file (default single); `--root` (default "."); flags --single, --no-backup, --no-format, --quiet, --undo (all store_true). main maps: backup = not --no-backup, format = not --no-format (so formatting is on by default from the CLI), verbose = not --quiet, single = --single or mode in (single, single_file), and target filenames "{cwd basename}_func.py", "{cwd basename}_const.py", "{cwd basename}_class.py" (overriding any dataclass defaults). It prints "Running pyrefactor mode={mode} root={root}" then runs. Entry guard raises SystemExit(main()); exit code 0.

## Behavior & Invariants

Import optimization (_optimize_imports): strip and deduplicate lines; drop relative imports (lines beginning with "from ." or "import ."); accumulate from-import names per module and record plain imports per module; output two sorted groups — single-dot modules first, then dotted (package-path) modules — each module's names deduplicated and sorted; a from-line longer than 79 characters is wrapped as a parenthesized import with four-space indentation and a trailing comma; plain imports with no usable names degrade to "import {module}"; the result ends with a blank line, or is empty when no imports.

Merged-module construction (build_merged_module): items are deduplicated by parsed name in traversal order — the first definition wins and later duplicates are skipped with a "WARNING: {kind} \\"{name}\\" defined in both {first path} and {dup path}" line on stdout; relative imports are filtered out; function and class blocks are topologically sorted against all known names (constants are not reordered); the body is constants, then functions, then classes, separated by blank lines; the optimized import block and the __all__ list bracket the body; parts are joined with two blank lines and the text ends with one newline.

Mode runners (all honor backup-before-write via ensure_backups on the files they will overwrite, and dry-run via mode == "dry-run", which suppresses all writes and formatting):

- single_file: recursive scan; the root __init__.py is parsed for imports and excluded from merging; everything else merges into "{package}.py" at the root with the init imports optimized and prepended; __init__.py becomes a single "from .{package} import *" line; on success (non-dry-run, verbose) it reparses the merged file and prints "Successfully merged {n} functions, {m} classes, and {k} constants into {package}.py".
- single (legacy): identical merge without prepending init imports and without the summary line.
- small: non-recursive scan; merged module path and init reexport as in single_file; formatting runs through the WORKERS pool.
- merge: recursive scan excluding the three category target files and __init__.py; writes funcs.py/consts.py/classes.py (the Options target names) containing the merged categories with the __init__.py's own defs/constants/classes appended; __init__.py is rebuilt from its original imports plus "from .{package} import *"; verbose prints counts of found imports, functions, constants, and classes (init included).
- subpkg: recursive scan excluding the root __init__.py; files are grouped by their parent directory relative to root; each group's category files are written inside that directory and its __init__.py is generated as one "from .{module stem} import name,name2" line per non-empty category (module stems from the target filenames) followed by the __all__ list of every collected name.
- dry-run mode dispatches to merge-mode logic with writing suppressed.
- --undo restores backups of the merged module, __init__.py, and the three category targets in root, printing "Restored {n} files from backups" when verbose.
- Unknown mode raises ValueError("Unknown mode: {mode}").

## Constraints

Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`. Stdlib only: argparse, ast, collections, dataclasses, fnmatch, functools, os, pathlib, re, shutil, subprocess, sys, typing, multiprocessing (imported inside the functions that use pools). The ruff formatter is invoked as an external binary and its absence must be harmless. Keep AST-based extraction (never regex-parsing full files), the multiprocessing pools at WORKERS for parsing and formatting, the .bak copy2 backup scheme, and deterministic sorted/deduplicated outputs so reruns are idempotent.

## Spec Gaps

`parse_top_level_items` treats only synchronous top-level FunctionDef as a function; async functions are neither collected nor preserved in merged output. Treat that as intended scoping, and note that decorators and comments between statements are preserved only within captured blocks.
"""

from __future__ import annotations
import argparse
import ast
from collections import defaultdict
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from functools import lru_cache
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Iterable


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


WORKERS: int = 6
BACKUP_SUFFIX: str = ".bak"


@dataclass(frozen=True)
class Options:
    mode: str = "single"
    root: str = "."
    backup: bool = True
    format: bool = False
    verbose: bool = True
    undo: bool = False
    single: bool = False
    target_consts: str = ""
    target_classes: str = ""
    target_funcs: str = ""

    def __post_init__(self) -> None:
        if not self.target_funcs:
            object.__setattr__(self, "target_funcs", "funcs.py")
        if not self.target_consts:
            object.__setattr__(self, "target_consts", "consts.py")
        if not self.target_classes:
            object.__setattr__(self, "target_classes", "classes.py")


def list_py_files(root: str, recursive: bool = True) -> list[Path]:
    root_path = Path(root)
    if recursive:
        return sorted(p for p in rglob(root_path, "*.py") if not p.name.endswith(f"{BACKUP_SUFFIX}.py"))
    return sorted(
        p
        for p in root_path.iterdir()
        if p.is_file() and p.suffix == ".py" and not p.name.endswith(f"{BACKUP_SUFFIX}.py")
    )


def ensure_backups(paths: Iterable[Path]) -> None:
    for p in paths:
        if p.exists():
            shutil.copy2(p, p.with_name(p.name + BACKUP_SUFFIX))


def restore_backups(paths: Iterable[Path]) -> list[Path]:
    restored = []
    for p in paths:
        backup = p.with_name(p.name + BACKUP_SUFFIX)
        if backup.exists():
            shutil.copy2(backup, p)
            restored.append(p)
    return restored


def overwrite_file(path: Path, content: str, dry_run: bool) -> None:
    if dry_run:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def try_format(path: Path) -> None:
    try:
        subprocess.run(["ruff", "format", str(path)], check=False)
    except Exception:
        pass


def parse_name_from_block(block: str) -> str | None:
    block = block.strip()
    if block.startswith("def "):
        return block[4:].split("(")[0].strip()
    if block.startswith("class "):
        return block[6:].split("(")[0].split(":")[0].strip()
    if "=" in block:
        target = block.split("=", 1)[0].strip()
        if target.isupper():
            return target
    return None


def extract_referenced_names(block: str) -> set[str]:
    return set(re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\b", block))


def topological_sort(blocks: list[str], known_names: set[str]) -> list[str]:
    name_to_block: dict[str, str] = {}
    for block in blocks:
        name = parse_name_from_block(block)
        if name:
            name_to_block[name] = block

    if not name_to_block:
        return blocks

    dependencies: dict[str, set[str]] = {}
    for name, block in name_to_block.items():
        refs = extract_referenced_names(block) & known_names - {name}
        dependencies[name] = refs

    in_degree = {name: 0 for name in name_to_block}
    for name, refs in dependencies.items():
        for ref in refs:
            if ref in in_degree:
                in_degree[name] += 1

    dependents: dict[str, list[str]] = {name: [] for name in name_to_block}
    for name, refs in dependencies.items():
        for ref in refs:
            if ref in dependents:
                dependents[ref].append(name)

    queue = [name for name, deg in in_degree.items() if deg == 0]
    ordered: list[str] = []
    while queue:
        name = queue.pop(0)
        ordered.append(name)
        for dependent in dependents[name]:
            in_degree[dependent] -= 1
            if in_degree[dependent] == 0:
                queue.append(dependent)

    if len(ordered) != len(name_to_block):
        return blocks
    return [name_to_block[name] for name in ordered]


def _optimize_imports(import_lines: list[str]) -> str:
    seen: set[str] = set()
    from_imports: defaultdict[str, list[str] | None] = defaultdict(list)

    for line in import_lines:
        line = line.strip()
        if not line or line in seen:
            continue
        if line.startswith("from .") or line.startswith("import ."):
            continue
        seen.add(line)

        if line.startswith("from "):
            parts = line.split()
            module = parts[1]
            names_part = line.split("import", 1)[1].strip()
            names = [n.strip() for n in names_part.replace("(", "").replace(")", "").split(",") if n.strip()]
            if from_imports[module] is None:
                from_imports[module] = []
            from_imports[module].extend(names)
        elif line.startswith("import "):
            modules = [m.strip() for m in line[7:].split(",")]
            for module in modules:
                if module not in from_imports:
                    from_imports[module] = None

    stdlib_plain: list[tuple[str, list[str] | None]] = []
    dotted: list[tuple[str, list[str] | None]] = []

    for module, names in from_imports.items():
        if module.startswith("."):
            continue
        if "." in module:
            dotted.append((module, names))
        else:
            stdlib_plain.append((module, names))

    def render(entries: list[tuple[str, list[str] | None]]) -> list[str]:
        rendered: list[str] = []
        for module, names in sorted(entries):
            if names is None:
                rendered.append(f"import {module}")
                continue
            unique_names = sorted(set(n for n in names if n))
            if not unique_names:
                rendered.append(f"import {module}")
                continue
            joined = ", ".join(unique_names)
            prefix = f"from {module} import "
            if len(prefix) + len(joined) > 79:
                body = ",\n    ".join(unique_names)
                rendered.append(f"from {module} import (\n    {body},\n)")
            else:
                rendered.append(f"{prefix}{joined}")
        return rendered

    lines = render(stdlib_plain) + render(dotted)
    return "\n".join(lines) + "\n\n" if lines else ""


@lru_cache(maxsize=256)
def _parse_import_names(line: str) -> tuple[str, ...]:
    if line.startswith("import "):
        return tuple(n.strip().split()[0] for n in line[7:].split(","))
    if line.startswith("from "):
        return (line.split()[1],)
    return ()


def _extract_block(lines: list[str], node: ast.AST) -> str:
    start = node.lineno - 1
    end = getattr(node, "end_lineno", start + 1)
    return "\n".join(lines[start:end]) + "\n"


def parse_top_level_items(path: Path) -> tuple[list[str], list[str], list[str], list[str]]:
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
    except Exception:
        return [], [], [], []

    lines = source.splitlines()
    funcs, consts, classes, imports = [], [], [], []

    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            imports.append(_extract_block(lines, node))
        elif isinstance(node, ast.FunctionDef):
            funcs.append(_extract_block(lines, node))
        elif isinstance(node, ast.ClassDef):
            classes.append(_extract_block(lines, node))
        elif (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id.isupper()
        ):
            consts.append(_extract_block(lines, node))

    return funcs, consts, classes, imports


def collect_from_files(paths: list[Path]) -> tuple[list[str], list[str], list[str], list[str], dict[Path, dict]]:
    import multiprocessing as mp

    try:
        with mp.Pool(WORKERS) as pool:
            results = list(pool.imap(parse_top_level_items, paths))
    finally:
        pass

    file_map: dict[Path, dict] = {}
    all_funcs, all_consts, all_classes, all_imports = [], [], [], []

    for path, (funcs, consts, classes, imports) in zip(paths, results, strict=False):
        file_map[path] = {"funcs": funcs, "consts": consts, "classes": classes, "imports": imports}
        all_funcs += funcs
        all_consts += consts
        all_classes += classes
        all_imports += imports

    return all_funcs, all_consts, all_classes, all_imports, file_map


def make_all_list(names: list[str]) -> str:
    unique_sorted = sorted(set(names))
    body = ",\n    ".join(f'"{n}"' for n in unique_sorted)
    return f"__all__ = [\n    {body}\n]\n"


def build_merged_module(file_map: dict[Path, dict]) -> str:
    all_imports: list[str] = []
    func_blocks, const_blocks, class_blocks = [], [], []
    func_names, const_names, class_names = [], [], []
    seen_names: dict[str, Path] = {}

    for path, entry in file_map.items():
        all_imports.extend(entry["imports"])

        for block in entry["consts"]:
            name = parse_name_from_block(block)
            if not name:
                continue
            if name in seen_names:
                print(f'WARNING: Constant "{name}" defined in both {seen_names[name]} and {path}')
                continue
            seen_names[name] = path
            const_blocks.append(block)
            const_names.append(name)

        for block in entry["funcs"]:
            name = parse_name_from_block(block)
            if not name:
                continue
            if name in seen_names:
                print(f'WARNING: Function "{name}" defined in both {seen_names[name]} and {path}')
                continue
            seen_names[name] = path
            func_blocks.append(block)
            func_names.append(name)

        for block in entry["classes"]:
            name = parse_name_from_block(block)
            if not name:
                continue
            if name in seen_names:
                print(f'WARNING: Class "{name}" defined in both {seen_names[name]} and {path}')
                continue
            seen_names[name] = path
            class_blocks.append(block)
            class_names.append(name)

    filtered_imports = [line for line in all_imports if not line.strip().startswith(("from .", "import ."))]
    optimized_imports = _optimize_imports(filtered_imports)
    known_names = set(const_names + func_names + class_names)

    if func_blocks:
        func_blocks = topological_sort(func_blocks, known_names)
    if class_blocks:
        class_blocks = topological_sort(class_blocks, known_names)

    sections = []
    if const_blocks:
        sections.append("\n".join(const_blocks).strip())
    if func_blocks:
        sections.append("\n\n".join(func_blocks).strip())
    if class_blocks:
        sections.append("\n\n".join(class_blocks).strip())

    body = "\n\n\n".join(s for s in sections if s)
    all_declaration = make_all_list(const_names + func_names + class_names)

    parts = []
    if optimized_imports.strip():
        parts.append(optimized_imports.strip())
    if body:
        parts.append(body)
    parts.append(all_declaration)

    return "\n\n\n".join(parts) + "\n"


def build_top_level_modules(file_map: dict[Path, dict]) -> tuple[str, str, str]:
    func_blocks, const_blocks, class_blocks = [], [], []
    for entry in file_map.values():
        func_blocks.extend(entry["funcs"])
        const_blocks.extend(entry["consts"])
        class_blocks.extend(entry["classes"])
    return ("\n\n".join(func_blocks), "\n\n".join(const_blocks), "\n\n".join(class_blocks))


def build_subpkg_modules(root: str, file_map: dict[Path, dict]) -> dict[str, tuple[str, str, str, dict]]:
    root_path = Path(root)
    grouped: dict[str, dict[str, list[str]]] = {}

    for path, entry in file_map.items():
        try:
            rel = path.relative_to(root_path)
        except ValueError:
            rel = path
        subpkg = str(rel.parent) if rel.parent != Path(".") else ""
        if subpkg not in grouped:
            grouped[subpkg] = {"funcs": [], "consts": [], "classes": []}
        grouped[subpkg]["funcs"].extend(entry["funcs"])
        grouped[subpkg]["consts"].extend(entry["consts"])
        grouped[subpkg]["classes"].extend(entry["classes"])

    result: dict[str, tuple[str, str, str, dict]] = {}
    for subpkg, entry in grouped.items():
        result[subpkg] = (
            "\n\n".join(entry["funcs"]),
            "\n\n".join(entry["consts"]),
            "\n\n".join(entry["classes"]),
            entry,
        )
    return result


def get_merged_module_path(opts: Options) -> Path:
    root_path = Path(opts.root).resolve()
    package_name = root_path.name
    return Path(opts.root) / f"{package_name}.py"


def get_category_paths(opts: Options) -> dict[str, Path]:
    root_path = Path(opts.root)
    return {
        "funcs": root_path / opts.target_funcs,
        "consts": root_path / opts.target_consts,
        "classes": root_path / opts.target_classes,
    }


def write_init_with_reexport(imports: list[str], root: str, dry_run: bool, opts: Options) -> None:
    root_path = Path(root)
    package_name = root_path.name
    optimized = _optimize_imports(imports)
    content = optimized.rstrip() + f"\n\nfrom .{package_name} import *\n"
    init_path = root_path / "__init__.py"
    overwrite_file(init_path, content, dry_run)
    if opts.format and not dry_run:
        try_format(init_path)


def run_single_file_mode(opts: Options) -> None:
    if opts.verbose:
        print("Running single_file mode: merging all Python files into one module")

    root_path = Path(opts.root)
    all_files = list_py_files(opts.root, recursive=True)
    init_path = root_path / "__init__.py"
    init_resolved = init_path.resolve()

    other_files: list[Path] = []
    init_imports: list[str] = []

    for path in all_files:
        if path.resolve() == init_resolved:
            _, _, _, init_imports = parse_top_level_items(path)
        else:
            other_files.append(path)

    if opts.verbose:
        print(f"Processing {len(other_files)} Python files...")

    _, _, _, _, file_map = collect_from_files(other_files)
    merged_source = build_merged_module(file_map)

    if init_imports:
        merged_source = _optimize_imports(init_imports) + merged_source

    package_name = root_path.resolve().name
    merged_path = root_path / f"{package_name}.py"

    if opts.verbose:
        print(f"Creating merged module: {merged_path}")

    if opts.backup:
        ensure_backups([merged_path, init_path])

    dry_run = opts.mode == "dry-run"
    overwrite_file(merged_path, merged_source, dry_run)
    init_content = f"from .{package_name} import *\n"
    overwrite_file(init_path, init_content, dry_run)

    if opts.format and not dry_run:
        if opts.verbose:
            print("Formatting files...")
        try_format(merged_path)
        try_format(init_path)

    if opts.verbose and not dry_run:
        funcs, consts, classes, _, _ = collect_from_files([merged_path])
        print(
            f"Successfully merged {len(funcs)} functions, {len(classes)} classes, and {len(consts)} constants into {package_name}.py"
        )


def run_legacy_single_mode(opts: Options) -> None:
    root_path = Path(opts.root)
    all_files = list_py_files(opts.root, recursive=True)
    init_path = root_path / "__init__.py"
    init_resolved = init_path.resolve()
    other_files = [p for p in all_files if p.resolve() != init_resolved]

    _, _, _, _, file_map = collect_from_files(other_files)
    merged_source = build_merged_module(file_map)
    package_name = root_path.resolve().name
    merged_path = root_path / f"{package_name}.py"

    if opts.backup:
        ensure_backups([merged_path, init_path])

    dry_run = opts.mode == "dry-run"
    overwrite_file(merged_path, merged_source, dry_run)
    overwrite_file(init_path, f"from .{package_name} import *\n", dry_run)

    if opts.format and not dry_run:
        try_format(merged_path)
        try_format(init_path)


def run_small_package_mode(opts: Options) -> None:
    import multiprocessing as mp

    all_files = list_py_files(opts.root, recursive=False)
    init_path = Path(opts.root) / "__init__.py"
    other_files = [p for p in all_files if p != init_path]

    funcs, consts, classes, _, file_map = collect_from_files(other_files)
    if opts.verbose:
        print(f"Collected {len(funcs)} funcs, {len(classes)} classes, {len(consts)} consts")

    merged_source = build_merged_module(file_map)
    merged_path = get_merged_module_path(opts)
    package_name = merged_path.stem

    if opts.backup:
        ensure_backups([merged_path, init_path])

    dry_run = opts.mode == "dry-run"
    overwrite_file(merged_path, merged_source, dry_run)
    overwrite_file(init_path, f"from .{package_name} import *\n", dry_run)

    if opts.format and not dry_run:
        try:
            with mp.Pool(WORKERS) as pool:
                list(pool.imap_unordered(try_format, [merged_path, init_path]))
        finally:
            pass


def run_merge_mode(opts: Options) -> None:
    import multiprocessing as mp

    root_path = Path(opts.root)
    all_files = list_py_files(opts.root, recursive=True)
    category_paths = get_category_paths(opts)
    category_resolved = {p.resolve() for p in category_paths.values()}
    init_path = root_path / "__init__.py"
    init_resolved = init_path.resolve()

    other_files = [p for p in all_files if p.resolve() not in category_resolved and p.resolve() != init_resolved]

    funcs, consts, classes, imports, file_map = collect_from_files(other_files)
    init_funcs, init_consts, init_classes, init_imports = parse_top_level_items(init_path)

    if opts.verbose:
        print(f"Found {len(imports) + len(init_imports)} imports")
        print(f"Found {len(funcs) + len(init_funcs)} functions")
        print(f"Found {len(consts) + len(init_consts)} constants")
        print(f"Found {len(classes) + len(init_classes)} classes")

    funcs_content, consts_content, classes_content = build_top_level_modules(file_map)

    if init_funcs:
        funcs_content = (funcs_content + "\n\n" + "\n\n".join(init_funcs)).strip()
    if init_consts:
        consts_content = (consts_content + "\n\n" + "\n\n".join(init_consts)).strip()
    if init_classes:
        classes_content = (classes_content + "\n\n" + "\n\n".join(init_classes)).strip()

    if opts.backup:
        ensure_backups([*category_paths.values(), init_path])

    dry_run = opts.mode == "dry-run"
    contents = {"funcs": funcs_content, "consts": consts_content, "classes": classes_content}
    for category, path in category_paths.items():
        overwrite_file(path, contents[category], dry_run)

    write_init_with_reexport(init_imports, opts.root, dry_run, opts)

    if opts.format and not dry_run:
        try:
            with mp.Pool(WORKERS) as pool:
                targets = [*category_paths.values(), init_path]
                list(pool.imap_unordered(try_format, targets))
        finally:
            pass


def run_subpkg_mode(opts: Options) -> None:
    root_path = Path(opts.root)
    all_files = list_py_files(opts.root, recursive=True)
    init_path = (root_path / "__init__.py").resolve()
    other_files = [p for p in all_files if p.resolve() != init_path]

    _, _, _, _, file_map = collect_from_files(other_files)
    subpkg_modules = build_subpkg_modules(opts.root, file_map)

    for subpkg_name, (funcs_content, consts_content, classes_content, _) in subpkg_modules.items():
        subpkg_dir = root_path / subpkg_name if subpkg_name else root_path
        category_paths = {
            "funcs": subpkg_dir / opts.target_funcs,
            "consts": subpkg_dir / opts.target_consts,
            "classes": subpkg_dir / opts.target_classes,
        }

        if opts.backup:
            ensure_backups([*category_paths.values(), subpkg_dir / "__init__.py"])

        dry_run = opts.mode == "dry-run"
        contents = {"funcs": funcs_content, "consts": consts_content, "classes": classes_content}
        for category, path in category_paths.items():
            overwrite_file(path, contents[category], dry_run)

        grouped_names = {"funcs": [], "consts": [], "classes": []}
        for path, entry in file_map.items():
            try:
                rel = path.relative_to(root_path)
            except ValueError:
                rel = path
            parent = str(rel.parent) if rel.parent != Path(".") else ""
            if parent == subpkg_name:
                grouped_names["funcs"].extend(entry["funcs"])
                grouped_names["consts"].extend(entry["consts"])
                grouped_names["classes"].extend(entry["classes"])

        if grouped_names["funcs"] or grouped_names["consts"] or grouped_names["classes"]:
            import_lines = []
            all_names = []

            if grouped_names["funcs"]:
                func_names = [n for n in (parse_name_from_block(b) for b in grouped_names["funcs"]) if n]
                if func_names:
                    module_name = Path(opts.target_funcs).stem
                    import_lines.append(f"from .{module_name} import {','.join(func_names)}")
                    all_names.extend(func_names)

            if grouped_names["consts"]:
                const_names = [n for n in (parse_name_from_block(b) for b in grouped_names["consts"]) if n]
                if const_names:
                    module_name = Path(opts.target_consts).stem
                    import_lines.append(f"from .{module_name} import {','.join(const_names)}")
                    all_names.extend(const_names)

            if grouped_names["classes"]:
                class_names = [n for n in (parse_name_from_block(b) for b in grouped_names["classes"]) if n]
                if class_names:
                    module_name = Path(opts.target_classes).stem
                    import_lines.append(f"from .{module_name} import {','.join(class_names)}")
                    all_names.extend(class_names)

            init_content = "\n".join(import_lines) + f"\n\n{make_all_list(all_names)}"
            overwrite_file(subpkg_dir / "__init__.py", init_content, dry_run)


def run(opts: Options) -> None:
    if opts.undo:
        package_name = Path(opts.root).resolve().name
        root_path = Path(opts.root)
        targets = [
            root_path / f"{package_name}.py",
            root_path / "__init__.py",
            root_path / opts.target_funcs,
            root_path / opts.target_consts,
            root_path / opts.target_classes,
        ]
        restored = restore_backups(targets)
        if opts.verbose:
            print(f"Restored {len(restored)} files from backups")
        return

    dispatch = {
        "single_file": run_single_file_mode,
        "single": run_legacy_single_mode,
        "small": run_small_package_mode,
        "merge": run_merge_mode,
        "subpkg": run_subpkg_mode,
    }

    if opts.mode == "dry-run":
        run_merge_mode(Options(**{**opts.__dict__, "mode": "dry-run"}))
        return

    handler = dispatch.get(opts.mode)
    if not handler:
        raise ValueError(f"Unknown mode: {opts.mode}")
    handler(opts)


def parse_cli_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="pyrefactor", description="Refactor small python packages")
    parser.add_argument("run", nargs="?", default="run")
    parser.add_argument(
        "--mode", choices=["small", "merge", "subpkg", "dry-run", "single", "single_file"], default="single"
    )
    parser.add_argument("--root", default=".")
    parser.add_argument("--single", action="store_true")
    parser.add_argument("--no-backup", action="store_true")
    parser.add_argument("--no-format", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--undo", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_cli_args()
    cwd = Path.cwd()
    package_name = cwd.name

    opts = Options(
        mode=args.mode,
        root=args.root,
        backup=not args.no_backup,
        format=not args.no_format,
        verbose=not args.quiet,
        undo=args.undo,
        single=args.single or args.mode in ("single", "single_file"),
        target_funcs=f"{package_name}_func.py",
        target_consts=f"{package_name}_const.py",
        target_classes=f"{package_name}_class.py",
    )

    print(f"Running pyrefactor mode={opts.mode} root={opts.root}")
    run(opts)


if __name__ == "__main__":
    raise SystemExit(main())
