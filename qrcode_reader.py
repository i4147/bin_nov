#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement qrcode_reader.py, a CLI that decodes QR codes from an image using pyzbar and Pillow.

## Interface
- def read_qr_code(image_path): returns the list of decoded data strings in positional order; may exit the process on errors.
- def main(): no parameters; wrapped in raise SystemExit(main()).

## Behavior and invariants
CLI: at least one argument required; otherwise print the two usage lines "Usage: python qr_reader.py <image_path>" and "Example: python qr_reader.py qrcode.png" and exit 1. Print "Reading QR code from: PATH" plus an empty line, then decode: open the image with PIL.Image.open and run pyzbar decode on it. No codes: print "No QR code found in the image." and return an empty list. Codes found: print "Found N QR code(s):" plus an empty line, then per code with a 1-based counter a block: "QR Code i:", "  Data: TEXT" (UTF-8 decode of the payload), "  Type: TYPE", "  Position: (left=L, top=T, width=W, height=H)" from the rect, and an empty line; collect the data strings. FileNotFoundError prints "Error: Image file 'PATH' not found." and exits 1; any other exception prints "Error processing image: MESSAGE" and exits 1. Back in main, when results are non-empty print "First QR code data only:" followed by the first data string.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib sys; PIL.Image and pyzbar.pyzbar.decode imported inside read_qr_code.
"""

from __future__ import annotations
import sys


def read_qr_code(image_path):
    from PIL import Image
    from pyzbar.pyzbar import decode

    try:
        img = Image.open(image_path)
        decoded_objects = decode(img)
        if not decoded_objects:
            print("No QR code found in the image.")
            return []
        print(f"Found {len(decoded_objects)} QR code(s):\n")
        results = []
        for i, obj in enumerate(decoded_objects, 1):
            data = obj.data.decode("utf-8")
            rect = obj.rect
            print(f"QR Code {i}:")
            print(f"  Data: {data}")
            print(f"  Type: {obj.type}")
            print(f"  Position: (left={rect.left}, top={rect.top}, width={rect.width}, height={rect.height})")
            print()
            results.append(data)
        return results
    except FileNotFoundError:
        print(f"Error: Image file '{image_path}' not found.")
        sys.exit(1)
    except Exception as e:
        print(f"Error processing image: {e}")
        sys.exit(1)


def main():
    if len(sys.argv) < 2:
        print("Usage: python qr_reader.py <image_path>")
        print("Example: python qr_reader.py qrcode.png")
        sys.exit(1)
    img_path = sys.argv[1]
    print(f"Reading QR code from: {img_path}\n")
    results = read_qr_code(img_path)
    if results:
        print("First QR code data only:")
        print(results[0])


if __name__ == "__main__":
    raise SystemExit(main())
