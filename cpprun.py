#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement cpprun.py, a Termux-friendly C/C++ runner that compiles a source file with the first available clang/gcc-family compiler and executes the binary with the caller's stdio, using the sh library to drive subprocesses.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`; module docstring stating usage `cpprun <file.c|file.cpp|file.cc> [args...]` and that sh comes from pip. NOTE: no `from __future__ import annotations` in this module. Stdlib os/pathlib/stat/sys plus third-party sh, imported locally inside the functions.

Constants: `COMPILERS` maps extensions to (preferred compiler, fallback tuple): .c to clang with (clang, gcc); .cpp, .cc, .cxx to clang++ with (clang++, g++).

Functions:
- `_pick_compiler(candidates)` — return the first candidate for which sh.which finds an executable, else None.
- `cpp_run(*args)` — returns an int status. No arguments prints `Usage: cpprun <file.c|file.cpp|file.cc> [args...]` and returns 1. Resolve the first argument with expanduser; missing file prints `Error: <path> not found` to stderr, returns 1. Unknown lowercase extension prints `Error: unsupported extension '<ext>'. Expected one of: <comma-joined keys>` to stderr, returns 1. Pick a compiler; none found prints `Error: no compiler found. Run: pkg install clang` to stderr, returns 1. Build the executable in TMPDIR or <PREFIX>/tmp (PREFIX default /data/data/com.termux/files/usr), created with parents; name it after the source stem. Compile with the chosen std flag (-std=c17 for C, -std=c++17 otherwise) plus -Wall -Wextra -O2, source, -o executable, with the sh command wired to sys.stdout/sys.stderr; sh.ErrorReturnCode returns its exit code, sh.CommandNotFound prints `Error: <compiler> not found on PATH` to stderr and returns 1. Add user/group/other execute bits to the binary, run it as an sh Command with the remaining args and inherited stdin/stdout/stderr; ErrorReturnCode returns its exit code, KeyboardInterrupt returns 130; success returns 0.

## Behavior
Entry: main guard `sys.exit(cpp_run(*sys.argv[1:]))`.
"""

import os
from pathlib import Path
import stat
import sys


COMPILERS = {
    ".c": ("clang", ("clang", "gcc")),
    ".cpp": ("clang++", ("clang++", "g++")),
    ".cc": ("clang++", ("clang++", "g++")),
    ".cxx": ("clang++", ("clang++", "g++")),
}


def _pick_compiler(candidates):
    import sh

    for c in candidates:
        if sh.which(c):
            return c
    return None


def cpp_run(*args):
    import sh

    if not args:
        print("Usage: cpprun <file.c|file.cpp|file.cc> [args...]")
        return 1

    src = Path(args[0]).expanduser().resolve()
    if not src.is_file():
        print(f"Error: {src} not found", file=sys.stderr)
        return 1

    ext = src.suffix.lower()
    if ext not in COMPILERS:
        print(f"Error: unsupported extension '{ext}'. Expected one of: {', '.join(COMPILERS)}", file=sys.stderr)
        return 1

    preferred, fallbacks = COMPILERS[ext]
    compiler_name = _pick_compiler((preferred, *fallbacks))
    if compiler_name is None:
        print("Error: no compiler found. Run: pkg install clang", file=sys.stderr)
        return 1

    tmpdir = Path(
        os.environ.get("TMPDIR") or f"{os.environ.get('PREFIX', '/data/data/com.termux/files/usr')}/tmp" or Path.home()
    )
    tmpdir.mkdir(parents=True, exist_ok=True)
    exe = tmpdir / src.stem

    std_flag = "-std=c17" if ext == ".c" else "-std=c++17"
    compiler = sh.Command(compiler_name)
    try:
        compiler(std_flag, "-Wall", "-Wextra", "-O2", str(src), "-o", str(exe), _out=sys.stdout, _err=sys.stderr)
    except sh.ErrorReturnCode as e:
        return e.exit_code
    except sh.CommandNotFound:
        print(f"Error: {compiler_name} not found on PATH", file=sys.stderr)
        return 1

    exe.chmod(exe.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    try:
        prog = sh.Command(str(exe))
        prog(*args[1:], _in=sys.stdin, _out=sys.stdout, _err=sys.stderr)
    except sh.ErrorReturnCode as e:
        return e.exit_code
    except KeyboardInterrupt:
        return 130

    return 0


if __name__ == "__main__":
    sys.exit(cpp_run(*sys.argv[1:]))
