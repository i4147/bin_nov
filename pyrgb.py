#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an interactive terminal RGB palette browser that shows a preview card for one R G B color or pages through the whole color space in demo mode.

## Goal
Stdlib-only Termux CLI. Two modes: python pyrgb.py R G B prints a color preview; python pyrgb.py -d [--step N] opens a full-screen paged grid of color cells navigable by keys. All terminal control uses ANSI escape sequences; no third-party dependencies.

## Interface
Constants: RESET (the ANSI reset escape string); SEQ_MAP mapping terminal escape byte sequences to names pgup, pgdn, up, down, home, end (covering both CSI and SS3 forms); CELL_W 15; CELL_PITCH 17.

- parse_args(argv: list[Any]) -> dict[str, Any]: recognizes -d/--demo, --step N (integer, at least 1) and -h/--help (print_usage then exit 0). --step without -d is an error. Non-demo mode requires exactly three positional integers R G B, each within 0-255. All errors exit via sys.exit with a short message (wrong arity prints the usage line "rgb.py R G B   or   rgb.py -d [--step N]"; non-integers and out-of-range values name the offender). Returns {"demo": True, "step": step} or {"demo": False, "rgb": (r, g, b)}.
- print_usage() -> None: prints the usage card (one-color and demo lines, option descriptions including what --step 51, 17 and 1 produce: 216 web-safe colors, 4096 colors, all 16.7 million) plus the demo key list.
- get_terminal_size(): os.get_terminal_size, falling back to 80 by 24 on OSError.
- compute_layout(): columns = terminal width // CELL_PITCH (minimum 1); rows = terminal height minus 4 (minimum 1); returns (columns, columns times rows) as the page size.
- show_color(r: int, g: int, b: int) -> None: prints the RGB triplet, the lowercase hex code (#rrggbb), a solid truecolor background block, a labeled block whose text color is black when the luminance 0.2126r + 0.7152g + 0.0722b exceeds 128 else white, and a row of block glyphs in the foreground color.
- get_values(step: int): list(range(0, 256, step)) with 255 appended when missing.
- color_at(idx: int, vals): with n = len(vals), returns (vals[idx // (n*n)], vals[(idx // n) % n], vals[idx % n]).
- render_page(vals, page, total_pages, step, cols, page_size) -> None: clears the screen, prints a bold header "RGB Demo - page X / Y - colors a..b of total (step N)" with thousands separators, then rows of up to cols cells (each a truecolor three-block glyph followed by the R G B values), then a dim key legend; single write plus flush.
- read_key(fd: Any) -> str: reads one byte; a bare Escape with nothing following within 0.02 seconds returns "esc"; CSI and SS3 sequences are consumed byte by byte (0.02 second timeouts, terminator byte in the range 0x40-0x7E) and mapped through SEQ_MAP, else "unknown"; other bytes decode as utf-8, with decode failures returning "unknown".
- run_demo(step: int) -> None: requires a tty on stdin and stdout (else sys.exit with an error). With more than 1000 pages, prints a warning and "Continue anyway? [y/N]" on stderr; EOF, Ctrl-C or any answer but y aborts. Then saves termios attributes, sets raw mode, switches to the alternate screen and hides the cursor; loops rendering the page and reading one key: q, Q or esc quits; pgup/up/b/B go back one page (clamped at 0); pgdn/down/space/n/N advance (clamped at the last page); g first page; G last page. The finally clause restores the cursor, leaves the alternate screen and restores terminal attributes.
- main(argv: list[Any]) -> None: dispatch on parse_args. Guard: main(sys.argv[1:]) with KeyboardInterrupt exiting 130.

## Constraints
; from __future__ import annotations. Stdlib only: os, pathlib, select, sys, termios, tty, typing.

## Spec Gaps
Exact wording of most error strings beyond the documented usage line is unspecified; keep messages short and imperative.
"""

from __future__ import annotations
import os
from pathlib import Path
import select
import sys
import termios
import tty
from typing import TYPE_CHECKING, Any, Sequence


RESET: str = "\033[0m"
SEQ_MAP: dict[bytes, str] = {
    b"\x1b[5~": "pgup",
    b"\x1b[6~": "pgdn",
    b"\x1b[A": "up",
    b"\x1b[B": "down",
    b"\x1b[H": "home",
    b"\x1b[F": "end",
    b"\x1b[1~": "home",
    b"\x1b[4~": "end",
}
CELL_W: int = 15
CELL_PITCH: int = 17


def parse_args(argv: list[Any]) -> dict[str, Any]:
    demo = False
    step = 17
    step_given = False
    positional = []
    i = 0
    args = list(argv)
    while i < len(args):
        a = args[i]
        if a in ("-d", "--demo"):
            demo = True
        elif a == "--step":
            i += 1
            if i >= len(args):
                sys.exit("error: --step requires a value")
            try:
                step = int(args[i])
            except ValueError:
                sys.exit(f"error: --step needs an integer, got {args[i]!r}")
            if step < 1:
                sys.exit("error: --step must be >= 1")
            step_given = True
        elif a in ("-h", "--help"):
            print_usage()
            sys.exit(0)
        else:
            positional.append(a)
        i += 1
    if demo:
        return {"demo": True, "step": step}
    if step_given:
        sys.exit("error: --step is only used with -d/--demo")
    if len(positional) != 3:
        sys.exit("usage: rgb.py R G B   or   rgb.py -d [--step N]")
    try:
        r, g, b = (int(v) for v in positional)
    except ValueError:
        sys.exit(f"error: not integers: {' '.join(positional)}")
    for name, v in zip("RGB", (r, g, b)):
        if not 0 <= v <= 255:
            sys.exit(f"error: {name}={v} out of range 0-255")
    return {"demo": False, "rgb": (r, g, b)}


def print_usage() -> None:
    print("usage: rgb.py R G B           show one color")
    print("       rgb.py -d [--step N]    browse all colors page by page")
    print()
    print("options:")
    print("  -d, --demo     page through the RGB color space")
    print("  --step N       demo resolution step (default 17)")
    print("                   51 → 216 web-safe colors, usually 1 page")
    print("                   17 → 4096 colors, ~7-50 pages depending on screen")
    print("                    1 → all 16,777,216 colors")
    print("  -h, --help     show this help")
    print()
    print("keys in demo mode:")
    print("  PgUp / PgDn    previous / next page")
    print("  ↑ / ↓          previous / next page")
    print("  b / space      previous / next page")
    print("  g / G          first / last page")
    print("  q / Esc        quit")


def get_terminal_size():

    try:
        sz = os.get_terminal_size()
        return sz.columns, sz.lines
    except OSError:
        return 80, 24


def compute_layout():
    term_w, term_h = get_terminal_size()
    cols = max(1, term_w // CELL_PITCH)
    rows = max(1, term_h - 4)
    return cols, cols * rows


def show_color(r: int, g: int, b: int) -> None:
    hexcode = f"#{r:02x}{g:02x}{b:02x}"
    fg = f"\033[38;2;{r};{g};{b}m"
    bg = f"\033[48;2;{r};{g};{b}m"
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    text = "\033[38;2;0;0;0m" if lum > 128 else "\033[38;2;255;255;255m"
    print(f"RGB   {r:>3} {g:>3} {b:>3}")
    print(f"HEX   {hexcode}")
    print()
    print(f"  {bg}                    {RESET}  solid block")
    print(f"  {bg}{text}    {hexcode}    {RESET}  labeled block")
    print(f"  {fg}████████████████████{RESET}  foreground text")
    print()


def get_values(step: int):
    vals = list(range(0, 256, step))
    if vals[-1] != 255:
        vals.append(255)
    return vals


def color_at(idx: int, vals: Sequence[Any]):
    n = len(vals)
    return vals[idx // (n * n)], vals[(idx // n) % n], vals[idx % n]


def render_page(vals: Sequence[Any], page: Any, total_pages: str, step: int, cols: int, page_size: int) -> None:
    n = len(vals)
    total = n**3
    start = page * page_size
    end = min(start + page_size, total)
    out = ["\033[H\033[2J"]
    out.append(
        f"\033[1mRGB Demo\033[0m  —  page {page + 1} / {total_pages}"
        f"  —  colors {start}..{end - 1} of {total:,}"
        f"  (step {step})"
    )
    out.append("")
    idx = start
    while idx < end:
        cells = []
        for _ in range(cols):
            if idx >= end:
                break
            r, g, b = color_at(idx, vals)
            cells.append(f"\033[38;2;{r};{g};{b}m███\033[0m {r:3d} {g:3d} {b:3d}")
            idx += 1
        out.append("  ".join(cells).rstrip())
    out.append("")
    out.append("\033[2m[PgUp/PgDn] page  [↑/↓] page  [g] first  [G] last  [q] quit\033[0m")
    sys.stdout.write("\n".join(out) + "\n")
    sys.stdout.flush()


def read_key(fd: Any) -> str:

    ch = os.read(fd, 1)
    if ch == b"\x1b":
        if not select.select([fd], [], [], 0.02)[0]:
            return "esc"
        ch2 = os.read(fd, 1)
        if ch2 == b"[":
            seq = b"["
            while True:
                if not select.select([fd], [], [], 0.02)[0]:
                    return "unknown"
                b = os.read(fd, 1)
                seq += b
                if 0x40 <= b[0] <= 0x7E:
                    break
            return SEQ_MAP.get(b"\x1b" + seq, "unknown")
        if ch2 == b"O":
            if not select.select([fd], [], [], 0.02)[0]:
                return "unknown"
            b = os.read(fd, 1)
            return SEQ_MAP.get(b"\x1bO" + b, "unknown")
        return "unknown"
    try:
        return ch.decode("utf-8")
    except UnicodeDecodeError:
        return "unknown"


def run_demo(step: int) -> None:

    if not sys.stdin.isatty() or not sys.stdout.isatty():
        sys.exit("error: demo mode needs an interactive terminal")
    vals = get_values(step)
    n = len(vals)
    total = n**3
    cols, page_size = compute_layout()
    total_pages = (total + page_size - 1) // page_size
    if total_pages > 1000:
        print(f"--step {step} → {total:,} colors, {total_pages:,} pages.", file=sys.stderr)
        print("That's a lot to page through. Try --step 17 instead.", file=sys.stderr)
        print("Continue anyway? [y/N] ", end="", file=sys.stderr, flush=True)
        try:
            ans = input().strip().lower()
        except (EOFError, KeyboardInterrupt):
            sys.stderr.write("\n")
            return
        if ans != "y":
            return
    fd = sys.stdin.fileno()
    old_attrs = termios.tcgetattr(fd)
    page = 0
    try:
        tty.setraw(fd)
        sys.stdout.write("\033[?1049h\033[?25l")
        sys.stdout.flush()
        while True:
            render_page(vals, page, total_pages, step, cols, page_size)
            key = read_key(fd)
            if key in ("q", "Q", "esc"):
                break
            if key in ("pgup", "up", "b", "B"):
                page = max(0, page - 1)
            elif key in ("pgdn", "down", " ", "n", "N"):
                page = min(total_pages - 1, page + 1)
            elif key == "g":
                page = 0
            elif key == "G":
                page = total_pages - 1
    finally:
        sys.stdout.write("\033[?25h\033[?1049l")
        sys.stdout.flush()
        termios.tcsetattr(fd, termios.TCSADRAIN, old_attrs)


def main(argv: list[Any]) -> None:
    opts = parse_args(argv)
    if opts["demo"]:
        run_demo(opts["step"])
    else:
        show_color(*opts["rgb"])


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except KeyboardInterrupt:
        sys.exit(130)
