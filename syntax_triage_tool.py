#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a syntax triage CLI that checks Python or Lua files in parallel and sorts failures aside into error directories (and optionally ok files into ok directories), with copy/move actions, two layouts, and a dry-run mode.

## Goal
Sweep given paths (default: current directory) for .py or .lua files, syntax-check each with the selected checker (Python AST parse, black --check formatting probe, or tree-sitter Lua parse), and relocate files: in per-dir layout only bad files go to <parent>/error/, in split layout all files go to ./ok or ./error in the current directory. Report per-file lines and a final summary; exit 1 when any bad file exists. Termux CLI with process-pool parallelism.

## Interface
Constants:
- _RGLIB_SKIP_DIRS: local skip table (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).
- CHECKERS: dict mapping "ast", "black", "lua" to the checker functions.

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir recursive fnmatch walk; never follows symlinks; skips skip-dir names; unreadable dirs ignored; slashed patterns delegate to pathlib rglob.
- unique_destination(dest: Path) -> Path: dest if free, else dest.parent/<stem>_N<suffix> for the first free N.
- check_python_ast(path: Path) -> tuple[Path, bool, str]: ast.parse of the UTF-8 text with filename set; returns (path, True, "") or (path, False, str(exception)) catching SyntaxError, ValueError, UnicodeDecodeError, and OSError.
- check_python_black(path: Path) -> tuple[Path, bool, str]: run black --check -q on the file; ok when returncode is 0; detail is the stripped stderr (or stdout) when it fails, empty when it passes.
- check_lua(path: Path) -> tuple[Path, bool, str]: obtain a tree-sitter Lua parser, preferring tspack.get_parser("lua") and falling back to constructing Parser(Language(tree_sitter_lua.language())); parse the file bytes; a depth-first stack walk over root_node children returns failure with detail "tree-sitter reported an ERROR/MISSING node" as soon as any node reports is_error or is_missing, else (path, True, ""). When no parser backend is available return (path, False, "missing deps: pip install tree-sitter tspack (or tree-sitter-lua)").
- collect_files(inputs: Sequence[Path], suffix: str, excluded_names: frozenset[str]) -> list[Path]: roots default to the current directory; directories are walked with rglob(root, "<glob star><suffix>") (e.g. *.py), non-directories are taken as single files; keep only real files whose path parts avoid the combined skip set (dh SKIP_DIRS unioned with the ok/error directory names) and whose resolved path differs from the tool's own file; deduplicate and return sorted.
- destination_for(path: Path, ok: bool, args: argparse.Namespace) -> Path | None: per-dir layout leaves ok files in place (None) and sends bad files to path.parent/<error_name>/<name>; split layout sends every file to ./<ok_name>/<name> or ./<error_name>/<name>.
- cmd_triage(args: argparse.Namespace) -> int; build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int dispatches through args.handler; __main__ guard: raise SystemExit(main()).

CLI: top-level description "Syntax-check files and sort the invalid ones aside."; one REQUIRED subcommand `triage` (subparsers dest "command", help "Check files and move/copy failures (or all files) aside"). triage flags: positional paths (nargs "*", type Path); -l/--language (choices python/lua, default python); -c/--checker (choices ast/black, default ast, Python only); -L/--layout (choices per-dir/split, default per-dir); -a/--action (choices copy/move, default copy); -e/--error-name (default "error"); -o/--ok-name (default "ok", split layout only); -j/--workers (int, default 8); -n/--dry-run (store_true, report only).

## Behavior & Invariants
- Selection: language lua forces suffix .lua and checker "lua"; python uses suffix .py and the chosen checker (ast or black).
- With no files: print "No files found to process." and exit 0. Otherwise print "Checking <n> file(s) with '<checker>'...".
- Parallelism: ProcessPoolExecutor with max(1, workers) processes; one submitted task per file; results consumed via as_completed, so completion order (not input order) drives output.
- Per result: update ok/bad counters. Ok files under per-dir layout print "OK    <path>" (four spaces) and stay untouched. Any file with a destination gets unique_destination applied, then either a dry-run line "'OK' or 'BAD'  would <action>: <path> -> <dest> <detail>" (trailing whitespace stripped, nothing written to disk) or a real relocation creating parent directories first and using shutil.move for move or shutil.copy2 for copy, printed as "'OK' or 'BAD'  <action>: <path> -> <dest> <detail>" (stripped). The detail is appended (usually empty) with a single space.
- Final line "Summary: <ok> ok, <bad> bad"; exit code 1 if any bad file was found, else 0. Errors inside a checker propagate (the module does not swallow checker crashes); the safe-lua-deps case above is the only guarded failure.
- In split layout the ok and error directory names are excluded from the scan so reruns do not re-process their own output; the tool itself is always excluded from collection.

## Constraints
- Shebang exactly: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Third-party/deps used as follows: dh (device-side helper exporting SKIP_DIRS, a set of directory names skipped during collection); tspack (tree-sitter bridge whose get_parser(language) returns an object with parse(bytes) yielding a tree with a root_node, raising ImportError or LookupError when unavailable); tree_sitter (Language, Parser) and tree_sitter_lua (language()) lazily imported only in the lua checker; black used as an external CLI binary via subprocess with capture_output and text=True.
- Stdlib: argparse, ast, collections.abc, fnmatch, os, pathlib, shutil, subprocess, typing, concurrent.futures (imported inside cmd_triage).
- Keep the process-pool checker dispatch through the CHECKERS dict and the sorted, deduplicated file list; keep dry-run side-effect free.

## Known Issues
- The original lua fallback wrapped a bare `pass` in try/except ImportError, so a missing tree-sitter-lua with no tspack could crash the worker with a NameError. Fixed behavior: when both parser sources fail, return the missing-deps failure tuple specified above instead of raising.
"""

from __future__ import annotations
import argparse
import ast
from collections.abc import Sequence
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import subprocess
from typing import TYPE_CHECKING, Any

from dh import SKIP_DIRS
import tspack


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


def unique_destination(dest: Path) -> Path:
    """Return *dest*, or ``name_N.suffix`` if it already exists."""

    if not dest.exists():
        return dest
    counter: int = 1
    while True:
        candidate: Path = dest.parent / f"{dest.stem}_{counter}{dest.suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def check_python_ast(path: Path) -> tuple[Path, bool, str]:
    """Return (path, ok, detail) using ``ast.parse``."""

    try:
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        return path, True, ""
    except (SyntaxError, ValueError, UnicodeDecodeError, OSError) as exc:
        return path, False, str(exc)


def check_python_black(path: Path) -> tuple[Path, bool, str]:
    """Return (path, ok, detail) using ``black --check``."""

    proc = subprocess.run(["black", "--check", "-q", str(path)], capture_output=True, text=True)
    detail: str = (proc.stderr or proc.stdout).strip()
    return path, proc.returncode == 0, "" if proc.returncode == 0 else detail


def check_lua(path: Path) -> tuple[Path, bool, str]:
    """Return (path, ok, detail) using tree-sitter-lua."""
    from tree_sitter import Language, Parser
    import tree_sitter_lua

    try:
        parser = tspack.get_parser("lua")
    except (ImportError, LookupError):
        try:
            pass
        except ImportError:
            return path, False, "missing deps: pip install tree-sitter tspack (or tree-sitter-lua)"
        parser = Parser(Language(tree_sitter_lua.language()))
    tree = parser.parse(path.read_bytes())
    stack: list[Any] = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.is_error or node.is_missing:
            return path, False, "tree-sitter reported an ERROR/MISSING node"
        stack.extend(node.children)
    return path, True, ""


CHECKERS: dict[str, Any] = {"ast": check_python_ast, "black": check_python_black, "lua": check_lua}


def collect_files(inputs: Sequence[Path], suffix: str, excluded_names: frozenset[str]) -> list[Path]:
    """Collect files with *suffix*, skipping venvs and the output dirs."""

    roots: list[Path] = list(inputs) or [Path.cwd()]
    self_path: Path = Path(__file__).resolve()
    skip: frozenset[str] = SKIP_DIRS | excluded_names
    found: set[Path] = set()
    for root in roots:
        candidates = rglob(root, f"*{suffix}") if root.is_dir() else iter((root,))
        for path in candidates:
            if path.is_file() and not skip.intersection(path.parts) and path.resolve() != self_path:
                found.add(path)
    return sorted(found)


def destination_for(path: Path, ok: bool, args: argparse.Namespace) -> Path | None:
    """Return where *path* should go, or None to leave it in place."""

    if args.layout == "per-dir":
        return None if ok else path.parent / args.error_name / path.name
    # split layout: ok/ and error/ in the current directory
    return (Path(args.ok_name) if ok else Path(args.error_name)) / path.name


def cmd_triage(args: argparse.Namespace) -> int:
    """Run the ``triage`` subcommand."""

    from concurrent.futures import ProcessPoolExecutor, as_completed

    suffix: str = ".lua" if args.language == "lua" else ".py"
    checker_name: str = "lua" if args.language == "lua" else args.checker
    files = collect_files(args.paths, suffix, frozenset({args.ok_name, args.error_name}))
    if not files:
        print("No files found to process.")
        return 0
    print(f"Checking {len(files)} file(s) with '{checker_name}'...")
    ok_count: int = 0
    bad_count: int = 0
    with ProcessPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = [pool.submit(CHECKERS[checker_name], path) for path in files]
        for future in as_completed(futures):
            path, ok, detail = future.result()
            ok_count, bad_count = (ok_count + (1 if ok else 0), bad_count + (0 if ok else 1))
            dest: Path | None = destination_for(path, ok, args)
            if dest is None:
                print(f"OK    {path}")
                continue
            dest = unique_destination(dest)
            if args.dry_run:
                print(f"{'OK' if ok else 'BAD'}  would {args.action}: {path} -> {dest} {detail}".rstrip())
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            if args.action == "move":
                shutil.move(str(path), str(dest))
            else:
                shutil.copy2(path, dest)
            print(f"{'OK' if ok else 'BAD'}  {args.action}: {path} -> {dest} {detail}".rstrip())
    print(f"Summary: {ok_count} ok, {bad_count} bad")
    return 1 if bad_count else 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="Syntax-check files and sort the invalid ones aside.")
    sub = parser.add_subparsers(dest="command", required=True)
    tri = sub.add_parser("triage", help="Check files and move/copy failures (or all files) aside")
    tri.add_argument("paths", nargs="*", type=Path, help="Files or dirs (default: current dir)")
    tri.add_argument("-l", "--language", choices=("python", "lua"), default="python")
    tri.add_argument(
        "-c",
        "--checker",
        choices=("ast", "black"),
        default="ast",
        help="Python only: syntax (ast) or formatting (black) check",
    )
    tri.add_argument(
        "-L",
        "--layout",
        choices=("per-dir", "split"),
        default="per-dir",
        help="per-dir: <dir>/error/ for bad files; split: ./ok and ./error for all",
    )
    tri.add_argument("-a", "--action", choices=("copy", "move"), default="copy")
    tri.add_argument("-e", "--error-name", default="error", help="Error dir name (default: error)")
    tri.add_argument("-o", "--ok-name", default="ok", help="OK dir name for split layout (default: ok)")
    tri.add_argument("-j", "--workers", type=int, default=8, help="Workers (default: 8)")
    tri.add_argument("-n", "--dry-run", action="store_true", help="Report only, touch nothing")
    tri.set_defaults(handler=cmd_triage)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
