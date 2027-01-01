#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement wtmp.py, a watchdog-based Termux watcher that copies archive files into the home tmp folder the moment they appear or change.

## Interface
- DEST_DIR = pathlib.Path("~/tmp/tgz").expanduser()
- ALLOWED_EXTENSIONS = (".tar.gz", ".whl", ".tar.xz", ".zip", ".tar.bz2")
- def copy_if_match(src_path) -> None: copy when the path string ends with any allowed extension.
- def startup_scan(fpath: str) -> None: os.walk the whole tree and call copy_if_match on every file found.
- class CopyEventHandler(FileSystemEventHandler) with on_created and on_modified, each calling copy_if_match(event.src_path) for non-directory events.

## Behavior and invariants
copy_if_match: suffix check on the raw string; mkdir DEST_DIR with parents and exist_ok; the destination is DEST_DIR joined with the basename of the source (overwrites allowed); shutil.copy2; print the source path on success; on any exception print "Failed to copy SRC: MESSAGE" and continue watching. Script: the watch path is sys.argv[1], defaulting to "/data/data/com.termux/files/usr/tmp". Run startup_scan first so pre-existing archives are captured, then schedule a recursive Observer with CopyEventHandler on that path, start it, sleep forever in 1-second steps, stop the observer on KeyboardInterrupt, and join it before exiting.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; NO from __future__ import annotations; stdlib os, pathlib, shutil, sys, time; third-party watchdog: Observer from watchdog.observers, FileSystemEventHandler from watchdog.events.
"""

import os
import pathlib
import shutil
import sys
import time

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer


DEST_DIR = pathlib.Path("~/tmp/tgz").expanduser()
ALLOWED_EXTENSIONS = (".tar.gz", ".whl", ".tar.xz", ".zip", ".tar.bz2")


def copy_if_match(src_path) -> None:
    if src_path.endswith(ALLOWED_EXTENSIONS):
        try:
            pathlib.Path(DEST_DIR).mkdir(exist_ok=True, parents=True)
            dest = os.path.join(DEST_DIR, pathlib.Path(src_path).name)
            shutil.copy2(src_path, dest)
            print(src_path)
        except Exception as e:
            print(f"Failed to copy {src_path}: {e}")


def startup_scan(fpath: str) -> None:
    for root, _dirs, files in os.walk(fpath):
        for f in files:
            full_path = os.path.join(root, f)
            copy_if_match(full_path)


class CopyEventHandler(FileSystemEventHandler):
    def on_created(self, event) -> None:
        if not event.is_directory:
            copy_if_match(event.src_path)

    def on_modified(self, event) -> None:
        if not event.is_directory:
            copy_if_match(event.src_path)


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "/data/data/com.termux/files/usr/tmp"
    startup_scan(path)
    event_handler = CopyEventHandler()
    observer = Observer()
    observer.schedule(event_handler, path, recursive=True)
    observer.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()
