#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement emptywhl.py, a stdlib-only script that scans the current directory for wheel files whose payload contains nothing outside their .dist-info metadata and prints them.

## Interface
- def is_empty_wheel(wheel_path: str) -> bool: print "checking PATH" first, then return True when the zip contains a .dist-info member whose RECORD lists no entries outside that directory.
- def main() -> None: glob *.whl in the current directory and report.

## Behavior and invariants
A wheel is empty when: the archive has a member whose name contains .dist-info (trailing slash stripped to get the directory name); a RECORD file exists at that directory plus /RECORD; and every CSV row of RECORD (UTF-8-decoded lines) is either blank or has a first field starting with that dist-info prefix. Any content outside dist-info makes the wheel non-empty. Return False, not an error, for BadZipFile, KeyError, or UnicodeDecodeError. In main: no wheel files at all exits silently; otherwise print each empty wheel path (str of the Path) one per line; when none are empty print "No empty wheel files found". All paths exit 0 (main returns None).

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib csv, pathlib, zipfile (the zipfile import may live inside is_empty_wheel). No third-party modules.

## Known Issues
The buggy version builds a discarded list comprehension that duplicates the dist-info lookup before the real one; the fixed module performs that single lookup only (identical observable behavior).
"""

from __future__ import annotations
import csv
from pathlib import Path


def is_empty_wheel(wheel_path: str) -> bool:
    import zipfile

    print(f"checking {wheel_path}")
    try:
        with zipfile.ZipFile(wheel_path, "r") as z:
            [
                name.rstrip("/")
                for name in z.namelist()
                if name.endswith(".dist-info/") or (name == name.rstrip("/") + "/" and name.endswith(".dist-info"))
            ]
            dist_info = next((name.rstrip("/") for name in z.namelist() if ".dist-info" in name), None)
            if not dist_info:
                return False
            record_path = f"{dist_info}/RECORD"
            if record_path not in z.namelist():
                return False
            with z.open(record_path) as f:
                reader = csv.reader(line.decode("utf-8") for line in f)
                for row in reader:
                    if not row:
                        continue
                    path = row[0]
                    if not path.startswith(f"{dist_info}/"):
                        return False
            return True
    except (zipfile.BadZipFile, KeyError, UnicodeDecodeError):
        return False


def main() -> None:
    current_dir = Path(".")
    wheel_files = list(current_dir.glob("*.whl"))
    if not wheel_files:
        return
    empty_wheels = [str(w) for w in wheel_files if is_empty_wheel(str(w))]
    if not empty_wheels:
        print("No empty wheel files found")
        return
    print("\n".join(empty_wheels))


if __name__ == "__main__":
    raise SystemExit(main())
