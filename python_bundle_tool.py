#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI tool that merges a small Python package or script directory into one self-contained file, and reverses text-concatenation merges back into the original file tree.

## Goal

A command-line utility for Android/Termux with two subcommands. `merge` turns a directory of `.py` files into a single file using one of two strategies: `bundle` (default; a runnable single file that embeds every module's source and executes them in dependency order) or `concat` (plain concatenation with per-file headers). `split` undoes a concat merge, recreating the original relative paths under an output directory. Typical use: `merge mypkg/ -o mypkg_single.py`, `merge scripts/ -m concat -o all.py`, `split all.py -o restored/`.

## Interface

Constants: `DEFAULT_MAX_FILES = 10`; `FILE_HEADER`, a compiled MULTILINE regex matching any line of the exact form `# File: <relpath>`; `_RGLIB_SKIP_DIRS`, a frozenset-like set of heavy directory names (.git, __pycache__, venvs, node_modules, caches, build/dist, IDE dirs).

Dataclass `ModuleInfo` (slots): fields `path: Path`, `fullname: str`, `source: str`, `deps: set[str]` defaulting to empty.

Module-level functions (all under `from __future__ import annotations`):
- `rglob(root, pattern="*", skip_dirs=None) -> list[Path]`: recursive fnmatch matcher built on os.scandir; never follows symlinks (files or dirs), prunes `skip_dirs` (default `_RGLIB_SKIP_DIRS`), swallows OSError on unreadable dirs, returns unsorted; patterns containing a slash delegate to `Path.rglob`.
- `find_py_files(root: Path, exclude: Path | None = None) -> list[Path]`: sorted `*.py` files under root, dropping anything under `__pycache__` and any file equal to or inside `exclude`.
- `fullname_for(root: Path, path: Path, package_mode: bool, package_name: str | None) -> str`: dotted module name of path relative to root; `__init__.py` maps to its package; in package_mode every name is prefixed with `package_name or root.name`; outside package_mode names are root-relative only.
- `resolve_relative(current: str, module: str | None, level: int) -> str | None`: absolute dotted target of a relative import from module `current`; level 0 returns `module`; returns None when the level climbs above the top-level package or the result is empty.
- `analyze(path, root, package_mode, package_name, known) -> ModuleInfo`: reads UTF-8 source, computes fullname, records dependencies: absolute imports of `package_name`-prefixed modules (package_mode) or any import whose top-level name is in `known` (flat mode), plus ImportFrom targets resolved via `resolve_relative`; unparseable files yield an info with no deps. The returned `deps` set is normalized so it only contains names present in `known`.
- `topological_order(modules: dict[str, ModuleInfo]) -> tuple[list[str], bool]`: Kahn's algorithm, zero-indegree nodes released in alphabetical order, edges are deps restricted to `modules`; second element is True (and leftover modules are appended alphabetically) when an import cycle exists.
- `bundle_source(modules, ordered, top_name) -> str`: emits the bundle file text (see Behavior).
- `rewrite_relative_imports(source: str, root: Path, path: Path, package_name: str) -> str`: rewrites each relative ImportFrom into an absolute `from <pkg>.<module> import <names>` line, computing spans from AST end positions so multi-line imports are replaced correctly; keeps as-aliases; returns source unchanged on SyntaxError or unresolvable levels.
- `concat_source(files: list[Path], root: Path, package_name: str) -> str`: joins per-file chunks `# File: <relpath>` newline `<source rstripped>` newline with blank-line separation, imports rewritten per file.
- `unique_path(path: Path) -> Path`: returns path, or the first free `<stem>_<n><suffix>` (n from 1).
- `parse_merged(text: str) -> dict[str, str]`: splits text on FILE_HEADER into mapping relpath to content; each content is stripped of leading newline(s) and trailing whitespace then guaranteed to end with exactly one newline.
- `cmd_merge(args) -> int`, `cmd_split(args) -> int`, `build_parser() -> argparse.ArgumentParser`, `main(argv: Sequence[str] | None = None) -> int` (dispatches via `args.handler`; module guard raises SystemExit with its result).

## Behavior and Invariants

- CLI: prog uses the default (script name). Subcommands are required. `merge`: positional `input` (optional Path, default cwd), `-o/--output` Path default None, `-m/--mode` choices bundle/concat default bundle, `-p/--package-name` default None, `-M/--max-files` int default 10, `-f/--force` store_true. `split`: positional `input` (Path, required), `-o/--out-dir` Path default cwd, `-F/--force` store_true (overwrite).
- Exit codes: 0 success; 2 for merge preconditions (input not a directory, no .py files found, file count exceeds max-files without --force) — each prints an explanatory line to stderr; 1 when split finds no `# File:` sections (message: only concat merges can be split).
- merge resolves the input; package_mode is true iff `root/__init__.py` exists; effective package name is the explicit one, else root.name in package_mode, else None. Default output is `<root.name>_single.py` resolved against cwd; the output file is excluded from the scan. Split resolves nothing: out paths are `out_dir / relpath`.
- Bundle output shape: a module docstring, a `# Modules:` comment listing the order, `import sys, types`, a `_orig_sources` dict mapping each module name to its repr'd source, a public `get_original_source(module_name)` helper returning the source or None, a loop creating real `types.ModuleType` entries in `sys.modules` with `__file__` of the form `<bundled:name>` and correct `__package__`, then execution of each module body (compile with the same `<bundled:name>` filename) in topological order. Finally, if the top-level package module exists, its non-underscore attributes are copied into the bundle's globals inside a try/except that swallows all exceptions; the file ends with an `# End of bundled package` comment.
- concat output is deterministic given sorted file order; each chunk's source has relative imports rewritten; trailing source whitespace is stripped.
- split: for each parsed file, create parent dirs; if the destination exists and --force is not given, use `unique_path` instead of failing; print `Created: <path>` per file. Writes use `dh.atomic_write(path, text, encoding="utf-8")` everywhere (atomic temp-then-replace, never a partial file).
- Cycles in bundle mode do not abort: warn on stderr and continue with best-effort ordering.

## Constraints

Shebang `#!/data/data/com.termux/files/usr/bin/env python` and `from __future__ import annotations`. Stdlib only (argparse, ast, collections.deque, dataclasses, fnmatch.fnmatchcase, os, pathlib, re, sys, typing) plus the device helper `dh.atomic_write` as above. Keep the scandir-based rglob (no pathlib rglob on the hot path except slashed patterns), the dep-normalization clamp to known modules, and reverse-order span editing for import rewrites.
"""

from __future__ import annotations
import argparse
import ast
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING

from dh import atomic_write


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


FILE_HEADER: re.Pattern[str] = re.compile(r"^# File: (.+?)$", re.MULTILINE)
DEFAULT_MAX_FILES: int = 10


@dataclass(slots=True)
class ModuleInfo:
    """One source module and its local dependencies."""

    path: Path
    fullname: str
    source: str
    deps: set[str] = field(default_factory=set)


def find_py_files(root: Path, exclude: Path | None = None) -> list[Path]:
    """All ``*.py`` files under *root* (pycache/exclude skipped)."""

    files: list[Path] = []
    for path in sorted(rglob(root, "*.py")):
        if "__pycache__" in path.parts:
            continue
        if exclude is not None and (path == exclude or exclude in path.parents):
            continue
        files.append(path)
    return files


def fullname_for(root: Path, path: Path, package_mode: bool, package_name: str | None) -> str:
    """Dotted module name for *path* relative to *root*."""
    parts: list[str] = list(path.relative_to(root).with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
        if package_mode:
            return package_name or root.name
        return ".".join(parts) if parts else root.name
    if package_mode:
        return ".".join([package_name or root.name, *parts])
    return ".".join(parts)


def resolve_relative(current: str, module: str | None, level: int) -> str | None:
    """Absolute dotted name for a relative import."""
    if level == 0:
        return module
    parent: list[str] = current.split(".")[:-1]
    if level - 1 > len(parent):
        return None
    target: list[str] = parent[: len(parent) - (level - 1)]
    if module:
        target += module.split(".")
    return ".".join(target) if target else None


def analyze(path: Path, root: Path, package_mode: bool, package_name: str | None, known: set[str]) -> ModuleInfo:
    """Parse one module and collect its local import dependencies."""

    source: str = path.read_text(encoding="utf-8")
    fullname: str = fullname_for(root, path, package_mode, package_name)
    info = ModuleInfo(path=path, fullname=fullname, source=source)
    try:
        tree: ast.Module = ast.parse(source, filename=str(path))
    except SyntaxError:
        return info
    prefix: str = package_name or root.name
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if package_mode:
                    if alias.name == prefix or alias.name.startswith(prefix + "."):
                        info.deps.add(alias.name)
                elif alias.name.split(".")[0] in known:
                    info.deps.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            resolved: str | None = resolve_relative(fullname, node.module, node.level or 0)
            if resolved:
                info.deps.add(resolved)
            elif package_mode and node.module and (node.module == prefix or node.module.startswith(prefix + ".")):
                info.deps.add(node.module)
    normalized: set[str] = set()
    for dep in info.deps:
        for candidate in known | info.deps:
            if (candidate == dep or candidate.startswith(dep + ".") or dep.startswith(candidate + ".")) and (
                candidate in known or "." not in candidate
            ):
                normalized.add(candidate if candidate in known else dep)
    info.deps = {d for d in normalized if d in known} or (info.deps & known)
    return info


def topological_order(modules: dict[str, ModuleInfo]) -> tuple[list[str], bool]:
    """Dependency-first order (cycles appended alphabetically)."""

    edges: dict[str, set[str]] = {name: {d for d in info.deps if d in modules} for name, info in modules.items()}
    indegree: dict[str, int] = {name: len(deps) for name, deps in edges.items()}
    queue: deque[str] = deque(sorted(n for n, deg in indegree.items() if deg == 0))
    ordered: list[str] = []
    while queue:
        name: str = queue.popleft()
        ordered.append(name)
        for other, deps in edges.items():
            if name in deps:
                deps.discard(name)
                indegree[other] -= 1
                if indegree[other] == 0:
                    queue.append(other)
    has_cycle: bool = len(ordered) != len(modules)
    if has_cycle:
        ordered += sorted(set(modules) - set(ordered))
    return ordered, has_cycle


def bundle_source(modules: dict[str, ModuleInfo], ordered: list[str], top_name: str) -> str:
    """Generate the self-contained single file (prefactor strategy)."""
    lines: list[str] = [
        '"""Auto-generated single-file package (python_bundle_tool)."""',
        f"# Modules: {', '.join(ordered)}",
        "import sys, types",
        "",
        "_orig_sources = {",
    ]
    for name in ordered:
        lines.append(f"    {name!r}: {modules[name].source!r},")
    lines += [
        "}",
        "",
        "def get_original_source(module_name):",
        '    """Original source string for a bundled module, or None."""',
        "    return _orig_sources.get(module_name)",
        "",
        "for _name in _orig_sources:",
        "    _mod = types.ModuleType(_name)",
        '    _mod.__file__ = f"<bundled:{_name}>"',
        "    _mod.__package__ = _name.rpartition('.')[0]",
        "    sys.modules[_name] = _mod",
        "",
        f"_order = {ordered!r}",
        "for _name in _order:",
        "    _mod = sys.modules[_name]",
        '    exec(compile(_orig_sources[_name], f"<bundled:{_name}>", "exec"), _mod.__dict__)',
        "",
    ]
    if top_name in modules:
        lines += [
            "try:",
            f"    import {top_name} as _top",
            "    for _k, _v in vars(_top).items():",
            "        if not _k.startswith('_'):",
            "            globals()[_k] = _v",
            "except Exception:",
            "    pass",
            "",
        ]
    lines.append("# End of bundled package")
    return "\n".join(lines) + "\n"


def rewrite_relative_imports(source: str, root: Path, path: Path, package_name: str) -> str:
    """``from .x import y`` -> ``from <pkg>.x import y`` (concat mode)."""

    fullname: str = fullname_for(root, path, True, package_name)
    try:
        tree: ast.Module = ast.parse(source)
    except SyntaxError:
        return source
    edits: list[tuple[int, int, str]] = []
    src_lines: list[str] = source.splitlines(keepends=True)
    offsets: list[int] = [0]
    for line in src_lines:
        offsets.append(offsets[-1] + len(line))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.level or 0) > 0 and node.end_lineno:
            absolute: str | None = resolve_relative(fullname, node.module, node.level)
            if absolute is None:
                continue
            names: str = ", ".join(f"{a.name} as {a.asname}" if a.asname else a.name for a in node.names)
            replacement: str = f"from {absolute} import {names}\n"
            start: int = offsets[node.lineno - 1]
            end: int = offsets[node.end_lineno]
            edits.append((start, end, replacement))
    result: str = source
    for start, end, replacement in sorted(edits, reverse=True):
        result = result[:start] + replacement + result[end:]
    return result


def concat_source(files: list[Path], root: Path, package_name: str) -> str:
    """Naive concatenation with ``# File:`` headers (mergepy strategy)."""

    chunks: list[str] = []
    for path in files:
        source: str = rewrite_relative_imports(path.read_text(encoding="utf-8"), root, path, package_name)
        rel: Path = path.relative_to(root)
        chunks.append(f"# File: {rel}\n{source.rstrip()}\n")
    return "\n".join(chunks)


def cmd_merge(args: argparse.Namespace) -> int:
    """Merge a package/script directory into one file."""

    root: Path = args.input.resolve()
    if not root.is_dir():
        print("Error: input must be a directory.", file=sys.stderr)
        return 2
    output: Path = (args.output or Path(f"{root.name}_single.py")).resolve()
    files: list[Path] = find_py_files(root, exclude=output)
    if not files:
        print("No Python files found.", file=sys.stderr)
        return 2
    if len(files) > args.max_files and not args.force:
        print(f"Found {len(files)} files > --max-files {args.max_files}; use --force.", file=sys.stderr)
        return 2
    package_mode: bool = (root / "__init__.py").exists()
    package_name: str | None = args.package_name or (root.name if package_mode else None)
    if args.mode == "concat":
        merged: str = concat_source(files, root, package_name or root.name)
        atomic_write(output, merged, encoding="utf-8")
        print(f"Merged {len(files)} files into {output} (concat)")
        return 0
    known: set[str] = {fullname_for(root, p, package_mode, package_name) for p in files}
    modules: dict[str, ModuleInfo] = {}
    for path in files:
        info: ModuleInfo = analyze(path, root, package_mode, package_name, known)
        modules[info.fullname] = info
    ordered, has_cycle = topological_order(modules)
    if has_cycle:
        print("Warning: import cycles detected; best-effort ordering used.", file=sys.stderr)
    atomic_write(output, bundle_source(modules, ordered, package_name or root.name), encoding="utf-8")
    print(f"Wrote bundled file: {output}")
    print(f"Modules ({len(modules)}): {', '.join(ordered)}")
    return 0


def unique_path(path: Path) -> Path:
    """Return *path* or ``name_N.suffix`` when it exists."""

    candidate: Path = path
    counter: int = 1
    while candidate.exists():
        candidate = path.parent / f"{path.stem}_{counter}{path.suffix}"
        counter += 1
    return candidate


def parse_merged(text: str) -> dict[str, str]:
    """Split ``# File:``-delimited content into {relpath: source}."""
    parts: list[str] = FILE_HEADER.split(text)
    files: dict[str, str] = {}
    for index in range(1, len(parts) - 1, 2):
        files[parts[index].strip()] = parts[index + 1].lstrip("\n").rstrip() + "\n"
    return files


def cmd_split(args: argparse.Namespace) -> int:
    """Undo a concat merge: recreate the original file tree."""

    files: dict[str, str] = parse_merged(args.input.read_text(encoding="utf-8"))
    if not files:
        print("No '# File:' sections found (only concat merges can be split).", file=sys.stderr)
        return 1
    for rel, content in files.items():
        dest: Path = args.out_dir / rel
        if dest.exists() and not args.force:
            dest = unique_path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(dest, content, encoding="utf-8")
        print(f"Created: {dest}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="Merge/split small Python packages.")
    sub = parser.add_subparsers(dest="command", required=True)
    me = sub.add_parser("merge", help="Merge a directory of .py files into one")
    me.add_argument("input", nargs="?", type=Path, default=Path.cwd())
    me.add_argument("-o", "--output", type=Path, default=None, help="Default: <dirname>_single.py")
    me.add_argument(
        "-m",
        "--mode",
        choices=("bundle", "concat"),
        default="bundle",
        help="bundle: runnable embedded modules; concat: # File: text merge",
    )
    me.add_argument("-p", "--package-name", default=None)
    me.add_argument("-M", "--max-files", type=int, default=DEFAULT_MAX_FILES)
    me.add_argument("-f", "--force", action="store_true", help="Allow > --max-files")
    me.set_defaults(handler=cmd_merge)
    sp = sub.add_parser("split", help="Split a concat merge back into files")
    sp.add_argument("input", type=Path)
    sp.add_argument("-o", "--out-dir", type=Path, default=Path.cwd())
    sp.add_argument("-F", "--force", action="store_true", help="Overwrite existing files")
    sp.set_defaults(handler=cmd_split)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
