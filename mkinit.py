#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a generator that rewrites a package's __init__.py from the modules and subpackages found in a directory, re-exporting public names and emitting an __all__ list.

## Goal
Given a project directory (default cwd), inspect every valid top-level module and subpackage and produce an __init__.py that imports public classes and functions. Termux dev tool; the file is overwritten idempotently on each run.

## Interface
- is_valid_module_file(path: Path) -> bool: an existing .py file whose name does not start with "_".
- is_valid_subpackage(path: Path) -> bool: an existing directory, name not starting with "_", containing __init__.py.
- parse_module(path: Path) -> ast.Module | None: UTF-8 read then ast.parse; UnicodeDecodeError, OSError or SyntaxError yield None.
- get_public_functions(tree) -> list[str]: top-level FunctionDef and AsyncFunctionDef names, excluding "_"-prefixed names and "main".
- get_public_classes(tree) -> list[str]: top-level ClassDef names not "_"-prefixed.
- has_only_main(tree) -> bool: True when the module defines "main" and no other public top-level function or class (underscore-prefixed definitions and non-def statements are ignored).
- build_init_content(project_dir: Path) -> str.
- clean_content(text: str) -> str.
- create_init_file(project_dir: Path | None = None) -> Path: resolves the directory (default cwd), raises NotADirectoryError when it is not one, writes the file, returns its path.

## Behavior & Invariants
build_init_content:
- Modules and subpackages are processed in sorted-name order; __init__.py itself is excluded.
- Per module with public names (classes first, then functions, deduplicated preserving order): "from .{stem with dashes replaced by underscores} import {names}" and the names appended to the export list. Modules with nothing public: "from . import {stem}" and the stem exported. Subpackages: "from . import {name}" and the name exported.
- Content layout: the import lines block, then an "__all__ = [" block with one quoted name per line indented four spaces and a closing "]", blocks separated by a blank line, the file ending with a single newline; an empty string when there is nothing to export.
clean_content: drops exactly the lines starting with "from . import " (bare relative imports); lines like "from .module import name" and everything else are kept. The written file therefore contains the symbol imports plus __all__.
- create_init_file writes the cleaned content as UTF-8 even when empty.

## Constraints
 stdlib only: ast, pathlib. No argparse; no third-party deps.
- Entry: create_init_file() under the main guard (no explicit exit code).
"""

from __future__ import annotations
import ast
from pathlib import Path


def is_valid_module_file(path: Path) -> bool:
    if not path.is_file():
        return False
    if path.suffix != ".py":
        return False
    if path.name.startswith("_"):
        return False
    return True


def is_valid_subpackage(path: Path) -> bool:
    if not path.is_dir():
        return False
    if path.name.startswith("_"):
        return False
    return (path / "__init__.py").is_file()


def parse_module(path: Path) -> ast.Module | None:
    try:
        source = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None

    try:
        return ast.parse(source, filename=str(path))
    except SyntaxError:
        return None


def get_public_functions(tree: ast.Module) -> list[str]:
    names: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("_"):
                continue
            if node.name == "main":
                continue
            names.append(node.name)
    return names


def get_public_classes(tree: ast.Module) -> list[str]:
    names: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            if not node.name.startswith("_"):
                names.append(node.name)
    return names


def has_only_main(tree: ast.Module) -> bool:
    has_main = False
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == "main":
                has_main = True
                continue
            if node.name.startswith("_"):
                continue
            return False
        elif isinstance(node, ast.ClassDef):
            if node.name.startswith("_"):
                continue
            return False
    return has_main


def build_init_content(project_dir: Path) -> str:
    import_lines: list[str] = []
    exported_names: list[str] = []

    module_files = sorted(
        (p for p in project_dir.iterdir() if is_valid_module_file(p) and p.name != "__init__.py"), key=lambda p: p.name
    )

    subpackages = sorted((p for p in project_dir.iterdir() if is_valid_subpackage(p)), key=lambda p: p.name)

    for module_path in module_files:
        tree = parse_module(module_path)
        if tree is None:
            continue

        if has_only_main(tree):
            continue

        module_name = module_path.stem
        functions = get_public_functions(tree)
        classes = get_public_classes(tree)

        names = list(dict.fromkeys(classes + functions))

        if names:
            import_list = ", ".join(names)
            import_lines.append(f"from .{module_name.replace('-', '_')} import {import_list}")
            exported_names.extend(names)
        else:
            import_lines.append(f"from . import {module_name}")

            exported_names.append(module_name)

    for pkg in subpackages:
        import_lines.append(f"from . import {pkg.name}")
        exported_names.append(pkg.name)

    exported_names = list(dict.fromkeys(exported_names))

    parts: list[str] = []
    if import_lines:
        parts.append("\n".join(import_lines))

    if exported_names:
        all_block = ["__all__ = ["]
        for name in exported_names:
            all_block.append(f'    "{name}",')
        all_block.append("]")
        parts.append("\n".join(all_block))

    return "\n\n".join(parts) + "\n" if parts else ""


def clean_content(text: str) -> str:
    lines = text.splitlines(keepends=True)
    result = []
    for line in lines:
        if line.startswith("from"):
            if not line.startswith("from . import "):
                result.append(line)
        else:
            result.append(line)
    return "".join(result)


def create_init_file(project_dir: Path | None = None) -> Path:
    if project_dir is None:
        project_dir = Path.cwd()

    project_dir = project_dir.resolve()
    if not project_dir.is_dir():
        raise NotADirectoryError(f"{project_dir} is not a directory")

    init_path = project_dir / "__init__.py"
    content = build_init_content(project_dir)
    content = clean_content(content)
    init_path.write_text(content, encoding="utf-8")

    return init_path


if __name__ == "__main__":
    create_init_file()
