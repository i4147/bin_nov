#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Decode QR codes from an image file and print their payloads.

## Interface
- def extract_qr_data_zbar(image_path): imports PIL.Image and pyzbar.pyzbar inside; open the image, convert to RGB when the mode differs, decode with pyzbar.decode, and return a list of UTF-8 strings for every symbol of type QRCODE. Any exception: print "Error: {e}" to stderr and return [].
- def main(): exactly one CLI argument required, else print "Usage: python qr_extractor.py <path_to_qrcode_image>" and exit 1; missing file: print "Error: File '{p}' not found." and exit 1.
Entry: raise SystemExit(main()).

## Behavior
With results: an empty line, "Found {n} QR code(s):", a rule of 40 dashes, "QR #{i}: {data}" per result (1-based), another rule of 40 dashes. Without results: "No QR codes found in the image.". Both end with exit status 0.

## Constraints
; from __future__ import annotations; stdlib os, sys; third-party PIL (Pillow, Image.open) and pyzbar (decode; needs the zbar native library, installed as a Termux package). Both imports happen inside extract_qr_data_zbar so the module imports cleanly without them.
"""

from __future__ import annotations
import os
import sys


def extract_qr_data_zbar(image_path):
    from PIL import Image
    from pyzbar import pyzbar

    try:
        with Image.open(image_path) as img:
            if img.mode != "RGB":
                img = img.convert("RGB")
            decoded = pyzbar.decode(img)
            results = []
            for obj in decoded:
                if obj.type == "QRCODE":
                    results.append(obj.data.decode("utf-8"))
            return results
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        return []


def main():
    if len(sys.argv) != 2:
        print("Usage: python qr_extractor.py <path_to_qrcode_image>")
        sys.exit(1)
    image_path = sys.argv[1]
    if not os.path.exists(image_path):
        print(f"Error: File '{image_path}' not found.")
        sys.exit(1)
    results = extract_qr_data_zbar(image_path)
    if results:
        print(f"\nFound {len(results)} QR code(s):")
        print("-" * 40)
        for i, data in enumerate(results, 1):
            print(f"QR #{i}: {data}")
        print("-" * 40)
    else:
        print("No QR codes found in the image.")


if __name__ == "__main__":
    raise SystemExit(main())
