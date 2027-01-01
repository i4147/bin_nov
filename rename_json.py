#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Rename PyPI metadata JSON files in the current directory to their package name (NAME.json).

## Interface
def rename_pypi_metadata_files() -> None. Entry: called directly under the main guard. No CLI arguments. Exit 0.

## Behavior
- List the top-level *.json entries of the current directory via os.listdir.
- Per file: parse as UTF-8 JSON. The package name is data["info"]["name"] when both keys exist, else data["name"]; when neither is found print "Warning: Could not find package name in {file}" and leave the file alone.
- When the computed name equals the current name print "Skipping: {file} is already correctly named." and continue.
- Otherwise Path.rename to "{name}.json" and print "Renamed: {old} -> {new}".
- json.JSONDecodeError: "Error: {file} is not a valid JSON file."; any other error: "An error occurred with {file}: {e}". Every per-file failure continues with the remaining files.
- Only names change; contents are untouched and nested directories are ignored.

## Constraints
; from __future__ import annotations; stdlib json, os, pathlib only.
"""

from __future__ import annotations
import json
import os
from pathlib import Path


def rename_pypi_metadata_files() -> None:
    files = [f for f in os.listdir(".") if f.endswith(".json")]
    for filename in files:
        try:
            with Path(filename).open(encoding="utf-8") as f:
                data = json.load(f)
            pkg_name = None
            if "info" in data and "name" in data["info"]:
                pkg_name = data["info"]["name"]
            elif "name" in data:
                pkg_name = data["name"]
            if pkg_name:
                new_name = f"{pkg_name}.json"
                if filename == new_name:
                    print(f"Skipping: {filename} is already correctly named.")
                    continue
                Path(filename).rename(new_name)
                print(f"Renamed: {filename} -> {new_name}")
            else:
                print(f"Warning: Could not find package name in {filename}")
        except json.JSONDecodeError:
            print(f"Error: {filename} is not a valid JSON file.")
        except Exception as e:
            print(f"An error occurred with {filename}: {e}")


if __name__ == "__main__":
    rename_pypi_metadata_files()
