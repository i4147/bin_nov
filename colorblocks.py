#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a terminal color swatch generator that prints rows of random 24-bit color blocks with optional value labels, reproducible seeding, and pipe-safe output.

## Goal
colorblocks prints N rows (default: a random count) of width-W space swatches, one random RGB color per row, using ANSI 24-bit background colors. Stdlib only; tuned for speed and low memory on Termux; honors the NO_COLOR convention; survives closed pipes.

## Interface
- __version__ = "2.0.0"; RESET = the ANSI reset escape (ESC byte 0x1B followed by [0m); DEFAULT_WIDTH = 8; MAX_WIDTH = 200; CHUNK_PIXELS = 4096; BATCH_ROWS = 512; RANDOM_ROWS_BOUND = 1000; EPILOG: a multi-line examples-and-environment help text rendered with RawDescriptionHelpFormatter.
- iter_secure(count: int) -> Iterator[tuple[int, int, int]]: colors from os.urandom, read in bulk chunks of CHUNK_PIXELS times 3 bytes.
- iter_seeded(count: int, rng: random.Random) -> Iterator[tuple[int, int, int]]: rng.getrandbits(24) split into three bytes (reproducible, not secure).
- make_formatter(width: int, color: bool, show_values: bool, hex_mode: bool) -> Callable[[int, int, int], str]: builds the row formatter once; the swatch is width spaces wrapped in the background escape ESC[48;2;R;G;Bm plus the reset when color is on, else plain spaces; when labels are shown append a space and either #rrggbb or the decimal triple.
- write_rows(rows, fmt, out: TextIO) -> int: format the rows, join BATCH_ROWS at a time with newlines, flush at the end, return the row count.
- bounded_int(lo: int, hi: int | None = None) -> Callable[[str], int]: argparse type rejecting non-integers ("invalid integer: {value!r}") and out-of-range values ("must be >= {lo}" or "must be between {lo} and {hi}, got {n}").
- build_parser() -> argparse.ArgumentParser: prog colorblocks, description "Print random 24-bit colour swatches in the terminal."; -n/--count type bounded_int(0), default None; -w/--width type bounded_int(1, MAX_WIDTH), default 8; --hex store_true; -q/--quiet store_true (hide labels); --plain store_true (no ANSI colors); --seed int default None; --version action=version printing "{prog} {__version__}".
- main(argv: list[str] | None = None) -> int; entry raises SystemExit(main()).

## Behavior & Invariants
- --plain together with --quiet is rejected via parser.error (exit 2) because it would print only blank lines.
- Color is disabled by --plain or by a non-empty NO_COLOR environment variable.
- Without -n the row count is max(0, X - 1) where X is secrets.randbelow(1000) unseeded or rng.randrange(1000) seeded; seeded mode uses iter_seeded with random.Random(seed), otherwise iter_secure.
- BrokenPipeError redirects stdout to os.devnull via dup2 so the exit-time flush cannot raise again, and returns 0; KeyboardInterrupt returns 130; normal completion returns 0.

## Constraints
Shebang line: #!/data/data/com.termux/files/usr/bin/env python. Must include from __future__ import annotations. Stdlib only: argparse, os, random, sys, collections.abc, secrets, typing.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
from collections.abc import Callable, Iterator
from secrets import randbelow
from typing import TextIO

__version__ = "2.0.0"

RESET = "\x1b[0m"
DEFAULT_WIDTH = 8
MAX_WIDTH = 200
CHUNK_PIXELS = 4096  # pixels fetched per os.urandom() call
BATCH_ROWS = 512  # rows joined and written per out.write() call
RANDOM_ROWS_BOUND = 1000


def iter_secure(count: int) -> Iterator[tuple[int, int, int]]:
    """Yield `count` colours from the OS CSPRNG, reading entropy in bulk."""
    remaining = count
    while remaining > 0:
        n = min(remaining, CHUNK_PIXELS)
        buf = os.urandom(n * 3)
        for i in range(0, n * 3, 3):
            yield buf[i], buf[i + 1], buf[i + 2]
        remaining -= n


def iter_seeded(count: int, rng: random.Random) -> Iterator[tuple[int, int, int]]:
    """Yield `count` reproducible colours. Not cryptographically secure."""
    getbits = rng.getrandbits
    for _ in range(count):
        x = getbits(24)
        yield x >> 16, (x >> 8) & 0xFF, x & 0xFF


def make_formatter(width: int, color: bool, show_values: bool, hex_mode: bool) -> Callable[[int, int, int], str]:
    """Build a row formatter once so the hot loop does no flag checks."""
    block = " " * width

    def fmt(r: int, g: int, b: int) -> str:
        swatch = f"\x1b[48;2;{r};{g};{b}m{block}{RESET}" if color else block
        if not show_values:
            return swatch
        label = f"#{r:02x}{g:02x}{b:02x}" if hex_mode else f"{r} {g} {b}"
        return f"{swatch} {label}"

    return fmt


def write_rows(
    rows: Iterator[tuple[int, int, int]],
    fmt: Callable[[int, int, int], str],
    out: TextIO,
) -> int:
    """Format and write rows in batches. Returns the number of rows written."""
    batch: list[str] = []
    total = 0
    for rgb in rows:
        batch.append(fmt(*rgb))
        if len(batch) >= BATCH_ROWS:
            out.write("\n".join(batch))
            out.write("\n")
            total += len(batch)
            batch.clear()
    if batch:
        out.write("\n".join(batch))
        out.write("\n")
        total += len(batch)
    out.flush()
    return total


def bounded_int(lo: int, hi: int | None = None) -> Callable[[str], int]:
    """Return an argparse type that accepts integers within [lo, hi]."""

    def parse(value: str) -> int:
        try:
            n = int(value)
        except ValueError:
            raise argparse.ArgumentTypeError(f"invalid integer: {value!r}") from None
        if n < lo or (hi is not None and n > hi):
            bound = f">= {lo}" if hi is None else f"between {lo} and {hi}"
            raise argparse.ArgumentTypeError(f"must be {bound}, got {n}")
        return n

    return parse


EPILOG = """\
examples:
  %(prog)s                     random row count (same default as the original script)
  %(prog)s -n 20               exactly 20 rows
  %(prog)s -n 5 -w 16 --hex    wider swatches with hex labels
  %(prog)s -n 50 --seed 42     reproducible palette (NOT cryptographically secure)
  %(prog)s -n 10 --plain       values only, no ANSI colour codes
  %(prog)s -n 3 -q             swatches without numeric labels
  %(prog)s -n 100000 | head -5 exits cleanly when the pipe closes

environment:
  NO_COLOR                     if set to a non-empty value, disables colour
                               (see https://no-color.org)
"""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="colorblocks",
        description="Print random 24-bit colour swatches in the terminal.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "-n",
        "--count",
        type=bounded_int(0),
        default=None,
        help="number of rows (default: random, as in the original script)",
    )
    p.add_argument(
        "-w",
        "--width",
        type=bounded_int(1, MAX_WIDTH),
        default=DEFAULT_WIDTH,
        help=f"swatch width in columns (default: {DEFAULT_WIDTH})",
    )
    p.add_argument("--hex", action="store_true", help="show #rrggbb labels instead of decimal values")
    p.add_argument("-q", "--quiet", action="store_true", help="hide the numeric labels")
    p.add_argument(
        "--plain", action="store_true", help="disable ANSI colour codes (useful if the terminal lacks truecolor)"
    )
    p.add_argument("--seed", type=int, default=None, help="seed for reproducible output (uses random, not secrets)")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.plain and args.quiet:
        parser.error("--plain and --quiet together would print only blank lines")

    color = not (args.plain or os.environ.get("NO_COLOR"))

    if args.seed is not None:
        rng = random.Random(args.seed)
        count = args.count if args.count is not None else max(0, rng.randrange(RANDOM_ROWS_BOUND) - 1)
        rows = iter_seeded(count, rng)
    else:
        # Same count logic as the original: range(1, randbelow(1000)) runs randbelow(1000) - 1 times.
        count = args.count if args.count is not None else max(0, randbelow(RANDOM_ROWS_BOUND) - 1)
        rows = iter_secure(count)

    fmt = make_formatter(args.width, color, not args.quiet, args.hex)

    try:
        write_rows(rows, fmt, sys.stdout)
    except BrokenPipeError:
        # Point stdout at devnull so Python's exit-time flush does not raise again.
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        return 0
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
