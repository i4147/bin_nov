#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement felopy.py, a Termux CLI wrapper that runs the external felo superagent command, extracts fenced Python code blocks from its output, and saves them as a timestamped Python file.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, docstring mentioning usage `felopy [--timeout SECONDS] QUERY ...`, stdlib argparse/datetime/os/pathlib/re/subprocess/sys only.

Constants: `SAVE_DIR` = Path("~/tmp/apps").expanduser().

Functions:
- `extract_code_blocks(text: str) -> list[str]` — find all fenced blocks via a DOTALL regex for triple-backtick fences optionally tagged python; if none found, retry with a generic fence regex; return each block's inner text stripped.
- `main() -> None`.

## Behavior
argparse: description "Run felo superagent and save returned code as a Python file."; flag `-t/--timeout` type int default 300, help "Timeout in seconds for the felo command (default: 300)"; positional `query` nargs +, help "Query string to pass to felo superagent". Join query words with spaces. Build command: `felo superagent --timeout <timeout> --query <query>`; print `[wrapper] Running: <joined command>` to stderr; run it with capture_output and text mode. Combine stdout, a newline, and stderr as the searched text. If no blocks found: print `[wrapper] No code blocks found in felo output.` to stderr, echo the full felo output between `---- felo output ----` and `---------------------` banner lines to stderr, and exit with status 1. Otherwise join blocks with a blank-line separator, create SAVE_DIR if needed, write to `felo_<YYYYmmdd_HHMMSS>.py` (local time, e.g. felo_20270101_121500.py) as UTF-8, and print the saved file path to stdout. Entry: under main guard `raise SystemExit(main())`.
"""

from __future__ import annotations
import argparse
from datetime import datetime
import os
from pathlib import Path
import re
import subprocess
import sys


SAVE_DIR = Path("~/tmp/apps").expanduser()


def extract_code_blocks(text: str) -> list[str]:

    pattern = re.compile(r"```(?:python)?\s*\n(.*?)```", re.DOTALL)
    blocks = pattern.findall(text)
    if not blocks:
        pattern = re.compile(r"```\s*\n(.*?)```", re.DOTALL)
        blocks = pattern.findall(text)
    return [b.strip() for b in blocks]


def main() -> None:

    parser = argparse.ArgumentParser(description="Run felo superagent and save returned code as a Python file.")
    parser.add_argument(
        "-t", "--timeout", type=int, default=300, help="Timeout in seconds for the felo command (default: 300)"
    )
    parser.add_argument("query", nargs="+", help="Query string to pass to felo superagent")
    args = parser.parse_args()
    query = " ".join(args.query)
    cmd = ["felo", "superagent", "--timeout", str(args.timeout), "--query", query]
    print(f"[wrapper] Running: {' '.join(cmd)}", file=sys.stderr)
    result = subprocess.run(cmd, capture_output=True, text=True)
    output = result.stdout + "\n" + result.stderr
    blocks = extract_code_blocks(output)
    if not blocks:
        print("[wrapper] No code blocks found in felo output.", file=sys.stderr)
        print("---- felo output ----", file=sys.stderr)
        print(output, file=sys.stderr)
        print("---------------------", file=sys.stderr)
        sys.exit(1)
    code = "\n\n".join(blocks)
    os.makedirs(SAVE_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"felo_{timestamp}.py"
    filepath = Path(SAVE_DIR).joinpath(filename)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(code)
    print(filepath)


if __name__ == "__main__":
    raise SystemExit(main())
