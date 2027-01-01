#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a universal command wrapper that runs an arbitrary command with glob-expanded arguments, ANSI-colored and optionally timestamped streaming output, automatic logging under the user's tmp tree, clipboard capture via termux-clipboard-set, and faithful exit-code propagation.

## Goal
Usage: wrapper [flags] COMMAND [args...]. The child's merged stdout and stderr stream line by line (error-ish lines tinted), every raw line is mirrored into a per-run log file, the captured output is copied to the Android clipboard by default, and the child's exit status becomes the wrapper's (127 when the command is missing, 130 on Ctrl-C, 1 for wrapper-level failures).

## Interface
- Constants: LOG_DIR = Path.home() joined with tmp/log/apps; CLIPBOARD_MAX_BYTES = 1 MiB; COLORS map of ANSI codes for reset, bold, red, green, yellow, blue, magenta, cyan, and gray (90-series).
- supports_color() -> bool: False when NO_COLOR is set, TERM is "dumb", or stdout is not a TTY.
- color(text: str, color_name: str = "reset", bold: bool = False) -> str: plain text when colors are unsupported, otherwise prefix plus reset; unknown names fall back to reset.
- expand_glob_args(args: list[str]) -> list[str]: arguments containing a star, question mark, or open bracket are glob-expanded (sorted matches appended; no matches keeps the literal argument); others pass through. Only arguments expand, never the command name.
- create_log_file(name: str) -> Path: LOG_DIR created; "{name}_{YYYYmmdd_HHMMSS}_{millis:03d}.log" with _{counter} collision suffixes.
- write_log_header(log_file, command: list[str], cwd: str) and write_log_footer(log_file, exit_code: int): appended blocks framed by 50 equals signs with "Command:" (shlex-joined), "Timestamp:", "Cwd:" and "Exit Code:", "Completed:" lines.
- copy_to_clipboard(data: str) -> bool: termux-clipboard-set with the text on stdin and a 10 s timeout; True only on return code 0; FileNotFoundError and TimeoutExpired yield False.
- parse_args(argv: list[str]) -> tuple[str, list[str], argparse.Namespace]: flags --no-color, --no-log, --timestamp, --no-clipboard, --help (all store_true; parser built with add_help=False); parse_known_args so flags may appear anywhere; --help prints help and exits 0; a missing wrapped command prints usage to stderr and exits with "error: provide a command to wrap, e.g. wrapper.py ls -la *.py".
- class nullcontext: local stand-in for contextlib.nullcontext (enter returns None, exit returns False).
- main() -> None, ending with SystemExit(exit_code).

## Behavior & Invariants
- Child: subprocess.Popen([name, *args], stdout piped, stderr merged into stdout, text mode, line-buffered). Line styling: lines starting with "Error:", "error:", "WARNING:", or "warning:" become yellow; "Fatal:", "fatal:", or "Traceback" become bold red; --timestamp prefixes "[HH:MM:SS] " in gray before styling. Every raw uncolored line is appended to the log and flushed; console writes flush immediately.
- Clipboard capture collects lines until the UTF-8 byte total exceeds 1 MiB, then disables itself with a yellow stderr notice "[clipboard] Output exceeds 1024KB limit, skipping copy"; --no-clipboard disables it from the start; the joined text is copied after the child exits.
- No log file with --no-log; otherwise the footer records the final exit code and stderr shows "Log saved to: {path}" in cyan.
- KeyboardInterrupt while streaming: exit 130 plus bold red "Interrupted by user"; FileNotFoundError: exit 127 plus bold red "Error: command '{name}' not found" and a log note; any other exception: exit 1 plus bold red "Error running command: {exc}" and a log note.

## Constraints
Stdlib only: argparse, datetime, glob, os, pathlib, shlex, subprocess, sys, time. No from __future__ import.  required. Entrypoint raises SystemExit(main()).
"""

import argparse
import datetime
import glob
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time


LOG_DIR = Path.home() / "tmp" / "log" / "apps"
CLIPBOARD_MAX_BYTES = 1 * 1024 * 1024
COLORS = {
    "reset": "\033[0m",
    "bold": "\033[1m",
    "red": "\033[31m",
    "green": "\033[32m",
    "yellow": "\033[33m",
    "blue": "\033[34m",
    "magenta": "\033[35m",
    "cyan": "\033[36m",
    "gray": "\033[90m",
}


def supports_color() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("TERM") == "dumb":
        return False
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()


def color(text: str, color_name: str = "reset", bold: bool = False) -> str:
    if not supports_color():
        return text
    prefix = COLORS.get(color_name, COLORS["reset"])
    if bold:
        prefix += COLORS["bold"]
    return f"{prefix}{text}{COLORS['reset']}"


def expand_glob_args(args: list[str]) -> list[str]:
    expanded = []
    for arg in args:
        if not any(ch in arg for ch in "*?["):
            expanded.append(arg)
            continue

        matches = glob.glob(arg)
        if matches:
            expanded.extend(sorted(matches))
        else:
            expanded.append(arg)
    return expanded


def create_log_file(name: str) -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    milliseconds = int(time.time() * 1000) % 1000
    log_file = LOG_DIR / f"{name}_{timestamp}_{milliseconds:03d}.log"
    counter = 1
    while log_file.exists():
        log_file = LOG_DIR / f"{name}_{timestamp}_{milliseconds:03d}_{counter}.log"
        counter += 1
    return log_file


def write_log_header(log_file: Path, command: list[str], cwd: str) -> None:
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(f"{'=' * 50}\n")
        f.write(f"Command: {shlex.join(command)}\n")
        f.write(f"Timestamp: {timestamp}\n")
        f.write(f"Cwd: {cwd}\n")
        f.write(f"{'=' * 50}\n\n")


def write_log_footer(log_file: Path, exit_code: int) -> None:
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(f"\n{'=' * 50}\n")
        f.write(f"Exit Code: {exit_code}\n")
        f.write(f"Completed: {timestamp}\n")
        f.write(f"{'=' * 50}\n")


def copy_to_clipboard(data: str) -> bool:
    try:
        proc = subprocess.run(["termux-clipboard-set"], input=data, text=True, capture_output=True, timeout=10)
        return proc.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


def parse_args(argv: list[str]) -> tuple[str, list[str], argparse.Namespace]:
    parser = argparse.ArgumentParser(
        description="Universal command wrapper with logging, colors, and clipboard", add_help=False
    )
    parser.add_argument("--no-color", action="store_true", help="Disable colored output")
    parser.add_argument("--no-log", action="store_true", help="Disable logging")
    parser.add_argument("--timestamp", action="store_true", help="Prefix output with timestamps")
    parser.add_argument("--no-clipboard", action="store_true", help="Disable clipboard copying (enabled by default)")
    parser.add_argument("--help", action="store_true", help="Show this help message")

    known, rest = parser.parse_known_args(argv)

    if known.help:
        parser.print_help()
        raise SystemExit(0)

    if not rest:
        parser.print_usage(sys.stderr)
        raise SystemExit("error: provide a command to wrap, e.g. wrapper.py ls -la *.py")

    return rest[0], rest[1:], known


def main() -> None:
    name, command_args, opts = parse_args(sys.argv[1:])

    command_args = expand_glob_args(command_args)

    command = [name, *command_args]

    log_file = None
    if not opts.no_log:
        log_file = create_log_file(name)
        write_log_header(log_file, command, os.getcwd())

    exit_code = 1

    output_buffer = [] if not opts.no_clipboard else None
    output_size = 0

    try:
        with open(log_file, "a", encoding="utf-8") if log_file else nullcontext() as log_f:
            # Line-buffered
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)

            for line in process.stdout:
                if line.startswith(("Error:", "error:", "WARNING:", "warning:")):
                    output = color(line, "yellow")
                elif line.startswith(("Fatal:", "fatal:", "Traceback")):
                    output = color(line, "red", bold=True)
                else:
                    output = line

                if opts.timestamp:
                    ts = datetime.datetime.now().strftime("%H:%M:%S")
                    output = color(f"[{ts}] ", "gray") + output

                sys.stdout.write(output)
                sys.stdout.flush()

                if log_f:
                    log_f.write(line)
                    log_f.flush()

                if output_buffer is not None:
                    output_buffer.append(line)
                    output_size += len(line.encode("utf-8"))

                    if output_size > CLIPBOARD_MAX_BYTES:
                        output_buffer = None
                        print(
                            color(
                                f"\n[clipboard] Output exceeds {CLIPBOARD_MAX_BYTES // 1024}KB limit, skipping copy",
                                "yellow",
                            ),
                            file=sys.stderr,
                        )

            process.wait()
            exit_code = process.returncode

    except KeyboardInterrupt:
        exit_code = 130
        print(color("\nInterrupted by user", "red", bold=True), file=sys.stderr)
    except FileNotFoundError:
        exit_code = 127
        msg = color(f"Error: command '{name}' not found", "red", bold=True)
        print(msg, file=sys.stderr)
        if log_file:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(f"Error: command '{name}' not found\n")
    except Exception as exc:
        exit_code = 1
        error_msg = color(f"Error running command: {exc}", "red", bold=True)
        print(error_msg, file=sys.stderr)
        if log_file:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(f"Error: {exc}\n")

    if output_buffer is not None:
        clipboard_text = "".join(output_buffer)
        copy_to_clipboard(clipboard_text)

    if log_file:
        write_log_footer(log_file, exit_code)
        print(color(f"Log saved to: {log_file}", color="cyan"), file=sys.stderr)

    raise SystemExit(exit_code)


class nullcontext:
    def __enter__(self):
        return None

    def __exit__(self, *args):
        return False


if __name__ == "__main__":
    raise SystemExit(main())
