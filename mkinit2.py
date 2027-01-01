#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an __init__.py generator that parses sibling Python modules for public names and writes or refreshes the package __init__ with relative imports and an __all__ list.

## Goal
Run in a package directory: parse every sibling .py module (excluding dunder and private files), collect public function, async-function and class names, and create __init__.py from scratch or merge the new names into the existing file, backing it up first. Parsing runs in a pool of 8 processes.

## Interface
- get_public_names(path: Path) -> list[str]: parse UTF-8 with ast; SyntaxError prints "Warning: Could not parse {path}: {e}" to stderr and returns []; names are collected with a full-tree walk: every FunctionDef, AsyncFunctionDef and ClassDef whose name does not start with an underscore (public methods nested inside classes are included); the result is the sorted set.
- get_python_modules(directory: Path) -> list[Path]: glob *.py excluding __init__.py and any name starting with an underscore, sorted.
- process_module(module_path: Path) -> tuple[str, list[str]]: (module stem, public names).
- parse_existing_init(init_file: Path) -> tuple[set[str], set[str], list[str]]: reads the lines and parses; on SyntaxError returns two empty sets plus the original lines; otherwise collects the imported names of level-1 relative imports and the string elements of any module-level __all__ assignment (list or tuple of constants); returns (existing imports, existing __all__ entries, original lines).
- main(); entry raises SystemExit(main()).

## Behavior & Invariants
- main prints the scanned directory, gathers the modules, and aborts with "No Python modules found in the current directory." when there are none; parsing uses a multiprocessing Pool of 8 via pool.map and prints one line per module with its public-name count; modules without public names are skipped.
- Existing __init__.py: copy it to __init__.py.bak (shutil.copy2) and announce the backup; strip trailing blank lines; append the per-module import lines "from .{module} import {names}" for public names not already imported (updating the seen set as it goes); remove the old __all__ assignment (single-line, or multi-line until its closing bracket); append a blank line and, when non-empty, an "__all__ = [...]" line with the sorted union of the parsed __all__ entries and every collected import name, repr-quoted; end with one blank line; write the joined content and print whether new imports were appended or only __all__ was refreshed, then echo the generated content between 40-dash rules.
- Fresh creation: one "from .{module} import {all public names}" line per module in sorted module order, then a blank line and the __all__ line (module order, not globally sorted) when any exports exist, then a trailing blank line; an empty result writes an empty file; print "Created {path}" and echo the content between dash rules.

## Known Issues
parse_existing_init only records names from "from . import X" style statements (module is None, level 1), but this tool generates "from .module import name" lines; on re-runs those are not recognized and the same imports are appended again. The fixed implementation must collect the imported names of all level-1 relative imports regardless of the module part, making regeneration idempotent.

## Constraints
Shebang line: #!/data/data/com.termux/files/usr/bin/env python. No from __future__ import (the source predates it). Stdlib only: ast, pathlib, shutil, sys; multiprocessing imported inside main.
"""

import ast
from pathlib import Path
import shutil
import sys


def get_public_names(path: Path) -> list[str]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=str(path))
    except SyntaxError as e:
        print(f"Warning: Could not parse {path}: {e}", file=sys.stderr)
        return []
    public_names = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_"):
                public_names.append(node.name)
        elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            public_names.append(node.name)
    return sorted(set(public_names))


def get_python_modules(directory: Path) -> list[Path]:
    modules = []
    for path in directory.glob("*.py"):
        if path.name != "__init__.py" and (not path.name.startswith("_")):
            modules.append(path)
    return sorted(modules)


def process_module(module_path: Path) -> tuple[str, list[str]]:
    return module_path.stem, get_public_names(module_path)


def parse_existing_init(init_file: Path) -> tuple[set[str], set[str], list[str]]:
    existing_imports: set[str] = set()
    existing_all: set[str] = set()
    try:
        with open(init_file, "r", encoding="utf-8") as f:
            original_lines = f.readlines()
        tree = ast.parse("".join(original_lines), filename=str(init_file))
    except SyntaxError:
        return existing_imports, existing_all, original_lines

    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module is None and node.level == 1:
            for alias in node.names:
                existing_imports.add(alias.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    if isinstance(node.value, (ast.List, ast.Tuple)):
                        for elt in node.value.elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                existing_all.add(elt.value)

    return existing_imports, existing_all, original_lines


def main():
    import multiprocessing as mp

    cwd = Path.cwd()
    print(f"Scanning directory: {cwd}")
    modules = get_python_modules(cwd)
    if not modules:
        print("No Python modules found in the current directory.")
        return

    print(f"Found {len(modules)} Python module(s). Parsing in parallel...")

    with mp.Pool(processes=8) as pool:
        results = pool.map(process_module, modules)

    module_public: dict[str, list[str]] = {}
    for module_name, public_names in results:
        module_public[module_name] = public_names
        print(f"  - {module_name}.py: {len(public_names)} public name(s)")

    modules_with_public = [(name, names) for name, names in module_public.items() if names]

    init_file = cwd / "__init__.py"

    if init_file.exists():
        backup_file = init_file.with_suffix(".py.bak")
        shutil.copy2(init_file, backup_file)
        print(f"\nBackup created: {backup_file}")

        existing_imports, existing_all, original_lines = parse_existing_init(init_file)

        while original_lines and original_lines[-1].strip() == "":
            original_lines.pop()

        new_lines = list(original_lines)
        if new_lines:
            new_lines.append("")

        appended_any = False
        for module_name, public_names in modules_with_public:
            missing = [n for n in public_names if n not in existing_imports]
            if missing:
                names_str = ", ".join(missing)
                new_lines.append(f"from .{module_name} import {names_str}")
                existing_imports.update(missing)
                appended_any = True

        merged_all = sorted(existing_all | existing_imports)

        cleaned_lines = []
        skip = False
        for line in new_lines:
            if skip:
                if "]" in line:
                    skip = False
                continue
            if line.strip().startswith("__all__"):
                if "[" in line and "]" in line:
                    continue
                skip = True
                continue
            cleaned_lines.append(line)
        while cleaned_lines and cleaned_lines[-1].strip() == "":
            cleaned_lines.pop()

        if merged_all:
            cleaned_lines.append("")
            all_str = ", ".join(repr(name) for name in merged_all)
            cleaned_lines.append(f"__all__ = [{all_str}]")

        cleaned_lines.append("")
        new_content = "\n".join(cleaned_lines)

        with open(init_file, "w", encoding="utf-8") as f:
            f.write(new_content)

        if appended_any:
            print(f"\nUpdated {init_file} (appended missing imports).")
        else:
            print(f"\nUpdated {init_file} (no new imports, __all__ refreshed).")
        print("\nGenerated content:")
        print("-" * 40)
        print(new_content)
        print("-" * 40)
    else:
        lines = []
        all_exports = []
        for module_name, public_names in modules_with_public:
            names_str = ", ".join(public_names)
            lines.append(f"from .{module_name} import {names_str}")
            all_exports.extend(public_names)
        if all_exports:
            lines.append("")
            all_str = ", ".join(repr(name) for name in all_exports)
            lines.append(f"__all__ = [{all_str}]")
        if lines:
            lines.append("")
        init_content = "\n".join(lines)

        with open(init_file, "w", encoding="utf-8") as f:
            f.write(init_content)
        print(f"\nCreated {init_file}")
        print("\nGenerated content:")
        print("-" * 40)
        print(init_content)
        print("-" * 40)


if __name__ == "__main__":
    raise SystemExit(main())
