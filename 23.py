#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement 23.py, a parallel code-quality driver that runs ruff check --fix and ruff format over every Python file under the current directory using a multiprocessing pool.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`; stdlib: collections (deque), multiprocessing (Lock, Pool), pathlib, sys; device-side helper libs: `from dh import runcmd` (runcmd(cmd list, show_output bool) returns (rc, stdout, stderr)) and `from fastwalk import walk_files` (recursive file-path generator under root).

Constants: `MAX_WORKERS` = 8; `print_lock` = a multiprocessing Lock.

Functions:
- `is_python_file(path: Path) -> bool` — True when the suffix is .py; for extension-less files, read the first 64 bytes and return True only when both the string python and a hash-bang appear in that head (unreadable files return False).
- `process_file(path: str | Path) -> None` — print `[OK] <file name>` immediately. Run `ruff check --fix --unsafe-fixes --line-length 120 --quiet <path>` with output shown, then `ruff format --config /data/data/com.termux/files/home/.config/ruff/ruff.toml <path>`. Collect report blocks: when the check run failed or produced stderr, a header `--- Issues fixing <name> ---` followed by stderr then stdout as available; when the format run failed or produced stderr, a header `--- Issues formatting <name> ---` followed by stderr. Emit collected blocks under print_lock with a flushed stdout.
- `get_all_files(cwd)` — list of Paths from walk_files(cwd) that are files and pass is_python_file.
- `main() -> None`.

## Behavior
main walks the cwd; with no Python files print `no file found.` and return. Otherwise create a Pool with MAX_WORKERS processes and submit files with apply_async, keeping a bounded pending deque of results: once more than 32 are pending, pop the oldest and block on its get(); drain the remaining results the same way at the end, then close and join the pool. Entry: main guard `raise SystemExit(main())`.

## Known Issues
The source referenced deque without importing it, raising NameError on any run with files. The fixed implementation must import deque from collections.
"""

from __future__ import annotations
from multiprocessing import Lock, Pool
from pathlib import Path
import sys

from dh import runcmd
from collections import deque
from fastwalk import walk_files


MAX_WORKERS = 8
print_lock = Lock()


def is_python_file(path: Path) -> bool:
    if path.suffix == ".py":
        return True
    if path.suffix == "":
        try:
            with Path(path).open("rb") as f:
                head = f.read(64)
                if b"python" in head and b"#!" in head:
                    return True
        except Exception:
            return False
    return False


def process_file(path: str | Path) -> None:
    path = Path(path)
    print(f"[OK] {path.name}")
    cmd = ["ruff", "check", "--fix", "--unsafe-fixes", "--line-length", "120", "--quiet", str(path)]
    rc_check, out_check, err_check = runcmd(cmd, show_output=True)
    format_cmd = ["ruff", "format", "--config", "/data/data/com.termux/files/home/.config/ruff/ruff.toml", str(path)]
    rc_fmt, _out_fmt, err_fmt = runcmd(format_cmd, show_output=True)
    output = []
    if rc_check != 0 or err_check.strip():
        output.append(f"--- Issues fixing {path.name} ---")
        if err_check.strip():
            output.append(err_check.strip())
        if out_check.strip():
            output.append(out_check.strip())
    if rc_fmt != 0 or err_fmt.strip():
        output.append(f"--- Issues formatting {path.name} ---")
        if err_fmt.strip():
            output.append(err_fmt.strip())
    if output:
        with print_lock:
            print("\n".join(output))
            sys.stdout.flush()


def get_all_files(cwd: Path):
    py_files = []
    for pth in walk_files(cwd):
        path = Path(pth)
        if path.is_file() and is_python_file(path):
            py_files.append(path)
    return py_files


def main() -> None:
    cwd = Path.cwd()
    files = get_all_files(cwd)
    if not files:
        print("no file found.")
        return
    pool = Pool(processes=MAX_WORKERS)
    pending = deque()
    for f in files:
        pending.append(pool.apply_async(process_file, (f,)))
        if len(pending) > 32:
            pending.popleft().get()
    while pending:
        pending.popleft().get()
    pool.close()
    pool.join()


if __name__ == "__main__":
    raise SystemExit(main())
