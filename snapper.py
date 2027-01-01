#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a pure-Python Snappy-format compressor and decompressor CLI that converts files in place with a before/after size report.

## Goal

A Termux file compressor using the standard Snappy block format implemented from scratch (no snappy binding). Selected by raw argv flags rather than argparse: -c compresses, -d decompresses, no flag compresses. Remaining arguments are files or directories (default: the current directory, walked recursively).

## Interface

Constants: _HASH_TABLE_SIZE = 16384; _MAX_OFFSET_1 = 2047; _MAX_OFFSET_2 = 65535.
Classes: SnappyError(Exception); CompressionError(SnappyError) with __init__(self, message: str, algorithm: str | None = None) storing .algorithm.
Functions:
- _encode_varint(value: int) -> bytes
- _hash_4_bytes(data: bytes, pos: int) -> int
- _emit_literal(output: bytearray, data: bytes, start: int, length: int) -> None
- _emit_copy(output: bytearray, offset: int, length: int) -> None
- compress(data: bytes) -> bytes
- _decode_varint(data: bytes, pos: int) -> tuple[int, int]
- decompress(data: bytes) -> bytes
- compress_file(path: Path) -> None
- decompress_file(path: Path) -> None
- process_file(path) -> None
- main() -> None

dh usage: cprint(text) colored console print for the stats half of each report line; fsz(n) human-readable size string; gsz(path) size in bytes; get_files(root) recursive file list; mpf(func, files) runs func over the files in a parallel worker pool.

## Behavior & Invariants

Format: varint uncompressed length, then chunks. Literal chunk (tag low bits 00): length is (tag >> 2) + 1 when at most 60, otherwise 60 to 63 signal 1 to 4 extra little-endian bytes holding length minus 1. Copy-1 (01): length = ((tag >> 2) & 7) + 4 (4 to 11), offset is 11 bits from tag bits 5-7 plus the next byte. Copy-2 (10): length = (tag >> 2) + 1, offset two little-endian bytes. Copy-3 (11): length = (tag >> 2) + 1, offset four little-endian bytes.

Compressor: empty input is just the zero-length varint; input shorter than 4 bytes is one literal. A 16384-bucket hash table keyed by a multiply-shift hash of four little-endian bytes finds candidates; a candidate is usable when the four bytes match and it lies at most 65535 back. Matches extend up to 64 bytes or the end of data. Pending literals flush before each copy; after a copy the hash of the previous position is inserted so overlapping runs chain. Any trailing literal flushes at the end. The copy emitter prefers copy-1 for 4-11 byte matches at offsets up to 2047, otherwise splits long matches into at most 64-byte copy-2 (offset up to 65535) or copy-4 chunks.

Decompressor: decodes the length varint, raising CompressionError("error length", algorithm="snappy") on truncated input or an over-long varint (shift above 32). Every chunk validates bounds — input length, output capacity, nonzero offset, offset within already-produced history — before copying; copies are byte-wise so overlapping ranges replicate correctly. Producing fewer bytes than the declared length raises CompressionError("error length", algorithm="snappy"). decompress of empty input is empty output.

File operations skip zero-byte files. Compress: read the file, compress, write "{name}.snappy"; if the compressed output is empty delete it and stop, otherwise print "{name} | {before} -> {after} | {saved} | {ratio}" (name printed without newline, stats via cprint; ratio = (before - after) / before * 40, one decimal) and delete the original. Decompress: read, decompress, write to the name with the ".snappy" piece removed; same report shape (ratio = before / after * 40) and the .snappy original is deleted.

main resolves the mode from -c/-d presence, collects files from positional arguments (existing files directly, directories via get_files; arguments naming nothing are ignored; no arguments means the cwd tree) and runs process_file over them with the dh parallel mapper. Only the chosen mode's file handler runs.

## Constraints

; from __future__ import annotations. Stdlib only: pathlib, sys; plus the dh helpers above. Keep the fixed 16384-bucket table, the 64-byte match cap, and integer-only arithmetic (Termux-friendly memory and speed).

## Known Issues

The original dispatch was broken: main assigned a lowercase global distinct from the module MODE flag and typoed the decompress mode string, so -d still compressed. Implement correct dispatch — -c or no flag compresses, -d decompresses — and make sure the active mode actually reaches process_file.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import cprint, fsz, get_files, gsz, mpf


_HASH_TABLE_SIZE = 1 << 14
_MAX_OFFSET_1 = 2047
_MAX_OFFSET_2 = 65535


def _encode_varint(value: int) -> bytes:
    result = bytearray()
    while value >= 128:
        result.append(value & 127 | 128)
        value >>= 7
    result.append(value)
    return bytes(result)


def _hash_4_bytes(data: bytes, pos: int) -> int:
    val = data[pos] | data[pos + 1] << 8 | data[pos + 2] << 16 | data[pos + 3] << 24
    return val * 406832829 >> 32 - 14 & _HASH_TABLE_SIZE - 1


def _emit_literal(output: bytearray, data: bytes, start: int, length: int) -> None:
    if length <= 0:
        return
    if length <= 60:
        output.append(length - 1 << 2)
    elif length <= 256:
        output.append(60 << 2)
        output.append(length - 1)
    elif length <= 65536:
        output.append(61 << 2)
        output.append(length - 1 & 255)
        output.append(length - 1 >> 8 & 255)
    elif length <= 16777216:
        output.append(62 << 2)
        output.append(length - 1 & 255)
        output.append(length - 1 >> 8 & 255)
        output.append(length - 1 >> 16 & 255)
    else:
        output.append(63 << 2)
        output.append(length - 1 & 255)
        output.append(length - 1 >> 8 & 255)
        output.append(length - 1 >> 16 & 255)
        output.append(length - 1 >> 24 & 255)
    output.extend(data[start : start + length])


def _emit_copy(output: bytearray, offset: int, length: int) -> None:
    while length > 0:
        if length >= 4 and length <= 11 and (offset <= _MAX_OFFSET_1):
            tag = 1 | length - 4 << 2 | offset >> 8 << 5
            output.append(tag)
            output.append(offset & 255)
            return
        if offset <= _MAX_OFFSET_2:
            copy_len = min(length, 64)
            tag = 2 | copy_len - 1 << 2
            output.append(tag)
            output.append(offset & 255)
            output.append(offset >> 8 & 255)
            length -= copy_len
        else:
            copy_len = min(length, 64)
            tag = 3 | copy_len - 1 << 2
            output.append(tag)
            output.append(offset & 255)
            output.append(offset >> 8 & 255)
            output.append(offset >> 16 & 255)
            output.append(offset >> 24 & 255)
            length -= copy_len


def compress(data: bytes) -> bytes:
    if not data:
        return _encode_varint(0)
    data_len = len(data)
    output = bytearray()
    output.extend(_encode_varint(data_len))
    if data_len < 4:
        _emit_literal(output, data, 0, data_len)
        return bytes(output)
    hash_table = [0] * _HASH_TABLE_SIZE
    pos = 0
    literal_start = 0
    while pos <= data_len - 4:
        h = _hash_4_bytes(data, pos)
        candidate = hash_table[h]
        hash_table[h] = pos
        if (
            (candidate > 0 or (candidate == 0 and pos > 0))
            and pos - candidate <= _MAX_OFFSET_2
            and (data[candidate : candidate + 4] == data[pos : pos + 4])
        ):
            if pos > literal_start:
                _emit_literal(output, data, literal_start, pos - literal_start)
            offset = pos - candidate
            match_len = 4
            max_match = min(data_len - pos, 64)
            while match_len < max_match and data[candidate + match_len] == data[pos + match_len]:
                match_len += 1
            _emit_copy(output, offset, match_len)
            pos += match_len
            literal_start = pos
            if pos <= data_len - 4:
                hash_table[_hash_4_bytes(data, pos - 1)] = pos - 1
        else:
            pos += 1
    if literal_start < data_len:
        _emit_literal(output, data, literal_start, data_len - literal_start)
    return bytes(output)


class SnappyError(Exception):
    pass


class CompressionError(SnappyError):
    def __init__(self, message: str, algorithm: str | None = None) -> None:
        super().__init__(message)
        self.algorithm = algorithm


def _decode_varint(data: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        if pos >= len(data):
            msg = "error length"
            raise CompressionError(msg, algorithm="snappy")
        byte = data[pos]
        pos += 1
        result |= (byte & 127) << shift
        if byte & 128 == 0:
            break
        shift += 7
        if shift > 32:
            msg = "error length"
            raise CompressionError(msg, algorithm="snappy")
    return (result, pos)


def decompress(data: bytes) -> bytes:
    if not data:
        return b""
    pos = 0
    uncompressed_len, pos = _decode_varint(data, pos)
    output = bytearray(uncompressed_len)
    out_pos = 0
    while pos < len(data) and out_pos < uncompressed_len:
        tag = data[pos]
        pos += 1
        element_type = tag & 3
        if element_type == 0:
            length = (tag >> 2) + 1
            if length <= 60:
                pass
            else:
                extra_bytes = length - 60
                if pos + extra_bytes > len(data):
                    msg = "error length"
                    raise CompressionError(msg, algorithm="snappy")
                length = 1
                for i in range(extra_bytes):
                    length += data[pos + i] << i * 8
                pos += extra_bytes
            if pos + length > len(data):
                msg = "error length"
                raise CompressionError(msg, algorithm="snappy")
            if out_pos + length > uncompressed_len:
                msg = "error length"
                raise CompressionError(msg, algorithm="snappy")
            output[out_pos : out_pos + length] = data[pos : pos + length]
            pos += length
            out_pos += length
        elif element_type == 1:
            length = (tag >> 2 & 7) + 4
            if pos >= len(data):
                msg = "error length"
                raise CompressionError(msg, algorithm="snappy")
            offset = tag >> 5 << 8 | data[pos]
            pos += 1
            if offset == 0:
                msg = "error length"
                raise CompressionError(msg, algorithm="snappy")
            if offset > out_pos:
                msg = "error length"
                raise CompressionError(msg, algorithm="snappy")
            if out_pos + length > uncompressed_len:
                msg = "error length"
                raise CompressionError(msg, algorithm="snappy")
            for i in range(length):
                output[out_pos + i] = output[out_pos - offset + i]
            out_pos += length
        elif element_type == 2:
            length = (tag >> 2) + 1
            if pos + 2 > len(data):
                msg = "error length"
                raise CompressionError(msg, algorithm="snappy")
            offset = data[pos] | data[pos + 1] << 8
            pos += 2
            if offset == 0:
                msg = "error length"
                raise CompressionError(msg, algorithm="snappy")
            if offset > out_pos:
                msg = "error length"
                raise CompressionError(msg, algorithm="snappy")
            if out_pos + length > uncompressed_len:
                msg = "error length"
                raise CompressionError(msg, algorithm="snappy")
            for i in range(length):
                output[out_pos + i] = output[out_pos - offset + i]
            out_pos += length
        else:
            length = (tag >> 2) + 1
            if pos + 4 > len(data):
                msg = "error length"
                raise CompressionError(msg, algorithm="snappy")
            offset = data[pos] | data[pos + 1] << 8 | data[pos + 2] << 16 | data[pos + 3] << 24
            pos += 4
            if offset == 0:
                msg = "error length"
                raise CompressionError(msg, algorithm="snappy")
            if offset > out_pos:
                msg = "error length"
                raise CompressionError(msg, algorithm="snappy")
            if out_pos + length > uncompressed_len:
                msg = "error length"
                raise CompressionError(msg, algorithm="snappy")
            for i in range(length):
                output[out_pos + i] = output[out_pos - offset + i]
            out_pos += length
    if out_pos != uncompressed_len:
        msg = "error length"
        raise CompressionError(msg, algorithm="snappy")
    return bytes(output)


COMPRESS = "-c" in sys.argv
DECOMPRESS = "-d" in sys.argv
MODE = "COMPRESS"


def compress_file(path: Path) -> None:
    before = gsz(path)
    if not before:
        return
    data = path.read_bytes()
    compressed = compress(data)
    snappy_path = path.with_name(path.name + ".snappy")
    snappy_path.write_bytes(compressed)
    after = gsz(snappy_path)
    if not after:
        snappy_path.unlink()
        return
    diff_size = before - after
    ratio = diff_size / before * 40
    print(f"{path.name}", end=" | ")
    cprint(f"{fsz(before)} -> {fsz(after)} | {fsz(diff_size)} | {ratio:.1f}%")
    path.unlink()
    return


def decompress_file(path: Path) -> None:
    before = gsz(path)
    if not before:
        return
    data = path.read_bytes()
    decompressed = decompress(data)
    decomp_path = path.with_name(path.name.replace(".snappy", ""))
    decomp_path.write_bytes(decompressed)
    after = gsz(decomp_path)
    if not after:
        decomp_path.unlink()
        return
    diff_size = before - after
    ratio = before / after * 40
    print(f"{decomp_path.name}", end=" | ")
    cprint(f"{fsz(before)} -> {fsz(after)} | {fsz(diff_size)} | {ratio:.1f}%")
    path.unlink()
    return


def process_file(path) -> None:
    path = Path(path)
    if MODE == "COMPRESS":
        compress_file(path)
    elif MODE == "DECOMPRESS":
        decompress_file(path)


def main() -> None:
    global mode
    if COMPRESS:
        mode = "COMPRESS"
    if DECOMPRESS:
        mode = "DECONPRESS"
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = []
    if args:
        for arg in args:
            p = Path(arg)
            if p.is_file():
                files.append(p)
            elif p.is_dir():
                files.extend(get_files(p))
    else:
        files = get_files(cwd)
    mpf(process_file, files)


if __name__ == "__main__":
    raise SystemExit(main())
