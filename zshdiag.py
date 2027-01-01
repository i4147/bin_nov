#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a self-contained zsh diagnostic that reports duplicate aliases and functions and commands shadowed by PATH executables.

## Goal
Statically scan the user's zsh configuration (~/.zshrc, ~/.config/zsh.d/*.zsh, everything *.zsh under ~/.oh-my-zsh) and print four diagnostic sections: scanned files, executables present in more than one PATH directory, aliases that collide with PATH executables or custom scripts, and duplicate alias/function definitions. No CLI arguments; plain print() output; always exit 0. Runs as a script and importable as a module; no TTY or network needed.

## Interface
- Constants: HOME = Path.home(); ZSHRC = HOME / ".zshrc"; CUSTOM_DIR = HOME / ".config" / "zsh.d"; OH_MY_ZSH = HOME / ".oh-my-zsh". ALIAS_RE matches alias-definition lines: optional quoting of the name (opening quote re-matched as closing), name characters limited to letters, digits, underscore, dot, plus and hyphen, followed by "=". FUNCTION_RE matches both "function name" declarations (optional empty parentheses) and "name()" style definitions immediately followed by an opening brace.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive fnmatch over entry names below root, returning Paths for files and directories; skips symlinks; prunes the default _RGLIB_SKIP_DIRS set (VCS, cache, venv, node_modules, build/dist/target, IDE dirs); unreadable directories yield nothing; slashed patterns delegate to pathlib.Path.rglob.
- config_files() -> list[Path]: ZSHRC when it is a file, then sorted *.zsh of CUSTOM_DIR, then sorted rglob of OH_MY_ZSH for *.zsh, deduplicated preserving first occurrence.
- collect_definitions(files: list[Path]) -> (aliases, functions): files read with errors="replace", line by line; a line matching ALIAS_RE records (path, line number) under the alias name and is not re-checked as a function; otherwise FUNCTION_RE records the function name (first or second capture group). Both results are defaultdict(list).
- path_binaries() -> tuple[dict[str, list[Path]], list[Path]]: walks PATH entries (empty entries mean "."), expanduser plus resolve; maps each executable regular file's name to the list of directories (in PATH order) providing it; returns that map and the resolved directory list.
- show_locations(locations: Iterable[Any]) -> str: "path:line" pairs joined with commas.
- main() -> None: produces the fixed four-section report (see Behavior).

## Behavior & Invariants
- Section 1: "Zsh configuration diagnostic" over a 30-character equals rule, then the file count and each file path.
- Section 2: "Duplicate executable names in PATH" over 34 dashes: names with more than one directory, sorted, as "name: dir, dir"; else "None found."
- Section 3: "Alias conflicts with PATH executables or custom scripts" over 55 dashes: for each alias name sorted, reasons in order — "executable in PATH: {dirs}" when the name is a PATH executable; "custom script file: {CUSTOM_DIR}/{name}.zsh" when a *.zsh stem in CUSTOM_DIR matches; plus "command resolves to: {shutil.which(name)}" only when no PATH-executable reason was already added. Each conflict prints "name (alias at {locations})" with reasons as "- " bullets; else "None found."
- Section 4: "Duplicate alias definitions" (27 dashes) and "Duplicate function definitions" (30 dashes): names with more than one definition site, sorted, as "name: path:line, ..."; else "None found."
- A closing two-line note states this is a static scan that does not evaluate zsh conditionals, sourced files, generated aliases, or runtime plugin behavior.
- Unreadable config files are skipped silently.

## Constraints
- ; from __future__ import annotations; stdlib only (collections, contextlib, fnmatch, os, pathlib, re, shutil, typing). Entry: main() under the __main__ guard through SystemExit.
"""

from __future__ import annotations
from collections import defaultdict
import contextlib
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import shutil
from typing import TYPE_CHECKING, Any, Iterable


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


HOME = Path.home()
ZSHRC = HOME / ".zshrc"
CUSTOM_DIR = HOME / ".config" / "zsh.d"
OH_MY_ZSH = HOME / ".oh-my-zsh"
ALIAS_RE = re.compile(r"""^\s*alias\s+(['"]?)([A-Za-z0-9_.+-]+)\1\s*=""")
FUNCTION_RE = re.compile(
    r"""^\s*(?:function\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(\s*\))?|""" r"""([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*\))\s*\{"""
)


def config_files():
    files = []
    if ZSHRC.is_file():
        files.append(ZSHRC)
    if CUSTOM_DIR.is_dir():
        files.extend(sorted(CUSTOM_DIR.glob("*.zsh")))
    if OH_MY_ZSH.is_dir():
        files.extend(sorted(rglob(OH_MY_ZSH, "*.zsh")))
    return list(dict.fromkeys(files))


def collect_definitions(files: list[Path]):

    aliases = defaultdict(list)
    functions = defaultdict(list)
    for path in files:
        try:
            lines = path.read_text(errors="replace").splitlines()
        except OSError:
            continue
        for number, line in enumerate(lines, 1):
            alias_match = ALIAS_RE.match(line)
            if alias_match:
                aliases[alias_match.group(2)].append((path, number))
                continue
            function_match = FUNCTION_RE.match(line)
            if function_match:
                name = function_match.group(1) or function_match.group(2)
                functions[name].append((path, number))
    return aliases, functions


def path_binaries() -> tuple[dict[str, list[Path]], list[Path]]:

    occurrences = defaultdict(list)
    path_dirs = []
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        directory = Path(entry or ".").expanduser()
        with contextlib.suppress(OSError):
            directory = directory.resolve()
        path_dirs.append(directory)
        if not directory.is_dir():
            continue
        try:
            for item in directory.iterdir():
                if item.is_file() and os.access(item, os.X_OK):
                    occurrences[item.name].append(directory)
        except OSError:
            pass
    return occurrences, path_dirs


def show_locations(locations: Iterable[Any]) -> str:
    return ", ".join(f"{path}:{line}" for path, line in locations)


def main() -> None:

    files = config_files()
    aliases, functions = collect_definitions(files)
    binaries, _path_dirs = path_binaries()
    print("Zsh configuration diagnostic")
    print("=" * 30)
    print(f"Scanned config files: {len(files)}")
    for path in files:
        print(f"  {path}")
    print("\nDuplicate executable names in PATH")
    print("-" * 34)
    duplicates = {name: dirs for name, dirs in binaries.items() if len(dirs) > 1}
    if duplicates:
        for name, dirs in sorted(duplicates.items()):
            print(f"{name}: " + ", ".join(map(str, dirs)))
    else:
        print("None found.")
    print("\nAlias conflicts with PATH executables or custom scripts")
    print("-" * 55)
    conflicts = []
    custom_names = {path.stem for path in CUSTOM_DIR.glob("*.zsh")} if CUSTOM_DIR.is_dir() else set()
    for name, locations in sorted(aliases.items()):
        reasons = []
        if name in binaries:
            reasons.append("executable in PATH: " + ", ".join(map(str, binaries[name])))
        if name in custom_names:
            reasons.append(f"custom script file: {CUSTOM_DIR / (name + '.zsh')}")
        if shutil.which(name) and not any(reason.startswith("executable in PATH") for reason in reasons):
            reasons.append(f"command resolves to: {shutil.which(name)}")
        if reasons:
            conflicts.append((name, locations, reasons))
    if conflicts:
        for name, locations, reasons in conflicts:
            print(f"{name} (alias at {show_locations(locations)})")
            for reason in reasons:
                print(f"  - {reason}")
    else:
        print("None found.")
    print("\nDuplicate alias definitions")
    print("-" * 27)
    duplicate_aliases = {n: locs for n, locs in aliases.items() if len(locs) > 1}
    if duplicate_aliases:
        for name, locations in sorted(duplicate_aliases.items()):
            print(f"{name}: {show_locations(locations)}")
    else:
        print("None found.")
    print("\nDuplicate function definitions")
    print("-" * 30)
    duplicate_functions = {n: locs for n, locs in functions.items() if len(locs) > 1}
    if duplicate_functions:
        for name, locations in sorted(duplicate_functions.items()):
            print(f"{name}: {show_locations(locations)}")
    else:
        print("None found.")
    print("\nNote: This is a static scan. It does not evaluate zsh conditionals,")
    print("sourced files, generated aliases, or runtime plugin behavior.")


if __name__ == "__main__":
    raise SystemExit(main())
