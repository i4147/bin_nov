#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Read a file's creation (birth) time via the Linux statx syscall through ctypes and print it as a UTC datetime.

## Goal
A script (no main guard: top-level code runs on execution or import) that queries the btime of a target file and prints "Creation time: {datetime or None}".

## Interface
- StatxTimestamp: ctypes.Structure with fields tv_sec (c_int64), tv_nsec (c_uint32), __reserved (c_int32).
- Statx: ctypes.Structure mirroring the Linux struct statx layout, including stx_mask, stx_blksize, stx_attributes, ids/mode/ino/size/blocks, stx_attributes_mask, the four StatxTimestamp fields stx_atime, stx_btime, stx_ctime, stx_mtime, rdev/dev major-minor pairs, and 14 spare c_uint64.
- Module constants: libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True); AT_FDCWD = -100; STATX_BTIME = 2048 (0x800).
- get_creation_time_statx(path: str) -> datetime | None: zeroes a Statx buffer and calls libc.statx(AT_FDCWD, path.encode(), 0, STATX_BTIME, byref(buffer)); when the call returns 0 and stx_mask has the STATX_BTIME bit, returns datetime.fromtimestamp(stx_btime.tv_sec, tz=UTC); otherwise returns None. Never raises on unsupported filesystems.

## Behavior & Invariants
- Script body: creation_time = get_creation_time_statx("filename.txt"); print "Creation time: {creation_time}". A missing file, unsupported kernel, or filesystem without btime prints None rather than crashing (statx returns nonzero).
- The struct layout must match the kernel ABI exactly (c_int64 seconds, c_uint32 nanoseconds) or the extracted time is garbage.

## Constraints
Stdlib only: __future__ annotations, ctypes, ctypes.util, datetime (UTC, datetime). Linux-only (statx syscall via libc). Termux shebang.

## Spec Gaps
The target path "filename.txt" is hard-coded at top level; whether it should come from argv is unspecified.
"""

from __future__ import annotations
import ctypes
import ctypes.util
from datetime import UTC, datetime


class StatxTimestamp(ctypes.Structure):
    _fields_ = [("tv_sec", ctypes.c_int64), ("tv_nsec", ctypes.c_uint32), ("__reserved", ctypes.c_int32)]


class Statx(ctypes.Structure):
    _fields_ = [
        ("stx_mask", ctypes.c_uint32),
        ("stx_blksize", ctypes.c_uint32),
        ("stx_attributes", ctypes.c_uint64),
        ("stx_nlink", ctypes.c_uint32),
        ("stx_uid", ctypes.c_uint32),
        ("stx_gid", ctypes.c_uint32),
        ("stx_mode", ctypes.c_uint16),
        ("__spare0", ctypes.c_uint16 * 1),
        ("stx_ino", ctypes.c_uint64),
        ("stx_size", ctypes.c_uint64),
        ("stx_blocks", ctypes.c_uint64),
        ("stx_attributes_mask", ctypes.c_uint64),
        ("stx_atime", StatxTimestamp),
        ("stx_btime", StatxTimestamp),
        ("stx_ctime", StatxTimestamp),
        ("stx_mtime", StatxTimestamp),
        ("stx_rdev_major", ctypes.c_uint32),
        ("stx_rdev_minor", ctypes.c_uint32),
        ("stx_dev_major", ctypes.c_uint32),
        ("stx_dev_minor", ctypes.c_uint32),
        ("__spare2", ctypes.c_uint64 * 14),
    ]


libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
AT_FDCWD = -100
STATX_BTIME = 2048


def get_creation_time_statx(path: str) -> datetime | None:
    statx_buf = Statx()
    result = libc.statx(AT_FDCWD, path.encode(), 0, STATX_BTIME, ctypes.byref(statx_buf))
    if result == 0 and statx_buf.stx_mask & STATX_BTIME:
        timestamp = statx_buf.stx_btime.tv_sec
        return datetime.fromtimestamp(timestamp, tz=UTC)
    return None


creation_time = get_creation_time_statx("filename.txt")
print(f"Creation time: {creation_time}")
