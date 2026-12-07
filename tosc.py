#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations

import glob
import shutil
import sys
from pathlib import Path

TARGETS = [
    ("scripts archive", Path.home() / "isaac/may/scripts"),
    (".local bin", Path.home() / ".local/bin"),
    ("user site", Path.home() / ".local/lib/python3.14/site-packages"),
    ("text utils repo", Path.home() / "repos/text_utils"),
    (".cargo bin", Path.home() / ".cargo/bin"),
    ("repos", Path.home() / "repos"),
]


def i(a: str | Path) -> list[Path]:

    g = Path(a)
    if g.exists():
        return [g]
    k = glob.glob(str(a), recursive=True)
    return [Path(f) for f in k if Path(f).is_file()]


def choose_target(selector: str | None = None) -> Path:

    if selector is not None:
        if selector.isdigit() and 1 <= int(selector) <= len(TARGETS):
            return TARGETS[int(selector) - 1][1]
        print(f"invalid target choice: {selector!r}", file=sys.stderr)
        raise SystemExit(1)

    print("choose a target path:", file=sys.stderr)
    for n, (label, _p) in enumerate(TARGETS, 1):
        print(f"  {n}. {label}", file=sys.stderr)
    while True:
        c = input("1 2 3 4 5 6 ?").strip()
        if c.isdigit() and 1 <= int(c) <= len(TARGETS):
            return TARGETS[int(c) - 1][1]
        print("invalid choice, try again", file=sys.stderr)


def main() -> None:
    from dh import unique_path

    if len(sys.argv) < 2:
        print(
            f"usage: {Path(sys.argv[0]).name} TARGET_NUM [-f LISTFILE] [FILE ...]",
            file=sys.stderr,
        )
        raise SystemExit(1)

    h = choose_target(sys.argv[1])
    args = sys.argv[2:]
    if not args:
        print(
            f"usage: {Path(sys.argv[0]).name} TARGET_NUM [-f LISTFILE] [FILE ...]",
            file=sys.stderr,
        )
        raise SystemExit(1)
    patterns = []
    listfile = None
    k = 0
    while k < len(args):
        a = args[k]
        if a == "-f":
            if k + 1 >= len(args):
                print("-f requires an argument", file=sys.stderr)
                raise SystemExit(1)
            listfile = args[k + 1]
            k += 2
            continue
        patterns.append(a)
        k += 1
    if listfile is not None:
        try:
            with open(listfile) as fh:
                for line in fh:
                    line = line.strip()
                    if line and not line.startswith("#"):
                        patterns.append(line)
        except OSError as e:
            print(f"cannot read {listfile}: {e}", file=sys.stderr)
            raise SystemExit(1)
    if not patterns:
        print("no files to move", file=sys.stderr)
        raise SystemExit(1)
    d = []
    for a in patterns:
        e = i(a)
        if not e:
            print(f"no matches: {a}", file=sys.stderr)
            continue
        d.extend(e)
    for c in d:
        b = h / c.name
        if b.exists():
            b = unique_path(b)
        shutil.move(str(c), str(b))
        print(f"{c.name} --> {b.name}")


if __name__ == "__main__":
    raise SystemExit(main())
