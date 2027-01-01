#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement show_encodings.py, a CLI that prints the detected text encoding of a file, using chardet first and charset_normalizer as a low-confidence fallback.

## Interface
- def get_file_encoding() -> None: performs the whole job, driven by sys.argv; wrapped under the main guard with no SystemExit of its own.

## Behavior and invariants
CLI contract: exactly one argument, the file path. No argument: print to stderr "Error: Please provide an input file path." followed by the usage line "Usage: python script.py <path_to_file>" and exit 1. The path not being an existing file: print to stderr "Error: File 'PATH' does not exist." and exit 1. Otherwise read the raw bytes; an empty file prints "utf-8". Run chardet.detect on the bytes; when its encoding is falsy or its confidence (0.0 when None) is below 0.5, ask charset_normalizer.from_bytes(bytes).best() and adopt its encoding when a best match exists. Print the chosen encoding, or "utf-8" when still undetermined. Output is a single line, suitable for command substitution. Any exception while reading or detecting: print "Error reading file: MESSAGE" to stderr and exit 1.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib pathlib, sys; third-party chardet (detect returns a dict with encoding and confidence keys) and charset_normalizer (from_bytes().best() returns an object exposing .encoding, or None), both imported inside the function.

## Spec Gaps
The usage line hardcodes "python script.py" regardless of the real script name; keep the exact stderr texts above as the contract.
"""

from __future__ import annotations
from pathlib import Path
import sys


def get_file_encoding() -> None:

    import chardet
    import charset_normalizer

    if len(sys.argv) < 2:
        print("Error: Please provide an input file path.", file=sys.stderr)
        print("Usage: python script.py <path_to_file>", file=sys.stderr)
        sys.exit(1)
    file_path = Path(sys.argv[1])
    if not file_path.is_file():
        print(f"Error: File '{file_path}' does not exist.", file=sys.stderr)
        sys.exit(1)
    try:
        raw_bytes = file_path.read_bytes()
        if not raw_bytes:
            print("utf-8")
            return
        chardet_result = chardet.detect(raw_bytes)
        encoding = chardet_result.get("encoding")
        confidence = chardet_result.get("confidence") or 0.0
        if not encoding or confidence < 0.5:
            normalizer_result = charset_normalizer.from_bytes(raw_bytes).best()
            if normalizer_result:
                encoding = normalizer_result.encoding
        print(encoding or "utf-8")
    except Exception as e:
        print(f"Error reading file: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    get_file_encoding()
