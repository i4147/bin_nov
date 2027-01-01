#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an environment snapshotter that categorizes every installed distribution as editable, pure-Python, or compiled, and writes them as a structured requirements.txt.

## Goal

Inventory the current Python environment via importlib.metadata, classify each distribution into three buckets (editable installs, pure-Python wheels, packages containing compiled binaries), and write a commented, sectioned requirements.txt in the current directory that could be replayed with pip. Termux/Android CLI; importable.

## Interface

- get_site_packages_dirs() -> set[Path]: the resolved sysconfig paths for "purelib" and "platlib" (skipping any that resolve to nothing).
- is_editable_install(dist: importlib.metadata.Distribution, dist_path: Path, site_dirs: set[Path]) -> bool: a distribution whose located base path lies outside every standard site-packages directory counts as editable. Otherwise, when the distribution's "direct_url.json" metadata parses as JSON and its dir_info.editable flag is truthy (PEP 660), it is editable too. Any exception in the metadata read is swallowed and yields False.
- is_pure_package(dist: importlib.metadata.Distribution) -> bool: when the distribution's "WHEEL" metadata contains a line starting with "root-is-purelib:" (case-insensitive), the answer is whether that line contains "true" (case-insensitive), decided immediately. Absent or unreadable WHEEL metadata falls through to a file scan: any packaged file with suffix .so, .pyd, .dylib, or .dll (case-insensitive) makes the package non-pure; otherwise it is pure.
- main() -> None: iterate importlib.metadata.distributions(); skip distributions whose locate_file("") is falsy. For each: resolve the located base path to dist_path, take the name from metadata["Name"] and the version from dist.version. Classification order: editable first, then pure, then the remainder. Bucket lines are:
  - editable: "-e {parent directory of dist_path}  # {name}=={version}" (a pip-installable local path requirement annotated with the pin);
  - pure and not_pure: "{name}=={version}".
  Each bucket is sorted case-insensitively. The output file is requirements.txt in the current directory, written atomically (dh.atomic_write, UTF-8) with exactly this layout: line "# editable", then the editable lines or "# No packages found" when empty, a blank line; "# pure" section likewise; "# not pure" section likewise (no trailing blank after it), with one final newline terminating the file. Console output: "Successfully generated categorized file: {absolute path}" then "-> Editable: {n} | Pure: {n} | Not Pure: {n}". Entry point: raise SystemExit(main()) under the main guard.

## Behavior & Invariants

- Classification is per-distribution and independent; one unreadable metadata file never aborts the scan.
- Editable entries preserve the real on-disk location so the generated file can reinstall them; pinned entries use the canonical name==version form.
- The generated file always contains all three section headers, with placeholder comments for empty sections, making it diff-stable.
- A package with binary extensions is never classified pure even if its WHEEL tag suggests purelib, and vice versa the WHEEL decision short-circuits the file scan.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: importlib.metadata, json, pathlib, sysconfig, typing. Third-party: dh (atomic_write(path, text, encoding=...) replacing files atomically).
- No argparse; no command-line options; output file name fixed to requirements.txt.
"""

from __future__ import annotations
import importlib.metadata
import json
from pathlib import Path
import sysconfig
from typing import TYPE_CHECKING

from dh import atomic_write


def get_site_packages_dirs() -> set[Path]:
    """Retrieves all standard site-packages paths for the current environment."""

    paths = set()
    for path_type in ("purelib", "platlib"):
        path_str = sysconfig.get_path(path_type)
        if path_str:
            paths.add(Path(path_str).resolve())
    return paths


def is_editable_install(dist: importlib.metadata.Distribution, dist_path: Path, site_dirs: set[Path]) -> bool:
    """Determines if a package is an editable installation."""

    # Check if the code path lives outside of standard site-packages directories
    if not any(dist_path.is_relative_to(s_dir) for s_dir in site_dirs):
        return True

    # Fallback: Check if PEP 660 direct_url.json explicitly marks it as an editable project
    try:
        direct_url_content = dist.read_text("direct_url.json")
        if direct_url_content:
            data = json.loads(direct_url_content)
            if data.get("dir_info", {}).get("editable", False):
                return True
    except Exception:
        pass

    return False


def is_pure_package(dist: importlib.metadata.Distribution) -> bool:
    """Determines if a package is pure Python or contains binary compilation wheels."""

    try:
        wheel_content = dist.read_text("WHEEL")
        if wheel_content:
            for line in wheel_content.splitlines():
                if line.lower().startswith("root-is-purelib:"):
                    return "true" in line.lower()
    except Exception:
        pass

    if dist.files:
        binary_extensions = {".so", ".pyd", ".dylib", ".dll"}
        for file_ref in dist.files:
            if Path(file_ref).suffix.lower() in binary_extensions:
                return False

    return True


def main() -> None:

    site_dirs = get_site_packages_dirs()

    # Storage bucket for each target category
    segments = {"editable": [], "pure": [], "not_pure": []}

    for dist in importlib.metadata.distributions():
        if not dist.locate_file(""):
            continue

        dist_path = Path(str(dist.locate_file(""))).resolve()
        pkg_name = dist.metadata["Name"]
        pkg_version = dist.version
        pkg_format = f"{pkg_name}=={pkg_version}"

        # 1. Evaluate Segment: Editable Layouts
        if is_editable_install(dist, dist_path, site_dirs):
            # Attempt to output as an installable pip local path requirement if editable path is known
            segments["editable"].append(f"-e {dist_path.parent}  # {pkg_name}=={pkg_version}")

        # 2. Evaluate Segment: Pure Python Wheels
        elif is_pure_package(dist):
            segments["pure"].append(pkg_format)

        # 3. Evaluate Segment: Compiled / Platform C-Extensions
        else:
            segments["not_pure"].append(pkg_format)

    # Sort each individual segment alphabetically
    for key in segments:
        segments[key].sort(key=str.lower)

    # Build the structured requirements.txt string contents
    output_lines = []

    output_lines.append("# editable")
    output_lines.extend(segments["editable"] or ["# No packages found"])
    output_lines.append("")  # Blank spacer newline

    output_lines.append("# pure")
    output_lines.extend(segments["pure"] or ["# No packages found"])
    output_lines.append("")

    output_lines.append("# not pure")
    output_lines.extend(segments["not_pure"] or ["# No packages found"])

    # Write out block to file
    output_file = Path("requirements.txt")
    atomic_write(output_file, "\n".join(output_lines) + "\n", encoding="utf-8")

    print(f"Successfully generated categorized file: {output_file.resolve()}")
    print(
        f"-> Editable: {len(segments['editable'])} | Pure: {len(segments['pure'])} | Not Pure: {len(segments['not_pure'])}"
    )


if __name__ == "__main__":
    raise SystemExit(main())
