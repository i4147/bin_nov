#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a CLI that extracts hex and rgb/rgba color literals from text files under the current directory and renders them as ANSI truecolor swatch blocks with readable labels.

## Goal
Walk "." recursively, read text-like files (5 MB cap each), collect every color literal, deduplicate, sort by luminance, and print swatch blocks showing each color's hex and rgba forms; print "No colors found." when none exist.

## Interface
- HEX_RE: runs of 3, 6 or 8 hex digits not bordered by further hex digits (verbose pattern, no "#" required). RGBA_RE: word-boundary-anchored rgb(...) or rgba(...) with three comma-separated channels of 1-3 digits and an optional alpha of digits and dots, case-insensitive.
- @dataclass(frozen=True) Color: r: int, g: int, b: int, a: float = 1.0; as_tuple() -> tuple[int, int, int, float].
- clamp01(x: float) -> float: 0.0 below zero, capped at 1.0.
- parse_hex_to_rgba(hex_body: str) -> Color: 3 digits expand each nibble doubled; 6 digits split into byte pairs; 8 digits add alpha as the last byte over 255.0; any other length raises ValueError.
- parse_rgba_match(m: re.Match) -> Color | None: channels outside 0-255 return None; a missing alpha is 1.0; an alpha above 1.0 is divided by 255.0; the result is clamped into [0, 1].
- extract_colors_from_text(text: str) -> list[Color]: every HEX_RE match parsed first (unparseable ones silently dropped), then every RGBA_RE match.
- TEXT_LIKE_EXTS: a set of lowercase text-file extensions (source intended common text formats such as .txt, .md, .css, .html, .htm, .js, .json; see Known Issues).
- iter_text_files(root: Path) -> Iterable[Path]: uses rglob "*" (recursive fnmatch over entry names below root returning Paths for files and directories; skips symlinks; prunes the default _RGLIB_SKIP_DIRS set of VCS, cache, venv, node_modules, build/dist/target and IDE directories; unreadable directories yield nothing; slashed patterns delegate to pathlib.Path.rglob) and yields files whose lowercase suffix is in TEXT_LIKE_EXTS or that dh.is_binary(str(path)) reports as text.
- safe_read_text(path: Path, limit_bytes: int = 5000000) -> str | None: files over the limit or unreadable return None; decode attempts in order utf-8, utf-16, latin-1 (strict), finally utf-8 with errors="replace".
- rgba_to_hex(c: Color) -> str: "#rrggbb", lowercase.
- rgb_to_luminance(r: int, g: int, b: int) -> float: WCAG sRGB linearization (channel over 255, linearized below or above the 0.04045 threshold) weighted 0.2126, 0.7152, 0.0722.
- ansi_rgb_bg(r, g, b) -> str: CSI 48;2;r;g;b m. ansi_rgb_fg(r, g, b) -> str: CSI 38;2;r;g;b m. ANSI_RESET: CSI 0 m.
- best_text_color(c: Color) -> tuple[int, int, int]: (0, 0, 0) when luminance is above 0.35, else (255, 255, 255).
- demo_color_blocks(colors: list[Color], max_items: int = 200) -> None: deduplicates by as_tuple, sorts by (luminance, r, g, b), truncates to max_items; prints "Found {unique} unique colors (showing {shown})."; per color prints two swatch lines — the hex form and the "rgba(r,g,b,a)" form with three alpha decimals — each drawn with the color as background and the contrast-chosen foreground, reset afterward, separated by a blank line.
- main() -> None: collects colors from every text file under "."; none prints "No colors found."; otherwise demo_color_blocks(found, max_items=200). Entry: raise SystemExit(main()).

## Known Issues
- The source assigns TEXT_LIKE_EXTS = TXT_EXT where TXT_EXT is undefined, so importing the module raises NameError. The fixed module defines TEXT_LIKE_EXTS directly as a set of lowercase text extensions and never references TXT_EXT.

## Constraints
 Stdlib: contextlib, dataclasses, fnmatch, os, pathlib, re. External: dh.is_binary(str_path) -> bool, a heuristic binary-file check (NUL-byte sniffing) used to admit non-listed text files.
"""

from __future__ import annotations
import contextlib
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re

from typing import Iterable

from dh import is_binary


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


HEX_RE = re.compile(
    r"""
    (?<![0-9A-Fa-f])
    (?:
        [0-9A-Fa-f]{3}
        |[0-9A-Fa-f]{6}
        |[0-9A-Fa-f]{8}
    )
    (?![0-9A-Fa-f])
    """,
    re.VERBOSE,
)
RGBA_RE = re.compile(
    r"""
    \b
    rgba?
    \(
        \s*
        (?P<r>\d{1,3})
        \s*,\s*
        (?P<g>\d{1,3})
        \s*,\s*
        (?P<b>\d{1,3})
        (?: \s*,\s*(?P<a>[\d\.]+) )?
        \s*
    \)
    \b
    """,
    re.VERBOSE | re.IGNORECASE,
)


@dataclass(frozen=True)
class Color:
    r: int
    g: int
    b: int
    a: float = 1.0

    def as_tuple(self) -> tuple[int, int, int, float]:
        return self.r, self.g, self.b, self.a


def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else min(x, 1.0)


def parse_hex_to_rgba(hex_body: str) -> Color:
    if len(hex_body) == 3:
        r = int(hex_body[0] * 2, 16)
        g = int(hex_body[1] * 2, 16)
        b = int(hex_body[2] * 2, 16)
        a = 1.0
    elif len(hex_body) == 6:
        r = int(hex_body[0:2], 16)
        g = int(hex_body[2:4], 16)
        b = int(hex_body[4:6], 16)
        a = 1.0
    elif len(hex_body) == 8:
        r = int(hex_body[0:2], 16)
        g = int(hex_body[2:4], 16)
        b = int(hex_body[4:6], 16)
        aa = int(hex_body[6:8], 16)
        a = aa / 255.0
    else:
        msg = f"Unexpected hex length: {len(hex_body)}"
        raise ValueError(msg)
    return Color(r=r, g=g, b=b, a=a)


def parse_rgba_match(m: re.Match) -> Color | None:
    r = int(m.group("r"))
    g = int(m.group("g"))
    b = int(m.group("b"))
    a_str = m.groupdict().get("a")
    if not (0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255):
        return None
    if a_str is None:
        a = 1.0
    else:
        a_val = float(a_str)
        a = a_val / 255.0 if a_val > 1.0 else a_val
        a = clamp01(a)
    return Color(r=r, g=g, b=b, a=a)


def extract_colors_from_text(text: str) -> list[Color]:
    colors: list[Color] = []
    for hm in HEX_RE.finditer(text):
        hex_body = hm.group(0)
        with contextlib.suppress(Exception):
            colors.append(parse_hex_to_rgba(hex_body))
    for rm in RGBA_RE.finditer(text):
        c = parse_rgba_match(rm)
        if c is not None:
            colors.append(c)
    return colors


TEXT_LIKE_EXTS = {".txt", ".md", ".css", ".html", ".htm", ".js", ".json"}


def iter_text_files(root: Path) -> Iterable[Path]:
    for path in rglob(root, "*"):
        if not path.is_file():
            continue
        ext = path.suffix.lower()
        if ext in TEXT_LIKE_EXTS or not is_binary(str(path)):
            yield path


def safe_read_text(path: Path, limit_bytes: int = 5000000) -> str | None:
    try:
        size = path.stat().st_size
        if size > limit_bytes:
            return None
        data = path.read_bytes()
        for enc in ("utf-8", "utf-16", "latin-1"):
            try:
                return data.decode(enc, errors="strict")
            except Exception:
                pass
        return data.decode("utf-8", errors="replace")
    except Exception:
        return None


def rgba_to_hex(c: Color) -> str:
    return f"#{c.r:02x}{c.g:02x}{c.b:02x}"


def rgb_to_luminance(r: int, g: int, b: int) -> float:
    def lin(x: int):
        x = x / 255.0
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4

    R = lin(r)
    G = lin(g)
    B = lin(b)
    return 0.2126 * R + 0.7152 * G + 0.0722 * B


def ansi_rgb_bg(r: int, g: int, b: int) -> str:
    return f"\x1b[48;2;{r};{g};{b}m"


def ansi_rgb_fg(r: int, g: int, b: int) -> str:
    return f"\x1b[38;2;{r};{g};{b}m"


ANSI_RESET = "\x1b[0m"


def best_text_color(c: Color) -> tuple[int, int, int]:
    lum = rgb_to_luminance(c.r, c.g, c.b)
    return (0, 0, 0) if lum > 0.35 else (255, 255, 255)


def demo_color_blocks(colors: list[Color], max_items: int = 200) -> None:
    uniq: dict[tuple[int, int, int, float], Color] = {}
    for c in colors:
        uniq[c.as_tuple()] = c
    all_colors = list(uniq.values())
    all_colors.sort(key=lambda c: (rgb_to_luminance(c.r, c.g, c.b), c.r, c.g, c.b))
    if len(all_colors) > max_items:
        all_colors = all_colors[:max_items]
    print(f"Found {len(uniq)} unique colors (showing {len(all_colors)}).")
    for c in all_colors:
        fg_r, fg_g, fg_b = best_text_color(c)
        bg = ansi_rgb_bg(c.r, c.g, c.b)
        fg = ansi_rgb_fg(fg_r, fg_g, fg_b)
        rgba_str = f"rgba({c.r},{c.g},{c.b},{c.a:.3f})"
        hex_str = rgba_to_hex(c)
        block = f"{bg}{fg}  {hex_str}  {ANSI_RESET}"
        text = f"{bg}{fg}  {rgba_str}  {ANSI_RESET}"
        print(block + "\n" + text + "\n")


def main() -> None:
    root = Path(".")
    all_found: list[Color] = []
    for path in iter_text_files(root):
        text = safe_read_text(path)
        if not text:
            continue
        found = extract_colors_from_text(text)
        if found:
            all_found.extend(found)
    if not all_found:
        print("No colors found.")
        return
    demo_color_blocks(all_found, max_items=200)


if __name__ == "__main__":
    raise SystemExit(main())
