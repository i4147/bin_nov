#!/data/data/com.termux/files/usr/bin/env python
"""
Decode the base64 lines of a file into binary files and keep only the failures in the source. Every non-empty line is decoded, after stripping a leading base64, data-URI prefix when present, and written to <sha256>.bin. Lines that fail are printed with their line number and left in the input file, so a repeated run continues where it stopped.

Usage:
    b642f FILE

Examples:
    $ b642f payloads.txt Runs as a script (python b642f.py) in the directory it should act on; the module can also be imported.

"""

from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Any
    from typing import Sequence
from pathlib import Path
import sys


def content_hash(data: bytes | str) -> str:
    from hashlib import sha256

    if not isinstance(data, bytes):
        data = data.encode("utf8")
    return sha256(data).hexdigest()


cleanup: bool = True
cwd = Path.cwd()
out_dir: Path = Path("output")
if not out_dir.exists():
    out_dir.mkdir(exist_ok=True)


def try_again(txt: str, fout: Path) -> None:
    import base64
    from dh import atomic_write

    try:
        txt = txt[:-1]
        dbz = base64.b64decode(txt)
        atomic_write(fout, dbz)
    except:
        return


def clean_line(txt: str) -> str:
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
    import base64
    from dh import atomic_write
    from dh import cprint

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
                atomic_write(output_path, decoded_bytes)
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
        atomic_write(path, new_content)


if __name__ == "__main__":
    INPUT_FILE = Path(sys.argv[1])
    decode_base64_lines(INPUT_FILE)
