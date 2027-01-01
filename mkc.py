#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Compile a C or C++ source file with clang/clang++ and strip the resulting binary.

## Interface
def compile_file(source_path: str) -> None. No argparse; sys.argv[1] is the source file. Entry: with no arguments print "Usage: python mkc.py <file.c or file.cpp>" to stderr and exit 1; otherwise compile_file(sys.argv[1]).

## Behavior
- Missing source: "Error: {path} not found" on stderr, exit 1.
- Suffix .c selects clang; .cpp selects clang++; anything else: "Error: unsupported file type {suffix}" on stderr, exit 1.
- The output binary is the source stem in the current directory.
- Compile with check=True and captured text output; on success print "Compiled {source} -> {output}", then run strip on the binary (check=True, captured) and print "Stripped {output}".
- CalledProcessError from either step: print "Error: Compilation failed" to stderr plus the captured stderr when present, exit 1.

## Constraints
; from __future__ import annotations; stdlib pathlib, subprocess, sys only. clang, clang++ and strip are external Termux tools assumed on PATH. Exit status is 0 only when both compile and strip succeed.
"""

from __future__ import annotations
from pathlib import Path
import subprocess
import sys


def compile_file(source_path: str) -> None:
    source = Path(source_path)
    if not source.exists():
        print(f"Error: {source_path} not found", file=sys.stderr)
        sys.exit(1)
    if source.suffix == ".c":
        compiler = "clang"
    elif source.suffix == ".cpp":
        compiler = "clang++"
    else:
        print(f"Error: unsupported file type {source.suffix}", file=sys.stderr)
        sys.exit(1)
    output = source.stem
    compile_cmd = [compiler, str(source), "-o", output]
    try:
        result = subprocess.run(compile_cmd, check=True, capture_output=True, text=True)
        print(f"Compiled {source_path} → {output}")
        strip_cmd = ["strip", output]
        subprocess.run(strip_cmd, check=True, capture_output=True)
        print(f"Stripped {output}")
    except subprocess.CalledProcessError as e:
        print("Error: Compilation failed", file=sys.stderr)
        if e.stderr:
            print(e.stderr, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python mkc.py <file.c or file.cpp>", file=sys.stderr)
        sys.exit(1)
    compile_file(sys.argv[1])
