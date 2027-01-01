#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a multiprocessing scanner that detects deprecated pkg_resources usage in Python files and can autofix it by rewriting calls to importlib/packaging equivalents and inserting the required import lines.

## Goal
Sweep .py files (given paths, or the current directory recursively) and either report (default) or autofix (with -a) uses of pkg_resources. Report mode lists, per affected file, the matched call patterns with line numbers and the imports needed to migrate. Autofix mode rewrites each deprecated call to its modern replacement, strips the pkg_resources import lines, inserts the new import statements near the top of the file, and summarizes the fix count. Termux CLI using a process pool for speed.

## Interface
Constants:
- _RGLIB_SKIP_DIRS: skip table for the walker (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).
- REPLACEMENTS: ordered mapping of call regex to replacement text, each pattern matching the literal pkg_resources, a dot, the method name, and an opening parenthesis (the dot and parenthesis are regex-escaped in the implementation): resource_filename and resource_string both become importlib.resources.files; require becomes packaging.requirements.Requirement; get_distribution becomes importlib.metadata.version; iter_entry_points becomes importlib.metadata.entry_points; parse_version becomes packaging.version.Version. Iteration order is the order just listed.

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir recursive fnmatch walk; never follows symlinks; skips skip-dir names; unreadable dirs silently ignored; slashed patterns delegate to pathlib rglob.
- detect_pkg_resources(path: Path) -> dict: read the file as UTF-8; on OSError or UnicodeDecodeError return {"file": path, "error": str(e), "found": False}. When no line matches an import of pkg_resources (a line starting with "import pkg_resources" or "from pkg_resources"), return {"file": path, "found": False}. Otherwise return {"file": path, "found": bool(usages), "usages": [{"pattern": <regex source>, "line": <1-based line number>}, ...] and "imports_needed": sorted list} where line numbers are counted on the original content (newlines before the match start plus one) and imports_needed maps usages to modules: resource_filename/resource_string to importlib.resources; require to packaging.requirements; get_distribution and iter_entry_points to importlib.metadata; parse_version to packaging.version.
- autofix_pkg_resources(path: Path) -> dict: read as UTF-8; on failure return {"file": path, "error": str(e), "fixed": False}. Steps: remove whole import lines beginning with "import pkg_resources" or "from pkg_resources"; apply every REPLACEMENTS substitution whose pattern is present, collecting the needed import modules from the replacement text (importlib.resources, packaging.requirements, importlib.metadata, packaging.version); if any are needed, insert lines "import <module>" (sorted, newline-separated, plus a trailing newline) immediately after an optional shebang line and an optional module docstring, or prepend them when that anchor does not match. If content changed, write the file back in place with a plain UTF-8 write (not atomic) and return {"file": path, "fixed": True, "imports_added": sorted list}; a write OSError returns {"file": path, "error": "Write failed: <e>", "fixed": False}; unchanged content returns {"file": path, "fixed": False, "reason": "No changes needed"}. Must be module-level (picklable) for the process pool.
- collect_python_files(paths: list[str]) -> list[Path]: a given path that is a file with a .py suffix is included directly; a directory contributes its recursive *.py matches; everything else is ignored; results are deduplicated and sorted.
- main() -> None; __main__ guard: raise SystemExit(main()).

CLI (description "Detect and autofix deprecated pkg_resources usage.", RawDescriptionHelpFormatter with a five-line examples epilog): positional paths (nargs "*", default current directory recursively); -a/--autofix (store_true, replace with importlib/packaging); -j/--jobs (int, default 4, number of parallel processes).

## Behavior & Invariants
- File discovery happens before any pool work; with no files print "No .py files found." and exit 0. Otherwise print "Found <n> file(s) | Mode: AUTOFIX or REPORT" followed by a blank line.
- Work runs in a multiprocessing.Pool with exactly jobs processes and pool.map, so results arrive in file order.
- Report mode per found file: "⚠ <path>" (Unicode warning sign), then "   Line <n>: <pattern>" per usage, then "   Imports: <comma-space-joined modules>" and a blank line. Files that merely import pkg_resources without matching call patterns produce no output. Footer: blank line, "Found pkg_resources in <n>/<total> file(s)", and when n is positive "Run with -a to autofix.".
- Autofix mode per file: error results print "❌ <path>: <error>" (Unicode cross mark); fixed files print "✓ <path> | Added: <imports>" (Unicode check mark) and are counted; unchanged files print "- <path>: <reason>" only when the reason is not "No changes needed" (i.e. files never touched by pkg_resources are silent). Footer: blank line and "Fixed <n>/<total> file(s)".
- KeyboardInterrupt prints two newlines then "Interrupted by user."; any other exception prints "Error: <e>"; both leave the process exit status 0 (main returns None through SystemExit).
- Autofix is line-based rewriting, not an AST transform: it does not verify the result still parses, and imports_needed insertion goes after shebang and docstring only.

## Constraints
- Shebang exactly: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Stdlib only: argparse, fnmatch, os, pathlib, re, and multiprocessing (Pool imported inside main). No third-party dependencies.
- Keep the os.scandir walk with the skip table and no symlink following; keep the process pool with pool.map (ordered results); keep the ordered REPLACEMENTS iteration since the first matching substitution wins for shared prefixes.

## Known Issues
- Autofix writes results with a plain open-for-write instead of the corpus's usual atomic temp-and-rename; a crash mid-write can truncate the target. The specified behavior keeps the plain write (documented above), so implementers must not silently switch to atomic writes and change observable semantics; a temp-then-rename implementation is acceptable only if failure modes (error dict with "Write failed") are preserved.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re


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


REPLACEMENTS = {
    (r"pkg_resources\.resource_filename\(", "importlib.resources.files("),
    (r"pkg_resources\.resource_string\(", "importlib.resources.files("),
    (r"pkg_resources\.require\(", "packaging.requirements.Requirement("),
    (r"pkg_resources\.get_distribution\(", "importlib.metadata.version("),
    (r"pkg_resources\.iter_entry_points\(", "importlib.metadata.entry_points("),
    (r"pkg_resources\.parse_version\(", "packaging.version.Version("),
}


def detect_pkg_resources(path: Path) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
    except (OSError, UnicodeDecodeError) as e:
        return {"file": path, "error": str(e), "found": False}
    has_import = re.search(r"^import\s+pkg_resources|^from\s+pkg_resources", content, re.MULTILINE)
    if not has_import:
        return {"file": path, "found": False}
    usages = []
    for pattern, _ in REPLACEMENTS:
        matches = re.finditer(pattern, content)
        for match in matches:
            line_num = content[: match.start()].count("\n") + 1
            usages.append({"pattern": pattern, "line": line_num})
    result = {"file": path, "found": bool(usages), "usages": usages, "imports_needed": set()}
    if has_import:
        if re.search(r"pkg_resources\.resource_filename", content):
            result["imports_needed"].add("importlib.resources")
        if re.search(r"pkg_resources\.resource_string", content):
            result["imports_needed"].add("importlib.resources")
        if re.search(r"pkg_resources\.require", content):
            result["imports_needed"].add("packaging.requirements")
        if re.search(r"pkg_resources\.get_distribution", content):
            result["imports_needed"].add("importlib.metadata")
        if re.search(r"pkg_resources\.iter_entry_points", content):
            result["imports_needed"].add("importlib.metadata")
        if re.search(r"pkg_resources\.parse_version", content):
            result["imports_needed"].add("packaging.version")
    result["imports_needed"] = sorted(result["imports_needed"])
    return result


def autofix_pkg_resources(path: Path) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
    except (OSError, UnicodeDecodeError) as e:
        return {"file": path, "error": str(e), "fixed": False}
    original_content = content
    content = re.sub(r"^import\s+pkg_resources\n|^from\s+pkg_resources.*\n", "", content, flags=re.MULTILINE)
    imports_needed = set()
    for old_pattern, new_pattern in REPLACEMENTS:
        if re.search(old_pattern, content):
            content = re.sub(old_pattern, new_pattern, content)
            if "importlib.resources" in new_pattern:
                imports_needed.add("importlib.resources")
            elif "packaging.requirements" in new_pattern:
                imports_needed.add("packaging.requirements")
            elif "importlib.metadata" in new_pattern:
                imports_needed.add("importlib.metadata")
            elif "packaging.version" in new_pattern:
                imports_needed.add("packaging.version")
    if imports_needed:
        import_lines = "\n".join(f"import {imp}" for imp in sorted(imports_needed))
        match = re.search(r"^(#!.*\n)?(\"\"\".*?\"\"\"\n)?", content, re.MULTILINE | re.DOTALL)
        if match:
            insert_pos = match.end()
            content = content[:insert_pos] + import_lines + "\n" + content[insert_pos:]
        else:
            content = import_lines + "\n" + content
    if content != original_content:
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            return {"file": path, "fixed": True, "imports_added": sorted(imports_needed)}
        except OSError as e:
            return {"file": path, "error": f"Write failed: {e}", "fixed": False}
    return {"file": path, "fixed": False, "reason": "No changes needed"}


def collect_python_files(paths: list[str]) -> list[Path]:
    py_files = []
    for path_str in paths:
        path = Path(path_str)
        if path.is_file() and path.suffix == ".py":
            py_files.append(path)
        elif path.is_dir():
            py_files.extend(rglob(path, "*.py"))
    return sorted(set(py_files))


def main():
    from multiprocessing import Pool

    parser = argparse.ArgumentParser(
        description="Detect and autofix deprecated pkg_resources usage.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python script.py
  python script.py -a
  python script.py src/ -a
  python script.py file.py
  python script.py file1.py file2.py
        """,
    )
    parser.add_argument("paths", nargs="*", help="Python files or directories to process (default: . recursively)")
    parser.add_argument(
        "-a", "--autofix", action="store_true", help="Autofix pkg_resources usage (replace with importlib/packaging)"
    )
    parser.add_argument("-j", "--jobs", type=int, default=4, help="Number of parallel processes (default: 4)")
    args = parser.parse_args()
    paths = args.paths if args.paths else ["."]
    py_files = collect_python_files(paths)
    if not py_files:
        print("No .py files found.")
        return
    print(f"Found {len(py_files)} file(s) | Mode: {'AUTOFIX' if args.autofix else 'REPORT'}")
    print()
    try:
        if args.autofix:
            with Pool(processes=args.jobs) as pool:
                results = pool.map(autofix_pkg_resources, py_files)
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
            print()
            print(f"Fixed {fixed_count}/{len(py_files)} file(s)")
        else:
            with Pool(processes=args.jobs) as pool:
                results = pool.map(detect_pkg_resources, py_files)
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
                        print(f"   Line {usage['line']}: {usage['pattern']}")
                    print(f"   Imports: {imports}\n")
            print()
            print(f"Found pkg_resources in {found_count}/{len(py_files)} file(s)")
            if found_count > 0:
                print("Run with -a to autofix.")
    except KeyboardInterrupt:
        print("\n\nInterrupted by user.")
    except Exception as e:
        print(f"Error: {e}")


if __name__ == "__main__":
    raise SystemExit(main())
