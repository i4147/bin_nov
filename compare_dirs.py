#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a two-directory top-level file comparison CLI with optional deletion of duplicated files.

## Interface
- get_sha256(path: str | Path) -> str: stream the file in CHUNK_SIZE = 32768 byte chunks and return the sha256 hexdigest.
- write_shell_copy(script_path: Path, src_root: Path, dst_root: Path, only_dirs, only_files) -> None: write a /bin/sh script starting with the shebang line; for each sorted directory a "mkdir -p" line with the quoted destination; for each sorted file one combined "mkdir -p <quoted parent> && cp -a <quoted source> <quoted destination>" line on its own line, all paths shlex.quoted; then chmod the script adding user, group and other execute bits.
- main() -> None. Uses dh.cprint for a highlighted label line.

## Behavior & Invariants
Two positional directory arguments from sys.argv, stripped; arguments containing a tilde are expanduser'd. Compare top-level file names via glob("*") on both directories. Common names: print each as "  - <path in dir1>", or print "no common files" and exit 1. Write the common dir1 paths newline-joined to common.txt in the cwd. Prompt "delete from <dir1>  ? " via input(); on the exact answer "y": for every common pair with equal sha256 print "the files are identical" plus both paths and unlink the dir1 copy; pairs with differing content print "similar name filed:" plus both paths and keep both. Finally cprint "only in first" and list the names present only in dir1.

## Known Issues
write_shell_copy is public API but never invoked by main; keep it implemented and exported. The original crashes with IndexError when fewer than two arguments are given; a correct implementation requires exactly two arguments.

## Constraints
; from __future__ import annotations; stdlib hashlib/pathlib/shlex/stat/sys; external dh.cprint(text, color=...).
"""

from __future__ import annotations
from hashlib import sha256
from pathlib import Path
import shlex
import stat
import sys

from dh import cprint


CHUNK_SIZE = 32768


def get_sha256(path: str | Path) -> str:
    path = Path(path)
    h = sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(CHUNK_SIZE), b""):
            h.update(chunk)
    return h.hexdigest()


def write_shell_copy(script_path: Path, src_root: Path, dst_root: Path, only_dirs, only_files) -> None:
    with script_path.open("w", encoding="utf-8") as sh:
        sh.write("#!/bin/sh\n")
        for d in sorted(only_dirs):
            dst_dir = dst_root / d
            sh.write(f"mkdir -p {shlex.quote(str(dst_dir))}\n")
        for f in sorted(only_files):
            dst_file = dst_root / f
            src_file = src_root / f
            parent = dst_file.parent
            sh.write(f"""mkdir -p {shlex.quote(str(parent))} && cp -a {shlex.quote(str(src_file))} {shlex.quote(str(dst_file))}
""")
    st = script_path.stat()
    script_path.chmod(st.st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def main() -> None:
    cwd = Path.cwd()
    dir1 = sys.argv[1].strip()
    dir2 = sys.argv[2].strip()
    first = Path(dir1).expanduser() if "~" in dir1 else Path(dir1)
    second = Path(dir2).expanduser() if "~" in dir2 else Path(dir2)
    f_files = [p.name for p in first.glob("*") if p.is_file()]
    [p.name for p in first.glob("*") if p.is_dir()]
    s_files = [p.name for p in second.glob("*") if p.exists() and p.is_file()]
    [p.name for p in second.glob("*") if p.is_dir()]
    common1 = [(Path(dir1).resolve() / p) for p in f_files if p in s_files]
    common2 = {str(Path(dir1).resolve() / p): str(Path(dir2).resolve() / p) for p in f_files if p in s_files}
    if common1:
        for k in common1:
            print(f"  - {k}")
    else:
        print("no common files")
        sys.exit(1)
    only_files_first = [p for p in f_files if p not in s_files]
    [p for p in s_files if p not in f_files]
    common_txt = cwd / "common.txt"
    common_txt.write_text("\n".join([str(p) for p in common1]))
    ans = input(f"delete from {dir1}  ? ")
    if ans == "y":
        for k, v in common2.items():
            if get_sha256(k) == get_sha256(v):
                print(f"the files are identical \n{k}\n{v}")
                Path(k).unlink()
            else:
                print(f"similar name filed:\n{k}\n{v}\n")
    cprint("only in first")
    for p in only_files_first:
        print(p)


if __name__ == "__main__":
    raise SystemExit(main())
