#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement ereport.py, a script that runs a fixed battery of Python analysis tools over every .py file in the current directory and saves one JSON report per file under report/.

## Goal
For each .py file in the cwd (excluding the script itself), run mypy, ruff, ty, pyrefly and pylint, capture results, and write a structured JSON report into a report subdirectory.

## Interface
- TOOLS: module-level dict preserving insertion order, mapping tool name to the argument list run before the target file: mypy with --ignore-missing-imports; ruff check --fix --unsafe-fixes; ty check; pyrefly check; pylint --errors-only.
- execute_tool(cmd_base: list[str], target_file: Path) -> dict: run one tool on one file and return a result dict.
- analyze_file(py_file: Path, report_dir: Path) -> None: build and save one report.
- main() -> None: directory scan and driver.

## Behavior and Invariants
- execute_tool: if shutil.which finds no executable for cmd_base[0], return status skipped with an error message naming the missing executable. Otherwise run cmd_base plus the file path via subprocess (capture, text, no check); on success return exit_code, has_errors (exit code nonzero), and output equal to stdout plus stderr stripped, or No output. when empty. Any exception returns status error with the exception text.
- analyze_file: print Processing: <file name>; report JSON contains filename, resolved filepath string, and a tools object keyed in TOOLS order; save as report_dir / <file stem>.json with indent 2 and print the saved path.
- main: create report/ in the cwd (exist_ok); select sorted top-level .py files excluding the script's own name; with none, print No .py files found in current directory. and return; otherwise announce the count and destination, process each file in order, then print a completion line.

## Constraints
Shebang: Termux env python. No __future__ import. Stdlib only: json, pathlib, shutil, subprocess. No external dependencies; tools missing from PATH are skipped, never fatal. Keep the module-level TOOLS constant exactly as listed.

## Known Issues
The original entry wrapped the exit value in a second SystemExit, forcing exit status 1; exit with main's return value directly.
"""

import json
from pathlib import Path
import shutil
import subprocess


TOOLS = {
    "mypy": ["mypy", "--ignore-missing-imports"],
    "ruff": ["ruff", "check", "--fix", "--unsafe-fixes"],
    "ty": ["ty", "check"],
    "pyrefly": ["pyrefly", "check"],
    "pylint": ["pylint", "--errors-only"],
}


def execute_tool(cmd_base: list[str], target_file: Path) -> dict:
    tool_name = cmd_base[0]

    if shutil.which(tool_name) is None:
        return {"status": "skipped", "error": f"Executable '{tool_name}' not found in PATH."}

    cmd = cmd_base + [str(target_file)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        combined_output = (proc.stdout + proc.stderr).strip()
        return {
            "exit_code": proc.returncode,
            "has_errors": proc.returncode != 0,
            "output": combined_output if combined_output else "No output.",
        }
    except Exception as exc:
        return {"status": "error", "error": str(exc)}


def analyze_file(py_file: Path, report_dir: Path) -> None:
    print(f"Processing: {py_file.name}")
    report_data = {"filename": py_file.name, "filepath": str(py_file.resolve()), "tools": {}}

    for tool_name, cmd_base in TOOLS.items():
        report_data["tools"][tool_name] = execute_tool(cmd_base, py_file)

    output_json = report_dir / f"{py_file.stem}.json"
    output_json.write_text(json.dumps(report_data, indent=2), encoding="utf-8")
    print(f"  -> Report saved: {output_json}")


def main() -> None:
    current_dir = Path.cwd()
    report_dir = current_dir / "report"
    report_dir.mkdir(exist_ok=True)

    script_name = Path(__file__).name

    py_files = sorted([f for f in current_dir.iterdir() if f.is_file() and f.suffix == ".py" and f.name != script_name])

    if not py_files:
        print("No .py files found in current directory.")
        return

    print(f"Found {len(py_files)} Python file(s). Generating reports in '{report_dir.name}/'...\n")
    for py_file in py_files:
        analyze_file(py_file, report_dir)

    print("\nCompleted analysis for all files.")


if __name__ == "__main__":
    raise SystemExit(main())
