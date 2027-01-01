#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Strip the shebang first line from Python files, in parallel, reporting bytes saved.

## Interface
- MAX_QUEUE = 16 (module constant bounding uncollected worker futures).
- def process_file(path) -> None: read the file as UTF-8; when the first line starts with #!/ (a shebang), rewrite the file without that first line and print "{name} updated."; files without a shebang and all read or write errors are silently ignored (bare exception pass).
- def main() -> None: imports multiprocessing.get_context inside; before = dh.gsz(cwd); the file list comes from sys.argv[1:] paths or dh.get_files(cwd, ext=[".py"]); process in a spawn-context Pool of 8 workers with a deque holding at most MAX_QUEUE pending results, collecting as it goes; then print "space saved: {fsz(before - gsz(cwd))}".
Entry: raise SystemExit(main()).

## Behavior
Empty files and unreadable files are no-ops. The rewrite joins the remaining lines with newlines, so a trailing newline at the end of the file is not preserved after stripping. Exit 0.

## Constraints
; from __future__ import annotations; stdlib collections.deque, pathlib, sys, multiprocessing (inside main); dh.fsz, dh.get_files, dh.gsz as described. The spawn context and the bounded deque pattern are part of the design to keep.
"""

from __future__ import annotations
from collections import deque
from pathlib import Path
import sys

from dh import fsz, get_files, gsz


MAX_QUEUE = 16


def process_file(path) -> None:
    path = Path(path)
    try:
        content = path.read_text(encoding="utf-8")
        lines = content.splitlines()
        new_lines = []
        if lines[0].startswith("#!/"):
            new_lines = lines[1:]
            content = "\n".join(new_lines)
            path.write_text(content, encoding="utf-8")
            print(f"{path.name} updated.")
            return
        return
    except Exception:
        pass


def main() -> None:
    from multiprocessing import get_context

    cwd = Path.cwd()
    before = gsz(cwd)
    args = sys.argv[1:]
    files = [Path(arg) for arg in args] if args else get_files(cwd, ext=[".py"])
    with get_context("spawn").Pool(8) as pool:
        pending = deque()
        for f in files:
            pending.append(pool.apply_async(process_file, (f,)))
            if len(pending) > MAX_QUEUE:
                pending.popleft().get()
        while pending:
            pending.popleft().get()
    diffsize = before - gsz(cwd)
    print(f"space saved: {fsz(diffsize)}")


if __name__ == "__main__":
    raise SystemExit(main())
