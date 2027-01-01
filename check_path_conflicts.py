#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a bash-oriented conflict checker that reports aliases and shell functions shadowing PATH binaries, duplicate PATH commands, and suggested fixes, exiting 1 when conflicts exist.

## Goal
Scan the live PATH (existing directories only), the aliases file ~/.config/bash.d/aliases.sh and the functions file ~/.config/bash.d/functions.sh, and print an emoji-headed report: commands found, duplicate commands across PATH dirs, alias and function totals plus their conflicts with PATH commands (the first PATH hit is the conflicting binary), a summary count, and - with --verbose or -v anywhere in argv - a suggestions section. Exit 1 when any alias or function conflicts; otherwise print "No conflicts detected! Your aliases and functions are safe." and exit 0. Module constant prefix "/data/data/com.termux/files" is stripped from displayed paths.

## Interface
- get_path_dirs() -> list[str]: PATH split on colons, keeping only non-empty existing entries.
- get_commands_from_path(path_dirs: list[str]) -> tuple[dict, dict]: maps each executable file name (os.access X_OK) to (full path string, directory), later directories overwriting earlier ones, plus a name-to-directories map kept only for names found in more than one directory; per-entry and per-directory OSError and PermissionError are skipped.
- extract_aliases(aliases_file: Path) -> dict[str, bool]: multiline regex for "alias NAME=" lines (NAME starts with a letter or underscore, then word or hyphen characters) after joining backslash-newline continuations; missing file -> empty dict; read errors print "Warning: Could not read aliases file: {e}".
- extract_functions(functions_file: Path) -> dict[str, bool]: the three shell function forms (NAME with parens and brace, "function NAME" with brace, "function NAME" with parens and brace) over stripped non-comment lines; same missing and error policy with its own warning text.
- check_conflicts(names, path_commands, name_type: str): the subset of path_commands restricted to the given names (name_type is informational only).
- display_results(alias_conflicts, func_conflicts, path_duplicates, path_dirs: list[str]) -> None: banner "PATH CONFLICT ANALYSIS" framed by 40-dash rules; the first 10 scanned dirs then "... and {n} more"; a duplicate warning block limited to 10 entries with blinking-cyan ANSI-wrapped names and prefix-stripped paths; "ALIASES ({n} total)" and "FUNCTIONS ({n} total)" sections listing conflicts with either per-kind suggestions ("Rename these aliases or remove the conflicting binaries" and "Rename these functions or use 'command' prefix") or a "No conflicts with PATH commands" check line; a summary "{n} total conflict(s) found" with advice that bash prefers aliases and functions and that the "command" prefix or a leading backslash bypasses them, closed by a dash rule.
- suggest_fixes(alias_conflicts, func_conflicts) -> None: no-op without conflicts; otherwise "SUGGESTED FIXES:" with up to 5 sorted examples per kind (rename alias, backslash escape for aliases; rename function, "command" prefix for functions) and a closing line about the --verbose flag.
- main() -> None, exiting via sys.exit.

## Behavior & Invariants
- No argparse: verbose detection is a membership test on sys.argv.
- ANSI escape sequences are embedded directly in the report strings.

## Constraints
Stdlib collections, os, pathlib, re, sys. No third-party modules.  and from __future__ import annotations required. Entrypoint raises SystemExit(main()).
"""

from __future__ import annotations
from collections import defaultdict
import os
from pathlib import Path
import re
import sys


prefix = "/data/data/com.termux/files"


def get_path_dirs() -> list[str]:
    path_env = os.environ.get("PATH", "")
    path_dirs = path_env.split(":")
    return [d for d in path_dirs if d and Path(d).exists()]


def get_commands_from_path(path_dirs: list[str]):
    commands = {}
    duplicate_commands = defaultdict(list)
    for dir_path in path_dirs:
        try:
            p = Path(dir_path)
            if not p.is_dir():
                continue
            for item in p.iterdir():
                try:
                    if item.is_file() and os.access(item, os.X_OK):
                        item_str = str(item)
                        commands[item.name] = item_str, dir_path
                        duplicate_commands[item.name].append(dir_path)
                except OSError:
                    continue
        except (PermissionError, OSError):
            continue
    conflicts = {cmd: paths for cmd, paths in duplicate_commands.items() if len(paths) > 1}
    return commands, conflicts


def extract_aliases(aliases_file: Path):
    aliases = {}
    alias_pattern = re.compile(r"^\s*alias\s+([a-zA-Z_][a-zA-Z0-9_-]*)\s*=", re.MULTILINE)
    if not aliases_file.exists():
        return {}
    try:
        content = aliases_file.read_text(encoding="utf-8")
        content = re.sub(r"\\\n", "", content)
        matches = alias_pattern.findall(content)
        for match in matches:
            aliases[match] = True
    except Exception as e:
        print(f"Warning: Could not read aliases file: {e}")
    return aliases


def extract_functions(functions_file: Path):
    functions = {}
    patterns = [
        re.compile(r"^\s*([a-zA-Z_][a-zA-Z0-9_-]*)\s*\(\s*\)\s*\{"),
        re.compile(r"^\s*function\s+([a-zA-Z_][a-zA-Z0-9_-]*)\s*\{"),
        re.compile(r"^\s*function\s+([a-zA-Z_][a-zA-Z0-9_-]*)\s*\(\s*\)\s*\{"),
    ]
    if not functions_file.exists():
        return {}
    try:
        for line in functions_file.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            for pattern in patterns:
                match = pattern.search(stripped)
                if match:
                    functions[match.group(1)] = True
                    break
    except Exception as e:
        print(f"Warning: Could not read functions file: {e}")
    return functions


def check_conflicts(names, path_commands, name_type: str):
    return {name: path_commands[name] for name in names if name in path_commands}


def display_results(alias_conflicts, func_conflicts, path_duplicates, path_dirs: list[str]) -> None:
    print("-" * 40)
    print("🔍 PATH CONFLICT ANALYSIS")
    print("-" * 40)
    print(f"\n📁 PATH directories scanned ({len(path_dirs)}):")
    for i, dir_path in enumerate(path_dirs[:10], 1):
        print(f"   {i}. {dir_path}")
    if len(path_dirs) > 10:
        print(f"   ... and {len(path_dirs) - 10} more")
    if path_duplicates:
        print(f"\n⚠️  WARNING: Commands found in multiple PATH locations ({len(path_duplicates)}):")
        for cmd, paths in sorted(path_duplicates.items())[:10]:
            print(f"   • '\033[5;96m{cmd}\033[0m' found in:")
            for path in paths:
                print(f"     - {str(path).replace(prefix, '')}")
        if len(path_duplicates) > 10:
            print(f"   ... and {len(path_duplicates) - 10} more")
    else:
        print("\n✓ No duplicate commands across PATH directories")
    alias_total = len(alias_conflicts) if isinstance(alias_conflicts, dict) else 0
    func_total = len(func_conflicts) if isinstance(func_conflicts, dict) else 0
    print(f"\n📋 ALIASES ({alias_total} total)")
    if alias_conflicts:
        print(f"   ❌ Conflicts with PATH commands ({alias_total}):")
        for alias, (full_path, dir_path) in sorted(alias_conflicts.items()):
            print(f"      • '\033[5;96m{alias}\033[0m' -> conflicts with: {str(full_path).replace(prefix, '')}")
        print("\n   💡 Suggestion: Rename these aliases or remove the conflicting binaries")
    else:
        print("   ✓ No conflicts with PATH commands")
    print(f"\n🔧 FUNCTIONS ({func_total} total)")
    if func_conflicts:
        print(f"   ❌ Conflicts with PATH commands ({func_total}):")
        for func, (full_path, dir_path) in sorted(func_conflicts.items()):
            print(f"      • '{func}' -> conflicts with: {full_path}")
        print("\n   💡 Suggestion: Rename these functions or use 'command' prefix")
    else:
        print("   ✓ No conflicts with PATH commands")
    total_conflicts = alias_total + func_total
    print("\n" + "=" * 40)
    print(f"📊 SUMMARY: {total_conflicts} total conflict(s) found")
    if total_conflicts > 0:
        print("\n⚠️  Conflicts can cause unexpected behavior!")
        print("   Bash will use aliases/functions over PATH binaries")
        print("   To use the binary instead, prefix with 'command' or r''")
        print("   Example: command ls  or  \\ls")
    print("-" * 40)


def suggest_fixes(alias_conflicts, func_conflicts) -> None:
    if not alias_conflicts and not func_conflicts:
        return
    print("\n🔧 SUGGESTED FIXES:")
    print("-" * 40)
    if alias_conflicts:
        print("\nFor alias conflicts:")
        for conflict in sorted(alias_conflicts.keys())[:5]:
            print(f"   • Rename alias: alias {conflict}_alias='...'")
            print(f"   • Or use in scripts: \\{conflict} (escapes alias)")
    if func_conflicts:
        print("\nFor function conflicts:")
        for conflict in sorted(func_conflicts.keys())[:5]:
            print(f"   • Rename function: {conflict}_func() {{ ... }}")
            print(f"   • Or use in scripts: command {conflict}")
    print("\nTo see all conflicts in detail, run with --verbose flag")


def main():
    verbose = "--verbose" in sys.argv or "-v" in sys.argv
    config_dir = Path.home() / ".config/bash.d"
    aliases_file = config_dir / "aliases.sh"
    functions_file = config_dir / "functions.sh"
    print("🔍 Scanning for conflicts between bash aliases/functions and PATH binaries...")
    path_dirs = get_path_dirs()
    path_commands, path_duplicates = get_commands_from_path(path_dirs)
    print(f"✓ Found {len(path_commands)} unique commands in PATH")
    print(f"✓ Found {len(path_duplicates)} commands with duplicates across PATH")
    aliases = extract_aliases(aliases_file)
    functions = extract_functions(functions_file)
    print(f"✓ Found {len(aliases)} aliases")
    print(f"✓ Found {len(functions)} functions")
    alias_conflicts = check_conflicts(aliases.keys(), path_commands, "aliases")
    func_conflicts = check_conflicts(functions.keys(), path_commands, "functions")
    display_results(alias_conflicts, func_conflicts, path_duplicates, path_dirs)
    if verbose:
        suggest_fixes(alias_conflicts, func_conflicts)
    if alias_conflicts or func_conflicts:
        sys.exit(1)
    print("\n✅ No conflicts detected! Your aliases and functions are safe.")
    sys.exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
