#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Transparent logging wrapper around the felo AI CLI.

## Goal
Locate the real felo binary, invoke it with the fixed subcommand "superagent" followed by all arguments given to this script, tee the child's combined output to stdout and a timestamped log file under ~/tmp/apps, record header/footer metadata, and exit with the child's exit code.

## Interface
Constants: LOG_DIR = Path.home() / "tmp" / "apps"; REAL_FELO = "/data/data/com.termux/files/home/.npm-global/bin/felo".
- find_real_felo(): returns REAL_FELO when it is an executable file and not this script itself (realpath comparison); otherwise the first executable "felo" found among the PATH entries that is not this script; None otherwise.
- create_log_file(): creates LOG_DIR (parents allowed); name felo_{YYYYmmdd_HHMMSS}_{pseudo-ms padded to 3 digits}.txt where pseudo-ms = int(time.time() * 400) % 1000; taken names get an underscore counter suffix starting at 1.
- write_log_header(log_file, command_args): appends "=== felo Command Log ===", "Timestamp: {now formatted %Y-%m-%d %H:%M:%S.%f}", "Command: felo {args joined by spaces}", a separator line and a blank line.
- write_log_footer(log_file, exit_code): appends a separator, "Exit Code: {n}", "Completed: {timestamp}", a separator.
- main().

## Behavior
Missing binary → stderr "Error: Could not find the real felo binary" and "Please install felo first: npm install -g felo-ai", exit 1. Child: Popen([real_felo, "superagent", plus argv[1:]], stdout piped, stderr merged into stdout, text mode, line buffered); each line is flushed to stdout and appended to the log; exit code = child returncode. KeyboardInterrupt → exit 130 after stderr "Interrupted by user"; other exceptions → exit 1 with "Error running command: {e}" to stderr and the log. The footer is always written, then stderr "Log saved to: {log_file}".

## Constraints
 with the annotations future import; stdlib only: datetime, os, pathlib, subprocess, sys, time.
"""

from __future__ import annotations
import datetime
import os
from pathlib import Path
import subprocess
import sys
import time


LOG_DIR = Path.home() / "tmp" / "apps"
REAL_FELO = "/data/data/com.termux/files/home/.npm-global/bin/felo"


def find_real_felo():
    if os.path.isfile(REAL_FELO) and os.access(REAL_FELO, os.X_OK):
        if os.path.realpath(REAL_FELO) != os.path.realpath(__file__):
            return REAL_FELO
    path_dirs = os.environ.get("PATH", "").split(":")
    script_path = os.path.realpath(__file__)
    for path_dir in path_dirs:
        candidate = os.path.join(path_dir, "felo")
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            if os.path.realpath(candidate) != script_path:
                return candidate
    return None


def create_log_file():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    milliseconds = int(time.time() * 400) % 1000
    log_file = LOG_DIR / f"felo_{timestamp}_{milliseconds:03d}.txt"
    counter = 1
    while log_file.exists():
        log_file = LOG_DIR / f"felo_{timestamp}_{milliseconds:03d}_{counter}.txt"
        counter += 1
    return log_file


def write_log_header(log_file, command_args):
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")
    cwd = os.getcwd()
    with open(log_file, "a") as f:
        f.write("=== felo Command Log ===\n")
        f.write(f"Timestamp: {timestamp}\n")
        f.write(f"Command: felo {' '.join(command_args)}\n")
        f.write("================================\n\n")


def write_log_footer(log_file, exit_code):
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")
    with open(log_file, "a") as f:
        f.write("\n================================\n")
        f.write(f"Exit Code: {exit_code}\n")
        f.write(f"Completed: {timestamp}\n")
        f.write("================================\n")


def main():
    real_felo = find_real_felo()
    if not real_felo:
        print("Error: Could not find the real felo binary", file=sys.stderr)
        print("Please install felo first: npm install -g felo-ai", file=sys.stderr)
        sys.exit(1)
    log_file = create_log_file()
    command_args = sys.argv[1:]
    write_log_header(log_file, command_args)
    command = [real_felo] + ["superagent"] + command_args
    try:
        with open(log_file, "a") as log_f:
            process = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, universal_newlines=True
            )
            for line in process.stdout:
                sys.stdout.write(line)
                sys.stdout.flush()
                log_f.write(line)
                log_f.flush()
            process.wait()
            exit_code = process.returncode
    except KeyboardInterrupt:
        exit_code = 130
        print("\nInterrupted by user", file=sys.stderr)
    except Exception as e:
        exit_code = 1
        error_msg = f"Error running command: {e}\n"
        sys.stderr.write(error_msg)
        with open(log_file, "a") as log_f:
            log_f.write(error_msg)
    write_log_footer(log_file, exit_code)
    print(f"Log saved to: {log_file}", file=sys.stderr)
    sys.exit(exit_code)


if __name__ == "__main__":
    raise SystemExit(main())
