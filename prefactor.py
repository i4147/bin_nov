#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement prefactor, a stdlib-only Termux CLI that merges a small multi-module Python library or package into one self-contained single-file package by analyzing imports with ast, ordering modules topologically, and generating a loader script that reconstructs every original module in sys.modules.

## Goal
Take an input directory of .py files (or a package with __init__.py), compute each module's full name and inter-module dependencies, topologically order the modules so dependencies come first, and write a single .py file that embeds every original source and executes them in dependency order into sys.modules, optionally re-exporting the top-level package's public names. Guardrails cap the file count without --force.

## Interface
CLI (argparse, description "Merge a small Python library into a single-file package."):
- Positional `input` (type Path, nargs "?", default Path.cwd()): directory containing the .py files or package.
- Positional `output_dir` (type Path, nargs "?", default Path.cwd() / "out"): where the merged file is written (created if missing).
- `--out-name` (str, default None): output filename; default "<package_name or root folder name>_single.py".
- `--max-files` (int, default MAX_DEFAULT = 10): file-count guard.
- `--package-name` (str, default None): force the package name; default is the input folder name when the input is a package.
- `--force` (store_true): allow merging even when the file count exceeds --max-files.
- `-j` / `--jobs` (int, default 0): worker process count; 0 or negative means auto (cpu_count).
- Exit codes: 2 with a stderr message when the input is not an existing directory ("Input must be an existing directory."), when no .py files are found ("No Python files found under input directory."), or when the file count exceeds --max-files without --force ("Found N files which is > M. Use --force to override."). 0 on success.

Constants: `MAX_DEFAULT` = 10; `_RGLIB_SKIP_DIRS` = the standard heavy-directory set (.git, __pycache__, venvs, caches, node_modules, build/dist/target, editor dirs) used as rglob's default.

Functions:
- `rglob(root, pattern="*", skip_dirs=None) -> list[Path]`: os.scandir-based recursive fnmatch matcher that never follows symlinks and prunes skip_dirs; delegates to pathlib for patterns containing a slash.
- `find_py_files(root: Path, exclude: Path | None = None) -> list[Path]`: sorted "*.py" rglob results minus anything with "__pycache__" in its path parts minus anything under the resolved exclude directory (is_relative_to with a startswith fallback).
- `module_fullname_for_path(root: Path, path: Path, package_mode: bool, package_name: str | None) -> str`: dotted name from the root-relative path without suffix; an "__init__" leaf maps to the package name (given package name, else root folder name) in package mode, or to the remaining dotted parts (root folder name when empty) otherwise; other files get the package prefix prepended in package mode, else the plain dotted parts.
- `resolve_relative_import(curr_fullname: str, module: str | None, level: int) -> str | None`: level 0 returns module unchanged; otherwise trim level-1 parents from the current dotted name (None when over-trimmed), append the module parts, None when nothing remains.
- `analyze_file(args) -> ModuleInfo`: args is the tuple (path, root, package_mode, package_name, full_map); reads UTF-8 source; a SyntaxError yields a ModuleInfo with an empty fullname (re-filled by the caller); collects dependency names from ast.Import and ast.ImportFrom nodes (see Behavior), then normalizes them onto known module names (exact match, or either side being a dotted prefix of the other).
- `topological_sort(modules: dict[str, ModuleInfo]) -> tuple[list[str], list[set[str]]]`: Kahn's algorithm over deps restricted to known modules; nodes left after the queue drains are appended sorted and returned as one cycle group in the second element.
- `build_merged_source(modules: dict[str, ModuleInfo], ordered: list[str], out_module_name: str) -> str`: emits the generated loader (see Behavior).
- `main()`.

`ModuleInfo` dataclass with fields `path: Path`, `fullname: str`, `source: str`, `deps: set[str]`.

Imports: argparse, ast, collections.deque, dataclasses, fnmatch.fnmatchcase, os, pathlib, sys; multiprocessing.Pool and cpu_count imported lazily in main. Stdlib only.

## Behavior and Invariants
- Dependency extraction: for ast.Import names — in package mode, keep names equal to or beneath the package prefix; otherwise keep names whose first dotted segment is a known module. For ast.ImportFrom — resolve the module through resolve_relative_import using the current module's full name and the import level; when resolution fails but the module text equals or starts with the package prefix, keep it as-is.
- Analysis parallelism: build the fullname map for all files first and pass it to every worker; with jobs > 0 use min(jobs, file count) processes, else min(cpu_count, file count); a single worker runs a plain serial map instead of a Pool. Results are keyed by fullname in file order (later files may overwrite earlier names on collision); files that failed to parse get their fullname computed by the parent.
- Generated loader contract: the output file must be a standalone script containing, in order: a banner comment "# Auto-generated single-file package by merge_to_single.py" plus a "# Reconstructed modules: ..." line; an "import sys, types" line; a `_orig_sources` dict mapping each module's repr'd name to its repr'd full source text in dependency order; a `get_original_source(module_name)` helper returning the original source or None; a loop pre-creating a types.ModuleType per name in sys.modules with __file__ set to "<merged:<name>>" and __package__ set from the name's parent; an `_order` list of names; a loop that compiles each source with the synthetic filename "<merged:<name>>" and execs it into the module's __dict__ in dependency order; and, when the output module name itself is one of the merged modules, a best-effort try block that imports that name and re-exports every non-underscore attribute of the imported module into the merged file's global namespace (exceptions swallowed with pass); closing comment "# End of merged package". All generated lines join with newlines and the file is written as UTF-8 text.
- Cycle handling: a warning "Warning: cycles detected among modules; attempting best-effort merge." goes to stderr, the merge still proceeds using the sorted leftover order, and the cycle groups print afterwards as "Cycles (approx): <groups>".
- Success output: "Wrote merged file to: <path>" and "Modules merged (N): <names in merged order>".
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, stdlib only, main-guard entry raising SystemExit(main()).
"""

from __future__ import annotations
import argparse
import ast
from collections import deque
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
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


MAX_DEFAULT = 10


@dataclass
class ModuleInfo:
    path: Path
    fullname: str
    source: str
    deps: set[str]


def find_py_files(root: Path, exclude: Path | None = None) -> list[Path]:
    files = []
    for p in sorted(rglob(root, "*.py")):
        if "__pycache__" in p.parts:
            continue
        if exclude:
            try:
                if p.resolve().is_relative_to(exclude.resolve()):
                    continue
            except Exception:
                if str(p.resolve()).startswith(str(exclude.resolve())):
                    continue
        files.append(p)
    return files


def module_fullname_for_path(root: Path, path: Path, package_mode: bool, package_name: str | None) -> str:
    rel = path.relative_to(root)
    parts = list(rel.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
        if package_mode:
            return package_name if package_name else root.name
        else:
            return ".".join(parts) if parts else root.name
    elif package_mode:
        prefix = package_name if package_name else root.name
        return ".".join([prefix] + parts)
    else:
        return ".".join(parts)


def resolve_relative_import(curr_fullname: str, module: str | None, level: int) -> str | None:
    if level == 0:
        return module
    cur_parts = curr_fullname.split(".")
    parent_parts = cur_parts[:-1]
    if level - 1 > len(parent_parts):
        return None
    target_parts = parent_parts[: len(parent_parts) - (level - 1)]
    if module:
        target_parts += module.split(".")
    if not target_parts:
        return None
    return ".".join(target_parts)


def analyze_file(args) -> ModuleInfo:
    path, root, package_mode, package_name, full_map = args
    src = path.read_text(encoding="utf8")
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return ModuleInfo(path=path, fullname="", source=src, deps=set())
    fullname = module_fullname_for_path(root, path, package_mode, package_name)
    deps: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.name
                if package_mode:
                    prefix = package_name if package_name else root.name
                    if name == prefix or name.startswith(prefix + "."):
                        deps.add(name)
                else:
                    base = name.split(".")[0]
                    if base in full_map:
                        deps.add(name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module
            level = node.level or 0
            resolved = resolve_relative_import(fullname, mod, level)
            if resolved:
                deps.add(resolved)
            elif package_mode and mod:
                prefix = package_name if package_name else root.name
                if mod == prefix or mod.startswith(prefix + "."):
                    deps.add(mod)
    normalized: set[str] = set()
    for d in deps:
        if d in full_map:
            normalized.add(d)
        else:
            for candidate in full_map:
                if candidate == d or candidate.startswith(d + ".") or d.startswith(candidate + "."):
                    normalized.add(candidate)
    return ModuleInfo(path=path, fullname=fullname, source=src, deps=normalized)


def topological_sort(modules: dict[str, ModuleInfo]) -> tuple[list[str], list[set[str]]]:
    edges = {name: set(info.deps) for name, info in modules.items()}
    for name in edges:
        edges[name] = {d for d in edges[name] if d in modules}
    in_deg = {n: len(ds) for n, ds in edges.items()}
    q = deque([n for n, deg in in_deg.items() if deg == 0])
    ordered: list[str] = []
    while q:
        n = q.popleft()
        ordered.append(n)
        for m, ds in edges.items():
            if n in ds:
                ds.remove(n)
                in_deg[m] -= 1
                if in_deg[m] == 0:
                    q.append(m)
    cycles = []
    if len(ordered) != len(edges):
        remaining = set(edges) - set(ordered)
        ordered += sorted(remaining)
        cycles = [remaining]
    return ordered, cycles


def build_merged_source(modules: dict[str, ModuleInfo], ordered: list[str], out_module_name: str) -> str:
    lines: list[str] = []
    lines.append("# Auto-generated single-file package by merge_to_single.py")
    lines.append(f"# Reconstructed modules: {', '.join(ordered)}")
    lines.append("import sys, types")
    lines.append("")
    lines.append("_orig_sources = {")
    for name in ordered:
        src = modules[name].source
        lines.append(f"    {name!r}: {src!r},")
    lines.append("}")
    lines.append("")
    lines.append("def get_original_source(module_name):")
    lines.append('    """Return the original source (as a string) for a merged module, or None."""')
    lines.append("    return _orig_sources.get(module_name)")
    lines.append("")
    lines.append("# Pre-create module objects and insert into sys.modules")
    lines.append("for _name in _orig_sources:")
    lines.append("    mod = types.ModuleType(_name)")
    lines.append('    mod.__file__ = f"<merged:{_name}>"')
    lines.append("    mod.__package__ = _name.rpartition('.')[0]")
    lines.append("    sys.modules[_name] = mod")
    lines.append("")
    lines.append("_order = [")
    for name in ordered:
        lines.append(f"    {name!r},")
    lines.append("]")
    lines.append("")
    lines.append("for _name in _order:")
    lines.append("    src = _orig_sources[_name]")
    lines.append("    mod = sys.modules[_name]")
    lines.append("    # compile with a synthetic filename so tracebacks mention the original module name")
    lines.append("    exec(compile(src, f\"<merged:{_name}>\", 'exec'), mod.__dict__)")
    lines.append("")
    if out_module_name in modules:
        lines.append("try:")
        lines.append(f"    import {out_module_name} as _top")
        lines.append("    # re-export public names (non-underscore) into the merged-file global namespace")
        lines.append("    for _k, _v in vars(_top).items():")
        lines.append("        if not _k.startswith('_'):")
        lines.append("            globals()[_k] = _v")
        lines.append("except Exception:")
        lines.append("    # best-effort; ignore runtime errors during re-export")
        lines.append("    pass")
    lines.append("")
    lines.append("# End of merged package")
    return "\n".join(lines)


def main():
    from multiprocessing import Pool, cpu_count

    parser = argparse.ArgumentParser(description="Merge a small Python library into a single-file package.")
    parser.add_argument(
        "input",
        nargs="?",
        type=Path,
        default=Path.cwd(),
        help="Input directory containing .py files or a package. Defaults to current directory.",
    )
    parser.add_argument(
        "output_dir",
        nargs="?",
        type=Path,
        default=Path.cwd() / "out",
        help="Directory to write merged file to. Defaults to ./out.",
    )
    parser.add_argument("--out-name", type=str, default=None, help="Output filename (defaults to <pkg>_single.py).")
    parser.add_argument("--max-files", type=int, default=MAX_DEFAULT, help="Max number of files allowed (default: 10).")
    parser.add_argument(
        "--package-name", type=str, default=None, help="Force package name (defaults to input folder name if package)."
    )
    parser.add_argument("--force", action="store_true", help="Force merge even if file count > max-files.")
    parser.add_argument(
        "-j", "--jobs", type=int, default=0, help="Number of worker processes to use (default: auto cpu count)."
    )
    args = parser.parse_args()
    root: Path = args.input.resolve()
    if not root.exists() or not root.is_dir():
        print("Input must be an existing directory.", file=sys.stderr)
        sys.exit(2)
    out_dir: Path = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    files = find_py_files(root, exclude=out_dir)
    if not files:
        print("No Python files found under input directory.", file=sys.stderr)
        sys.exit(2)
    package_mode = (root / "__init__.py").exists()
    package_name = args.package_name if args.package_name else root.name if package_mode else None
    if len(files) > args.max_files and not args.force:
        print(f"Found {len(files)} files which is > {args.max_files}. Use --force to override.", file=sys.stderr)
        sys.exit(2)
    full_map_candidates: dict[str, Path] = {}
    for p in files:
        name = module_fullname_for_path(root, p, package_mode, package_name)
        full_map_candidates[name] = p
    pool_args = [(p, root, package_mode, package_name, full_map_candidates) for p in files]
    if args.jobs and args.jobs > 0:
        workers = min(args.jobs, max(1, len(files)))
    else:
        workers = min(cpu_count(), max(1, len(files)))
    if workers == 1:
        results = list(map(analyze_file, pool_args))
    else:
        with Pool(processes=workers) as pool:
            results = pool.map(analyze_file, pool_args)
    modules: dict[str, ModuleInfo] = {}
    for mi in results:
        if not mi.fullname:
            mi.fullname = module_fullname_for_path(root, mi.path, package_mode, package_name)
        modules[mi.fullname] = mi
    ordered, cycles = topological_sort(modules)
    if cycles:
        print("Warning: cycles detected among modules; attempting best-effort merge.", file=sys.stderr)
    out_name = args.out_name or f"{package_name or root.name}_single.py"
    out_path = out_dir / out_name
    merged = build_merged_source(modules, ordered, package_name or root.name)
    out_path.write_text(merged, encoding="utf8")
    print(f"Wrote merged file to: {out_path}")
    print(f"Modules merged ({len(modules)}): {', '.join(ordered)}")
    if cycles:
        print("Cycles (approx):", cycles)


if __name__ == "__main__":
    raise SystemExit(main())
