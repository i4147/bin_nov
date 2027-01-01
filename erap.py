#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a batch code-checker runner that executes static-analysis tools over Python files and appends their findings as comments into the files.

## Goal
Run selected checker executables (ty, pyright, pylint, pyrefly, mypy) over given .py files or directory trees (default "."), then append each tool's combined stdout and stderr as comment blocks at the end of each file. Files are processed in parallel.

## Interface
- _RGLIB_SKIP_DIRS and rglob(root, pattern="*", skip_dirs=None): shared contract; recursive fnmatchcase name match via os.scandir, symlinks never followed or yielded, skip_dirs pruning (VCS, caches, virtualenvs, node_modules, build dirs), OSError swallowed, slash patterns delegate to Path.rglob.
- get_pyfiles_iter(root: Path): yields rglob(root, "*.py").
- runcmd(cmd: list[str]) -> tuple[int, str]: subprocess.run with capture_output=True, text=True, check=False; returns (returncode, stdout plus stderr concatenated).
- run_tool(tool: str, path: Path) -> tuple[str, str | None]: commands are ty check {path}, pyright {path}, pylint -E {path}, pyrefly check {path}, mypy {path}; unknown tools return (tool, None). Output is None when the stripped combined output is empty; FileNotFoundError gives (tool, "ERROR: {tool} not found in PATH"); any other exception gives (tool, "ERROR: {e}").
- append_tool_outputs(path: Path, outputs: dict[str, str | None]) -> None: append, utf-8: two newlines, then per tool a header "# ===== {tool} output =====", each non-blank output line prefixed with "# "; None/empty output writes "# (no issues)".
- process_file(path: Path, tools: list[str]) -> str: run the tools in order; returns "✓ Skipped (ty: all checks passed): {path}" without appending when ty is the only tool and its output contains "all checks passed" case-insensitively, or when the ty output contains the marker "error[unresolved-import]: Cannot resolve imported module `dh`" (a known false positive); otherwise appends outputs and returns "✓ Updated: {path}".
- collect_pyfiles(paths: list[str]): per argument, an existing .py file is yielded directly, a directory yields all *.py below it, anything else is skipped silently.
- main(): argparse with RawDescriptionHelpFormatter and an Examples epilog; positional paths nargs="*", help "Python files or directories to process (default: . recursively)"; -a/--all help "Run all tools: ty, pyright, pylint, pyrefly"; -g/--pyright, -p/--pylint, -r/--pyrefly, -t/--ty, -m/--mypy, all store_true.

## Behavior & Invariants
- Tool selection: -a selects ty, pyright, pylint, pyrefly, mypy in that order; otherwise the selected flags in order ty, pyright, pylint, pyrefly, mypy; with no flags, ty, pyright, pyrefly.
- No paths means ["."]. No files found prints "No .py files found." and exits 0.
- multiprocessing Pool of 4 processes, apply_async per file, results printed in submission order ("✓ ..." lines). Normal runs exit 0.

## Known Issues
The skip check currently indexes the ty output unconditionally: when ty is not among the selected tools this raises KeyError, and an empty ty output raises AttributeError. Correct behavior: evaluate the skip conditions only when ty ran; in all other cases always append outputs.

## Constraints
; from __future__ import annotations. Stdlib: argparse, fnmatch, os, pathlib, subprocess, multiprocessing (imported lazily in main). No third-party packages; the checker executables must exist on PATH (their absence is reported per tool, not fatal).
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import subprocess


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


def get_pyfiles_iter(root: Path):
    yield from rglob(root, "*.py")


def runcmd(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    combined = proc.stdout + proc.stderr
    return proc.returncode, combined


def run_tool(tool: str, path: Path) -> tuple[str, str | None]:
    try:
        if tool == "ty":
            cmd = ["ty", "check", str(path)]
        elif tool == "pyright":
            cmd = ["pyright", str(path)]
        elif tool == "pylint":
            cmd = ["pylint", "-E", str(path)]
        elif tool == "pyrefly":
            cmd = ["pyrefly", "check", str(path)]
        elif tool == "mypy":
            cmd = ["mypy", str(path)]
        else:
            return tool, None
        _returncode, output = runcmd(cmd)
        return tool, output if output.strip() else None
    except FileNotFoundError:
        return tool, f"ERROR: {tool} not found in PATH"
    except Exception as e:
        return tool, f"ERROR: {e!s}"


def append_tool_outputs(path: Path, outputs: dict[str, str | None]) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write("\n\n")
        for tool, output in outputs.items():
            f.write(f"# ===== {tool} output =====\n")
            if output:
                for line in output.split("\n"):
                    if line.strip():
                        f.write(f"# {line}\n")
            else:
                f.write("# (no issues)\n")


def process_file(path: Path, tools: list[str]) -> str:
    outputs = {}
    for tool in tools:
        tool_name, output = run_tool(tool, path)
        outputs[tool_name] = output
    if (tools == ["ty"] and outputs.get("ty") and ("all checks passed" in outputs["ty"].lower())) or (
        "error[unresolved-import]: Cannot resolve imported module `dh`" in outputs["ty"].lower()
    ):
        return f"✓ Skipped (ty: all checks passed): {path}"
    append_tool_outputs(path, outputs)
    return f"✓ Updated: {path}"


def collect_pyfiles(paths: list[str]):
    for path_str in paths:
        path = Path(path_str)
        if path.is_file() and path.suffix == ".py":
            yield path
        elif path.is_dir():
            yield from get_pyfiles_iter(path)


def main():
    from multiprocessing import Pool

    parser = argparse.ArgumentParser(
        description="Run code checkers and append outputs to Python files.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python script.py file.py
  python script.py . -a
  python script.py . -g -p
  python script.py dir/ -r
  python script.py file1.py file2.py -g -p
        """,
    )
    parser.add_argument("paths", nargs="*", help="Python files or directories to process (default: . recursively)")
    parser.add_argument("-a", "--all", action="store_true", help="Run all tools: ty, pyright, pylint, pyrefly")
    parser.add_argument("-g", "--pyright", action="store_true", help="Run pyright")
    parser.add_argument("-p", "--pylint", action="store_true", help="Run pylint")
    parser.add_argument("-r", "--pyrefly", action="store_true", help="Run pyrefly")
    parser.add_argument("-t", "--ty", action="store_true", help="Run ty")
    parser.add_argument("-m", "--mypy", action="store_true", help="Run mypy")
    args = parser.parse_args()
    paths = args.paths if args.paths else ["."]
    enabled_tools = []
    if args.all:
        enabled_tools = ["ty", "pyright", "pylint", "pyrefly", "mypy"]
    else:
        if args.ty:
            enabled_tools.append("ty")
        if args.pyright:
            enabled_tools.append("pyright")
        if args.pylint:
            enabled_tools.append("pylint")
        if args.pyrefly:
            enabled_tools.append("pyrefly")
        if args.mypy:
            enabled_tools.append("mypy")
        if not enabled_tools:
            enabled_tools = ["ty", "pyright", "pyrefly"]
    files = list(collect_pyfiles(paths))
    if not files:
        print("No .py files found.")
        return
    with Pool(processes=4) as pool:
        async_results = [pool.apply_async(process_file, args=(f, enabled_tools)) for f in files]
        for result in async_results:
            print(result.get())


if __name__ == "__main__":
    raise SystemExit(main())
