#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI script that compresses a text file with the LLM-oriented Compressor from compression_prompt.

## Goal
Read one text file, compress it with the Compressor API, and write the compressed text to a sibling file with a .compressed suffix.

## Interface
- Script-only logic under the if __name__ == "__main__" guard; input path taken from sys.argv[1].
- from compression_prompt import Compressor; the compression result exposes a compressed_text attribute.
- Output written with dh.atomic_write(outf, text), an atomic write (temporary file plus rename).

## Behavior & Invariants
- Read the input with the default text encoding; compress by calling the Compressor API with the full text as input_text.
- Output path: fn.with_suffix(".compressed") — the original suffix is replaced (notes.md becomes notes.compressed); an existing output is replaced atomically.
- No usage guard: a missing argument raises IndexError; a missing or unreadable input propagates its OSError; no status output is printed.

## Known Issues
The source constructs a Compressor instance into an unused variable but calls Compressor.compress on the class itself. The fixed implementation calls compress on an instance, e.g. Compressor().compress(input_text=text).

## Constraints
Stdlib: pathlib, sys. Third-party: compression_prompt (Compressor.compress(input_text=...) returning a result with .compressed_text) and dh.atomic_write(path, text).  and from __future__ import annotations required.
"""

from __future__ import annotations
from pathlib import Path
import sys

from compression_prompt import Compressor
from dh import atomic_write


if __name__ == "__main__":
    fn = Path(sys.argv[1])
    text = fn.read_text()
    c = Compressor()
    result = Compressor.compress(input_text=text)
    outf = fn.with_suffix(".compressed")
    atomic_write(outf, result.compressed_text)
