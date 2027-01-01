#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement reqmaker.py, a CLI that runs pip check, extracts missing dependencies, prints who requires them, and saves the missing package names into requirements.txt.

## Goal
Diagnose a broken environment: parse the output of python -m pip check into missing-dependency records, print a sorted report of each missing package and the packages that require it, and overwrite ./requirements.txt with the sorted missing package names.

## Interface
- REQ = Path("requirements.txt") (module constant).
- BLACKLIST: module constant set of packages never reported: pydantic-core, h5py, jiter, jupyter-server-ydoc, scipy, rpds-py, nh3, pandas, torch, torchvision, scikit-learn, pynacl, gensim, spacy, torchaudio, selenium, jupyter-ydoc, tensorflow.
- save_to_req(packages) -> None: writes newline-joined names plus one trailing newline to REQ.
- run_pip_check(): stdout of pip check, or empty string on failure.
- parse_pip_check(output): defaultdict(list) mapping missing package to list of requirers.
- format_deptree(missing_deps) -> None: report printer.
- main() -> None: driver.
Script entry: run main() and exit with its return.

## Behavior and Invariants
- run_pip_check executes [sys.executable, -m, pip, check] with captured text output; CalledProcessError returns its stdout (stripped) or empty string when stdout is absent.
- Parsing matches lines of the shape: a package token, arbitrary text, the word requires, a missing package name, a comma, and the phrase which is not installed ending the line; the missing name is skipped when blacklisted, else appended to its requirer's list.
- format_deptree: nothing missing prints No missing dependencies found.; otherwise prints a required packages: header then one line per package in sorted order, "  - <pkg> --> <sorted unique requirers, comma separated>".
- main: empty pip check output prints No output from `pip check`. Are you in a virtual environment? and returns without writing. Otherwise parse, report, and save sorted missing keys (possibly empty, still written).

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib: collections, pathlib, re, subprocess, sys. No external dependencies. Keep the exact constant names and the five-function split.

## Spec Gaps
None.
"""

from __future__ import annotations
from collections import defaultdict
from pathlib import Path
import re
import subprocess
import sys


REQ = Path("requirements.txt")
BLACKLIST = {
    "pydantic-core",
    "h5py",
    "jiter",
    "jupyter-server-ydoc",
    "scipy",
    "rpds-py",
    "nh3",
    "pandas",
    "torch",
    "torchvision",
    "scikit-learn",
    "pynacl",
    "gensim",
    "spacy",
    "torchaudio",
    "selenium",
    "jupyter-ydoc",
    "tensorflow",
}


def save_to_req(packages) -> None:
    REQ.write_text("\n".join(packages) + "\n", encoding="utf-8")


def run_pip_check():
    try:
        result = subprocess.run([sys.executable, "-m", "pip", "check"], capture_output=True, text=True, check=True)
        return result.stdout.strip()
    except subprocess.CalledProcessError as e:
        return e.stdout.strip() if e.stdout else ""


def parse_pip_check(output):
    pattern = re.compile(r"^(\S+)\s+.*requires\s+([^,]+),\s+which is not installed\.$", re.MULTILINE)
    missing_deps = defaultdict(list)
    for line in output.splitlines():
        match = pattern.match(line.strip())
        if match:
            requirer = match.group(1)
            missing_pkg = match.group(2).strip()
            if missing_pkg in BLACKLIST:
                continue
            missing_deps[missing_pkg].append(requirer)
    return missing_deps


def format_deptree(missing_deps) -> None:
    if not missing_deps:
        print("No missing dependencies found.")
        return
    print("required packages:")
    for pkg, requirers in sorted(missing_deps.items()):
        unique_requirers = sorted(set(requirers))
        requirers_str = ", ".join(unique_requirers)
        print(f"  - {pkg} --> {requirers_str}")


def main() -> None:
    output = run_pip_check()
    if not output:
        print("No output from `pip check`. Are you in a virtual environment?")
        return
    missing_deps = parse_pip_check(output)
    format_deptree(missing_deps)
    save_to_req(sorted(missing_deps.keys()))


if __name__ == "__main__":
    raise SystemExit(main())
