#!/data/data/com.termux/files/usr/bin/env python

"""
Read and generate QR codes. The read subcommand decodes the codes of the given images or directories with pyzbar or OpenCV (--qr-only, --data-only, --json) and make renders a new code from the data with the qrcode package.

Usage:
    qrcode_tool {read,make} [options]

Positional arguments:
    images ... data

Subcommands:
    read Decode codes in image file(s)/dir(s) make Generate a QR code image (needs qrcode pkg)

Options:
    --qr-only Ignore non-QR barcodes (qrcoder) --data-only Print payloads only --verbose Also print symbol positions --json JSON output -o, --output --size Force square pixel size

Examples:
    $ qrcode_tool read qr.png $ qrcode_tool make 'hello' -o hello.png

Command-line script:
    run python qrcode_tool.py or the qrcode_tool command.

"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
import contextlib
from dataclasses import asdict, dataclass
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Any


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


@dataclass(slots=True)
class DecodedCode:
    data: str
    kind: str
    position: str = ""


def decode_with_pyzbar(image: object, qr_only: bool) -> list[DecodedCode] | None:
    from pyzbar.pyzbar import decode

    try:
        pass
    except ImportError:
        return None
    results: list[DecodedCode] = []
    for symbol in decode(image):
        kind: str = str(symbol.type)
        if qr_only and kind != "QRCODE":
            continue
        rect = symbol.rect
        results.append(
            DecodedCode(
                data=symbol.data.decode("utf-8", errors="replace"),
                kind=kind,
                position=f"x={rect.left} y={rect.top} w={rect.width} h={rect.height}",
            )
        )
    return results


def decode_with_opencv(path: Path) -> list[DecodedCode] | None:

    import cv2

    try:
        pass
    except ImportError:
        return None
    image = cv2.imread(str(path))
    if image is None:
        return []
    detector = cv2.QRCodeDetector()
    data: str
    points: object
    data, points, _ = detector.detectAndDecode(image)
    if data:
        return [DecodedCode(data=data, kind="QRCODE", position=str(points))]
    multi_ok, infos = False, ()
    with contextlib.suppress(Exception):
        multi_ok, infos, _p, _s = detector.detectAndDecodeMulti(image)
    if multi_ok:
        return [DecodedCode(data=str(d), kind="QRCODE") for d in infos if d]
    return []


def decode_image(path: Path, qr_only: bool) -> list[DecodedCode]:
    from PIL import Image

    try:
        pass
    except ImportError:
        msg = "Missing optional dependency: pip install Pillow pyzbar (+ apt libzbar0)"
        raise SystemExit(msg) from None
    with Image.open(path) as img:
        rgb = img.convert("RGB")
        via_zbar: list[DecodedCode] | None = decode_with_pyzbar(rgb, qr_only)
    if via_zbar is not None:
        return via_zbar
    via_cv: list[DecodedCode] | None = decode_with_opencv(path)
    if via_cv is not None:
        return via_cv
    msg = "No decoder available: pip install pyzbar (+ libzbar0) or opencv-python"
    raise SystemExit(msg)


def find_images(inputs: Sequence[Path]) -> list[Path]:

    suffixes: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"})
    found: list[Path] = []
    for root in inputs:
        if root.is_file():
            found.append(root)
        elif root.is_dir():
            found.extend(p for p in sorted(rglob(root, "*")) if p.is_file() and p.suffix.lower() in suffixes)
    return found


def cmd_read(args: argparse.Namespace) -> int:

    images: list[Path] = find_images(args.images)
    if not images:
        print("No images found.", file=sys.stderr)
        return 1
    any_found: bool = False
    json_rows: list[dict[str, object]] = []
    for path in images:
        try:
            codes: list[DecodedCode] = decode_image(path, args.qr_only)
        except OSError as exc:
            print(f"Error: {path}: {exc}", file=sys.stderr)
            continue
        if codes:
            any_found = True
        if args.json:
            json_rows.append({"file": str(path), "codes": [asdict(c) for c in codes]})
            continue
        if args.data_only:
            for code in codes:
                print(code.data)
            continue
        if not codes:
            print(f"{path}: no code found")
            continue
        print(f"{path}: {len(codes)} code(s)")
        for index, code in enumerate(codes, start=1):
            print(f"  #{index} [{code.kind}] {code.data}")
            if args.verbose and code.position:
                print(f"      position: {code.position}")
    if args.json:
        print(json.dumps(json_rows, indent=2, ensure_ascii=False))
    return 0 if any_found else 1


def cmd_make(args: argparse.Namespace) -> int:

    import qrcode

    try:
        pass
    except ImportError:
        print("Missing optional dependency: pip install qrcode", file=sys.stderr)
        return 1
    image: Any = qrcode.make(args.data)
    if args.size is not None:
        image = image.resize((args.size, args.size))
    image.save(str(args.output))
    print(f"Wrote QR code to {args.output}")
    return 0


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(description="Read (and make) QR codes.")
    sub = parser.add_subparsers(dest="command", required=True)
    rd = sub.add_parser("read", help="Decode codes in image file(s)/dir(s)")
    rd.add_argument("images", nargs="+", type=Path)
    rd.add_argument("-q", "--qr-only", action="store_true", help="Ignore non-QR barcodes (qrcoder)")
    rd.add_argument("-d", "--data-only", action="store_true", help="Print payloads only")
    rd.add_argument("-v", "--verbose", action="store_true", help="Also print symbol positions")
    rd.add_argument("-j", "--json", action="store_true", help="JSON output")
    rd.set_defaults(handler=cmd_read)
    mk = sub.add_parser("make", help="Generate a QR code image (needs qrcode pkg)")
    mk.add_argument("data")
    mk.add_argument("-o", "--output", type=Path, default=Path("qrcode.png"))
    mk.add_argument("-s", "--size", type=int, default=None, help="Force square pixel size")
    mk.set_defaults(handler=cmd_make)
    return parser


def main(argv: Sequence[str] | None = None) -> int:

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
