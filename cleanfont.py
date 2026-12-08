#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations

import re
import sys
from typing import Any


CJK_BLOCKS: list[tuple[Any, ...]] = [
    (0x2E80, 0x2EFF),
    (0x2F00, 0x2FDF),
    (0x3000, 0x303F),
    (0x31C0, 0x31EF),
    (0x3200, 0x32FF),
    (0x3300, 0x33FF),
    (0x3400, 0x4DBF),
    (0x4E00, 0x9FFF),
    (0xF900, 0xFAFF),
    (0xFE30, 0xFE4F),
    (0xFF00, 0xFFEF),
    (0x20000, 0x2A6DF),
    (0x2A700, 0x2EBEF),
    (0x2F800, 0x2FA1F),
    (0x30000, 0x323AF),
]

FONT_EXTS: set[str] = {".ttf", ".otf", ".woff", ".woff2"}
TEXT_EXTS: set[str] = {".css", ".min.css", ".html", ".htm"}

FONT_MIME: dict[str, str] = {
    "ttf": "font/ttf",
    "otf": "font/otf",
    "woff": "font/woff",
    "woff2": "font/woff2",
}

CSS_URL_RE = re.compile(
    r"url\(\s*(['\"]?)(data:font/(?:ttf|otf|woff|woff2);base64,)([A-Za-z0-9+/=]+)\1\s*\)",
    re.IGNORECASE,
)
HTML_SRC_RE = re.compile(
    r"(src|href)\s*=\s*(['\"])(data:font/(?:ttf|otf|woff|woff2);base64,)([A-Za-z0-9+/=]+)\2",
    re.IGNORECASE,
)


def is_cjk(cp: Any) -> bool:
    return any(lo <= cp <= hi for lo, hi in CJK_BLOCKS)


def make_options():
    from fontTools import subset

    opts = subset.Options()
    opts.layout_features = ["*"]
    opts.name_IDs = ["*"]
    opts.name_languages = ["*"]
    opts.notdef_outline = True
    opts.recommended_glyphs = True
    opts.glyph_names = True
    return opts


def subset_font_data(data: bytes, ext: str) -> bytes | None:
    import contextlib
    import os
    import tempfile
    from pathlib import Path

    from fontTools import subset

    opts = make_options()
    fd, tmp = tempfile.mkstemp(prefix=".cleanfont-", suffix=f".{ext}")
    os.close(fd)
    try:
        Path(tmp).write_bytes(data)
        font = subset.load_font(tmp, opts)
        try:
            cmap = font.getBestCmap()
            keep = sorted(cp for cp in cmap if not is_cjk(cp))
            if len(keep) == len(cmap):
                return None
            sub = subset.Subsetter(options=opts)
            sub.populate(unicodes=keep)
            sub.subset(font)
            out_fd, out_tmp = tempfile.mkstemp(prefix=".cleanfont-out-", suffix=f".{ext}")
            os.close(out_fd)
            try:
                subset.save_font(font, out_tmp, opts)
                return Path(out_tmp).read_bytes()
            finally:
                with contextlib.suppress(OSError):
                    os.unlink(out_tmp)
        finally:
            font.close()
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


def process_text_file(path: str) -> bool:
    from pathlib import Path

    text = Path(path).read_text(encoding="utf-8", errors="replace")
    original = text
    changed = False

    def replace_css(m: re.Match) -> str:

        nonlocal changed
        import base64

        ext = (
            "woff2"
            if "woff2" in m.group(2)
            else "woff"
            if "woff" in m.group(2)
            else "ttf"
            if "ttf" in m.group(2)
            else "otf"
        )
        try:
            data = base64.b64decode(m.group(3))
            new_data = subset_font_data(data, ext)
            if new_data is None:
                return m.group(0)
            changed = True
            return f"url({m.group(1)}{m.group(2)}{base64.b64encode(new_data).decode('ascii')}{m.group(1)})"
        except Exception:
            return m.group(0)

    def replace_html(m: re.Match) -> str:

        nonlocal changed
        import base64

        ext = (
            "woff2"
            if "woff2" in m.group(3)
            else "woff"
            if "woff" in m.group(3)
            else "ttf"
            if "ttf" in m.group(3)
            else "otf"
        )
        try:
            data = base64.b64decode(m.group(4))
            new_data = subset_font_data(data, ext)
            if new_data is None:
                return m.group(0)
            changed = True
            return f"{m.group(1)}={m.group(2)}{m.group(3)}{base64.b64encode(new_data).decode('ascii')}{m.group(2)}"
        except Exception:
            return m.group(0)

    text = CSS_URL_RE.sub(replace_css, text)
    text = HTML_SRC_RE.sub(replace_html, text)

    if changed:
        from dh import atomic_write

        atomic_write(path, text, encoding="utf-8", mode_from=path)
        print(f"{path}: cleaned embedded fonts")
        return True
    return False


def subset_inplace(path: str) -> None:
    import contextlib
    import os
    import tempfile
    from pathlib import Path

    from fontTools import subset

    opts = make_options()
    font = subset.load_font(path, opts)
    tmp = None
    try:
        cmap = font.getBestCmap()
        keep = sorted(cp for cp in cmap if not is_cjk(cp))
        dropped = len(cmap) - len(keep)
        if dropped == 0:
            print(f"{path}: no CJK glyphs, skipping")
            return

        print(f"{path}: keeping {len(keep):,} code points (dropping {dropped:,})")
        sub = subset.Subsetter(options=opts)
        sub.populate(unicodes=keep)
        sub.subset(font)

        ext = os.path.splitext(path)[1]
        d = os.path.dirname(os.path.abspath(path)) or "."
        fd, tmp = tempfile.mkstemp(prefix=".cleanfont-", suffix=ext, dir=d)
        os.close(fd)

        subset.save_font(font, tmp, opts)
        font.close()
        font = None

        from dh import atomic_write

        atomic_write(path, Path(tmp).read_bytes(), format="bytes", mode_from=path)
        tmp = None
    finally:
        if font is not None:
            font.close()
        if tmp is not None and Path(tmp).exists():
            with contextlib.suppress(OSError):
                os.unlink(tmp)


def collect_targets(args: list[Any]):
    import os
    from pathlib import Path

    if not args:
        args = ["."]
    seen, out = set(), []
    for a in args:
        if Path(a).is_dir():
            for root, _dirs, names in os.walk(a):
                for n in names:
                    ext = os.path.splitext(n)[1].lower()
                    if ext in FONT_EXTS or ext in TEXT_EXTS:
                        p = os.path.join(root, n)
                        rp = os.path.realpath(p)
                        if rp not in seen:
                            seen.add(rp)
                            out.append(p)
        else:
            rp = os.path.realpath(a)
            if rp not in seen:
                seen.add(rp)
                out.append(a)
    return out


def main(argv: list[Any]) -> int:
    import os

    files = collect_targets(argv)
    if not files:
        print("no font or text files found", file=sys.stderr)
        return 1

    failures = 0
    for p in files:
        try:
            ext = os.path.splitext(p)[1].lower()
            if ext in FONT_EXTS:
                subset_inplace(p)
            elif ext in TEXT_EXTS:
                process_text_file(p)
        except Exception as e:
            print(f"{p}: ERROR: {e}", file=sys.stderr)
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
