#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement rename_by_parent.py, a script that renames every README.pdf in the tree below the current directory to the name of its parent directory plus the .pdf extension.

## Interface
- class DirectoryWalker: a lazy recursive iterator over a directory tree. __init__(self, directory) -> None seeds an internal stack with the start directory and empty state. __getitem__(self, index) returns the next entry: when the cached listing is exhausted it pops a directory from the stack and lists it with os.listdir; it returns each entry as the full joined path string, pushing subdirectories that are not symlinks back onto the stack for later traversal. When the final directory is exhausted, iteration ends. Symlinked directories are never descended into; directory paths themselves are yielded as entries too and filtered by the caller.

## Behavior and invariants
Script body under the main guard with no functions: walk the cwd with DirectoryWalker; for every entry that is a file (os.path.isfile) and ends with README.pdf, compute the parent directory name (the last path segment) and the new name PARENT.pdf. Rename only when that name does not already exist (os.path.exists check). On success print "file FULLPATH renamed to NEWNAME"; on OSError print the error message and continue with the next file.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib os and os.path (dirname, isfile, join may be imported under short aliases), pathlib. No third-party modules.

## Spec Gaps
The existence check tests the bare new name relative to the current working directory rather than inside the target directory; keep or correct this, and behavior for unreadable directories is unspecified.
"""

from __future__ import annotations
import os
from os.path import (
    dirname as dirn,
    isfile as isf,
    join as jn,
)
from pathlib import Path


class DirectoryWalker:
    def __init__(self, directory) -> None:
        self.stack = [directory]
        self.files = []
        self.index = 0

    def __getitem__(self, index):
        while 1:
            try:
                file = self.files[self.index]
                self.index = self.index + 1
            except IndexError:
                self.directory = self.stack.pop()
                self.files = os.listdir(self.directory)
                self.index = 0
            else:
                fullname = jn(self.directory, file)
                if os.path.isdir(fullname) and not os.path.islink(fullname):
                    self.stack.append(fullname)
                return fullname
        return None


if __name__ == "__main__":
    cwd = Path.cwd()
    for file in DirectoryWalker(str(cwd)):
        if isf(file) and file.endswith("README.pdf"):
            dirname1 = dirn(file)
            full_name = file
            dirs = dirname1.split("/")
            last_dir = dirs[len(dirs) - 1]
            new_name = last_dir + ".pdf"
            if not os.path.exists(new_name):
                try:
                    os.rename(file, jn(dirname1, new_name))
                    print(f"file {full_name} renamed to {new_name}")
                except OSError as e:
                    print(e)
