#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a magic-file to JSON converter: parse a file(1)-style magic rule subset, grouped by MIME type sections, into a JSON document.

## Interface
- bytes_to_hex(data: bytes) -> str: uppercase hexadecimal rendering of the bytes.
- parse_magic_line(line: str) -> dict | None: a rule line has the shape [index>]offset=value: an optional decimal rule index followed by a greater-than sign, a mandatory decimal offset, an equals sign, then the match value. No match returns None. The value is encoded latin-1, falling back to errors=replace for unencodable text. Returns a dict with rule_index (int or None), offset (int), value_bytes and hex (uppercase).
- parse_magic_file(path: str, encoding="latin-1") -> dict: read the file in binary and decode lines latin-1 errors=replace; skip blank lines; lines shaped "[section]" set the current MIME type, first occurrence wins as key; lines starting with # or ! are comments and skipped; a rule before any section prints "Warning: rule outside section: <line repr>" to stderr and is skipped; an unparseable rule prints "Warning: Failed to parse rule: <line repr>" to stderr. Each parsed rule is appended to its section as {"offset": int, "value_hex": uppercase hex, "length": value byte length}, plus "rule_index" only when present. Returns the section-to-rules mapping.
- main() -> None.

## Behavior & Invariants
argv[1] input, optional argv[2] output; a missing input prints "Usage: python magic_to_json.py <magic_file> [output.json]" to stderr and exits 1. Serialize with json.dumps indent=2 ensure_ascii=False; with an output path write it utf-8 and print a check-marked "Written to <path>"; otherwise print the JSON to stdout.

## Constraints
; from __future__ import annotations; stdlib only: json, re, sys.
"""

from __future__ import annotations
import json
import re
import sys


def bytes_to_hex(data: bytes) -> str:
    return data.hex().upper()


def parse_magic_line(line: str):
    match = re.match(r"^(?:(\d+?)>)?(\d+)=", line)
    if not match:
        return None
    rule_index = int(match.group(1)) if match.group(1) else None
    offset = int(match.group(2))
    value_part = line[match.end() :]
    try:
        value_bytes = value_part.encode("latin-1")
    except UnicodeEncodeError:
        value_bytes = value_part.encode("latin-1", errors="replace")
    return {"rule_index": rule_index, "offset": offset, "value_bytes": value_bytes, "hex": bytes_to_hex(value_bytes)}


def parse_magic_file(path: str, encoding="latin-1"):
    result = {}
    current_mimetype = None
    with open(path, "rb") as f:
        raw_lines = f.readlines()
    lines = [line.decode("latin-1", errors="replace") for line in raw_lines]
    for line in lines:
        line = line.rstrip("\n\r")
        if not line.strip():
            continue
        if line.startswith("[") and line.endswith("]"):
            current_mimetype = line[1:-1].strip()
            if current_mimetype not in result:
                result[current_mimetype] = []
            continue
        if line.startswith(("#", "!")):
            continue
        if current_mimetype is None:
            print(f"Warning: rule outside section: {line!r}", file=sys.stderr)
            continue
        parsed = parse_magic_line(line)
        if parsed:
            rule = {"offset": parsed["offset"], "value_hex": parsed["hex"], "length": len(parsed["value_bytes"])}
            if parsed["rule_index"] is not None:
                rule["rule_index"] = parsed["rule_index"]
            result[current_mimetype].append(rule)
        else:
            print(f"Warning: Failed to parse rule: {line!r}", file=sys.stderr)
    return result


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python magic_to_json.py <magic_file> [output.json]", file=sys.stderr)
        sys.exit(1)
    input_file = sys.argv[1]
    output_file = sys.argv[2] if len(sys.argv) > 2 else None
    data = parse_magic_file(input_file)
    json_output = json.dumps(data, indent=2, ensure_ascii=False)
    if output_file:
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(json_output)
        print(f"✅ Written to {output_file}")
    else:
        print(json_output)


if __name__ == "__main__":
    raise SystemExit(main())
