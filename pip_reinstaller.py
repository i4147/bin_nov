#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pip_reinstaller.py, a stdlib-only script that force-reinstalls every package listed in a text file, one pip invocation per package, logging failures to a file in the home directory.

## Interface
- def main(): no parameters; wrapped in raise SystemExit(main()).

## Behavior and invariants
Usage: ARGV0 <pkg_list_file>; a missing argument prints the usage line and exits 1. Expanduser the path; not a file: print "File not found: PATH" and exit 1. Read the file, strip each line, drop blanks. Truncate and create ~/reinstall_pip_failed.txt (empty) at start. Print "Total packages to reinstall: N", then "Interpreter: EXE" and an empty line. Copy os.environ into a per-run env where CFLAGS defaults to "-O2" when unset. For each package with a 1-based counter: print "[i/N] Reinstalling PKG ..." with flush=True, then run the current interpreter with -m pip install --force-reinstall --no-input --disable-pip-version-check --root-user-action=ignore PKG under that env, output streaming straight to the terminal. A nonzero return prints "  !! Failed: PKG (exit CODE)" and appends the package name plus a newline to the failure log; success prints "  ok". Sleep 0.2 seconds between packages. Finish with an empty line then "Done. Failures logged to ~/reinstall_pip_failed.txt".

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; NO from __future__ import annotations; stdlib os, pathlib, subprocess, sys, time; no third-party modules.
"""

import os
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

    pkgs = [l.strip() for l in pkg_file.read_text().splitlines() if l.strip()]

    failed_file = Path.home() / "reinstall_pip_failed.txt"
    failed_file.write_text("")

    py = sys.executable

    print(f"Total packages to reinstall: {len(pkgs)}")
    print(f"Interpreter: {py}\n")

    env = os.environ.copy()
    env.setdefault("CFLAGS", "-O2")

    for i, pkg in enumerate(pkgs, 1):
        print(f"[{i}/{len(pkgs)}] Reinstalling {pkg} ...", flush=True)
        r = subprocess.run(
            [
                py,
                "-m",
                "pip",
                "install",
                "--force-reinstall",
                "--no-input",
                "--disable-pip-version-check",
                "--root-user-action=ignore",
                pkg,
            ],
            env=env,
        )
        if r.returncode != 0:
            print(f"  !! Failed: {pkg} (exit {r.returncode})")
            with failed_file.open("a") as f:
                f.write(pkg + "\n")
        else:
            print("  ok")
        time.sleep(0.2)

    print(f"\nDone. Failures logged to {failed_file}")


if __name__ == "__main__":
    raise SystemExit(main())
