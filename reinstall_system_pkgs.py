#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement reinstall_system_pkgs.py, a Termux script that reinstalls every package named in a text file via apt and logs failures.

## Goal
Read a newline-separated package list, run "apt install --reinstall -y <pkg>" for each package in order with apt output visible in the terminal, and record any failures in a file in the home directory.

## Interface
- main(): the only function, driven by sys.argv. Entry: raise SystemExit(main()).
- ; no future import; stdlib pathlib, subprocess, sys, time only.

## Behavior
- Fewer than two argv items: print "Usage: {sys.argv[0]} <pkg_list_file>" and exit 1.
- The argument is expanded with expanduser; if it is not an existing file print "File not found: {pkg_file}" and exit 1.
- Packages are the non-blank lines, stripped, in file order.
- Reset Path.home() / "reinstall_failed.txt" to an empty file before starting.
- Print "Total packages to reinstall: {n}" followed by a blank line.
- For each package i (1-based): print "[{i}/{n}] Reinstalling {pkg} ..." flushed; run apt synchronously; on a nonzero return code print "  !! Failed: {pkg} (exit {rc})" and append the package name and a newline to the failed file; on success print "  ok". Sleep 0.2 seconds after each package.
- Finish with "Done. Failures (if any) logged to {failed_file}" and exit 0.
"""

from pathlib import Path
import subprocess
import sys
import time


def main():
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <pkg_list_file>")
        sys.exit(1)

    pkg_file = Path(sys.argv[1]).expanduser()
    if not pkg_file.is_file():
        print(f"File not found: {pkg_file}")
        sys.exit(1)

    pkgs = [line.strip() for line in pkg_file.read_text().splitlines() if line.strip()]

    failed_file = Path.home() / "reinstall_failed.txt"
    failed_file.write_text("")  # reset

    print(f"Total packages to reinstall: {len(pkgs)}\n")

    for i, pkg in enumerate(pkgs, 1):
        print(f"[{i}/{len(pkgs)}] Reinstalling {pkg} ...", flush=True)
        r = subprocess.run(["apt", "install", "--reinstall", "-y", pkg])
        if r.returncode != 0:
            print(f"  !! Failed: {pkg} (exit {r.returncode})")
            with failed_file.open("a") as f:
                f.write(pkg + "\n")
        else:
            print("  ok")
        time.sleep(0.2)

    print(f"\nDone. Failures (if any) logged to {failed_file}")


if __name__ == "__main__":
    raise SystemExit(main())
