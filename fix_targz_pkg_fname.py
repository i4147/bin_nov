#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an sdist renamer: derive the canonical Name-Version from a .tar.gz package archive and rename the file to <Name>-<Version>.tar.gz.

## Interface
- get_metadata_from_tar(tar_path) -> tuple[name, version] | tuple[None, None]: open with tarfile in r:gz mode (tarfile may be imported locally). An empty archive gives (None, None). top_dir is the first path segment of the first member. Priority 1: read <top_dir>/PKG-INFO then <top_dir>/METADATA decoded utf-8 errors=ignore and parse the "Name:" and "Version:" header lines (multiline matching, values stripped); both present returns them. Priority 2: <top_dir>/setup.py, setup.cfg, pyproject.toml in that order; parse quoted name= and version= assignments and return once both are known. Priority 3: parse top_dir itself as a name followed by a dash and a version starting with a digit. Otherwise (None, None).
- rename_tar_files(directory): non-recursive directory.glob("*.tar.gz"). Per file: no metadata prints "ERROR: Could not determine name/version for <file>"; a target identical to the current name does nothing; an existing target prints "SKIP: <old> -> <new> (already exists)"; otherwise rename and print "RENAMED: <old> -> <new>".
- Main guard: optional argv[1] target directory, default ".".

## Known Issues
In the setup-file fallback the source references the name and version variables even when only one regex matched, which can raise NameError; the correct behavior is to require both matches, treating a missing one as absent, and continue to the next fallback when incomplete.

## Constraints
 (no future import in this module); stdlib pathlib/re/tarfile/sys, with tarfile and sys imported locally being acceptable.
"""

from pathlib import Path
import re


def get_metadata_from_tar(tar_path):
    import tarfile

    with tarfile.open(tar_path, "r:gz") as tar:
        members = tar.getmembers()
        if not members:
            return None, None
        top_dir = members[0].name.split("/")[0]
        for meta_name in ["PKG-INFO", "METADATA"]:
            try:
                member = tar.getmember(f"{top_dir}/{meta_name}")
                content = tar.extractfile(member).read().decode("utf-8", errors="ignore")
                name = re.search(r"^Name:\s*(.+)$", content, re.MULTILINE)
                version = re.search(r"^Version:\s*(.+)$", content, re.MULTILINE)
                if name and version:
                    return name.group(1).strip(), version.group(1).strip()
            except KeyError:
                continue
        for fallback in ["setup.py", "setup.cfg", "pyproject.toml"]:
            try:
                member = tar.getmember(f"{top_dir}/{fallback}")
                content = tar.extractfile(member).read().decode("utf-8", errors="ignore")
                name_match = re.search(r"name\s*=\s*['\"]([^'\"]+)['\"]", content)
                version_match = re.search(r"version\s*=\s*['\"]([^'\"]+)['\"]", content)
                if name_match:
                    name = name_match.group(1)
                if version_match:
                    version = version_match.group(1)
                if name and version:
                    return name, version
            except KeyError:
                continue
        match = re.match(r"^(.+)-(\d[^-]*)$", top_dir)
        if match:
            return match.group(1), match.group(2)
    return None, None


def rename_tar_files(directory):
    directory = Path(directory)
    tar_files = list(directory.glob("*.tar.gz"))
    for tar_path in tar_files:
        name, version = get_metadata_from_tar(tar_path)
        if name and version:
            new_name = f"{name}-{version}.tar.gz"
            new_path = directory / new_name
            if new_path != tar_path:
                if new_path.exists():
                    print(f"SKIP: {tar_path.name} -> {new_name} (already exists)")
                else:
                    tar_path.rename(new_path)
                    print(f"RENAMED: {tar_path.name} -> {new_name}")
        else:
            print(f"ERROR: Could not determine name/version for {tar_path.name}")


if __name__ == "__main__":
    import sys

    target_dir = sys.argv[1] if len(sys.argv) > 1 else "."
    rename_tar_files(target_dir)
