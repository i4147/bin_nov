#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Delete every line containing a search string from the given files (or all text files in the cwd), reporting lines removed and space freed.

## Interface
- clean_text(text, strtofind): strtofind is a list of substrings. Splits text with splitlines; a line containing any substring is dropped. Returns a tuple of the kept lines joined with newlines and the removed-line count.
- clean_file(path, strtofind): reads utf-8 with errors=ignore; unreadable file returns (path, 0, 0) without raising. Writes back only when the cleaned text differs. Returns (path, removed count, character count saved as len(original) minus len(cleaned)).
- main(): returns 1 when no arguments, None otherwise. Entry: raise SystemExit(main()).

## Behavior & Invariants
- CLI: usage "{argv0} [file ...] <search_string>". The LAST argument is always the search string; every preceding argument is a file path. No file arguments means dh.get_nobinary(Path.cwd()) (all non-binary files in the cwd).
- One file: processed directly, and "{path}: {removed} line(s) removed" prints even when nothing was removed.
- Multiple files: multiprocessing Pool of 8 with apply_async per file (close then join); only files with at least one removed line are printed.
- Final output always: "total lines removed : {n}" then "space freed : {fsz(before_bytes - after_bytes)}" using dh.gsz for directory sizes and dh.fsz for human-readable sizes.

## Constraints
Stdlib: pathlib, sys, multiprocessing (imported inside main). Third-party: dh (fsz, get_nobinary, gsz). This module has NO from __future__ import annotations. Termux shebang.

## Known Issues
Entry line double-wrapped main in SystemExit so a successful run exited 1; fixed entry exits 0 on success and keeps exit 1 for the no-arguments usage case.
"""

from pathlib import Path
import sys

from dh import fsz, get_nobinary, gsz


def clean_text(text, strtofind):
    kept = []
    removed = 0
    for line in text.splitlines():
        if any(s in line for s in strtofind):
            removed += 1
        else:
            kept.append(line)
    return "\n".join(kept), removed


def clean_file(path, strtofind):
    try:
        original = Path(path).read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return path, 0, 0
    cleaned, removed = clean_text(original, strtofind)
    if cleaned != original:
        Path(path).write_text(cleaned, encoding="utf-8")
    return path, removed, len(original) - len(cleaned)


def main():
    from multiprocessing import Pool

    args = sys.argv[1:]
    if not args:
        print(f"usage: {sys.argv[0]} [file ...] <search_string>")
        return 1

    strtofind = [args[-1]]
    file_args = args[:-1]
    files = [Path(a) for a in file_args] if file_args else get_nobinary(Path.cwd())

    root = Path.cwd()
    isz = gsz(root)

    total_removed = 0

    if len(files) == 1:
        path, removed, _ = clean_file(files[0], strtofind)
        total_removed += removed
        print(f"{path}: {removed} line(s) removed")
    else:
        pool = Pool(8)
        results = [pool.apply_async(clean_file, (f, strtofind)) for f in files]
        pool.close()
        pool.join()
        for r in results:
            path, removed, _ = r.get()
            if removed:
                print(f"{path}: {removed} line(s) removed")
            total_removed += removed

    esz = gsz(root)
    print(f"total lines removed : {total_removed}")
    print(f"space freed : {fsz(isz - esz)}")


if __name__ == "__main__":
    raise SystemExit(main())
