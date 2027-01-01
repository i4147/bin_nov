#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI tool that detects Python import statements that are not at the head of a file (nested inside functions or classes, or appearing after other module-level code) and can optionally move them to the top, showing diffs and rewriting files, with libcst as the parsing engine.

## Goal
Scan .py files or directory trees for misplaced imports, report each one with its line number and surrounding context, and optionally restructure the file so imports sit at the top (after the module docstring and after the contiguous top-level import block). Useful as a lint/fix pass over a script corpus.

## Interface
Module constant _RGLIB_SKIP_DIRS: set of heavy directory names to prune (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

- rglob(root, pattern="*", skip_dirs=None): recursive scandir walk collecting paths matching an fnmatch pattern, never following symlinks, pruning skip_dirs names (defaults to _RGLIB_SKIP_DIRS), silently skipping unreadable directories; patterns containing a slash delegate to Path.rglob; returns list[Path].
- _color(text, code) -> str: wrap text in the ANSI escape for the given SGR code and reset. YELLOW = "33", BOLD = "1".
- find_misplaced_imports(module) -> list: given a libcst module, return Import and ImportFrom nodes that are misplaced. An import is at head only when it is at module level and every preceding module-level statement is also an import. Misplaced means: a module-level import appearing after non-import code, or any import nested inside a function or class body. Duplicates by line number are reported once.
- move_imports(module, misplaced_nodes) -> tuple[str, int]: return (new_source, moved_count). Only whole simple-statement lines in which every statement is a misplaced import to move are removed; the removed import statements are re-inserted at the head: immediately after the module docstring when present (a leading expression statement that is a simple or concatenated string) and after the last contiguous top-level import line (skipping blank lines in between). moved_count is the number of statements actually moved and can be smaller than len(misplaced_nodes).
- report_file(filename, source, misplaced_nodes) -> None: for each misplaced node print a bold "filename:startline" header, the source line before the import, the import lines colored yellow, and the line after, as context.
- show_diff(filename, old, new) -> None: write a difflib.unified_diff with fromfile "a/<filename>" and tofile "b/<filename>" to stdout.
- confirm(filename) -> bool: prompt "Move misplaced imports in <filename> to top? [y/N] " and loop until the answer is empty, n, no (False) or y, yes (True), case-insensitive and stripped.
- collect_files(paths) -> list[Path]: directories expand to sorted rglob "*.py"; a path that is a .py file is appended as-is; other paths are silently ignored.
- main() -> None: argparse driver (exit codes below).

libcst contracts used: cst.parse_module(source) yields a module whose body holds SimpleStatementLine wrappers; Import and ImportFrom nodes; a CSTVisitor subclass with visit/leave FunctionDef and ClassDef hooks plus visit_Import and visit_ImportFrom, and module.visit(visitor); a CSTTransformer with leave_SimpleStatementLine (may return cst.RemoveFromParent()) and leave_Module (updated_node.with_changes(body=...)), where cst.SimpleStatementLine(body=[imp]) builds replacement lines and module.code renders the source.

CLI: positional files, nargs "+", "Files or directories to scan"; -i/--interactive store_true, ask before moving each import; --check store_true, exit code 1 if any issues found; --diff store_true, show a diff of proposed changes; --write store_true, write changes back to files. All flags are store_true with default False.

## Behavior and Invariants
- Per file: read as UTF-8 (read errors go to stderr as "Error reading <f>: <e>" and the file is skipped); parse with libcst and detect (parse errors go to stderr as "Error parsing <f>: <e>", skipped). Files without misplaced imports produce no output.
- When misplaced imports exist: report them, compute the transformed source (transformation errors go to stderr as "Error moving imports in <f>: <e>" and are skipped), and if fewer imports were moved than detected print to stderr a note of the form "(note: only N of M detected imports are movable automatically)".
- Modes: interactive (-i) always shows the diff and asks for confirmation, writing only on confirmation and printing "  Updated <f>" (with a leading arrow glyph) after a successful write; non-interactive shows the diff when --diff is set and writes when --write is set; with no flags the tool is report-only and never modifies files.
- Unknown or unreadable paths never abort the run; the scan continues with the remaining files.
- Exit codes: 0 normally; with --check, 1 when at least one file had misplaced imports.
- Color output is unconditional (no TTY detection, no color toggle flag).

## Constraints
- . No __future__ import.
- Stdlib: argparse, difflib, fnmatch (fnmatchcase), os, pathlib, sys. Third-party pinned: libcst (parse, visitors, transformers, code generation) imported lazily inside functions is acceptable.
- Keep the design: statement-line granularity for moves (a line is moved only when all its statements are misplaced imports), docstring-preserving insertion point, dedup of detections by line number, context-aware reporting with ANSI color.
- Entrypoint: under if __name__ == "__main__", raise SystemExit(main()).

## Spec Gaps
- libcst node line numbers are read via a lineno attribute; the implementation must obtain each import node's 1-based line number in the original source by whatever libcst mechanism is available in the installed version (for example metadata-based code positions), since raw lineno access is version-dependent.
"""

import argparse
import difflib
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


# --- ANSI color helpers ------------------------------------------------------
def _color(text, code):
    return f"\033[{code}m{text}\033[0m"


YELLOW = "33"
BOLD = "1"


# --- Detection ---------------------------------------------------------------
def find_misplaced_imports(module):
    """Find Import/ImportFrom nodes that are not at head of file.

    An import is "at head" iff it's at module level and every preceding
    module-level statement is also an import. Anything else is misplaced:
      - inside functions / classes, or
      - at module level but after regular code.
    """
    import libcst as cst

    misplaced = []
    seen_line_nos = set()
    seen_non_import = False

    # (1) module-level imports that appear after code
    for stmt in module.body:
        if isinstance(stmt, cst.SimpleStatementLine):
            for s in stmt.body:
                if isinstance(s, (cst.Import, cst.ImportFrom)):
                    if seen_non_import:
                        misplaced.append(s)
                        seen_line_nos.add(s.lineno)
                else:
                    seen_non_import = True
        else:
            seen_non_import = True

    # (2) nested imports (inside def / class)
    class NestedFinder(cst.CSTVisitor):
        def __init__(self):
            self.depth = 0

        def visit_FunctionDef(self, node):
            self.depth += 1

        def leave_FunctionDef(self, node):
            self.depth -= 1

        def visit_ClassDef(self, node):
            self.depth += 1

        def leave_ClassDef(self, node):
            self.depth -= 1

        def _check(self, node):
            if self.depth > 0 and node.lineno not in seen_line_nos:
                misplaced.append(node)
                seen_line_nos.add(node.lineno)

        def visit_Import(self, node):
            self._check(node)

        def visit_ImportFrom(self, node):
            self._check(node)

    module.visit(NestedFinder())
    return misplaced


# --- Transformation ----------------------------------------------------------
def move_imports(module, misplaced_nodes):
    """Return new source code with misplaced imports moved to top.

    Returns (new_source, moved_count).
    """
    import libcst as cst

    line_nos = {n.lineno for n in misplaced_nodes}

    class Mover(cst.CSTTransformer):
        def __init__(self):
            self.moved = []

        def leave_SimpleStatementLine(self, original_node, updated_node):
            if not original_node.body:
                return updated_node

            # Only remove the line if *every* statement on it is an import
            # that we want to move.
            for s in original_node.body:
                if not (isinstance(s, (cst.Import, cst.ImportFrom)) and s.lineno in line_nos):
                    return updated_node

            self.moved.extend(original_node.body)
            return cst.RemoveFromParent()

        def leave_Module(self, original_node, updated_node):
            if not self.moved:
                return updated_node

            body = list(updated_node.body)
            insert_idx = 0

            # Keep module docstring first
            if body and isinstance(body[0], cst.SimpleStatementLine):
                if (
                    len(body[0].body) == 1
                    and isinstance(body[0].body[0], cst.Expr)
                    and isinstance(body[0].body[0].value, (cst.SimpleString, cst.ConcatenatedString))
                ):
                    insert_idx = 1

            # Insert after the last contiguous top-level import
            for i in range(insert_idx, len(body)):
                stmt = body[i]
                if isinstance(stmt, cst.SimpleStatementLine):
                    if all(isinstance(s, (cst.Import, cst.ImportFrom)) for s in stmt.body):
                        insert_idx = i + 1
                    else:
                        break
                elif isinstance(stmt, cst.EmptyLine):
                    continue
                else:
                    break

            new_stmts = [cst.SimpleStatementLine(body=[imp]) for imp in self.moved]
            new_body = body[:insert_idx] + new_stmts + body[insert_idx:]
            return updated_node.with_changes(body=new_body)

    mover = Mover()
    new_module = module.visit(mover)
    return new_module.code, len(mover.moved)


# --- Reporting ---------------------------------------------------------------
def report_file(filename, source, misplaced_nodes):
    lines = source.split("\n")
    for node in misplaced_nodes:
        start = node.lineno
        try:
            end = node.end_lineno
        except Exception:
            end = start

        print(f"\n{_color(f'{filename}:{start}', BOLD)}")
        if start >= 2:
            print(f"  {lines[start - 2]}")
        for ln in range(start, end + 1):
            print(_color(f"  {lines[ln - 1]}", YELLOW))
        if end < len(lines):
            print(f"  {lines[end]}")


def show_diff(filename, old, new):
    sys.stdout.writelines(
        difflib.unified_diff(
            old.splitlines(keepends=True),
            new.splitlines(keepends=True),
            fromfile=f"a/{filename}",
            tofile=f"b/{filename}",
        )
    )


def confirm(filename):
    while True:
        resp = input(f"\nMove misplaced imports in {filename} to top? [y/N] ").strip().lower()
        if resp in ("", "n", "no"):
            return False
        if resp in ("y", "yes"):
            return True


# --- CLI ---------------------------------------------------------------------
def collect_files(paths):
    files = []
    for p in paths:
        path = Path(p)
        if path.is_dir():
            files.extend(sorted(rglob(path, "*.py")))
        elif path.suffix == ".py" and path.is_file():
            files.append(path)
    return files


def main():
    import libcst as cst

    parser = argparse.ArgumentParser(description="Report .py files that have imports not at head of file.")
    parser.add_argument("files", nargs="+", help="Files or directories to scan")
    parser.add_argument("-i", "--interactive", action="store_true", help="Ask before moving each import")
    parser.add_argument("--check", action="store_true", help="Exit with code 1 if any issues are found")
    parser.add_argument("--diff", action="store_true", help="Show diff of proposed changes")
    parser.add_argument("--write", action="store_true", help="Write changes back to files")
    args = parser.parse_args()

    files = collect_files(args.files)
    found_any = False

    for f in files:
        try:
            source = f.read_text(encoding="utf-8")
        except Exception as e:
            print(f"Error reading {f}: {e}", file=sys.stderr)
            continue

        try:
            module = cst.parse_module(source)
            misplaced = find_misplaced_imports(module)
        except Exception as e:
            print(f"Error parsing {f}: {e}", file=sys.stderr)
            continue

        if not misplaced:
            continue

        found_any = True
        report_file(str(f), source, misplaced)

        try:
            new_source, moved_count = move_imports(module, misplaced)
        except Exception as e:
            print(f"Error moving imports in {f}: {e}", file=sys.stderr)
            continue

        if moved_count < len(misplaced):
            print(
                f"  (note: only {moved_count} of {len(misplaced)} detected imports are movable automatically)",
                file=sys.stderr,
            )

        if args.interactive:
            show_diff(str(f), source, new_source)
            if confirm(str(f)):
                f.write_text(new_source, encoding="utf-8")
                print(f"  → Updated {f}")
        elif args.write or args.diff:
            if args.diff:
                show_diff(str(f), source, new_source)
            if args.write:
                f.write_text(new_source, encoding="utf-8")

    if args.check and found_any:
        sys.exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
