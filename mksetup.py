#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement mksetup.py, a Termux script that regenerates a setup.py from an unpacked wheel's .dist-info directory.

## Goal
Read the METADATA file (RFC 822 headers) and entry_points.txt from the single *.dist-info directory in the target folder and emit a runnable setuptools setup.py capturing name, version, description, dependencies, extras, entry points, and classifiers.

## Interface
- generate_setup(base_dir: str = ".") -> None
No other public functions; the main guard calls generate_setup(".").

## Behavior & Invariants
- Locate dist-info directories with glob "*.dist-info" under base_dir; none found raises FileNotFoundError("No .dist-info directory found in the current folder."); the first match is used.
- METADATA is split at the first blank line: headers parsed with email.parser.HeaderParser, the remainder becomes the long description (stripped, empty when absent).
- Extracted fields with defaults: Name "unknown-package", Version "0.0.0", Summary, Author, Author-email, Home-page, License, Requires-Python (empty strings when missing), plus all Classifier values.
- Requires-Dist entries split on the "; extra ==" marker: the marker's left side (stripped) goes to install_requires; the right side is stripped of quotes and any further environment-marker text to name the extra, grouped into extras_require; entries without the marker go to install_requires.
- entry_points.txt, when present, is parsed with configparser; each section maps to a list of "key = value" strings.
- The generated setup.py imports setup and find_packages from setuptools and calls setup with all fields as repr'd literals; long_description_content_type defaults to "text/markdown"; packages uses find_packages(exclude=["*.dist-info", "*.data"]) with include_package_data True; install_requires, extras_require, entry_points, and classifiers are formatted with pprint.pformat(indent=8).
- Output goes to base_dir/setup.py; print "Successfully generated <path> for <name> (<version>)".

## Constraints
Termux shebang; from __future__ import annotations; stdlib only (configparser, email.parser.HeaderParser, glob, os, pprint).
"""

from __future__ import annotations
import configparser
from email.parser import HeaderParser
import glob
import os
import pprint


def generate_setup(base_dir: str = ".") -> None:
    # 1. Locate the .dist-info directory

    dist_info_dirs = glob.glob(os.path.join(base_dir, "*.dist-info"))
    if not dist_info_dirs:
        msg = "No .dist-info directory found in the current folder."
        raise FileNotFoundError(msg)
    dist_info = dist_info_dirs[0]

    # 2. Parse the METADATA file (uses RFC 822 email header format)
    metadata_path = os.path.join(dist_info, "METADATA")
    with open(metadata_path, "r", encoding="utf-8") as f:
        raw_meta = f.read()

    # Split headers from the long description (separated by a blank line)
    parts = raw_meta.split("\n\n", 1)
    headers = HeaderParser().parsestr(parts[0])
    long_description = parts[1].strip() if len(parts) > 1 else ""

    # 3. Extract core fields
    name = headers.get("Name", "unknown-package")
    version = headers.get("Version", "0.0.0")
    summary = headers.get("Summary", "")
    author = headers.get("Author", "")
    author_email = headers.get("Author-email", "")
    url = headers.get("Home-page", "")
    license_name = headers.get("License", "")
    python_requires = headers.get("Requires-Python", "")
    classifiers = headers.get_all("Classifier") or []

    # 4. Separate standard dependencies from optional extras
    install_requires = []
    extras_require = {}
    for req in headers.get_all("Requires-Dist") or []:
        if "; extra ==" in req:
            pkg_part, extra_part = req.split("; extra ==", 1)
            # Clean up quotes and potential additional environment markers
            extra_name = extra_part.strip().strip("'\"").split(";")[0].strip("'\" ")
            extras_require.setdefault(extra_name, []).append(pkg_part.strip())
        else:
            install_requires.append(req.strip())

    # 5. Parse entry_points.txt (for CLI commands / plugins)
    entry_points = {}
    ep_path = os.path.join(dist_info, "entry_points.txt")
    if os.path.exists(ep_path):
        config = configparser.ConfigParser()
        config.read(ep_path, encoding="utf-8")
        for section in config.sections():
            entry_points[section] = [f"{k} = {v}" for k, v in config.items(section)]

    # 6. Format and write setup.py
    setup_code = f"""from setuptools import setup, find_packages

setup(
    name={name!r},
    version={version!r},
    description={summary!r},
    long_description={long_description!r},
    long_description_content_type={headers.get("Description-Content-Type", "text/markdown")!r},
    author={author!r},
    author_email={author_email!r},
    url={url!r},
    license={license_name!r},
    packages=find_packages(exclude=["*.dist-info", "*.data"]),
    include_package_data=True,
    python_requires={python_requires!r},
    install_requires={pprint.pformat(install_requires, indent=8)},
    extras_require={pprint.pformat(extras_require, indent=8)},
    entry_points={pprint.pformat(entry_points, indent=8)},
    classifiers={pprint.pformat(classifiers, indent=8)},
)
"""

    output_path = os.path.join(base_dir, "setup.py")
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(setup_code)

    print(f"Successfully generated {output_path} for {name} ({version})")


if __name__ == "__main__":
    generate_setup(".")
