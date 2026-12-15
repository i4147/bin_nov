#!/data/data/com.termux/files/usr/bin/env python
"""Clipboard watcher for Termux.

Polls ``termux-clipboard-get`` every N seconds and appends non-empty clipboard
contents to a file. Stop cleanly with Ctrl+C.

Usage:
    python clipboard_watch.py output.txt 30
    python clipboard_watch.py output.txt 30 -t -d -v
"""

import argparse
import subprocess
import sys
import time
from datetime import datetime

CLIP_CMD = "termux-clipboard-get"


def eprint(msg: str) -> None:
    """Print to stderr with an immediate flush."""
    print(msg, file=sys.stderr, flush=True)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Poll the Termux clipboard and append non-empty contents to a file.",
        epilog="Stop the watcher with Ctrl+C.",
    )
    p.add_argument("outfile", help="file to append clipboard contents to")
    p.add_argument("interval", type=float, help="polling interval in seconds (e.g. 30)")
    p.add_argument("-t", "--timestamp", action="store_true", help="prefix every entry with an ISO-8601 timestamp")
    p.add_argument("-d", "--dedup", action="store_true", help="skip consecutive duplicates of the same clipboard text")
    p.add_argument("-v", "--verbose", action="store_true", help="log polling and writing activity to stderr")
    p.add_argument("--once", action="store_true", help="poll once, write if non-empty, then exit")
    p.add_argument(
        "--timeout",
        type=float,
        default=5.0,
        metavar="SEC",
        help="timeout for termux-clipboard-get in seconds (default: 5)",
    )
    return p


def read_clipboard(timeout: float):
    """Return (text, error_message, fatal). ``text`` is None on error."""
    try:
        result = subprocess.run(
            [CLIP_CMD],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        return None, (f"'{CLIP_CMD}' not found (install with: pkg install termux-api)"), True
    except subprocess.TimeoutExpired:
        return None, f"'{CLIP_CMD}' timed out after {timeout:g}s", False

    if result.returncode != 0:
        detail = (result.stderr or "").strip() or "no stderr output"
        return None, f"'{CLIP_CMD}' exited {result.returncode}: {detail}", False

    return result.stdout.strip(), None, False


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.interval < 0:
        parser.error("interval must be >= 0")
    if args.interval == 0:
        eprint("warn: interval is 0, the clipboard will be polled in a tight loop")

    try:
        fh = open(args.outfile, "a", encoding="utf-8")
    except OSError as exc:
        eprint(f"error: cannot open {args.outfile!r}: {exc}")
        return 1

    verbose = args.verbose
    last_clip = None
    last_error = None
    polls = writes = skipped = 0
    started = time.monotonic()

    eprint(f"watching clipboard every {args.interval:g}s -> {args.outfile} (Ctrl+C to stop)")

    try:
        with fh:
            while True:
                polls += 1
                clip, err, fatal = read_clipboard(args.timeout)

                if err is not None:
                    if fatal:
                        eprint(f"error: {err}")
                        return 1
                    # Only log a changed error, so a broken clipboard doesn't spam.
                    if err != last_error:
                        eprint(f"warn: {err}")
                        last_error = err
                    elif verbose:
                        eprint(f"warn (repeated): {err}")
                elif clip:
                    last_error = None
                    if args.dedup and clip == last_clip:
                        skipped += 1
                        if verbose:
                            eprint(f"skip duplicate: {clip[:60]!r}")
                    else:
                        entry = f"[{datetime.now().isoformat(timespec='seconds')}] {clip}" if args.timestamp else clip
                        fh.write(entry + "\n")
                        fh.flush()  # survive an abrupt kill
                        writes += 1
                        last_clip = clip
                        if verbose:
                            eprint(f"write #{writes}: {clip[:60]!r}")
                else:
                    last_error = None
                    if verbose:
                        eprint("poll: clipboard empty")

                if args.once:
                    break
                time.sleep(args.interval)

    except KeyboardInterrupt:
        elapsed = time.monotonic() - started
        eprint(f"\ninterrupted: {writes} written, {skipped} skipped, {polls} polls in {elapsed:.1f}s")
        return 130  # conventional exit code for SIGINT / Ctrl+C

    elapsed = time.monotonic() - started
    eprint(f"finished: {writes} written, {skipped} skipped, {polls} polls in {elapsed:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
