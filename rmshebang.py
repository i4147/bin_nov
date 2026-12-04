#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import os
from pathlib import Path
import re
import sys
from typing import TextIO

from dh import atomic_write, fsz, get_files


SCAN_LINES: int = 3
MAX_WORKERS: int = min(8, os.cpu_count() or 4)
EXTENSIONS: list[str] = [".py", ".zsh", ".sh"]
DEFAULT_INTERP: dict[str, str] = {".py": "python3", ".sh": "sh", ".zsh": "zsh"}
TERMUX_ENV: str = "/data/data/com.termux/files/usr/bin/env"
MIN_SCORE: int = 2

# each pattern counts once if it matches anywhere in the file
PY_PATTERNS: list[re.Pattern[str]] = [
    re.compile(p, re.M)
    for p in (
        r"^\s*def \w+\(",
        r"^\s*async def \w+\(",
        r"^\s*class \w+.*:\s*$",
        r"^\s*import \w",
        r"^\s*from [\w.]+ import ",
        r"^\s*if __name__\s*==",
        r"^\s*(if|elif|else|for|while|try|except|finally|with)\b.*:\s*$",
        r"^\s*@\w+",
        r"\bself\.\w",
        r"\bprint\(",
        r"\b(True|False|None)\b",
        r"\blambda\b.*:",
    )
]
SH_PATTERNS: list[re.Pattern[str]] = [
    re.compile(p, re.M)
    for p in (
        r"^\s*(then|fi|esac|done)\b",
        r"^\s*do\s*$",
        r"^\s*(if|while|until|for|elif)\b[^\n]*;\s*(then|do)\b",
        r"^\s*case\s+.+\s+in\b",
        r"^\s*(export|alias|unset|source|readonly|local)\s",
        r"\$\{?[A-Za-z_]\w*\}?",
        r"\$\(",
        r"^\s*\w+\(\)\s*\{",
        r"^\s*function\s+\w+",
        r"&&|\|\|",
        r"2>&1|>\s*/dev/null",
    )
]
ZSH_PATTERNS: list[re.Pattern[str]] = [
    re.compile(p, re.M)
    for p in (
        r"\b(typeset|setopt|unsetopt|autoload|compdef|zstyle|bindkey|zmodload|emulate|precmd|preexec)\b",
        r"\$\{\(",
        r"\bprint -[a-zA-Z]",
    )
]


def detect_language(text: str) -> str | None:
    """Return 'python3', 'zsh', 'sh', or None when the evidence is too weak."""
    if "\x00" in text:
        return None
    py = sum(1 for p in PY_PATTERNS if p.search(text))
    sh = sum(1 for p in SH_PATTERNS if p.search(text))
    if max(py, sh) < MIN_SCORE or py == sh:
        return None
    if py > sh:
        return "python3"
    return "zsh" if any(p.search(text) for p in ZSH_PATTERNS) else "sh"


def interp_name(shebang: str) -> str | None:
    """Return the interpreter name from a shebang line, e.g. 'python3' or 'bash'."""
    tokens = shebang[2:].split()
    if not tokens:
        return None
    name = Path(tokens[0]).name
    if name == "env":
        for tok in tokens[1:]:
            if not tok.startswith("-"):
                return Path(tok).name
        return None
    return name


def scan_head(fh: TextIO) -> tuple[list[str], int | None, str | None]:
    """Read up to SCAN_LINES lines. Return (lines, shebang index, interpreter)."""
    head: list[str] = []
    for i in range(SCAN_LINES):
        line = fh.readline()
        if not line:
            break
        head.append(line)
        s = line.lstrip()
        if s.startswith("#!/"):
            return head, i, interp_name(s)
        # a quoted shebang such as "#!/bin/sh" does not start with "#!/",
        # so it is never treated as a shebang and is preserved
    return head, None, None


def plan(head: list[str], idx: int | None, interp: str | None, suffix: str, add: bool) -> list[str] | None:
    """Return the new first lines, or None when nothing needs to change."""
    if not add:
        if idx is None:
            return None
        return head[:idx] + head[idx + 1 :]

    want = interp or DEFAULT_INTERP.get(suffix)
    if not want:
        return None
    new_line = f"#!{TERMUX_ENV} {want}\n"
    if idx is None:
        return [new_line] + head
    if head[idx].rstrip("\r\n") == new_line.rstrip("\n"):
        return None
    new_head = head.copy()
    new_head[idx] = new_line
    return new_head


def process_file(path: Path, add: bool) -> int:
    """Process one file. Returns the number of bytes saved (negative if it grew)."""
    try:
        before = path.stat().st_size
        with path.open("r", encoding="utf-8", newline="") as fh:
            head, idx, interp = scan_head(fh)

            if add and idx is None and path.suffix == "":
                # extensionless, no shebang: detect from the whole file
                text = "".join(head) + fh.read()
                lang = detect_language(text)
                if lang is None:
                    return 0
                new_text = f"#!{TERMUX_ENV} {lang}\n{text}"
            else:
                new_head = plan(head, idx, interp, path.suffix, add)
                if new_head is None:
                    return 0
                new_text = "".join(new_head) + fh.read()  # read the rest only when changing

        atomic_write(path, new_text, encoding="utf-8")
        print(f"{path.name} updated.")
        return before - path.stat().st_size
    except (OSError, UnicodeDecodeError) as exc:
        print(f"skipped {path.name}: {exc}", file=sys.stderr)
        return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Remove shebangs from the first 3 lines, or replace/add Termux shebangs with -a."
    )
    parser.add_argument(
        "-a",
        "--add",
        action="store_true",
        help="add/replace a Termux shebang from the previous shebang, extension, or keyword detection",
    )
    parser.add_argument("files", nargs="*", type=Path, help="files to process (default: scan cwd)")
    args = parser.parse_args()

    cwd = Path.cwd()
    files = args.files or get_files(cwd, ext=[*EXTENSIONS, ""])
    worker = partial(process_file, add=args.add)

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        saved = sum(pool.map(worker, files))

    print(f"space saved: {fsz(saved)}")


if __name__ == "__main__":
    raise SystemExit(main())
