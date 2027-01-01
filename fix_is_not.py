#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a recursive Python-source scanner that finds the two-token sequence "is not" and can rewrite it to the "!=" operator in place.

## Goal
Scan every *.py file below the current directory (excluding the script itself) for a NAME token "is" immediately followed by a NAME token "not", report each occurrence with its line number, and optionally auto-fix by replacing the pair with a single "!=" operator token using a tokenize round trip. Exits 0.

## Interface
_RGLIB_SKIP_DIRS: set of heavy directory names: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive walk matching names with fnmatchcase; skips symlinks and skip_dirs (defaulting to the constant above); a pattern containing a slash delegates to Path.rglob; directories as well as files can match; an OSError while scanning a directory silently drops that subtree.
- process_file(path: Path, auto_fix: bool = False) -> dict with keys path, found_count, lines (1-based line number of each hit), fixed (bool), error (str or None). Tokenize in binary mode; each "is"+"not" pair increments found_count and records its line; with auto_fix the pair is replaced by one OP token "!=", and if any replacement happened the modified token stream is untokenized and written back as bytes. Read, tokenize, or write failures land in error, never raised.
- main() -> None. Entry: raise SystemExit(main()).

## CLI contract
argparse: -a/--auto-fix (store_true): automatically replace "is not" with "!=" across files. Output: when no files match, a magnifying-glass emoji line "No Python files found to scan." and return. Otherwise "Found N Python files.", a lightning-emoji line announcing processing across cpu_count parallel workers (os.cpu_count() or 1), and with -a a wrench-emoji line that auto-fix mode is active, then a 40-dash rule. Per file, via concurrent.futures.ProcessPoolExecutor with max_workers equal to the CPU count and as_completed: errors print a cross-mark "[ERROR] {path}: {error}"; hits print a "[FIXED]" (wrench) or "[FOUND]" (warning sign) status with the path and "Found N time(s) on line(s):" plus comma-joined line numbers. Footer: another 40-dash rule, "Summary:", "   Files containing 'is not': N", "   Total instances found: N".

## Behavior & Invariants
- The script's own path is excluded by resolved-path comparison.
- found_count counts every hit whether or not it was fixed.
- Auto-fix changes only the token stream, so untokenize reconstructs all other formatting.

## Constraints
; from __future__ import annotations; stdlib only: argparse, fnmatch (fnmatchcase), os, pathlib, tokenize, concurrent.futures (imported inside main).
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import tokenize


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


def process_file(path: Path, auto_fix: bool = False) -> dict:
    result = {"path": path, "found_count": 0, "fixed": False, "lines": [], "error": None}
    try:
        with path.open("rb") as f:
            tokens = list(tokenize.tokenize(f.readline))
    except Exception as e:
        result["error"] = f"Failed to read/tokenize: {e}"
        return result
    modified_tokens = []
    i = 0
    n = len(tokens)
    is_modified = False
    while i < n:
        tok = tokens[i]
        if (
            i + 1 < n
            and tok.type == tokenize.NAME
            and tok.string == "is"
            and tokens[i + 1].type == tokenize.NAME
            and tokens[i + 1].string == "not"
        ):
            result["found_count"] += 1
            result["lines"].append(tok.start[0])
            if auto_fix:
                new_tok = tok._replace(type=tokenize.OP, string="!=")
                modified_tokens.append(new_tok)
                i += 2
                is_modified = True
                continue
        modified_tokens.append(tok)
        i += 1
    if is_modified and auto_fix:
        try:
            fixed_bytes = tokenize.untokenize(modified_tokens)
            path.write_bytes(fixed_bytes)
            result["fixed"] = True
        except Exception as e:
            result["error"] = f"Failed to write auto-fix: {e}"
    return result


def main():
    import concurrent.futures

    parser = argparse.ArgumentParser(
        description="Recursively find and optionally replace 'is not' with '!=' in Python files."
    )
    parser.add_argument(
        "-a", "--auto-fix", action="store_true", help="Automatically replace 'is not' with '!=' across files."
    )
    args = parser.parse_args()
    current_dir = Path(".")
    py_files = list(rglob(current_dir, "*.py"))
    script_path = Path(__file__).resolve()
    py_files = [f for f in py_files if f.resolve() != script_path]
    if not py_files:
        print("🔍 No Python files found to scan.")
        return
    cpu_cores = os.cpu_count() or 1
    print(f"🔍 Found {len(py_files)} Python files.")
    print(f"⚡ Processing concurrently across {cpu_cores} parallel workers...")
    if args.auto_fix:
        print("🛠️  Auto-fix mode active (-a). 'is not' operators will be converted to '!='.")
    print("-" * 40)
    total_files_with_issues = 0
    total_replacements = 0
    with concurrent.futures.ProcessPoolExecutor(max_workers=cpu_cores) as executor:
        futures = {executor.submit(process_file, f, args.auto_fix): f for f in py_files}
        for future in concurrent.futures.as_completed(futures):
            res = future.result()
            if res["error"]:
                print(f"❌ [ERROR] {res['path']}: {res['error']}")
                continue
            if res["found_count"] > 0:
                total_files_with_issues += 1
                total_replacements += res["found_count"]
                status = "[🔧 FIXED]" if res["fixed"] else "[⚠️  FOUND]"
                lines_str = ", ".join(map(str, res["lines"]))
                print(f"{status} {res['path']} -> Found {res['found_count']} time(s) on line(s): {lines_str}")
    print("-" * 40)
    print("📊 Summary:")
    print(f"   Files containing 'is not': {total_files_with_issues}")
    print(f"   Total instances found:     {total_replacements}")


if __name__ == "__main__":
    raise SystemExit(main())
