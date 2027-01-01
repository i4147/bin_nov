#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement cnn.py, a cleanup tool that deletes cache artifacts under the current directory in parallel.

## Interface
- FILE_EXTENSIONS = [".pyc", ".log", ".bak"]
- DIR_NAMES = ["__pycache__", ".ruff_cache", ".mypy_cache"]
- def remove_path(path: Path) -> None: delete one path with reporting.
- def scan_and_remove(base_path: Path): generator of doomed paths.
- def main() -> None; wrapped in raise SystemExit(main()).

## Behavior and invariants
scan_and_remove walks iterdir recursively, swallowing PermissionError per directory. Files whose name ends with any FILE_EXTENSIONS are yielded. Directories named in DIR_NAMES are yielded unless their parent directory is named site-packages: those print "not allowed: PATH" and are skipped, protecting installed packages. All other directories are recursed into. remove_path: files are unlinked with the message "Removed file: NAME"; directories are rmtree'd with "Removed directory: RELATIVE", where the path is shown relative to the cwd when possible (ValueError falls back to the full path); any exception prints "Failed to remove PATH: MESSAGE" without raising. main resolves the cwd and runs remove_path over the generator with a multiprocessing.Pool of cpu_count() workers, the pool imported inside main.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib pathlib, shutil, multiprocessing (from multiprocessing import Pool, cpu_count). No third-party modules.
"""

from __future__ import annotations
from pathlib import Path
import shutil


FILE_EXTENSIONS = [".pyc", ".log", ".bak"]
DIR_NAMES = ["__pycache__", ".ruff_cache", ".mypy_cache"]


def remove_path(path: Path) -> None:
    try:
        if path.is_file():
            path.unlink()
            print(f"Removed file: {path.name}")
        elif path.is_dir():
            shutil.rmtree(path)
            try:
                rel = path.relative_to(Path.cwd())
            except ValueError:
                rel = path
            print(f"Removed directory: {rel}")
    except Exception as e:
        print(f"Failed to remove {path}: {e}")


def scan_and_remove(base_path: Path):
    try:
        for item in base_path.iterdir():
            if item.is_file():
                if any(item.name.endswith(ext) for ext in FILE_EXTENSIONS):
                    yield item
            elif item.is_dir():
                if item.name in DIR_NAMES:
                    if item.parent.name == "site-packages":
                        print(f"not allowed: {item}")
                        continue
                    yield item
                else:
                    yield from scan_and_remove(item)
    except PermissionError:
        pass


def main() -> None:
    from multiprocessing import Pool, cpu_count

    base_path = Path.cwd().resolve()
    with Pool(cpu_count()) as pool:
        pool.map(remove_path, scan_and_remove(base_path))


if __name__ == "__main__":
    raise SystemExit(main())
