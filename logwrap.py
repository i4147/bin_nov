#!/data/data/com.termux/files/usr/bin/env python
"""logwrap — run a command and tee everything to a timestamped log.

Consolidates feloai.py (the `felo` AI-search wrapper, which prepends the
`superagent` subcommand) and wrapper_gh.py (the `gh` wrapper).  Any other
command works too; the log layout and live streaming of the originals is
kept byte for byte:

    logwrap.py felo what is new in python     # superagent + ~/tmp/apps/*.txt
    logwrap.py gh repo view i4147/bin_nov     # ~/tmp/log/apps/*.log
    logwrap.py pip list                       # generic wrapper
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

PRESETS = {
    "felo": {
        "bin": Path.home() / ".npm-global/bin/felo",
        "prepend": "superagent",
        "log_dir": Path.home() / "tmp/apps",
        "ext": ".txt",
        "title": "felo",
        "hint": "npm install -g felo-ai",
    },
    "gh": {
        "bin": Path("/data/data/com.termux/files/usr/bin/gh"),
        "prepend": None,
        "log_dir": Path.home() / "tmp/log/apps",
        "ext": ".log",
        "title": "GH",
        "hint": "pkg install gh",
    },
}


def find_binary(cmd: str, fixed: Path | None) -> Path | None:
    if fixed and fixed.is_file():
        return fixed
    self_dir = Path(__file__).resolve().parent
    for dir_ in os.environ.get("PATH", "").split(os.pathsep):
        cand = Path(dir_) / cmd
        if cand.is_file() and cand.resolve() != (self_dir / f"{cmd}.py").resolve():
            return cand
    return None


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if args else 1
    cmd, rest = args[0], args[1:]
    preset = PRESETS.get(
        cmd,
        {
            "bin": None,
            "prepend": None,
            "log_dir": Path.home() / "tmp/log/apps",
            "ext": ".log",
            "title": cmd,
            "hint": f"install {cmd}",
        },
    )
    binary = find_binary(cmd, preset["bin"])
    if binary is None:
        print(f"Error: Could not find the real {cmd} binary", file=sys.stderr)
        print(f"Please install {cmd} first: {preset['hint']}", file=sys.stderr)
        return 1

    full_cmd = [str(binary)] + ([preset["prepend"]] if preset.get("prepend") else []) + rest
    preset["log_dir"].mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    ms = int(time.time() * 400) % 1000
    log = preset["log_dir"] / f"{cmd}_{ts}_{ms:03d}{preset['ext']}"
    counter = 1
    while log.exists():
        log = preset["log_dir"] / f"{cmd}_{ts}_{ms:03d}_{counter}{preset['ext']}"
        counter += 1

    header = (
        f"=== {preset['title']} Command Log ===\n"
        f"Timestamp: {time.strftime('%Y-%m-%d %H:%M:%S.%f')}\n"
        f"Command: {cmd} {' '.join(rest)}\n"
        f"{'=' * 32}\n\n"
    )
    try:
        with open(log, "w", encoding="utf-8") as fh:
            fh.write(header)
            proc = subprocess.Popen(
                full_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=1, universal_newlines=True
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                sys.stdout.write(line)
                sys.stdout.flush()
                fh.write(line)
                fh.flush()
            code = proc.wait()
            fh.write(
                f"\n{'=' * 32}\nExit Code: {code}\nCompleted: {time.strftime('%Y-%m-%d %H:%M:%S.%f')}\n{'=' * 32}\n"
            )
    except KeyboardInterrupt:
        print("Interrupted by user", file=sys.stderr)
        return 130
    except Exception as exc:
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(f"\n{'=' * 32}\nError: {exc}\n{'=' * 32}\n")
        print(str(exc), file=sys.stderr)
        return 1
    print(f"Log saved to: {log}", file=sys.stderr)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
