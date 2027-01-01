#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI that finds deprecated pkg_resources usage in Python files, reports it with line numbers and the importlib/packaging imports needed to migrate, and optionally (-a) rewrites the common calls to their modern equivalents in place via a process pool.

## Goal
Migrate code off pkg_resources: report mode lists every pkg_resources import and call per file with line numbers and suggests which modules to import (importlib.metadata, importlib.resources, packaging.version, packaging.requirements); autofix mode removes the pkg_resources import lines, rewrites the well-known call patterns, inserts the needed new import statements after the shebang/docstring, and writes the file back atomically. Files are scanned in parallel.

## Interface
Module-level constants (part of the contract):
- REPLACEMENTS: ordered list of tuples (compiled regex, replacement template, needs_importlib_metadata, needs_importlib_resources) covering: get_distribution(x).version -> importlib.metadata.version(x); get_distribution(x) -> importlib.metadata.distribution(x); resource_string(pkg, res) -> importlib.resources.files(pkg).joinpath(res).read_bytes(); resource_text(pkg, res) -> importlib.resources.files(pkg).joinpath(res).read_text(encoding with utf-8); resource_filename(pkg, res) -> str(importlib.resources.files(pkg).joinpath(res)); resource_stream(pkg, res) -> importlib.resources.files(pkg).joinpath(res).open in binary mode; require(x) -> packaging.requirements.Requirement(x); parse_version( -> packaging.version.Version(; iter_entry_points( -> importlib.metadata.entry_points(; DistributionNotFound -> importlib.metadata.PackageNotFoundError. Each regex tolerates whitespace inside the call parentheses and uses backreferences to keep the original arguments.
- IMPORT_RE: multiline regex matching whole import lines of the forms "import pkg_resources" and "from pkg_resources import ...", capturing the indentation, the statement, the imported names, and any trailing comment, so autofix can delete the line without touching surrounding code.
- GENERIC_USAGE_RE: matches any "pkg_resources.{identifier}" attribute access, used to catch calls outside the known list.

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walker; skips symlinks and a heavy-dir set (.git, caches, venvs, node_modules, site-packages, dist, build, target, IDE dirs, .gradle); slash patterns delegate to Path.rglob; unreadable dirs skipped.
- collect_python_files(paths: list[str]) -> list[Path]: for each path string, a regular file with .py suffix is taken as-is; a directory contributes every rglob "*.py" hit whose path parts avoid the dh SKIP_DIRS set; the result is a sorted, deduplicated list.
- scan_file(path: Path) -> dict[str, Any]: unreadable (OSError or UnicodeDecodeError) returns {"file": path, "error": str, "found": False}. Otherwise: record whether the file has a pkg_resources import; walk the file line by line (1-based) collecting usages: import lines (kind "import"), matches of any REPLACEMENTS pattern (kind "usage"), and GENERIC_USAGE matches not already recorded at the same line (kind "generic"). When an import or any usage exists, derive imports_needed by scanning the lines for the migrated keywords: resource_filename/resource_string/resource_text/resource_stream imply importlib.resources; get_distribution/iter_entry_points/DistributionNotFound imply importlib.metadata; parse_version implies packaging.version; require implies packaging.requirements. Returns {"file": path, "found": bool, "usages": [{"pattern", "line", "kind"}...], "imports_needed": sorted list}.
- autofix_file(path: Path) -> dict[str, Any]: unreadable returns {"file": path, "error": str, "fixed": False}. Delete all pkg_resources import lines via IMPORT_RE. Apply every REPLACEMENTS pattern found in the remaining content, tracking required imports from the tuple flags and from markers inside the replacement text (importlib.metadata, importlib.resources, packaging.version, packaging.requirements). If any imports are needed, build lines "import {module}" (sorted, one per line) and insert them immediately after the shebang line and/or the module docstring (a docstring delimited by three consecutive double-quote characters), or prepend them when neither exists. When content changed, write with dh.atomic_write and return {"file": path, "fixed": True, "imports_added": sorted imports}; write failure returns {"file": path, "error": "Write failed: {e}", "fixed": False}; unchanged content returns {"file": path, "fixed": False, "reason": "No changes needed"}.
- main(argv: list[str] | None = None) -> int.
CLI: argparse, prog default, description "Detect and autofix deprecated pkg_resources usage." Positional paths nargs="*" ("Python files or directories to process", defaulting to the current directory when empty); -a/--autofix store_true. Entry raises SystemExit(main()).

External contracts (dh device-side helper lib): MAX_WORKERS (int, process pool size), SKIP_DIRS (set of directory names used to filter walk results), atomic_write(path, text, encoding=...) (temp file plus rename).

## Behavior and Invariants
- Startup: with no .py files found print "No .py files found." and return 0; otherwise print "Found {n} file(s) | Mode: AUTOFIX or REPORT" plus a blank line.
- Both modes use a multiprocessing Pool of MAX_WORKERS workers with pool.map over the worker functions (top-level and picklable).
- Report mode: for each result, an error prints an error-cross glyph line "{file}: {error}"; a file with findings prints a warning glyph line "{file}", then one "    Line {n}: {pattern}" per usage in discovery order, then "    Imports: {comma-separated sorted imports}" and a blank line; clean files print nothing. Summary: "Found pkg_resources in {k}/{n} file(s)"; when k > 0 additionally print "Run with -a to autofix."
- Autofix mode: an error prints the cross-glyph line; a fixed file prints a check glyph line "{file} | Added: {comma-separated imports}" and is counted; files with reason "No changes needed" stay silent (any other reason prints as "- {file}: {reason}"). Summary: "Fixed {k}/{n} file(s)".
- Rewrites are pure text substitutions; the arguments inside the original call are preserved verbatim into the replacement (backreferences), and replacement order means the more specific get_distribution().version pattern is applied before the generic get_distribution() pattern.
- Autogenerated import insertion must not corrupt files: it anchors after an optional shebang line and an optional module docstring and leaves the rest untouched; unchanged files are never rewritten.
- Error handling: Ctrl+C prints a blank line and "Interrupted by user." and returns 1; any other exception prints "Error: {e}" and returns 1; normal completion returns 0. One bad file never aborts the pool run.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python. Include from __future__ import annotations.
- Stdlib: argparse, fnmatch, os, pathlib, re, typing; multiprocessing.Pool imported lazily in main. Third-party: dh only (MAX_WORKERS, SKIP_DIRS, atomic_write) imported at module top.
- Keep: regex-based detection and rewriting (no AST), the ordered REPLACEMENTS table as the single source of truth for both detection and fixing, the scandir rglob with skip tables, atomic in-place writes, and the parallel pool processing.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
from typing import TYPE_CHECKING, Any

from dh import MAX_WORKERS, SKIP_DIRS, atomic_write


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


REPLACEMENTS: list[tuple[re.Pattern[str], str, bool, bool]] = [
    (
        re.compile(r"pkg_resources\.get_distribution\(\s*([^)]+?)\s*\)\.version"),
        r"importlib.metadata.version(\1)",
        True,
        False,
    ),
    (
        re.compile(r"pkg_resources\.get_distribution\(\s*([^)]+?)\s*\)"),
        r"importlib.metadata.distribution(\1)",
        True,
        False,
    ),
    (
        re.compile(r"pkg_resources\.resource_string\(\s*([^,]+?)\s*,\s*([^)]+?)\s*\)"),
        r"importlib.resources.files(\1).joinpath(\2).read_bytes()",
        False,
        True,
    ),
    (
        re.compile(r"pkg_resources\.resource_text\(\s*([^,]+?)\s*,\s*([^)]+?)\s*\)"),
        r"importlib.resources.files(\1).joinpath(\2).read_text(encoding='utf-8')",
        False,
        True,
    ),
    (
        re.compile(r"pkg_resources\.resource_filename\(\s*([^,]+?)\s*,\s*([^)]+?)\s*\)"),
        r"str(importlib.resources.files(\1).joinpath(\2))",
        False,
        True,
    ),
    (
        re.compile(r"pkg_resources\.resource_stream\(\s*([^,]+?)\s*,\s*([^)]+?)\s*\)"),
        r"importlib.resources.files(\1).joinpath(\2).open('rb')",
        False,
        True,
    ),
    (re.compile(r"pkg_resources\.require\(\s*([^)]+?)\s*\)"), r"packaging.requirements.Requirement(\1)", False, False),
    (re.compile(r"pkg_resources\.parse_version\("), r"packaging.version.Version(", False, False),
    (re.compile(r"pkg_resources\.iter_entry_points\("), r"importlib.metadata.entry_points(", True, False),
    (re.compile(r"pkg_resources\.DistributionNotFound"), r"importlib.metadata.PackageNotFoundError", True, False),
]
IMPORT_RE = re.compile(
    r"^(?P<indent>\s*)(?P<stmt>(?:import|from)\s+pkg_resources(?:\s+import\s+(?P<names>[^\n#]+))?)\s*(?P<comment>#.*)?$",
    re.MULTILINE,
)
GENERIC_USAGE_RE = re.compile(r"pkg_resources\.([A-Za-z_][A-Za-z0-9_]*)")


def collect_python_files(paths: list[str]) -> list[Path]:

    py_files: list[Path] = []
    for path_str in paths:
        path = Path(path_str)
        if path.is_file() and path.suffix == ".py":
            py_files.append(path)
        elif path.is_dir():
            for p in rglob(path, "*.py"):
                if not any(part in SKIP_DIRS for part in p.parts):
                    py_files.append(p)
    return sorted(set(py_files))


def scan_file(path: Path) -> dict[str, Any]:
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        return {"file": path, "error": str(e), "found": False}
    has_import = bool(IMPORT_RE.search(content))
    usages: list[dict[str, Any]] = []
    lines = content.splitlines()
    for i, line in enumerate(lines, start=1):
        if IMPORT_RE.search(line):
            usages.append({"pattern": line.strip(), "line": i, "kind": "import"})
        for pat, _, _, _ in REPLACEMENTS:
            for m in pat.finditer(line):
                usages.append({"pattern": m.group(0), "line": i, "kind": "usage"})
        for m in GENERIC_USAGE_RE.finditer(line):
            matched_str = m.group(0)
            if not any(u["pattern"] == matched_str and u["line"] == i for u in usages):
                usages.append({"pattern": matched_str, "line": i, "kind": "generic"})
    imports_needed: set[str] = set()
    if has_import or usages:
        for line in lines:
            if any(k in line for k in ["resource_filename", "resource_string", "resource_text", "resource_stream"]):
                imports_needed.add("importlib.resources")
            if any(k in line for k in ["get_distribution", "iter_entry_points", "DistributionNotFound"]):
                imports_needed.add("importlib.metadata")
            if "parse_version" in line:
                imports_needed.add("packaging.version")
            if "require" in line:
                imports_needed.add("packaging.requirements")
    return {
        "file": path,
        "found": bool(usages) or has_import,
        "usages": usages,
        "imports_needed": sorted(imports_needed),
    }


def autofix_file(path: Path) -> dict[str, Any]:

    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        return {"file": path, "error": str(e), "fixed": False}
    original_content = content
    content = IMPORT_RE.sub("", content)
    imports_needed: set[str] = set()
    for pat, repl, needs_meta, needs_res in REPLACEMENTS:
        if pat.search(content):
            content = pat.sub(repl, content)
            if needs_meta or "importlib.metadata" in repl:
                imports_needed.add("importlib.metadata")
            if needs_res or "importlib.resources" in repl:
                imports_needed.add("importlib.resources")
            if "packaging.version" in repl:
                imports_needed.add("packaging.version")
            if "packaging.requirements" in repl:
                imports_needed.add("packaging.requirements")
    if imports_needed:
        import_lines = "\n".join(f"import {imp}" for imp in sorted(imports_needed))
        match = re.search(r"^(#!.*\n)?(\"\"\".*?\"\"\")?", content, re.MULTILINE | re.DOTALL)
        if match:
            insert_pos = match.end()
            content = content[:insert_pos] + import_lines + "\n" + content[insert_pos:]
        else:
            content = import_lines + "\n" + content
    if content != original_content:
        try:
            atomic_write(path, content, encoding="utf-8")
            return {"file": path, "fixed": True, "imports_added": sorted(imports_needed)}
        except OSError as e:
            return {"file": path, "error": f"Write failed: {e}", "fixed": False}
    return {"file": path, "fixed": False, "reason": "No changes needed"}


def main(argv: list[str] | None = None) -> int:

    from multiprocessing import Pool

    parser = argparse.ArgumentParser(description="Detect and autofix deprecated pkg_resources usage.")
    parser.add_argument("paths", nargs="*", help="Python files or directories to process")
    parser.add_argument("-a", "--autofix", action="store_true", help="Autofix pkg_resources usage")
    args = parser.parse_args(argv)
    paths = args.paths or ["."]
    py_files = collect_python_files(paths)
    if not py_files:
        print("No .py files found.")
        return 0
    print(f"Found {len(py_files)} file(s) | Mode: {'AUTOFIX' if args.autofix else 'REPORT'}\n")
    try:
        if args.autofix:
            with Pool(processes=MAX_WORKERS) as pool:
                results = pool.map(autofix_file, py_files)
            fixed_count = 0
            for result in results:
                if result.get("error"):
                    print(f"❌ {result['file']}: {result['error']}")
                elif result.get("fixed"):
                    fixed_count += 1
                    imports = ", ".join(result.get("imports_added", []))
                    print(f"✓ {result['file']} | Added: {imports}")
                else:
                    reason = result.get("reason", "No pkg_resources found")
                    if reason != "No pkg_resources found":
                        print(f"- {result['file']}: {reason}")
            print(f"\nFixed {fixed_count}/{len(py_files)} file(s)")
        else:
            with Pool(processes=MAX_WORKERS) as pool:
                results = pool.map(scan_file, py_files)
            found_count = 0
            for result in results:
                if result.get("error"):
                    print(f"❌ {result['file']}: {result['error']}")
                elif result.get("found"):
                    found_count += 1
                    usages = result.get("usages", [])
                    imports = ", ".join(result.get("imports_needed", []))
                    print(f"⚠ {result['file']}")
                    for usage in usages:
                        print(f"    Line {usage['line']}: {usage['pattern']}")
                    print(f"    Imports: {imports}\n")
            print(f"\nFound pkg_resources in {found_count}/{len(py_files)} file(s)")
            if found_count > 0:
                print("Run with -a to autofix.")
    except KeyboardInterrupt:
        print("\nInterrupted by user.")
        return 1
    except Exception as e:
        print(f"Error: {e}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
