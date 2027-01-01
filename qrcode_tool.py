#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a QR tool whose read subcommand decodes QR codes and barcodes from images or directories (pyzbar with an OpenCV fallback) and whose make subcommand renders a QR code image from text.

## Goal
Termux CLI: read prints decoded payloads (optionally JSON or payloads-only, optionally QR-only, optionally with symbol positions) for image files or every image inside directories; make writes a QR PNG from a data string.

## Interface
- @dataclass(slots=True) DecodedCode: data: str, kind: str, position: str = "".
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: the shared scandir walk (symlinks skipped, skip dirs pruned, unreadable dirs ignored).
- decode_with_pyzbar(image: object, qr_only: bool) -> list[DecodedCode] | None: None means pyzbar is unavailable. Maps each decoded symbol to DecodedCode with the payload decoded utf-8 with replacement, str(symbol.type) as kind, and position "x=<l> y=<t> w=<w> h=<h>"; qr_only drops non-QRCODE kinds.
- decode_with_opencv(path: Path) -> list[DecodedCode] | None: None means OpenCV is unavailable. cv2.imread (a None image returns []); QRCodeDetector.detectAndDecode yields one DecodedCode (kind QRCODE, position from the points) when data is found; detectAndDecodeMulti is attempted best-effort (failure tolerated) and yields one entry per decoded payload.
- decode_image(path: Path, qr_only: bool) -> list[DecodedCode]: opens with PIL.Image and converts to RGB for pyzbar; falls back to OpenCV when pyzbar is unavailable; raises SystemExit with a pip-install hint when Pillow is missing ("Missing optional dependency: pip install Pillow pyzbar (+ apt libzbar0)") or when no decoder is available ("No decoder available: pip install pyzbar (+ libzbar0) or opencv-python").
- find_images(inputs: Sequence[Path]) -> list[Path]: files pass through; directories are walked via rglob keeping files whose lowercase suffix is one of .png .jpg .jpeg .webp .bmp .gif, sorted.
- cmd_read(args: argparse.Namespace) -> int; cmd_make(args: argparse.Namespace) -> int; build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int (dispatches to the subcommand handler stored via set_defaults and returns its int). Guard: raise SystemExit(main()).
- Parser: subparsers required (dest "command"). read: images (nargs "+", type Path), -q/--qr-only, -d/--data-only, -v/--verbose, -j/--json (all store_true). make: data positional, -o/--output (type Path, default qrcode.png), -s/--size (int, default None, "Force square pixel size").

## Behavior & Invariants
read: no images found prints "No images found." on stderr and exits 1. A per-image OSError prints "Error: <path>: <exc>" and continues. JSON mode collects rows {"file": path, "codes": [asdict per code]} and prints one indented JSON dump with ensure_ascii False. Data-only mode prints just the payloads. Default mode prints "<path>: no code found" or "<path>: N code(s)" followed by "#i [kind] data" lines plus "position: ..." lines under -v. Exit 0 when any code was found anywhere, else 1. make: qrcode.make(data), optional resize to size by size, save to the output path, print "Wrote QR code to <path>", exit 0; a missing qrcode package prints a message on stderr and exits 1.

## Known Issues
The original guarded the optional imports with try/except blocks whose bodies were only pass (the imports sat outside the try), so missing pyzbar, Pillow or qrcode crashed with a traceback instead of engaging the documented OpenCV fallback or the friendly install messages; the fixed behavior performs each optional import inside its guarded block so the fallback chain and error messages actually work.

## Constraints
; from __future__ import annotations. Stdlib: argparse, collections.abc, contextlib, dataclasses, fnmatch, json, os, pathlib, sys, typing. Third-party (all optional, imported lazily): PIL (Image.open), pyzbar.pyzbar (decode(image) -> symbols with type, data, rect), cv2 (imread, QRCodeDetector), qrcode (make(str) -> PIL image).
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
