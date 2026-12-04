#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations
import glob
import os
import shutil
import sys


# Expand every argument as a glob pattern (relative to the current directory)
keep = set()
for pattern in sys.argv[1:]:
    for match in glob.glob(pattern, recursive=True):
        keep.add(os.path.normpath(match))

# Directories that must survive because something under them is kept
ancestors = set()
for path in keep:
    parent = os.path.dirname(path)
    while parent and parent != os.curdir:
        ancestors.add(parent)
        parent = os.path.dirname(parent)


def is_kept(path: str) -> bool:
    """True if the path or one of its parents was matched by a pattern."""
    while path and path != os.curdir:
        if path in keep:
            return True
        path = os.path.dirname(path)
    return False


# Bottom-up walk so directories are handled after their contents
for root, dirs, files in os.walk(".", topdown=False):
    for name in files + dirs:
        path = os.path.normpath(os.path.join(root, name))
        if is_kept(path) or path in ancestors:
            continue
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.remove(path)
