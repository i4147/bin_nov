#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement b642f.py, a CLI that decodes base64 payloads found line by line in an input file, writing each decoded blob to a content-addressed .bin file and optionally rewriting the input with only the undecodable lines.

## Goal
Given an input file path as argv[1], decode every line as base64 (extracting the payload part of data-URI style lines), save each result as <sha256 of the original line>.bin in the cwd, and when cleanup is enabled shrink the input file to just the failed lines.

## Interface
- content_hash(data: bytes) -> str: lowercase hex sha256; non-bytes input is encoded as UTF-8 first.
- clean_line(txt): returns the substring after the marker base64, truncated at the first quote, space, or closing parenthesis.
- try_again(txt, fout) -> None: last-ditch decode attempt that retries after dropping the final character and writes the decoded bytes to the path fout; silently gives up on failure.
- decode_base64_lines(path: Path) -> None: the main loop.
Module-level state: cleanup = True; out_dir = Path("output") created at import if absent.
Script entry: decode_base64_lines(Path(sys.argv[1])).

## Behavior and Invariants
- Read the file line by line; skip blank lines. The output filename hash is taken over the line as read (stripped of surrounding whitespace) before any cleaning.
- Lines containing the data-URI marker are reduced by clean_line before decoding; decode with base64.b64decode; success writes the bytes to the hash-named .bin file.
- Failures print a line number, a cross mark, and the error; they are counted and their (possibly cleaned) text collected.
- Print the failed line-number list, then success and failure counts via dh.cprint in cyan, each on its own line with check and cross marks.
- When cleanup is true, rewrite the input file as the failed lines joined by newlines (no trailing newline). When no lines fail the file becomes empty.

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib: base64, hashlib (sha256), pathlib, sys. External: dh.cprint only. Keep the four functions and module-level cleanup flag.

## Known Issues
out_dir is created but never used (bin files land in the cwd) and try_again is never invoked; keep both as dormant API per the behavior above.
"""

from __future__ import annotations
import base64
from hashlib import sha256
from pathlib import Path
import sys

from dh import cprint


def content_hash(data: bytes) -> str:

    if not isinstance(data, bytes):
        data = data.encode("utf8")
    return sha256(data).hexdigest()


cleanup = True
cwd = Path.cwd()
out_dir = Path("output")
if not out_dir.exists():
    out_dir.mkdir(exist_ok=True)


def try_again(txt, fout) -> None:
    try:
        txt = txt[:-1]
        dbz = base64.b64decode(txt)
        fout.write_text(dbz)
    except:
        return


def clean_line(txt):
    cleaned: str = ""
    indx = txt.index("base64,") + 7
    cleaned = txt[indx:]
    if '"' in cleaned:
        end_indx = cleaned.index('"')
        cleaned = cleaned[:end_indx]
    elif " " in cleaned:
        end_indx = cleaned.index(" ")
        cleaned = cleaned[:end_indx]
    elif ")" in cleaned:
        end_indx = cleaned.index(")")
        cleaned = cleaned[:end_indx]
    return cleaned


def decode_base64_lines(path: Path) -> None:
    success_count = 0
    error_count = 0
    failed = []
    remained = []
    with path.open(encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            output_path = Path(f"{content_hash(line)}.bin")
            if "base64," in line:
                line = clean_line(line)
            try:
                decoded_bytes = base64.b64decode(line.strip())
                output_path.write_bytes(decoded_bytes)
                success_count += 1
            except Exception as e:
                print(f"✗ Line {i:4d} failed: {e}")
                error_count += 1
                failed.append(i)
                remained.append(line)
    print(failed)
    cprint(f"✓ {success_count}\n✘ {error_count}", color="cyan")
    if cleanup:
        new_content = "\n".join(remained)
        path.write_text(new_content)


if __name__ == "__main__":
    INPUT_FILE = Path(sys.argv[1])
    decode_base64_lines(INPUT_FILE)
