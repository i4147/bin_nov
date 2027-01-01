#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a converter that turns GNU gettext .mo catalog files into .po text files in place, using the msgunfmt utility when available and a pure-Python MO parser as a fallback.

## Goal
Accept a single .mo file or a directory (optionally recursive), convert each catalog to a sibling .po, and by default delete the .mo after success. The primary path shells out to msgunfmt; the --fallback path parses the MO binary format directly so no gettext tooling is needed.

## Interface
- rglob(root, pattern="*", skip_dirs=None): os.scandir-based recursive matcher; never follows or matches symlinks; prunes skip_dirs names (default _RGLIB_SKIP_DIRS: .git .hg .svn __pycache__ .mypy_cache .pytest_cache .ruff_cache .tox .nox .venv venv env .env node_modules site-packages dist build target .idea .vscode .cache __pypackages__ .gradle); patterns containing a slash delegate to Path.rglob; OSError silently ends a branch.
- check_msgunfmt() -> bool: runs msgunfmt --version with all output discarded; False on CalledProcessError or FileNotFoundError.
- mo_to_po(mo_path, remove_orig: bool = True, verbose: bool = False) -> bool
- mo_to_po_python_only(mo_path, remove_orig: bool = True, verbose: bool = False) -> bool
- process_directory(directory: Path, recursive: bool = False, remove_orig: bool = True, verbose: bool = False, fallback: bool = False) -> None
- main()
- CLI (description "Convert .mo files to .po files in-place", RawDescriptionHelpFormatter with an epilog of six example invocations: single file, -k file, directory, -r locale tree, -v -r, --fallback): positional path ("Path to .mo file or directory containing .mo files"); -k/--keep, -r/--recursive, -v/--verbose, --fallback all store_true.

## Behavior & Invariants
- msgunfmt path: missing file -> "Error: File not found: {p}" and False; wrong suffix -> "Warning: {p} does not have .mo extension, skipping..." and False; msgunfmt stdout is written to the sibling .po (utf-8); an empty generated file raises and is reported; verbose prints "Converted: {mo} -> {po}" and, after unlinking, "Removed original: {mo}"; CalledProcessError prints "Error converting {mo}: {stderr}" and any other exception "Error converting {mo}: {e}"; in both cases the partial .po is deleted and False is returned.
- Fallback path: read the 4-byte magic; bytes DE 12 04 95 mean big-endian, the reversed sequence means little-endian, anything else raises ValueError("Invalid .mo file magic number"). Then read version, string count, original-table offset, translation-table offset as unsigned 4-byte words in that endianness. Each table holds count pairs of (length, offset) words; strings are read at their offsets and decoded as utf-8. Output .po: a "# Converted from .mo file" comment line, an empty msgid/msgstr header pair, three header strings (MIME-Version 1.0, Content-Type text/plain with charset UTF-8, Content-Transfer-Encoding 8bit), a blank line, then one msgid/msgstr pair per table index in order (the two lists zipped without requiring equal lengths), each pair followed by a blank line. Errors print "Error in Python-only conversion {mo}: {e}" and delete the partial .po; original removal and verbose messages behave as in the msgunfmt path.
- process_directory: missing directory -> "Error: Directory not found: {d}" and return; recursive mode uses rglob("*.mo") else a non-recursive glob; none found -> "No .mo files found in {d}"; the converter is chosen by the fallback flag; per-file results are counted and end with "Summary: {s} converted, {f} failed".
- main: -k maps to remove_orig=False. When not --fallback and msgunfmt is absent, print "Warning: 'msgunfmt' not found. Install gettext utilities or use --fallback" plus an install hint line mentioning apt for Debian/Ubuntu and dnf for Fedora/RHEL, then exit 1. A file path converts once (exit 0 on success, 1 on failure); a directory runs process_directory then exits 0; anything else prints "Error: Path does not exist: {p}" and exits 1.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Stdlib only: argparse, fnmatch, os, pathlib, struct, subprocess, sys.

## Known Issues
The fallback writer emits msgid/msgstr payloads verbatim; per PO syntax the payload must escape embedded quote characters, backslashes, and literal newlines, so the fixed behavior escapes those before writing.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import struct
import subprocess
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


def check_msgunfmt() -> bool:
    try:
        subprocess.run(["msgunfmt", "--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False


def mo_to_po(mo_path, remove_orig: bool = True, verbose: bool = False) -> bool:
    mo_path = Path(mo_path)
    if not mo_path.exists():
        print(f"Error: File not found: {mo_path}")
        return False
    if mo_path.suffix != ".mo":
        print(f"Warning: {mo_path} does not have .mo extension, skipping...")
        return False
    po_path = mo_path.with_suffix(".po")
    try:
        with open(po_path, "w", encoding="utf-8") as po_file:
            subprocess.run(["msgunfmt", str(mo_path)], stdout=po_file, stderr=subprocess.PIPE, text=True, check=True)
        if po_path.stat().st_size == 0:
            raise Exception("Generated .po file is empty")
        if verbose:
            print(f"Converted: {mo_path} -> {po_path}")
        if remove_orig:
            mo_path.unlink()
            if verbose:
                print(f"Removed original: {mo_path}")
        return True
    except subprocess.CalledProcessError as e:
        print(f"Error converting {mo_path}: {e.stderr}")
        if po_path.exists():
            po_path.unlink()
        return False
    except Exception as e:
        print(f"Error converting {mo_path}: {e}")
        if po_path.exists():
            po_path.unlink()
        return False


def mo_to_po_python_only(mo_path, remove_orig: bool = True, verbose: bool = False) -> bool:

    mo_path = Path(mo_path)
    po_path = mo_path.with_suffix(".po")
    try:
        with open(mo_path, "rb") as mo_file:
            magic = mo_file.read(4)
            if magic == b"\xde\x12\x04\x95":
                endian = ">"
            elif magic == b"\x95\x04\x12\xde":
                endian = "<"
            else:
                raise ValueError("Invalid .mo file magic number")
            struct.unpack(endian + "I", mo_file.read(4))[0]
            num_strings = struct.unpack(endian + "I", mo_file.read(4))[0]
            orig_table_offset = struct.unpack(endian + "I", mo_file.read(4))[0]
            trans_table_offset = struct.unpack(endian + "I", mo_file.read(4))[0]
            mo_file.seek(orig_table_offset)
            orig_strings = []
            for _ in range(num_strings):
                length = struct.unpack(endian + "I", mo_file.read(4))[0]
                offset = struct.unpack(endian + "I", mo_file.read(4))[0]
                pos = mo_file.tell()
                mo_file.seek(offset)
                string = mo_file.read(length).decode("utf-8")
                mo_file.seek(pos)
                orig_strings.append(string)
            mo_file.seek(trans_table_offset)
            trans_strings = []
            for _ in range(num_strings):
                length = struct.unpack(endian + "I", mo_file.read(4))[0]
                offset = struct.unpack(endian + "I", mo_file.read(4))[0]
                pos = mo_file.tell()
                mo_file.seek(offset)
                string = mo_file.read(length).decode("utf-8")
                mo_file.seek(pos)
                trans_strings.append(string)
        with open(po_path, "w", encoding="utf-8") as po_file:
            po_file.write("# Converted from .mo file\n")
            po_file.write('msgid ""\n')
            po_file.write('msgstr ""\n')
            po_file.write(r'"MIME-Version: 1.0\n"\n')
            po_file.write(r'"Content-Type: text/plain; charset=UTF-8\n"\n')
            po_file.write(r'"Content-Transfer-Encoding: 8bit\n"\n\n')
            for orig, trans in zip(orig_strings, trans_strings, strict=False):
                po_file.write(f'msgid "{orig}"\n')
                po_file.write(f'msgstr "{trans}"\n\n')
        if verbose:
            print(f"Converted (Python-only): {mo_path} -> {po_path}")
        if remove_orig:
            mo_path.unlink()
            if verbose:
                print(f"Removed original: {mo_path}")
        return True
    except Exception as e:
        print(f"Error in Python-only conversion {mo_path}: {e}")
        if po_path.exists():
            po_path.unlink()
        return False


def process_directory(
    directory: Path, recursive: bool = False, remove_orig: bool = True, verbose: bool = False, fallback: bool = False
) -> None:
    directory = Path(directory)
    if not directory.exists():
        print(f"Error: Directory not found: {directory}")
        return
    if recursive:
        mo_files = list(rglob(directory, "*.mo"))
    else:
        mo_files = list(directory.glob("*.mo"))
    if not mo_files:
        print(f"No .mo files found in {directory}")
        return
    converter = mo_to_po if not fallback else mo_to_po_python_only
    success_count = 0
    fail_count = 0
    for mo_file in mo_files:
        if converter(mo_file, remove_orig, verbose):
            success_count += 1
        else:
            fail_count += 1
    print(f"\nSummary: {success_count} converted, {fail_count} failed")


def main():
    parser = argparse.ArgumentParser(
        description="Convert .mo files to .po files in-place",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s file.mo
  %(prog)s -k file.mo
  %(prog)s /path/to/locale/
  %(prog)s -r /usr/share/locale/
  %(prog)s -v -r ./locale/
  %(prog)s --fallback file.mo
        """,
    )
    parser.add_argument("path", help="Path to .mo file or directory containing .mo files")
    parser.add_argument("-k", "--keep", action="store_true", help="Keep original .mo files (don't remove)")
    parser.add_argument("-r", "--recursive", action="store_true", help="Process directories recursively")
    parser.add_argument("-v", "--verbose", action="store_true", help="Show detailed progress messages")
    parser.add_argument(
        "--fallback", action="store_true", help="Use pure Python fallback method (doesn't require gettext utilities)"
    )
    args = parser.parse_args()
    path = Path(args.path)
    remove_orig = not args.keep
    if not args.fallback and not check_msgunfmt():
        print("Warning: 'msgunfmt' not found. Install gettext utilities or use --fallback")
        print("Install with: sudo apt install gettext (Debian/Ubuntu) or sudo dnf install gettext (Fedora/RHEL)")
        sys.exit(1)
    if path.is_file():
        converter = mo_to_po if not args.fallback else mo_to_po_python_only
        success = converter(path, remove_orig, args.verbose)
        sys.exit(0 if success else 1)
    elif path.is_dir():
        process_directory(path, args.recursive, remove_orig, args.verbose, args.fallback)
        sys.exit(0)
    else:
        print(f"Error: Path does not exist: {path}")
        sys.exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
