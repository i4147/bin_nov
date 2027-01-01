#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement neg.py, a CLI tool that inverts the colours of image files in place, preserving alpha channels and EXIF/ICC/DPI metadata, writing each file atomically.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, docstring describing usage `neg IMAGE [IMAGE ...]` and JPEG quality 95; stdlib io/pathlib/sys/typing plus third-party Pillow (Image, ImageOps, UnidentifiedImageError) and `from dh import atomic_write` — dh is a device-side helper lib; here `atomic_write(path_str, data_bytes)` replaces a file's contents atomically with binary data.

Constants: `DIRECT_MODES` = set of modes L, RGB, CMYK; `META_KEYS` = tuple (exif, icc_profile, dpi).

Functions:
- `negate(img: Image.Image) -> Image.Image` — direct-invert modes L/RGB/CMYK with ImageOps.invert; otherwise detect alpha via an A band or a transparency info entry: for alpha images invert only RGB of the RGBA split and re-merge with the untouched alpha; anything else converts to RGB and inverts.
- `negate_inplace(path: Path) -> None` — resolve the path; raise FileNotFoundError for missing files. Open with PIL, load, record the format (raise ValueError `unknown image format` when absent), capture whichever META_KEYS are present in img.info, negate, then serialize to an in-memory buffer saving with the original format plus the captured metadata and quality 95 when the format is JPEG, and atomically replace the original file with those bytes.
- `main(argv: list[str]) -> int` — fewer than two argv items prints `usage: <script name> IMAGE [IMAGE ...]` to stderr and returns 2. For each path argument: negate in place and print `negated <path>`; on UnidentifiedImageError, FileNotFoundError, OSError, or ValueError print `error: <path>: <exc>` to stderr and continue, with overall return status 1 if any file failed, else 0.

## Behavior
Entry: under main guard `sys.exit(main(sys.argv))`. Per-file failures never abort the batch.
"""

from __future__ import annotations
import io
from pathlib import Path
import sys
from typing import TYPE_CHECKING

from dh import atomic_write
from PIL import Image, ImageOps, UnidentifiedImageError


DIRECT_MODES: set[str] = {"L", "RGB", "CMYK"}

META_KEYS: tuple[str, str, str] = ("exif", "icc_profile", "dpi")


def negate(img: Image.Image) -> Image.Image:

    if img.mode in DIRECT_MODES:
        return ImageOps.invert(img)

    has_alpha = "A" in img.getbands() or "transparency" in img.info
    if has_alpha:
        r, g, b, a = img.convert("RGBA").split()
        rgb = ImageOps.invert(Image.merge("RGB", (r, g, b)))
        r, g, b = rgb.split()
        return Image.merge("RGBA", (r, g, b, a))

    return ImageOps.invert(img.convert("RGB"))


def negate_inplace(path: Path) -> None:

    path = path.resolve()
    if not path.is_file():
        raise FileNotFoundError(path)

    with Image.open(path) as img:
        img.load()
        fmt = img.format
        if not fmt:
            msg = "unknown image format"
            raise ValueError(msg)
        meta = {k: img.info[k] for k in META_KEYS if k in img.info}
        out = negate(img)

    save_kwargs = dict(meta)
    if fmt == "JPEG":
        save_kwargs["quality"] = 95

    buf = io.BytesIO()
    out.save(buf, format=fmt, **save_kwargs)
    atomic_write(str(path), buf.getvalue())


def main(argv: list[str]) -> int:

    if len(argv) < 2:
        print(f"usage: {Path(argv[0]).name} IMAGE [IMAGE ...]", file=sys.stderr)
        return 2

    rc = 0
    for arg in argv[1:]:
        p = Path(arg)
        try:
            negate_inplace(p)
            print(f"negated {p}")
        except (UnidentifiedImageError, FileNotFoundError, OSError, ValueError) as exc:
            print(f"error: {p}: {exc}", file=sys.stderr)
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
