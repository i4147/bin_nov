#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a subcommand-driven color utility that extracts hex and rgb() colors from text or file trees, renders ANSI swatch previews, writes an HTML swatch page, converts hex to RGB, prints random color blocks, and sorts hex color files by hue.

## Goal

Termux CLI with six required subcommands: html, extract, extract-show, hex2rgb, showcolor, sorthue. It reuses dh helpers where available (atomic_write always; cprint, is_binary, should_skip with documented fallbacks) and includes the shared scandir-based rglob helper.

## Interface

Color frozen dataclass (slots): r, g, b int, a float = 1.0; as_tuple() -> (r, g, b, a); to_hex() -> lowercase "#rrggbb" (alpha omitted). Regex behavior: HEX_RE matches a hash followed by 6 or 3 hex digits with a word boundary, capturing only the digits; FULL_HEX_RE matches a whole line of exactly # plus 6 hex digits; BARE_HEX_RE matches standalone runs of 3, 6 or 8 hex digits not adjacent to other hex characters; RGB_RE matches rgb() and rgba() calls with decimal components and an optional alpha, case-insensitive. RESET holds the ANSI reset escape.

Helpers: _walk_files(root) (the root itself when it is a file, else os.walk filtered by dh.should_skip); _clamp(x) (0 when below 0, else min(x, 1)); _luminance(r, g, b) (relative luminance with sRGB linearization and weights 0.2126, 0.7152, 0.0722); _bg and _fg build 24-bit ANSI background and foreground escapes from the components; _text_color(r, g, b) returns black when luminance exceeds 0.35 else white; _hex_to_color(hex_str) (3 digits doubled per nibble; 6 digits split into bytes; 8 digits set alpha from the last byte divided by 255; other lengths raise ValueError); _match_rgba(match) (components must be within 0..255 else None; alpha above 1 is divided by 255 and then clamped); _extract_colors(text) collects bare-hex matches then rgba matches, order preserved, invalid hex silently skipped; _decode_file(path, max_size) returns None for oversized or unreadable files, otherwise decodes strict utf-8, then utf-16, then latin-1, falling back to utf-8 with replacement; _display_colors(colors, max_colors=200) deduplicates by as_tuple, sorts by (luminance, r, g, b), caps the list, prints "Found N unique colors (showing M)", then for each color a hex swatch line and an rgba line (alpha with three decimals), each drawn as background plus contrasting foreground plus two spaces plus the text plus reset, with a blank line between colors. Handlers cmd_html, cmd_extract, cmd_extract_show, cmd_hex2rgb, cmd_showcolor, cmd_sorthue(args) -> int; main(argv=None) -> int.

CLI (subparsers required, dest "command"): html: input nargs="?" default "/sdcard/colors", output nargs="?" default "/sdcard/colors.html". extract: path nargs="?" default ".", -o/--output default "colors". extract-show: path nargs="?" default ".", -m/--max-colors int default 200, -M/--max-size int default 5000000, -e/--ext action append default [] ("File extension to include (repeatable)"). hex2rgb: positional hex, -f/--format choices tuple, dict default dict, -a/--allow-short store_true ("Allow 3-digit #abc form"). showcolor: -c/--count int default None ("Number of blocks (default: random 1-999)"). sorthue: positional file.

## Behavior & Invariants

- html: reads the input text file line by line; every non-blank stripped line becomes a color, prefixed with a hash when it lacks one; the output is a minimal HTML document (head with title "Color Display", one div per color carrying background-color styling and the color text) written via dh.atomic_write; prints "<output> created"; exit 0.
- extract: walks the path skipping binary files, reads text utf-8 with errors="ignore", collects HEX_RE digit groups into a set, doubles 3-digit groups, and writes the sorted unique 6-digit strings (no hash prefix) newline-joined via atomic_write; prints "<N> colors found" (N counted before expansion) through cprint; exit 0.
- extract-show: rglob "*" over the path; a file is skipped when it is binary unless its lowercased suffix is listed in --ext; contents are decoded and scanned; "No colors found." plus exit 0 when nothing is found, otherwise the ANSI swatch display.
- hex2rgb: strips a leading hash; a 3-digit value requires --allow-short (error to stderr, exit 1); any other length except 6 errors to stderr with exit 1; prints a tuple literal or a dict literal (keys r, g, b) per --format.
- showcolor: n is the given count or random.randrange(1000); prints n swatch lines, each a random RGB 24-bit background, four spaces, reset, then the three component numbers separated by spaces.
- sorthue: keeps only lines matching FULL_HEX_RE, sorts them by colorsys.rgb_to_hsv, and rewrites the file in place (utf-8, direct write) with lowercased lines each terminated by a newline; non-matching lines are dropped; exit 0.

## Known Issues

The bundled dh fallback for is_binary opens the file with an invalid keyword argument instead of binary-read mode, so the fallback path treats every file as binary; the fixed fallback opens in binary-read mode and tests for a NUL byte in the first 1024 bytes. The fallback cprint must tolerate the color keyword (ignore it and print plainly). showcolor loops range(1, n) and therefore prints n-1 blocks (none when n is 1 or less); the fixed behavior prints exactly n blocks.

## Constraints

Stdlib: argparse, colorsys, contextlib, dataclasses, fnmatch, os, pathlib, random, re, sys, typing. Third-party: dh — atomic_write(path, text, encoding=...) and optionally cprint, is_binary, should_skip with the fallbacks above. Keep the shared rglob strategy and the exact ANSI escape forms.
"""

from __future__ import annotations
import argparse
import colorsys
import contextlib
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import random
import re
import sys
from typing import TYPE_CHECKING, Any, Iterator, Optional, Sequence

from dh import atomic_write


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


try:
    from dh import cprint, is_binary, should_skip
except ImportError:

    def cprint(*args: Any, **kwargs: Any) -> None:
        print(*args, **kwargs)

    def is_binary(path: str | bytes | Path) -> bool:
        try:
            with open(path, color="rb") as f:
                return b"\x00" in f.read(1024)
        except Exception:
            return True

    def should_skip(path: Path) -> bool:
        return False


HEX_RE = re.compile(r"#([a-fA-F0-9]{6}|[a-fA-F0-9]{3})\b")
FULL_HEX_RE = re.compile(r"^#([0-9a-fA-F]{6})$")
BARE_HEX_RE = re.compile(r"(?<![0-9A-Fa-f])" r"(?:[0-9A-Fa-f]{3}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})" r"(?![0-9A-Fa-f])")
RGB_RE = re.compile(
    r"\brgba?\(\s*(?P<r>\d{1,3})\s*,\s*(?P<g>\d{1,3})\s*,\s*" r"(?P<b>\d{1,3})(?:\s*,\s*(?P<a>[\d\.]+))?\s*\)\b",
    re.IGNORECASE,
)
RESET: str = "\x1b[0m"


def _walk_files(root: Path) -> Iterator[Path]:

    if root.is_file():
        yield root
        return
    for dirpath, _dirs, filenames in os.walk(root, topdown=True):
        d = Path(dirpath)
        for name in filenames:
            p = d / name
            if not should_skip(p):
                yield p


def _clamp(x: float) -> float:
    return 0.0 if x < 0.0 else min(x, 1.0)


def _luminance(r: int, g: int, b: int) -> float:

    def f(x: float) -> float:
        x /= 255.0
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4

    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def _bg(r: int, g: int, b: int) -> str:
    return f"\x1b[48;2;{r};{g};{b}m"


def _fg(r: int, g: int, b: int) -> str:
    return f"\x1b[38;2;{r};{g};{b}m"


def _text_color(r: int, g: int, b: int) -> tuple[int, int, int]:
    return (0, 0, 0) if _luminance(r, g, b) > 0.35 else (255, 255, 255)


@dataclass(frozen=True, slots=True)
class Color:
    r: int
    g: int
    b: int
    a: float = 1.0

    def as_tuple(self) -> tuple[int, int, int, float]:
        return (self.r, self.g, self.b, self.a)

    def to_hex(self) -> str:
        return f"#{self.r:02x}{self.g:02x}{self.b:02x}"


def _hex_to_color(hex_str: str) -> Color:
    if len(hex_str) == 3:
        r = int(hex_str[0] * 2, 16)
        g = int(hex_str[1] * 2, 16)
        b = int(hex_str[2] * 2, 16)
        a = 1.0
    elif len(hex_str) == 6:
        r = int(hex_str[0:2], 16)
        g = int(hex_str[2:4], 16)
        b = int(hex_str[4:6], 16)
        a = 1.0
    elif len(hex_str) == 8:
        r = int(hex_str[0:2], 16)
        g = int(hex_str[2:4], 16)
        b = int(hex_str[4:6], 16)
        a = int(hex_str[6:8], 16) / 255.0
    else:
        msg = f"Unexpected hex length: {len(hex_str)}"
        raise ValueError(msg)
    return Color(r=r, g=g, b=b, a=a)


def _match_rgba(m: "re.Match[str]") -> Optional[Color]:
    r = int(m.group("r"))
    g = int(m.group("g"))
    b = int(m.group("b"))
    if not (0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255):
        return None
    raw_a = m.groupdict().get("a")
    if raw_a is None:
        a = 1.0
    else:
        n = float(raw_a)
        a = n / 255.0 if n > 1.0 else n
        a = _clamp(a)
    return Color(r=r, g=g, b=b, a=a)


def _extract_colors(text: str) -> list[Color]:

    out: list[Color] = []
    for hm in BARE_HEX_RE.finditer(text):
        with contextlib.suppress(Exception):
            out.append(_hex_to_color(hm.group(0)))
    for rm in RGB_RE.finditer(text):
        c = _match_rgba(rm)
        if c is not None:
            out.append(c)
    return out


def _display_colors(colors: Sequence[Color], max_colors: int = 200) -> None:
    seen: dict[tuple[int, int, int, float], Color] = {}
    for c in colors:
        seen[c.as_tuple()] = c
    unique = list(seen.values())
    unique.sort(key=lambda c: (_luminance(c.r, c.g, c.b), c.r, c.g, c.b))
    if len(unique) > max_colors:
        unique = unique[:max_colors]
    print(f"Found {len(seen)} unique colors (showing {len(unique)}).")
    for c in unique:
        bg = _bg(c.r, c.g, c.b)
        fg = _fg(*_text_color(c.r, c.g, c.b))
        hex_s = c.to_hex()
        rgba_s = f"rgba({c.r},{c.g},{c.b},{c.a:.3f})"
        print(f"{bg}{fg}  {hex_s}  {RESET}")
        print(f"{bg}{fg}  {rgba_s}  {RESET}")
        print()


def _decode_file(path: Path, max_size: int) -> Optional[str]:
    try:
        if path.stat().st_size > max_size:
            return None
        raw = path.read_bytes()
        for enc in ("utf-8", "utf-16", "latin-1"):
            try:
                return raw.decode(enc, errors="strict")
            except Exception:
                pass
        return raw.decode("utf-8", errors="replace")
    except Exception:
        return None


def cmd_html(args: argparse.Namespace) -> int:

    in_path = Path(args.input)
    out_path = Path(args.output)
    with in_path.open(encoding="utf-8") as f:
        lines = f.readlines()
    colors: list[str] = []
    for d in lines:
        s = d.strip()
        if not s:
            continue
        if s.startswith("#"):
            colors.append(s)
        else:
            colors.append(f"#{s}")
    parts: list[str] = ["<html>", "<head>", "<title>Color Display</title>", "</head>", "<body>"]
    for c in colors:
        parts.append(f'<div style="background-color:{c}">{c}</div>')
    parts.append("</body>")
    parts.append("</html>")
    atomic_write(out_path, "\n".join(parts), encoding="utf-8")
    print(f"{out_path} created")
    return 0


def cmd_extract(args: argparse.Namespace) -> int:

    root = Path(args.path)
    found: set[str] = set()
    for f in _walk_files(root):
        if is_binary(str(f)):
            continue
        try:
            content = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        found.update(HEX_RE.findall(content))
    count = len(found)
    expanded: list[str] = []
    for c in found:
        expanded.append(c * 2 if len(c) == 3 else c)
    result = sorted({c for c in expanded if len(c) != 3})
    atomic_write(Path(args.output), "\n".join(result), encoding="utf-8")
    cprint(f"{count} colors found", color="green")
    return 0


def cmd_extract_show(args: argparse.Namespace) -> int:

    root = Path(args.path)
    allowed_ext: set[str] = set(args.ext or [])
    collected: list[Color] = []
    for f in rglob(root, "*"):
        if not f.is_file():
            continue
        if f.suffix.lower() not in allowed_ext and is_binary(str(f)):
            continue
        content = _decode_file(f, args.max_size)
        if not content:
            continue
        found = _extract_colors(content)
        if found:
            collected.extend(found)
    if not collected:
        print("No colors found.")
        return 0
    _display_colors(collected, max_colors=args.max_colors)
    return 0


def cmd_hex2rgb(args: argparse.Namespace) -> int:

    h = args.hex.lstrip("#")
    if not args.allow_short and len(h) == 3:
        print("Error: short hex requires --allow-short", file=sys.stderr)
        return 1
    if len(h) == 3:
        r = int(h[0] * 2, 16)
        g = int(h[1] * 2, 16)
        b = int(h[2] * 2, 16)
    elif len(h) == 6:
        r = int(h[0:2], 16)
        g = int(h[2:4], 16)
        b = int(h[4:6], 16)
    else:
        print(f"Error: unexpected hex length {len(h)}", file=sys.stderr)
        return 1
    if args.format == "tuple":
        print((r, g, b))
    else:
        print({"r": r, "g": g, "b": b})
    return 0


def cmd_showcolor(args: argparse.Namespace) -> int:

    n = args.count if args.count is not None else random.randrange(1000)
    for _ in range(1, n):
        r = random.randrange(256)
        g = random.randrange(256)
        b = random.randrange(256)
        print(f"{_bg(r, g, b)}        {RESET} {r!s} {g!s} {b!s}")
    return 0


def cmd_sorthue(args: argparse.Namespace) -> int:

    p = Path(args.file)

    def key(line: str) -> tuple[float, float, float]:

        r = int(line[1:3], 16) / 255
        g = int(line[3:5], 16) / 255
        b = int(line[5:7], 16) / 255
        return colorsys.rgb_to_hsv(r, g, b)

    with p.open(encoding="utf-8") as f:
        colors = [n.strip() for n in f if FULL_HEX_RE.match(n.strip())]
    colors.sort(key=key)
    with p.open("w", encoding="utf-8") as f:
        f.writelines(c.lower() + "\n" for c in colors)
    return 0


def main(argv: Optional[list[str]] = None) -> int:

    parser = argparse.ArgumentParser(description="Merged color utilities.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("html", help="Write an HTML color display page.")
    p.add_argument("input", nargs="?", default="/sdcard/colors")
    p.add_argument("output", nargs="?", default="/sdcard/colors.html")
    p.set_defaults(func=cmd_html)
    p = sub.add_parser("extract", help="Scan for hex colors and write them out.")
    p.add_argument("path", nargs="?", default=".")
    p.add_argument("-o", "--output", default="colors")
    p.set_defaults(func=cmd_extract)
    p = sub.add_parser("extract-show", help="Scan and print ANSI color swatches.")
    p.add_argument("path", nargs="?", default=".")
    p.add_argument("-m", "--max-colors", type=int, default=200)
    p.add_argument("-M", "--max-size", type=int, default=5_000_000)
    p.add_argument("-e", "--ext", action="append", default=[], help="File extension to include (repeatable).")
    p.set_defaults(func=cmd_extract_show)
    p = sub.add_parser("hex2rgb", help="Convert a hex color to RGB.")
    p.add_argument("hex")
    p.add_argument("-f", "--format", choices=["tuple", "dict"], default="dict")
    p.add_argument("-a", "--allow-short", action="store_true", help="Allow 3-digit #abc form.")
    p.set_defaults(func=cmd_hex2rgb)
    p = sub.add_parser("showcolor", help="Print random ANSI color blocks.")
    p.add_argument("-c", "--count", type=int, default=None, help="Number of blocks (default: random 1-999).")
    p.set_defaults(func=cmd_showcolor)
    p = sub.add_parser("sorthue", help="Sort #rrggbb lines by HSV hue.")
    p.add_argument("file")
    p.set_defaults(func=cmd_sorthue)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
