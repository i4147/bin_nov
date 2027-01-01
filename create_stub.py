#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Generate type stubs (.pyi) for Python files with mypy's stubgen, then list files that ended up without a stub.

## Interface
- def process_file(path) -> None: print "processing {name}"; the target stub is the path with suffix .pyi; when it already exists print "[SKIP] {name} (stub already exists)" and return; run ["stubgen", str(path)] with captured output and check=True; success prints "[OK] {name}"; CalledProcessError prints "[ERROR] {name}" followed by the captured stderr indented by two spaces, and continues.
- def main() -> None. Entry: raise SystemExit(main()).
dh: get_files(root, ext=[".py"]), mpf (parallel map).

## Behavior
- File list: sys.argv[1:] paths, else all .py files under the cwd.
- A single file is processed directly then exit 0 with no missing-stub report. Multiple files go through mpf, after which every input whose .pyi is still absent is listed: an empty line, "Files without generated stubs:", then " - {name}" per file.
- Exit 0 regardless of individual stubgen failures.

## Constraints
; from __future__ import annotations; stdlib pathlib, subprocess, sys; dh.get_files and dh.mpf as listed; stubgen (from the mypy package) must be on PATH.
"""

from __future__ import annotations
from pathlib import Path
import subprocess
import sys

from dh import get_files, mpf


def process_file(path) -> None:
    path = Path(path)
    print(f"processing {path.name}")
    stubfile = path.with_suffix(".pyi")
    if stubfile.exists():
        print(f"[SKIP] {path.name} (stub already exists)")
        return
    cmd = ["stubgen", str(path)]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        print(f"[OK] {path.name}")
    except subprocess.CalledProcessError as e:
        print(f"[ERROR] {path.name}")
        print(f"  {e.stderr}")


def main() -> None:
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = [Path(p) for p in args] if args else get_files(cwd, ext=[".py"])
    if len(files) == 1:
        process_file(files[0])
        sys.exit(0)
    mpf(process_file, files)
    stubless = []
    for f in files:
        stubpath = f.with_suffix(".pyi")
        if not stubpath.exists():
            stubless.append(f)
    if stubless:
        print("\nFiles without generated stubs:")
        for k in stubless:
            print(f" - {k.name}")


if __name__ == "__main__":
    raise SystemExit(main())
