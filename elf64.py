#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a recursive 64-bit ELF binary finder that scans a directory tree with pyelftools in parallel, prints a detail block per hit, and can delete the found binaries.

## Goal
find_elf64 DIRECTORY [-r] [-L]: walk the tree, pre-filter with a binary test, parse each binary with ELFFile, and report every 64-bit ELF with its size, type, machine, endianness and entry point. Optional removal runs in the main process. Designed for Termux storage sweeps.

## Interface
- Constants: _RGLIB_SKIP_DIRS, the heavy-directory prune set (VCS dirs, __pycache__, caches, venvs, node_modules, dist, build, target, IDE dirs, __pypackages__, .gradle); WORKERS = 8; ELF_TYPES mapping e_type codes to labels (ET_NONE no file type, ET_REL relocatable object, ET_EXEC executable, ET_DYN shared object / PIE, ET_CORE core dump); ELF_MACHINES mapping e_machine codes to labels (EM_386 x86, EM_X86_64 x86-64, EM_ARM ARM, EM_AARCH64 AArch64, EM_RISCV RISC-V, EM_MIPS MIPS, EM_PPC PowerPC, EM_PPC64 PowerPC64, EM_S390 S/390, EM_IA_64 IA-64); unknown codes fall back to the raw header value.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: the shared scandir recursive fnmatch walk; never follows symlinks; prunes skip_dirs by default; slash patterns delegate to Path.rglob.
- analyze_file(path: Path) -> dict | None: non-binary files (dh.is_binary) and unreadable ones yield None; open rb and construct ELFFile; elfclass other than 64 yields None; success yields a dict with keys path (string), size (bytes), type (ELF_TYPES label), machine (ELF_MACHINES label), endianness (little or big) and entry (lowercase hex string prefixed 0x); ELFError, OSError, PermissionError and KeyError yield None.
- iter_files(root: Path, follow_symlinks: bool = False) -> Iterator[Path]: rglob "*" entries that are files; symlinks skipped unless requested.
- scan(root: Path, follow_symlinks: bool = False) -> Iterator[dict]: multiprocessing Pool of WORKERS, imap_unordered with chunksize 1, yielding non-None results.
- parse_args(argv: list[str] | None = None) -> argparse.Namespace: description "Recursively find 64-bit ELF binaries.", ArgumentDefaultsHelpFormatter; positional directory (nargs ?, default ".", type Path); -r/--remove store_true ("delete each 64-bit ELF binary that is found"); -L/--follow-symlinks store_true ("follow symlinks during traversal").
- main(argv: list[str] | None = None) -> int; entry raises SystemExit(main()).

## Behavior & Invariants
- A non-directory root returns 1 silently.
- Each hit prints a numbered block: the path relative to the root (absolute when outside it), then indented Path, Size with comma thousands grouping, Type, Machine, Endianness, Entry; with -r the file is unlinked in the main process, printing "-> Removed" or "-> Failed to remove: {e}" to stderr; a blank line follows each block.
- A final "Found {N} 64-bit ELF binary/binaries." line prints only when N is above zero; KeyboardInterrupt prints "Interrupted by user." to stderr and returns 130; the normal return is 0.
- pyelftools imports (ELFError from elftools.common.exceptions, ELFFile from elftools.elf.elffile) happen inside analyze_file; multiprocessing inside scan.

## Known Issues
-L is accepted but the shared walker excludes every symlink, so it currently has no effect; the intended behavior is that with -L symlinked files and directories are followed.

## Constraints
Shebang line: #!/data/data/com.termux/files/usr/bin/env python. Must include from __future__ import annotations. Stdlib: argparse, fnmatch, os, pathlib, sys, typing. Third-party: dh (is_binary(path) -> bool, accepts strings) and elftools (pyelftools) with the two imports above.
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
