#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a package-hygiene CLI that verifies every public definition in a package directory is re-exported by __init__.py and can autofix the file by adding import lines and __all__ entries.

## Goal
For a directory (default cwd) containing __init__.py and sibling modules, compute the public top-level functions, classes and UPPERCASE constants defined in each module, compare them against the names __init__.py exports (via __all__, from-imports and imports), report the missing ones per file and category, and optionally rewrite __init__.py to export them (append style, or --fresh full rewrite with a backup). Exit 0 when everything is exported or the fix succeeded; 1 when definitions are missing without -a, or the autofix failed.

## Interface
Constants:
- CATEGORIES = ("functions", "classes", "constants").
- DEFAULT_SKIP = {"functions": {"main"}, "classes": set(), "constants": {"R", "T", "V"}}.
- ICONS: one emoji icon per category for the report (functions: wrench emoji; classes: classical-building emoji followed by one space; constants: pushpin emoji).
- EPILOG: a multi-line examples block shown in the help.
Functions:
- parse_module(path: Path) -> ast.Module | None: ast.parse of the utf-8 source; SyntaxError/UnicodeDecodeError and unexpected errors are logged via loguru and yield None.
- build_skip_rules(extra: list[str], use_defaults: bool) -> dict[str, set[str]]: per-category sets; defaults merged when requested; every extra name is added to ALL categories.
- is_public(name: str) -> bool: does not start with an underscore.
- named_targets(node: ast.stmt): yields (category, name) for FunctionDef/AsyncFunctionDef, ClassDef, and Assign/AnnAssign whose target is a Name with .isupper() (constants only).
- extract_definitions(path: Path, skip: dict[str, set[str]]) -> dict[str, list[str]]: top-level (tree.body) definitions only, public and not skipped; an unparsable file yields empty lists.
- string_elements(value: ast.expr) -> set[str]: string constants from a List or Tuple literal.
- extract_exports_from_init(init_path: Path) -> set[str]: names exported by __all__ assignments, ImportFrom aliases (asname preferred; wildcard imports are logged as warnings and skipped) and Import aliases (asname or first dotted component).
- check_directory(directory=None, skip=None, fresh=False) -> dict[str, dict[str, list[str]]]: the missing map (module filename -> category -> names). fresh skips reading __init__.py (empty export set); otherwise a missing __init__.py is a logged error returning {}. Candidate modules: directory.glob("*.py") sorted, excluding __init__.py and every name starting with "_"; a module whose stem is already exported is skipped entirely; names already exported are filtered per category; files with nothing missing are omitted.
- build_import_block(missing) -> str: modules sorted by filename; one line per module: "from .{module} import {name}" or the parenthesized form for multiple names (names sorted across all categories).
- build_all_block(names) -> str: "__all__ = [" then one indented double-quoted name per line (sorted), then "]".
- merge_into_existing(original, tree, import_block, new_names) -> str: when the module has an __all__ assignment, splice its lines into the sorted union of old and new names (using node lineno/end_lineno offsets) and append the import block after; otherwise append a blank line, the import block, another blank line, and a fresh __all__ block of new_names.
- render_fresh(import_block, new_names) -> str: import block and __all__ block joined by a blank line.
- autofix_init(init_path, missing, dry_run=False, fresh=False) -> bool.
- parse_args() -> Namespace; print_report(missing) -> int (returns the total count); main() -> int; entry raise SystemExit(main()).
CLI (description "Check and optionally autofix __init__.py exports.", RawDescriptionHelpFormatter, epilog EPILOG): -a/--autofix store_true; --fresh store_true (must parser.error("--fresh requires -a/--autofix") when given without -a); --dry-run store_true; -d/--directory type=Path default cwd; -s/--skip action append default [] metavar NAME; --no-defaults store_true; -v/--verbose store_true.

## Behavior & Invariants
main configures loguru first: remove default sinks, add a print-based sink (format "{level} | {message}" style, level DEBUG when -v else INFO, colorize). Prints "Checking package definitions in: {resolved directory}".
--fresh mode: check_directory(fresh=True), print a "Fresh mode" notice, then autofix_init(fresh=True); return 0 on success else 1. The fresh branch of autofix_init renders the from-scratch file; dry-run prints a banner "DRY RUN - would rewrite {init} from scratch:" (framed by 70 equals signs) and the full content; a real run backs up the existing file byte-for-byte to __init__.py.bak first (logged), writes, and logs success with the export count.
Normal mode: no missing names -> loguru success "All definitions are exported in __init__.py", exit 0. Otherwise print_report: banner of 70 equals signs around "DEFINITIONS NOT EXPORTED IN __init__.py"; per file an emoji-prefixed filename line; per category "{icon} {Category}:" then "      - {name}" lines (names sorted); returns the total, logged as a warning "Total missing definitions: {total}". With -a: a mode line ("Dry-run mode enabled - no files will be modified" or "Autofix enabled - updating __init__.py") then autofix_init; non-fresh dry-run prints "DRY RUN - would write to {init}:", "--- Proposed additions ---", the import block, a blank line and "__all__ entries added: {sorted names}"; a real run writes and logs success with the count. Without -a: print "Run with -a to automatically add these to __init__.py", exit 1.
autofix_init returns False (logged error, exit 1) when the existing file cannot be read, has a syntax error, or the write fails; it returns True immediately when there is nothing missing (non-fresh). loguru is imported lazily inside the functions.

## Constraints
Stdlib: argparse, ast, itertools.chain, pathlib. Third-party: loguru (logger.error/warning/debug/success/info calls). Keep the AST-based (not regex) extraction, the line-splice merge that preserves unrelated __init__.py content, and the .bak backup for --fresh. Shebang: #!/data/data/com.termux/files/usr/bin/env python (this module has no from __future__ import); main guarded.
"""

import argparse
import ast
from itertools import chain
from pathlib import Path


CATEGORIES = ("functions", "classes", "constants")

DEFAULT_SKIP = {"functions": {"main"}, "classes": set(), "constants": {"R", "T", "V"}}

ICONS = {"functions": "🔧", "classes": "🏛️ ", "constants": "📌"}

EPILOG = """
examples:
  python check_exports.py
  python check_exports.py -d ./mypkg --skip helper_fn --skip MAX_SIZE
  python check_exports.py --no-defaults
  python check_exports.py -d ./mypkg -a --dry-run
  python check_exports.py -d ./mypkg -a -v
  python check_exports.py -d ./mypkg -a --fresh --dry-run
"""


def parse_module(path: Path) -> ast.Module | None:
    from loguru import logger

    try:
        return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (SyntaxError, UnicodeDecodeError) as e:
        logger.error(f"Failed to parse {path}: {e}")
    except Exception as e:
        logger.error(f"Unexpected error reading {path}: {e}")
    return None


def build_skip_rules(extra: list[str], use_defaults: bool) -> dict[str, set[str]]:
    rules = {category: set() for category in CATEGORIES}
    if use_defaults:
        for category, names in DEFAULT_SKIP.items():
            rules[category] |= names
    for name in extra:
        for category in rules:
            rules[category].add(name)
    return rules


def is_public(name: str) -> bool:
    return not name.startswith("_")


def named_targets(node: ast.stmt):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        yield "functions", node.name
    elif isinstance(node, ast.ClassDef):
        yield "classes", node.name
    elif isinstance(node, ast.Assign):
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id.isupper():
                yield "constants", target.id
    elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id.isupper():
        yield "constants", node.target.id


def extract_definitions(path: Path, skip: dict[str, set[str]]) -> dict[str, list[str]]:
    definitions = {category: [] for category in CATEGORIES}
    tree = parse_module(path)
    if tree is None:
        return definitions

    for node in tree.body:
        for category, name in named_targets(node):
            if is_public(name) and name not in skip[category]:
                definitions[category].append(name)

    return definitions


def string_elements(value: ast.expr) -> set[str]:
    if isinstance(value, (ast.List, ast.Tuple)):
        return {elt.value for elt in value.elts if isinstance(elt, ast.Constant) and isinstance(elt.value, str)}
    return set()


def extract_exports_from_init(init_path: Path) -> set[str]:
    from loguru import logger

    exported: set[str] = set()
    tree = parse_module(init_path)
    if tree is None:
        return exported

    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    exported |= string_elements(node.value)

        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "*":
                    logger.warning(f"Wildcard import found in {init_path}")
                    continue
                exported.add(alias.asname or alias.name)

        elif isinstance(node, ast.Import):
            for alias in node.names:
                exported.add(alias.asname or alias.name.split(".")[0])

    return exported


def check_directory(
    directory: Path | None = None, skip: dict[str, set[str]] | None = None, fresh: bool = False
) -> dict[str, dict[str, list[str]]]:
    from loguru import logger

    directory = directory or Path.cwd()
    skip = skip if skip is not None else build_skip_rules([], use_defaults=True)
    init_path = directory / "__init__.py"

    if fresh:
        exported: set[str] = set()
    else:
        if not init_path.exists():
            logger.error(f"No __init__.py found in {directory}")
            return {}
        print(f"Reading exports from {init_path}")
        exported = extract_exports_from_init(init_path)
        logger.debug(f"Found {len(exported)} exported names: {sorted(exported)}")

    python_files = sorted(f for f in directory.glob("*.py") if f.name != "__init__.py" and not f.name.startswith("_"))
    if not python_files:
        logger.warning(f"No Python module files found in {directory}")
        return {}

    missing = {}
    for py_file in python_files:
        logger.debug(f"Scanning {py_file.name}")
        if py_file.stem in exported:
            continue
        definitions = extract_definitions(py_file, skip)
        file_missing = {
            category: [name for name in definitions[category] if name not in exported] for category in CATEGORIES
        }
        if any(file_missing.values()):
            missing[py_file.name] = file_missing

    return missing


def build_import_block(missing: dict[str, dict[str, list[str]]]) -> str:
    lines = []
    for filename in sorted(missing):
        module = Path(filename).stem
        names = sorted(chain.from_iterable(missing[filename].values()))
        if not names:
            continue
        if len(names) == 1:
            lines.append(f"from .{module} import {names[0]}")
        else:
            lines.append(f"from .{module} import ({', '.join(names)})")
    return "\n".join(lines)


def build_all_block(names: list[str] | set[str]) -> str:
    return "\n".join(["__all__ = ["] + [f'    "{name}",' for name in sorted(names)] + ["]"])


def merge_into_existing(original: str, tree: ast.Module, import_block: str, new_names: list[str]) -> str:
    all_node = next(
        (
            node
            for node in tree.body
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets)
        ),
        None,
    )

    if all_node is not None:
        combined = sorted(string_elements(all_node.value) | set(new_names))
        lines = original.splitlines(keepends=True)
        updated = "".join(
            lines[: all_node.lineno - 1] + [build_all_block(combined) + "\n"] + lines[all_node.end_lineno :]
        )
        if import_block:
            if not updated.endswith("\n"):
                updated += "\n"
            updated += "\n" + import_block + "\n"
        return updated

    updated = original if original.endswith("\n") else original + "\n"
    updated += "\n"
    if import_block:
        updated += import_block + "\n"
    updated += "\n" + build_all_block(new_names) + "\n"
    return updated


def render_fresh(import_block: str, new_names: list[str]) -> str:
    parts = [import_block] if import_block else []
    parts.append(build_all_block(new_names))
    return "\n\n".join(parts) + "\n"


def autofix_init(
    init_path: Path, missing: dict[str, dict[str, list[str]]], dry_run: bool = False, fresh: bool = False
) -> bool:
    from loguru import logger

    import_block = build_import_block(missing)
    new_names = sorted({name for categories in missing.values() for names in categories.values() for name in names})

    if fresh:
        updated = render_fresh(import_block, new_names)
    else:
        if not missing:
            return True
        try:
            original = init_path.read_text(encoding="utf-8")
        except Exception as e:
            logger.error(f"Failed to read {init_path}: {e}")
            return False
        try:
            tree = ast.parse(original, filename=str(init_path))
        except SyntaxError as e:
            logger.error(f"Cannot autofix, {init_path} has a syntax error: {e}")
            return False
        updated = merge_into_existing(original, tree, import_block, new_names)

    if dry_run:
        if fresh:
            print("\n" + "=" * 70)
            print(f"DRY RUN — would rewrite {init_path} from scratch:")
            print("=" * 70)
            print(updated)
        else:
            print("\n" + "=" * 70)
            print(f"DRY RUN — would write to {init_path}:")
            print("=" * 70)
            print("--- Proposed additions ---")
            print(import_block)
            print()
            print("__all__ entries added:", new_names)
        return True

    try:
        if fresh and init_path.exists():
            backup = init_path.with_name("__init__.py.bak")
            backup.write_bytes(init_path.read_bytes())
            logger.info(f"Backed up existing file to {backup}")
        init_path.write_text(updated, encoding="utf-8")
        if fresh:
            logger.success(f"Rewrote {init_path} with {len(new_names)} export(s)")
        else:
            logger.success(f"Updated {init_path} with {len(new_names)} new export(s)")
        return True
    except Exception as e:
        logger.error(f"Failed to write {init_path}: {e}")
        return False


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check and optionally autofix __init__.py exports.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "-a", "--autofix", action="store_true", help="Automatically add missing definitions to __init__.py"
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Rewrite __init__.py from scratch (requires -a). Backs up the old file to __init__.py.bak",
    )
    parser.add_argument("--dry-run", action="store_true", help="With -a, show what would be changed without writing")
    parser.add_argument(
        "-d", "--directory", type=Path, default=Path.cwd(), help="Directory to scan (default: current directory)"
    )
    parser.add_argument(
        "-s",
        "--skip",
        action="append",
        default=[],
        metavar="NAME",
        help="Skip this name in every category. Repeat the flag to add more names",
    )
    parser.add_argument(
        "--no-defaults", action="store_true", help="Do not apply the built-in skip rules (main, R, T, V)"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")

    args = parser.parse_args()
    if args.fresh and not args.autofix:
        parser.error("--fresh requires -a/--autofix")
    return args


def print_report(missing: dict[str, dict[str, list[str]]]) -> int:
    print()
    print("=" * 70)
    print("DEFINITIONS NOT EXPORTED IN __init__.py")
    print("=" * 70)

    total = 0
    for filename, categories in missing.items():
        print(f"\n📄 {filename}")
        for category, names in categories.items():
            if not names:
                continue
            total += len(names)
            print(f"  {ICONS[category]} {category.capitalize()}:")
            for name in sorted(names):
                print(f"      - {name}")
    return total


def main():
    from loguru import logger

    args = parse_args()

    logger.remove()
    logger.add(
        lambda msg: print(msg, end=""),
        format="<level>{level: <8}</level> | <level>{message}</level>",
        level="DEBUG" if args.verbose else "INFO",
        colorize=True,
    )

    directory = args.directory.resolve()
    print(f"Checking package definitions in: {directory}")

    skip = build_skip_rules(args.skip, use_defaults=not args.no_defaults)
    init_path = directory / "__init__.py"

    if args.fresh:
        missing = check_directory(directory, skip, fresh=True)
        print()
        print("Fresh mode enabled — __init__.py will be rewritten from scratch")
        return 0 if autofix_init(init_path, missing, dry_run=args.dry_run, fresh=True) else 1

    missing = check_directory(directory, skip)

    if not missing:
        logger.success("All definitions are exported in __init__.py")
        return 0

    total = print_report(missing)
    print()
    print("=" * 70)
    logger.warning(f"Total missing definitions: {total}")

    if args.autofix:
        print()
        print(
            "Dry-run mode enabled — no files will be modified"
            if args.dry_run
            else "Autofix enabled — updating __init__.py"
        )
        return 0 if autofix_init(init_path, missing, dry_run=args.dry_run) else 1

    print()
    print("Run with -a to automatically add these to __init__.py")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
