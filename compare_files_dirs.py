#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a multi-command file and directory comparison CLI offering line subtraction, common-file moving with prompts, hash-based directory reports, filecmp tree reports, membership diffs, common-line extraction, samefile checks and unified diffs.

## Goal
A merged toolbox of nine subcommands for Termux shells operating on pairs of files or directories, with utf-8 default encodings, sha256 hashing, and dh.atomic_write for generated report files. Each subcommand prints human-readable reports and returns a process exit status.

## Interface
- rglob(root, pattern="*", skip_dirs=None) plus _RGLIB_SKIP_DIRS: the shared scandir-based recursive matcher (symlinks never followed, heavy directories pruned by exact name, slash patterns delegated to pathlib.rglob).
- cprint(*args, **kwargs): dh.cprint when importable, else a plain print fallback.
- _resolve(p: str) -> Path: string.Template substitution of environment variables, then expanduser and resolve.
- _sha256_file(path, chunk_size=65536) -> hex digest reading in chunks; _dir_hashes(root, chunk_size) -> mapping of root-relative posix path to sha256 for every file under root.
- _read_lines_udiffer(path, encoding=None) -> list of lines: explicit encoding when given, else the default open with a utf_16 retry on UnicodeDecodeError.
- Handlers (each takes the argparse Namespace, returns int): cmd_a_b, cmd_compare_move, cmd_compare_dirs, cmd_compare_dirz, cmd_fcmp, cmd_pdif, cmd_pycommon, cmd_same_file, cmd_udiffer; plus main(argv=None) -> int.
- Parser: top-level description Merged file utilities; required subparsers with dest command; each subcommand sets defaults func to its handler and main dispatches args.func(args) returning its status.
  - a-b: positionals first, second; -e/--encoding default utf-8.
  - compare-move: source, target; -c/--common-dir default common; -y/--yes store_true.
  - compare-dirs: source, target; -C/--common-file default common.txt; -Y/--yes store_true; -h/--hash-chunk-size int default 32768.
  - compare-dirz: dir1, dir2; -d/--dir1-output default dir1.txt; -o/--common-output default common.txt; -O/--only-in-dir1-output default only_in_dir1.txt; -H/--hash-chunk-size int default 65536.
  - fcmp: directory; -b/--base default None.
  - pdif: file1, file2; -E/--encoding default utf-8.
  - pycommon: file1, file2; -n/--encoding default utf-8.
  - same-file: file1, file2, no flags.
  - udiffer: first, second; -N/--encoding default None.

## Behavior & Invariants
- a-b: rewrite the first file in place via atomic_write with the given encoding, keeping only lines whose newline-stripped content does not appear anywhere in the second file (second file read as a set).
- compare-move: both directories must exist, with typed error messages and exit 1 otherwise; collect top-level file names present in both; report each with same-size or mismatched-size glyphs; create common-dir under the cwd (exist_ok); unless -y, prompt to move the common files and cancel politely on anything but y; move each source file into the common dir with shutil.move, renaming to name_common1, name_common2 and so on on collisions (reported); per-file failures are collected; the summary lists moved counts, size-mismatch warnings (files still moved), failures, and where the files landed.
- compare-dirs: top-level common file names between source and target; print them, or print no-common-files and exit 1; write the source paths of common files to common-file under the cwd via atomic_write; unless -Y, prompt for deletion from the source directory and proceed only on the literal confirmation; for each common pair delete the source copy when the sha256 hashes match (chunk size from the flag), otherwise report a name-collision warning; finally print the only-in-first list. Note that -h overrides the usual help flag on this subcommand.
- compare-dirz: recursive hash maps of both trees; write three report files (changed, identical, only-in-dir1 relative paths, one per line, newline-joined, via atomic_write) and a completion message naming the three files.
- fcmp: build filecmp.dircmp between base (resolved; default cwd) and the given directory and invoke report_full_closure, which prints the tree report itself.
- pdif: read both files with the given encoding; newline-stripped lines; print each file's line count, the number of lines of each file present in the other (set membership, duplicates counted per occurrence), and the 1-based line numbers of non-member lines in each file; missing files print an error and exit 1.
- pycommon: both files must exist (error plus exit 1); print the lines of file1 that appear in file2, in file1 order, first occurrence only.
- same-file: print the Path.samefile result as True or False (False when either path is missing or on OSError); exit 0 when same, 1 when not.
- udiffer: difflib.unified_diff over both files with fromfile and tofile labels; no output means exit 0, otherwise write the diff lines to stdout and exit 1.
- Exit statuses flow from each handler through main; argparse errors exit 2 as usual.

## Constraints
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`.
- Stdlib: argparse, difflib, filecmp, fnmatch, hashlib, os, pathlib, shutil, string (Template), sys, typing.
- External dh: atomic_write (text mode; the compare-dirs call relies on the default encoding) and cprint behind a guarded import with the print fallback.
- Keep the scandir rglob, the chunked sha256 helpers, and the per-subcommand prompt behavior exactly as specified (input reads stdin).

## Known Issues
- fcmp wraps report_full_closure in print even though the method prints the report itself, so the output ends with a stray None line. Intended behavior: call the report method for its side effect and do not print its return value.
"""

from __future__ import annotations
import argparse
import difflib
import filecmp
from fnmatch import fnmatchcase
import hashlib
import os
from pathlib import Path
import shutil
from string import Template
import sys
from typing import TYPE_CHECKING, Any, Optional

from dh import atomic_write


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


try:
    from dh import cprint
except ImportError:

    def cprint(*args: Any, **kwargs: Any) -> None:
        print(*args, **kwargs)


def _resolve(p: str) -> Path:

    return Path(Template(p).substitute(os.environ)).expanduser().resolve()


def _sha256_file(path: Path, chunk_size: int = 65536) -> str:

    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def _dir_hashes(root: Path, chunk_size: int) -> dict[str, str]:
    result: dict[str, str] = {}
    for v in rglob(root, "*"):
        if v.is_file():
            z = v.relative_to(root)
            result[str(z)] = _sha256_file(v, chunk_size)
    return result


def _read_lines_udiffer(path: str, encoding: Optional[str] = None) -> list[str]:
    if encoding:
        with open(path, encoding=encoding) as f:
            return f.readlines()
    try:
        with open(path) as f:
            return f.readlines()
    except UnicodeDecodeError:
        with open(path, encoding="utf_16") as f:
            return f.readlines()


def cmd_a_b(args: argparse.Namespace) -> int:

    e = Path(args.first)
    f = Path(args.second)
    d = {line.rstrip("\n") for line in f.read_text(encoding=args.encoding).splitlines()}
    c = e.read_text(encoding=args.encoding).splitlines(keepends=True)
    a = [line for line in c if line.rstrip("\n") not in d]
    atomic_write(e, "".join(a), encoding=args.encoding)
    return 0


def cmd_compare_move(args: argparse.Namespace) -> int:

    A = _resolve(args.source)
    B = _resolve(args.target)
    print(f"Source directory (first):{A}")
    print(f"Target directory (second):{B}")
    print("-" * 40)
    if not A.exists():
        print(f"Error:Source directory '{args.source}' (expanded to '{A}') does not exist.")
        return 1
    if not B.exists():
        print(f"Error:Target directory '{args.target}' (expanded to '{B}') does not exist.")
        return 1
    o = Path.cwd() / args.common_dir
    o.mkdir(exist_ok=True)
    print(f"Created/verified directory:{o}")
    g = {f.name for f in A.iterdir() if f.is_file()}
    h = {f.name for f in B.iterdir() if f.is_file()}
    c = g & h
    if not c:
        print("\nNo files found that exist in both directories.")
        return 0
    print(f"\nFound {len(c)} file(s) that exist in BOTH directories:")
    for u in sorted(c):
        l = (A / u).stat().st_size
        n = (B / u).stat().st_size
        p = "✓" if l == n else "⚠"
        print(f"  {p} {u} (source:{l} bytes,target:{n} bytes)")
    print("\n" + "=" * 40)
    if not args.yes:
        x = input(f"Move these {len(c)} common file(s) from source to '{o}'? (y/n):").lower()
        if x != "y":
            print("Operation cancelled.")
            return 0
    j = 0
    d: list[str] = []
    b: list[str] = []
    for u in sorted(c):
        k = A / u
        s = o / u
        m = B / u
        if k.stat().st_size != m.stat().st_size:
            b.append(u)
        if s.exists():
            D = s.stem
            F = s.suffix
            y = 1
            while s.exists():
                v = f"{D}_common{y}{F}"
                s = o / v
                y += 1
            print(f"\n  Note:'{u}' will be renamed to '{s.name}' to avoid conflict")
        try:
            shutil.move(str(k), str(s))
            print(f"  ✓ Moved:{u}->{s.name}")
            j += 1
        except Exception as e:
            print(f"  ✗ Error moving {u}:{e}")
            d.append(u)
    print("\n" + "=" * 40)
    print(f"Summary:Successfully moved {j} of {len(c)} common file(s)")
    if b:
        print(f"\n⚠ Warning:{len(b)} file(s) had different sizes in source vs target:")
        for u in b:
            print(f"-{u}")
        print("  (Files were still moved,but verify they are correct versions)")
    if d:
        print(f"\nFailed to move {len(d)} file(s):")
        for u in d:
            print(f"-{u}")
    if j > 0:
        print(f"\nMoved common files are located in:{o}")
        print(f"Note:These files still exist in the target directory:{B}")
    return 0


def cmd_compare_dirs(args: argparse.Namespace) -> int:

    K = Path.cwd()
    E = args.source.strip()
    F = args.target.strip()
    B = Path(E).expanduser() if "~" in E else Path(E)
    y = Path(F).expanduser() if "~" in F else Path(F)
    u = [p.name for p in B.glob("*") if p.is_file()]
    w = [p.name for p in y.glob("*") if p.exists() and p.is_file()]
    r = [B.resolve() / p for p in u if p in w]
    s = {str(B.resolve() / p): str(y.resolve() / p) for p in u if p in w}
    if r:
        for k in r:
            print(f"-{k}")
    else:
        print("no common files")
        return 1
    a = [p for p in u if p not in w]
    g = K / args.common_file
    atomic_write(g, "\n".join([str(p) for p in r]))
    if not args.yes:
        J = input(f"delete from {E}  ? ")
    else:
        J = "y"
    if J == "y":
        for k, v in s.items():
            if _sha256_file(Path(k), args.hash_chunk_size) == _sha256_file(Path(v), args.hash_chunk_size):
                print(f"the files are identical \n{k}\n{v}")
                Path(k).unlink()
            else:
                print(f"similar name filed:\n{k}\n{v}\n")
    cprint("only in first")
    for p in a:
        print(p)
    return 0


def cmd_compare_dirz(args: argparse.Namespace) -> int:

    t = Path(args.dir1)
    u = Path(args.dir2)
    w = _dir_hashes(t, args.hash_chunk_size)
    x = _dir_hashes(u, args.hash_chunk_size)
    m: list[str] = []
    o: list[str] = []
    c: list[str] = []
    for l, B in w.items():
        if l not in x:
            c.append(l)
        elif x[l] == B:
            o.append(l)
        else:
            m.append(l)
    atomic_write(Path(args.dir1_output), "\n".join(m), encoding="utf-8")
    atomic_write(Path(args.common_output), "\n".join(o), encoding="utf-8")
    atomic_write(Path(args.only_in_dir1_output), "\n".join(c), encoding="utf-8")
    print("Comparison complete. See dir1.txt,common.txt,only_in_dir1.txt")
    return 0


def cmd_fcmp(args: argparse.Namespace) -> int:

    base = Path(args.base).resolve() if args.base else Path.cwd()
    target = Path(args.directory)
    c = filecmp.dircmp(base, target)
    print(c.report_full_closure())
    return 0


def cmd_pdif(args: argparse.Namespace) -> int:

    h = args.file1
    j = args.file2
    try:
        with Path(h).open("r", encoding=args.encoding) as n, Path(j).open("r", encoding=args.encoding) as o:
            f = n.readlines()
            g = o.readlines()
    except FileNotFoundError as e:
        print(f"Error:{e}")
        return 1
    f = [l.rstrip("\n") for l in f]
    g = [l.rstrip("\n") for l in g]
    c: list[int] = []
    d: list[int] = []
    b = 0
    for i, l in enumerate(f):
        if l not in g:
            c.append(i + 1)
    for i, l in enumerate(g):
        if l not in f:
            d.append(i + 1)
    for l in f:
        if l in g:
            b += 1
    print(f"{h} :{len(f)}")
    print(f"{j} :{len(g)}")
    print(f"common:{b}")
    print(f"Number of different lines in File 1:{len(c)}")
    if c:
        print(f"Line numbers:{c}")
    print(f"Number of different lines in File 2:{len(d)}")
    if d:
        print(f"Line numbers:{d}")
    return 0


def cmd_pycommon(args: argparse.Namespace) -> int:

    g = Path(args.file1)
    h = Path(args.file2)
    if not g.exists() or not h.exists():
        print("Error:One or both files do not exist.")
        return 1
    with g.open("r", encoding=args.encoding) as m:
        f = {j.strip("\n") for j in m}
    e: list[str] = []
    k: set[str] = set()
    with h.open("r", encoding=args.encoding) as n:
        for j in n:
            b = j.strip("\n")
            if b in f and b not in k:
                e.append(b)
                k.add(b)
                print(b)
    return 0


def cmd_same_file(args: argparse.Namespace) -> int:

    try:
        result = Path(args.file1).samefile(args.file2)
    except FileNotFoundError:
        result = False
    except OSError as e:
        print(f"error:{e}", file=sys.stderr)
        result = False
    print(result)
    return 0 if result else 1


def cmd_udiffer(args: argparse.Namespace) -> int:

    j = _read_lines_udiffer(args.first, args.encoding)
    h = _read_lines_udiffer(args.second, args.encoding)
    i = list(difflib.unified_diff(j, h, fromfile=args.first, tofile=args.second))
    if i:
        sys.stdout.writelines(i)
        return 1
    return 0


def main(argv: Optional[list[str]] = None) -> int:

    parser = argparse.ArgumentParser(description="Merged file utilities.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("a-b")
    p.add_argument("first")
    p.add_argument("second")
    p.add_argument("-e", "--encoding", default="utf-8")
    p.set_defaults(func=cmd_a_b)
    p = sub.add_parser("compare-move")
    p.add_argument("source")
    p.add_argument("target")
    p.add_argument("-c", "--common-dir", default="common")
    p.add_argument("-y", "--yes", action="store_true")
    p.set_defaults(func=cmd_compare_move)
    p = sub.add_parser("compare-dirs")
    p.add_argument("source")
    p.add_argument("target")
    p.add_argument("-C", "--common-file", default="common.txt")
    p.add_argument("-Y", "--yes", action="store_true")
    p.add_argument("-h", "--hash-chunk-size", type=int, default=32768)
    p.set_defaults(func=cmd_compare_dirs)
    p = sub.add_parser("compare-dirz")
    p.add_argument("dir1")
    p.add_argument("dir2")
    p.add_argument("-d", "--dir1-output", default="dir1.txt")
    p.add_argument("-o", "--common-output", default="common.txt")
    p.add_argument("-O", "--only-in-dir1-output", default="only_in_dir1.txt")
    p.add_argument("-H", "--hash-chunk-size", type=int, default=65536)
    p.set_defaults(func=cmd_compare_dirz)
    p = sub.add_parser("fcmp")
    p.add_argument("directory")
    p.add_argument("-b", "--base", default=None)
    p.set_defaults(func=cmd_fcmp)
    p = sub.add_parser("pdif")
    p.add_argument("file1")
    p.add_argument("file2")
    p.add_argument("-E", "--encoding", default="utf-8")
    p.set_defaults(func=cmd_pdif)
    p = sub.add_parser("pycommon")
    p.add_argument("file1")
    p.add_argument("file2")
    p.add_argument("-n", "--encoding", default="utf-8")
    p.set_defaults(func=cmd_pycommon)
    p = sub.add_parser("same-file")
    p.add_argument("file1")
    p.add_argument("file2")
    p.set_defaults(func=cmd_same_file)
    p = sub.add_parser("udiffer")
    p.add_argument("first")
    p.add_argument("second")
    p.add_argument("-N", "--encoding", default=None)
    p.set_defaults(func=cmd_udiffer)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
