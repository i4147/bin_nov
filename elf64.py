#!/data/data/com.termux/files/usr/bin/env python
"""
find_elf64.py - Recursively detect 64-bit ELF binaries.

Features:
  * Uses pyelftools for robust ELF parsing.
  * Uses binaryornot to quickly skip text files.
  * Uses pathlib for filesystem operations.
  * Parallel scan via multiprocessing.Pool.imap_unordered (8 workers).
  * Optional -r flag to remove found files (executed in main process).

Usage:
  python3 find_elf64.py [directory] [-r|--remove]

"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
from typing import Iterator

from dh import is_binary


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


WORKERS = 8

ELF_TYPES = {
    "ET_NONE": "no file type",
    "ET_REL": "relocatable object",
    "ET_EXEC": "executable",
    "ET_DYN": "shared object / PIE",
    "ET_CORE": "core dump",
}

ELF_MACHINES = {
    "EM_386": "x86",
    "EM_X86_64": "x86-64",
    "EM_ARM": "ARM",
    "EM_AARCH64": "AArch64",
    "EM_RISCV": "RISC-V",
    "EM_MIPS": "MIPS",
    "EM_PPC": "PowerPC",
    "EM_PPC64": "PowerPC64",
    "EM_S390": "S/390",
    "EM_IA_64": "IA-64",
}


def analyze_file(path: Path) -> dict | None:

    from elftools.common.exceptions import ELFError
    from elftools.elf.elffile import ELFFile

    try:
        if not is_binary(str(path)):
            return None
    except (OSError, PermissionError):
        return None

    try:
        with path.open("rb") as f:
            elf = ELFFile(f)

            if elf.elfclass != 64:
                return None

            info = {
                "path": str(path),
                "size": path.stat().st_size,
                "type": ELF_TYPES.get(elf.header["e_type"], elf.header["e_type"]),
                "machine": ELF_MACHINES.get(elf.header["e_machine"], elf.header["e_machine"]),
                "endianness": "little" if elf.little_endian else "big",
                "entry": f"0x{elf.header['e_entry']:x}",
            }
            return info
    except (ELFError, OSError, PermissionError, KeyError):
        return None


def iter_files(root: Path, follow_symlinks: bool = False) -> Iterator[Path]:
    for path in rglob(root, "*"):
        if not path.is_file():
            continue
        if path.is_symlink() and not follow_symlinks:
            continue
        yield path


def scan(root: Path, follow_symlinks: bool = False) -> Iterator[dict]:
    import multiprocessing as mp

    paths = iter_files(root, follow_symlinks=follow_symlinks)

    with mp.Pool(processes=WORKERS) as pool:
        for result in pool.imap_unordered(analyze_file, paths, chunksize=1):
            if result is not None:
                yield result


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Recursively find 64-bit ELF binaries.", formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    parser.add_argument("directory", nargs="?", default=".", type=Path, help="directory to scan")
    parser.add_argument("-r", "--remove", action="store_true", help="delete each 64-bit ELF binary that is found")
    parser.add_argument("-L", "--follow-symlinks", action="store_true", help="follow symlinks during traversal")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    root: Path = args.directory.resolve()
    if not root.is_dir():
        return 1

    count = 0
    try:
        for info in scan(root, follow_symlinks=args.follow_symlinks):
            count += 1
            path = Path(info["path"])

            try:
                display = path.relative_to(root)
            except ValueError:
                display = path

            print(f"[{count}] {display}")
            print(f"    Path:       {path}")
            print(f"    Size:       {info['size']:,} bytes")
            print(f"    Type:       {info['type']}")
            print(f"    Machine:    {info['machine']}")
            print(f"    Endianness: {info['endianness']}")
            print(f"    Entry:      {info['entry']}")

            if args.remove:
                try:
                    path.unlink()
                    print("    -> Removed")
                except OSError as e:
                    print(f"    -> Failed to remove: {e}", file=sys.stderr)

            print()
    except KeyboardInterrupt:
        print("\nInterrupted by user.", file=sys.stderr)
        return 130
    if count:
        print(f"Found {count} 64-bit ELF binary/binaries.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
