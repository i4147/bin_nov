#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement rufbin.py, a script that detects Python files in the current directory and formats each with ruff.

## Goal
Pick likely Python files among the cwd's immediate files (by shebang, Python content markers, or .py suffix), run ruff format on each, and tally successes and failures.

## Interface
- is_python_file(path: Path): heuristic detector.
- format_with_ruff(path: Path) -> tuple[bool, str]: formats one file; (True, empty string) on success, (False, reason) otherwise.
- main() -> None: driver.
Script entry: run main() and exit with its return.

## Behavior and Invariants
- is_python_file reads at most the first 1024 characters as UTF-8 ignoring decode errors. A shebang start followed by python anywhere in that text is positive. Otherwise any of these lowercase markers in the text is positive: def with space, class with space, import with space, from with space, async def, the main guard idiom, print call, raise with space, try colon, except with space, __init__. Otherwise positive only when the suffix equals .py case-insensitively. Any read error yields False.
- format_with_ruff runs ruff format <path> with captured text output, no shell, and a 30 second timeout. Zero exit is success. TimeoutExpired yields the failure reason Timeout (30s); a missing ruff executable yields ruff not installed or not in PATH; other exceptions yield their text. Failures carry the stripped stderr.
- main iterates cwd.iterdir() keeping existing files that pass is_python_file; an empty selection returns immediately. Each file is formatted in order; successes and failures are counted and failure messages collected as <file name>: <reason>. The function performs the pass silently apart from the internal tallies (no per-file printing).

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib: pathlib, subprocess. External tool invoked as a subprocess: ruff, with the exact subcommand format and 30 second timeout above. Keep the three-function split.

## Known Issues
The original entry wrapped the exit value in a second SystemExit, forcing exit status 1; exit with main's return directly.
"""

from __future__ import annotations
from pathlib import Path
import subprocess


def is_python_file(path: Path):
    try:
        with Path(path).open("r", encoding="utf-8", errors="ignore") as f:
            content = f.read(1024)
        if content.startswith("#!") and "python" in content.lower():
            return True
        python_indicators = [
            "def ",
            "class ",
            "import ",
            "from ",
            "async def",
            "if __name__ ==",
            "print(",
            "raise ",
            "try:",
            "except ",
            "__init__",
        ]
        content_lower = content.lower()
        for indicator in python_indicators:
            if indicator in content_lower:
                return True
        return path.suffix.lower() == ".py"
    except:
        return False


def format_with_ruff(path: Path):
    try:
        result = subprocess.run(["ruff", "format", str(path)], check=False, capture_output=True, text=True, timeout=30)
        if not result.returncode:
            return True, ""
        return False, result.stderr.strip()
    except subprocess.TimeoutExpired:
        return False, "Timeout (30s)"
    except FileNotFoundError:
        return False, "ruff not installed or not in PATH"
    except Exception as e:
        return False, str(e)


def main() -> None:
    cwd = Path()
    python_files = [item for item in cwd.iterdir() if item.is_file() and is_python_file(item)]
    if not python_files:
        return
    for _f in python_files:
        pass
    success_count = 0
    error_count = 0
    errors = []
    for path in python_files:
        success, error_msg = format_with_ruff(path)
        if success:
            success_count += 1
        else:
            error_count += 1
            errors.append(f"{path.name}: {error_msg}")
    if errors:
        for _error in errors:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
