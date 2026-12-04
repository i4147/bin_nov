#!/data/data/com.termux/files/usr/bin/env python
"""
Remove the shebang line from Python files. Deletes the first line when it starts with #!/ and rewrites the files in a spawn-based pool, printing the space that was freed.

Usage:
    rmshebang [files ...]

Examples:
    $ rmshebang pkg/ Runs as a script (python rmshebang.py) in the directory it should act on; the module can also be imported.

"""

from __future__ import annotations
from pathlib import Path
from typing import TYPE_CHECKING


MAX_QUEUE: int = 16


def process_file(path: Path) -> None:
    from dh import atomic_write

    path = Path(path)
    try:
        content = path.read_text(encoding="utf-8")
        lines = content.splitlines()
        new_lines = []
        if lines[0].startswith("#!/"):
            new_lines = lines[1:]
            content = "\n".join(new_lines)
            atomic_write(path, content, encoding="utf-8")
            print(f"{path.name} updated.")
            return
        return
    except Exception:
        pass


def main() -> None:
    from collections import deque
    from multiprocessing import get_context
    import sys

    from dh import fsz, get_files, gsz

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
