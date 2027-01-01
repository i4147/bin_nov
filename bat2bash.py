#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Windows batch-file to bash converter that rewrites every .bat file under a directory into an executable sibling .sh script and deletes the original .bat.

## Goal
A Termux utility for converting DOS batch scripts to bash. Given a directory (default: the current working directory), it finds all *.bat files recursively, converts each line by line, writes <name>.sh next to the source, marks it executable (mode 0o755), and removes the original .bat file. Progress and a final summary are printed to stdout with emoji-marked messages.

## Interface
class BatToShConverter with:
- __init__(self): counters converted_count = 0 and error_count = 0.
- convert_line(self, line: str) -> str
- convert_file(self, bat_file: Path) -> str
- process_directory(self, directory: Path | None = None) -> None
- print_summary(self) -> None
Class attribute COMMAND_MAP: an ordered mapping of anchored regex patterns to replacements, applied case-insensitively: bare and at-prefixed "echo off" become the comment "# Echo off"; "pause" becomes read -p "Press enter to continue..."; "cls" becomes clear; "exit" becomes exit 0; "cd" is kept as-is; bare "dir" becomes ls -la and "dir <args>" becomes ls -la with the arguments; "del" maps to rm; "copy" to cp; "move" and "ren" to mv; "type" to cat; "findstr" to grep; "if exist " to "if [ -f "; "if not exist " to "if [ ! -f ". The FIRST matching pattern wins and only that one is applied.
main(): target directory taken from sys.argv[1] when given, else the current directory.

## Behavior & Invariants
convert_line applies, in order: strip trailing carriage return and newline characters; blank or whitespace-only lines pass through unchanged; lines whose stripped text starts with REM have the first REM replaced by #; percent variables %NAME% (first character letter or underscore) become $NAME; a leading "set " is removed case-insensitively; batch string equality with optional quotes becomes the bracket test if [ "$left" = "$right" ]; then the first COMMAND_MAP match is substituted; a lone label line ":name" becomes a comment; "goto name" becomes "# TODO: goto name" (case-insensitive).
convert_file reads UTF-8 with errors ignored; on any read error it prints a cross-marked message, increments error_count, and returns an empty string. Output starts with a bash shebang line, a comment naming the source file, and a blank line, followed by each converted line plus a newline.
process_directory: a missing directory prints an error and returns; no .bat files prints an info message; per file it announces the conversion, writes the .sh, chmods 0o755, increments converted_count, and unlinks the .bat; write errors increment error_count. print_summary prints a banner with the success and error counts.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib only: fnmatch, os, pathlib, re, sys. No argparse; no third-party dependencies.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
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


class BatToShConverter:
    COMMAND_MAP: dict[str, str] = {
        r"^echo\s+off\s*$": "# Echo off",
        r"^@echo\s+off\s*$": "# Echo off",
        r"^pause\s*$": 'read -p "Press enter to continue..."',
        r"^cls\s*$": "clear",
        r"^exit\s*$": "exit 0",
        r"^cd\s+": "cd ",
        r"^dir\s*$": "ls -la",
        r"^dir\s+": "ls -la ",
        r"^del\s+": "rm ",
        r"^copy\s+": "cp ",
        r"^move\s+": "mv ",
        r"^ren\s+": "mv ",
        r"^type\s+": "cat ",
        r"^findstr\s+": "grep ",
        r"^if\s+exist\s+": "if [ -f ",
        r"^if\s+not\s+exist\s+": "if [ ! -f ",
    }

    def __init__(self):
        self.converted_count = 0
        self.error_count = 0

    def convert_line(self, line: str) -> str:
        line = line.rstrip("\r\n")
        if not line.strip() or line.strip().startswith("REM"):
            if line.strip().startswith("REM"):
                return line.replace("REM", "#", 1)
            return line
        line = re.sub(r"%([A-Za-z_][A-Za-z0-9_]*)%", r"$\1", line)
        line = re.sub(r"^set\s+", "", line, flags=re.IGNORECASE)
        line = re.sub(r'if\s+"?([^"]*?)"?\s+==\s+"?([^"]*?)"?', r'if [ "$\1" = "$\2" ]', line, flags=re.IGNORECASE)
        for pattern, replacement in self.COMMAND_MAP.items():
            if re.match(pattern, line, re.IGNORECASE):
                line = re.sub(pattern, replacement, line, flags=re.IGNORECASE)
                break
        line = re.sub(r"^:\w+\s*$", lambda m: f"# {m.group(0)}", line)
        line = re.sub(r"goto\s+(\w+)", r"# TODO: goto \1", line, flags=re.IGNORECASE)
        return line

    def convert_file(self, bat_file: Path) -> str:
        try:
            with open(bat_file, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()
        except Exception as e:
            print(f"❌ Error reading {bat_file}: {e}")
            self.error_count += 1
            return ""
        converted_lines = ["#!/bin/bash\n", "# Converted from " + bat_file.name + "\n", "\n"]
        for line in lines:
            converted_lines.append(self.convert_line(line) + "\n")
        return "".join(converted_lines)

    def process_directory(self, directory: Path | None = None) -> None:
        if directory is None:
            directory = Path.cwd()
        if not directory.exists():
            print(f"❌ Directory not found: {directory}")
            return
        bat_files = list(rglob(directory, "*.bat"))
        if not bat_files:
            print(f"ℹ️  No .bat files found in {directory}")
            return
        print(f"🔍 Found {len(bat_files)} .bat file(s)\n")
        for bat_file in bat_files:
            sh_file = bat_file.with_suffix(".sh")
            print(f"📝 Converting: {bat_file.name} → {sh_file.name}")
            converted_content = self.convert_file(bat_file)
            if converted_content:
                try:
                    with open(sh_file, "w", encoding="utf-8") as f:
                        f.write(converted_content)
                    sh_file.chmod(0o755)
                    self.converted_count += 1
                    bat_file.unlink()
                    print(f"   ✅ Converted successfully\n")
                except Exception as e:
                    print(f"   ❌ Error writing {sh_file}: {e}\n")
                    self.error_count += 1

    def print_summary(self) -> None:
        print("=" * 40)
        print(f"📊 Conversion Summary")
        print(f"   ✅ Successful: {self.converted_count}")
        print(f"   ❌ Errors: {self.error_count}")
        print("=" * 40)


def main():
    target_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    converter = BatToShConverter()
    converter.process_directory(target_dir)
    converter.print_summary()


if __name__ == "__main__":
    raise SystemExit(main())
