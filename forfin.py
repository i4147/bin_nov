#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Batch-run a CLI tool over all matching files in the current directory using a process pool (Termux/Android).

## Goal
Given a file extension and a CLI application plus its arguments, find every file with that extension in the current working directory (non-recursive glob), run the CLI on each file concurrently, and report per-file results plus a summary. Each worker invokes the CLI with the file path appended as the final argument. Parallelism is a multiprocessing Pool sized to 75 percent of cpu_count, minimum 1.

## Interface
- process_file(cli_app, cli_args, path): runs [cli_app] + cli_args + [str(path)] via subprocess.run with capture_output=True, text=True. Returns "✅ Processed: {path.name}" when returncode is 0; "❌ Failed: {path.name} - {stderr stripped}" otherwise; any exception yields "❌ Error processing {path.name}: {exception}". Never raises.
- main(): parses sys.argv, returns None. Entry: if __name__ == "__main__": raise SystemExit(main()).

## Behavior & Invariants
- CLI contract (plain sys.argv, no argparse): usage is extension cli_app [args...]. Fewer than 3 argv items prints usage with examples and exits 1. An extension not starting with "." prints an error and exits 1.
- No matching files: prints a message naming the pattern and directory, exits 0.
- Otherwise prints found-count, the command line, a 40-dash separator, waits for all results, prints a separator, all result lines joined by newline, a separator, then "Summary: {n} successful, {m} failed", where successes are lines starting with "✅".

## Constraints
Stdlib only: __future__ annotations, functools.partial, pathlib, subprocess, sys, multiprocessing (imported inside main). Shebang: #!/data/data/com.termux/files/usr/bin/env python.
"""

from __future__ import annotations
from functools import partial
from pathlib import Path
import subprocess
import sys


def process_file(cli_app, cli_args, path):
    try:
        cmd = [cli_app] + cli_args + [str(path)]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0:
            return f"✅ Processed: {path.name}"
        else:
            return f"❌ Failed: {path.name} - {result.stderr.strip()}"
    except Exception as e:
        return f"❌ Error processing {path.name}: {e!s}"


def main():
    from multiprocessing import Pool, cpu_count

    if len(sys.argv) < 3:
        print("Usage: python run_script.py <extension> <cli_app> [args...]")
        print("Example: python run_script.py .svg svgo")
        print("         python run_script.py .svg svgo -c config.json -o output/")
        sys.exit(1)
    extension = sys.argv[1]
    cli_app = sys.argv[2]
    cli_args = sys.argv[3:]
    if not extension.startswith("."):
        print(f"Error: Extension must start with '.', got '{extension}'")
        sys.exit(1)
    current_dir = Path.cwd()
    files = list(current_dir.glob(f"*{extension}"))
    if not files:
        print(f"No *{extension} files found in {current_dir}")
        sys.exit(0)
    print(f"Found {len(files)} *{extension} files in {current_dir}")
    print(f"Processing with: {cli_app} {' '.join(cli_args)}")
    print("-" * 40)
    num_processes = max(1, int(cpu_count() * 0.75))
    process_func = partial(process_file, cli_app, cli_args)
    with Pool(processes=num_processes) as pool:
        results = pool.map(process_func, files)
    print("-" * 40)
    print("\n".join(results))
    success_count = sum(1 for r in results if r.startswith("✅"))
    failure_count = len(results) - success_count
    print("-" * 40)
    print(f"Summary: {success_count} successful, {failure_count} failed")


if __name__ == "__main__":
    raise SystemExit(main())
