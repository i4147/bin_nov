#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement ico2jpg.py, a CLI tool that converts .ico and .icns icon files to .jpg images, picking the largest embedded size and flattening transparency onto white.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, docstring noting largest-size selection and optional original removal; stdlib argparse/pathlib/typing plus Pillow (import PIL.Image locally inside the conversion function).

Function:
- `convert_to_jpg(input_path: Path, remove_orig: bool = False) -> None` — skip with `Error: File not found -> <path>` when the file does not exist; skip with `Skipping unsupported file: <path>` unless the lowercased suffix is .ico or .icns. Output is input_path with suffix replaced by .jpg. Open with PIL; if the image exposes ico sizes use img.ico.sizes(), elif info carries sizes use that list — in both cases, when non-empty, set img.size to the entry maximizing width times height. Convert to RGBA, paste onto a new RGB image of the same size filled white (255, 255, 255) using the alpha channel as mask, save as JPEG quality 95, and print `Converted: <input> -> <output>`. When remove_orig is set and the output exists, unlink the input and print `Removed original: <input>`. Any exception prints `Failed to convert <input>: <e>` and continues — the function never raises.
- `main() -> None` — argparse, description "Convert .ico or .icns files to .jpg in-place."; positional `files` nargs + type Path, help "Path(s) to .ico or .icns file(s)"; `-r/--remove` store_true, help "Remove the original file after successful conversion". Iterate files calling convert_to_jpg with remove flag.

## Behavior
Entry: under main guard `raise SystemExit(main())`.
"""

from __future__ import annotations
import argparse
from pathlib import Path
from typing import TYPE_CHECKING


def convert_to_jpg(input_path: Path, remove_orig: bool = False) -> None:

    from PIL import Image

    if not input_path.is_file():
        print(f"Error: File not found -> {input_path}")
        return

    if input_path.suffix.lower() not in {".ico", ".icns"}:
        print(f"Skipping unsupported file: {input_path}")
        return

    output_path = input_path.with_suffix(".jpg")

    try:
        with Image.open(input_path) as img:
            # Icon files often store multiple sizes; pick the largest available
            if hasattr(img, "ico"):
                sizes = img.ico.sizes()
                if sizes:
                    best_size = max(sizes, key=lambda s: s[0] * s[1])
                    img.size = best_size
            elif hasattr(img, "info") and "sizes" in img.info:
                sizes = img.info["sizes"]
                if sizes:
                    best_size = max(sizes, key=lambda s: s[0] * s[1])
                    img.size = best_size

            # Convert transparency (RGBA/LA/P) onto a solid white background for JPEG
            img = img.convert("RGBA")
            background = Image.new("RGB", img.size, (255, 255, 255))
            background.paste(img, mask=img.split()[3])

            background.save(output_path, "JPEG", quality=95)
            print(f"Converted: {input_path} -> {output_path}")

        if remove_orig and output_path.exists():
            input_path.unlink()
            print(f"Removed original: {input_path}")

    except Exception as e:
        print(f"Failed to convert {input_path}: {e}")


def main() -> None:

    parser = argparse.ArgumentParser(description="Convert .ico or .icns files to .jpg in-place.")
    parser.add_argument("files", nargs="+", type=Path, help="Path(s) to .ico or .icns file(s)")
    parser.add_argument(
        "-r", "--remove", action="store_true", help="Remove the original file after successful conversion"
    )

    args = parser.parse_args()

    for file_path in args.files:
        convert_to_jpg(file_path, remove_orig=args.remove)


if __name__ == "__main__":
    raise SystemExit(main())
