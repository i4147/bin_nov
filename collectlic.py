#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement collectlic.py, a tool that concatenates the contents of every file whose name contains "license" (case-insensitive) under the current directory into a single file on shared storage.

## Interface
- EXCLUDE_DIRS = {".git"}
- OUTPUT_FILE = Path("/sdcard/all2.txt")
- def read_file(path: Path) -> str | None: read as UTF-8 with errors ignored; any failure returns None.
- def collect_files(root: Path): recursive generator; a PermissionError on a directory ends that branch silently. Yields files whose lowercased name contains "license", skipping the output file itself (comparison on resolved paths) and not descending into directories named .git.
- def build_all_txt(root_path: str) -> None.

## Behavior and invariants
build_all_txt collects the file list, prints "Found N files", creates /sdcard with parents and exist_ok, then writes each readable file's content, separating consecutive contents with three newline characters (two blank lines) but not after the last file; unreadable files print "Skipping unreadable file: PATH" and are omitted. Every included file prints "Added: PATH". Finish with an empty line then "Finished: /sdcard/all2.txt created.". Entry point: build_all_txt(".") under the main guard, no SystemExit wrapper.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib pathlib only; no third-party modules. The default target is the Android shared-storage path, so Termux storage permission is assumed.
"""

from __future__ import annotations
from pathlib import Path


EXCLUDE_DIRS = {".git"}
OUTPUT_FILE = Path("/sdcard/all2.txt")


def read_file(path: Path) -> str | None:
    try:
        with path.open(encoding="utf-8", errors="ignore") as f:
            return f.read()
    except Exception:
        return None


def collect_files(root: Path):
    try:
        for item in root.iterdir():
            if item.is_dir():
                if item.name not in EXCLUDE_DIRS:
                    yield from collect_files(item)
            elif item.is_file():
                if item.resolve() == OUTPUT_FILE.resolve():
                    continue
                if "license" in item.name.lower():
                    yield item
    except PermissionError:
        pass


def build_all_txt(root_path: str) -> None:
    root = Path(root_path)
    files = list(collect_files(root))
    print(f"Found {len(files)} files")
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_FILE.open("w", encoding="utf-8") as out:
        for i, path in enumerate(files, 1):
            content = read_file(path)
            if content is None:
                print(f"Skipping unreadable file: {path}")
                continue
            out.write(content)
            if i != len(files):
                out.write("\n\n\n")
            print(f"Added: {path}")
    print(f"\nFinished: {OUTPUT_FILE} created.")


if __name__ == "__main__":
    build_all_txt(".")
