#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement crun.py, a Termux tool that finds every .c and .cpp file under the current directory, compiles each with clang or clang++ in parallel, and prints the resulting size change of the working tree.

## Interface
- def get_filez(root_dir: str | Path): generator of paths. When root is not a directory, yield it unchanged. Otherwise os.walk topdown=True, pruning directory entries for which dh.should_skip is true or whose resolved path was already visited (symlink-loop protection), and yielding each file path that dh.should_skip does not reject.
- def process_file(path): compile one file; return truthy on success.
- def main() -> None; wrapped in raise SystemExit(main()).

## Behavior and invariants
main snapshots the total size of the cwd with dh.gsz, collects from get_filez the regular files with suffix .c or .cpp, runs process_file over them via dh.mpf (process pool over a list), then prints dh.fsz of the difference between the before and after directory sizes. process_file: a nonexistent path returns False; .c files compile with "clang SRC -o TARGET" and .cpp files with "clang++ SRC -o TARGET", TARGET being path.with_suffix(""); the command runs through the device helper returning (rc, stdout, stderr), the captured text is printed, and the return code is returned.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib os.walk and pathlib; dh.fsz (human-readable size), dh.gsz, dh.mpf, dh.should_skip.

## Known Issues
The buggy version calls an undefined run_command, which raises NameError at runtime. The fixed implementation runs the compile through dh.runcmd(cmd: list[str], show_output: bool = False) -> (rc, stdout, stderr), passing the two-element command list.
"""

from __future__ import annotations
from os import walk as os_walk
from pathlib import Path

from dh import fsz, gsz, mpf, runcmd, should_skip


def get_filez(root_dir: str | Path):

    visited_dirs: set[Path] = set()
    root_dir = Path(root_dir)
    if root_dir.is_dir():
        for dirpath, dirnames, filenames in os_walk(root_dir, topdown=True):
            base_path = Path(dirpath)
            for dirname in list(dirnames):
                full_path = base_path / dirname
                resolved_path = full_path.resolve()
                if should_skip(full_path) or resolved_path in visited_dirs:
                    dirnames.remove(dirname)
                visited_dirs.add(resolved_path)
            for filename in filenames:
                path = Path(dirpath) / filename
                if not should_skip(path):
                    yield path
    else:
        yield root_dir


def process_file(path):
    path = Path(path)
    if not path.exists():
        return False
    if path.suffix == ".c":
        cmd = ["clang", str(path), "-o", str(path.with_suffix(""))]
    if path.suffix == ".cpp":
        cmd = ["clang++", str(path), "-o", str(path.with_suffix(""))]
    ret, txt, _err = runcmd(cmd)
    print(txt)
    return ret


def main() -> None:
    cwd = Path().cwd()
    start_size = gsz(cwd)
    files = []
    for path in get_filez(cwd):
        if path.is_file() and path.suffix in {".c", ".cpp"}:
            files.append(path)
    mpf(process_file, files)
    print(f"{fsz(start_size - gsz(cwd))}")


if __name__ == "__main__":
    raise SystemExit(main())
