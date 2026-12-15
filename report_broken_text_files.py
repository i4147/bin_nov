#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations

import json
import multiprocessing as mp
import pathlib


def is_binary(file_path: str) -> bool:
    """
    Checks if a file contains binary data by looking for null bytes
    in the first 1024 bytes.
    """
    try:
        with open(file_path, "rb") as f:
            chunk = f.read(1024)
            if b"\x00" in chunk:
                return True
            # Also check if it can be decoded as utf-8
            chunk.decode("utf-8")
            return False
    except UnicodeDecodeError:
        return True
    except Exception:
        return False


def check_file(file_path: str) -> str | None:
    """
    Wrapper for the pool to return the relative path if the file is binary.
    """
    if is_binary(file_path):
        return str(file_path.relative_to("."))
    return None


def main() -> None:
    root = pathlib.Path(".")
    # Define text extensions to check
    text_extensions = {".txt", ".py", ".md", ".json", ".csv", ".xml", ".html", ".css", ".js"}

    files_to_check = []

    # Recursively gather files, skipping symlinks and .git directories
    for path in root.rglob("*"):
        if path.is_symlink():
            continue
        if ".git" in path.parts:
            continue
        if path.is_file() and path.suffix.lower() in text_extensions:
            files_to_check.append(path)

    # Process files using a multiprocessing pool
    with mp.Pool(processes=mp.cpu_count()) as pool:
        results = pool.map(check_file, files_to_check)

    # Filter out None values
    binary_text_files = [r for r in results if r is not None]

    # Report to console
    if binary_text_files:
        print("Files with text extensions containing binary content:")
        for file in binary_text_files:
            print(file)
    else:
        print("No binary files with text extensions found.")

    # Save to JSON report
    with open("binary_report.json", "w", encoding="utf-8") as f:
        json.dump(binary_text_files, f, indent=4)

    print(f"\nReport saved to binary_report.json. Found {len(binary_text_files)} files.")


if __name__ == "__main__":
    raise SystemExit(main())
