#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement tgzr.py, a script that archives a directory into a .tar.gz next to it and then deletes the original contents concurrently.

## Interface
- Module constant _WORKERS: int = 8.
- def _remove_item(path: Path) -> None: shutil.rmtree for directories that are not symlinks; unlink for everything else (files and symlinks).
- def remove_items_fast(items: Iterable[Path]) -> None: delete the items with a multiprocessing.Pool of _WORKERS processes; an empty list returns immediately; submit one apply_async per item and call get() on every result so worker exceptions propagate.
- def compress_and_cleanup(root: Path = Path()) -> None: the entry point (default root is the current directory).

## Behavior and invariants
Resolve root. Write root.parent / (root.name + ".tar.gz") with tarfile mode w:gz, adding the whole root tree under arcname root.name; print "Creating archive: PATH" before and "Archive created. Removing original files..." after. Then delete every direct child of root except any entry whose resolved path equals the archive path, using remove_items_fast, and print "Cleanup complete.". The archive always lives beside the root, never inside it, and is written completely before any deletion starts, so a failure mid-archiving leaves the tree intact.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib collections.abc.Iterable, pathlib, shutil, with tarfile and multiprocessing imported inside the functions that use them. No third-party modules. Runs under the main guard calling compress_and_cleanup() with no argument, no SystemExit wrapper, no exit-code override.
"""

from __future__ import annotations
from collections.abc import Iterable
from pathlib import Path
import shutil


_WORKERS: int = 8


def _remove_item(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()


def remove_items_fast(items: Iterable[Path]) -> None:
    import multiprocessing

    item_list: list[Path] = list(items)
    if not item_list:
        return

    with multiprocessing.Pool(processes=_WORKERS) as pool:
        async_results = [pool.apply_async(_remove_item, (item,)) for item in item_list]
        for result in async_results:
            result.get()


def compress_and_cleanup(root: Path = Path()) -> None:
    import tarfile

    root = root.resolve()
    archive_name: str = f"{root.name}.tar.gz"
    archive_path: Path = root.parent / archive_name

    print(f"Creating archive: {archive_path}")
    with tarfile.open(archive_path, "w:gz") as tar:
        tar.add(root, arcname=root.name)

    print("Archive created. Removing original files...")
    items: list[Path] = [item for item in root.iterdir() if item.resolve() != archive_path]
    remove_items_fast(items)
    print("Cleanup complete.")


if __name__ == "__main__":
    compress_and_cleanup()
