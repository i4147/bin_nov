#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations

from pathlib import Path
from typing import Any


TARGETS: list[tuple[Any, ...]] = [
    ("scripts archive", Path.home() / "isaac/may/scripts"),  # 1
    (".local bin", Path.home() / ".local/bin"),  # 2
    ("user site", Path.home() / ".local/lib/python3.14/site-packages"),  # 3
    ("text utils repo", Path.home() / "repos/text_utils"),  # 4
    (".cargo bin", Path.home() / ".cargo/bin"),  # 5
    ("repos", Path.home() / "repos"),  # 6
    ("repos", Path.home() / "projects/py/dh/src/dh/txt"),  # 7
]


def prog() -> str:
    import sys

    return Path(sys.argv[0]).name


def print_help() -> None:

    lines = [
        f"usage: {prog()} TARGET_NUM [-f LISTFILE] [FILE ...]",
        f"       {prog()} --help",
        "",
        "Move files into one of the predefined target directories.",
        "",
        "positional arguments:",
        "  TARGET_NUM          number of the target directory (see TARGETS below)",
        "",
        "options:",
        "  -f LISTFILE         read additional file patterns from LISTFILE, one",
        "                      per line (blank lines and lines starting with '#'",
        "                      are ignored)",
        "  -h, --help          show this help message and exit",
        "",
        "TARGETS:",
    ]
    for n, (label, p) in enumerate(TARGETS, 1):
        lines.append(f"  {n}. {label:<20} {p}")
    lines += [
        "",
        "FILE arguments may be paths or glob patterns; matching files are moved",
        "into the chosen target directory. If a file with the same name already",
        "exists there, a unique name is generated instead of overwriting it.",
        "",
        "examples:",
        f"  {prog()} 1 notes.txt report.pdf",
        f"  {prog()} 2 '*.sh'",
        f"  {prog()} 3 -f list.txt",
        f"  {prog()}            # interactive target chooser",
    ]
    print("\n".join(lines))


def i(a: str | Path) -> list[Path]:
    import glob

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
        c = input("1 2 3 4 5 6 ? ").strip()
        if c.isdigit() and 1 <= int(c) <= len(TARGETS):
            return TARGETS[int(c) - 1][1]
        print("invalid choice, try again", file=sys.stderr)


def main() -> None:
    import shutil
    import sys
    from dh import unique_path

    if len(sys.argv) < 2:
        print_help()
        raise SystemExit(0)

    if sys.argv[1] in ("-h", "--help"):
        print_help()
        raise SystemExit(0)

    h = choose_target(sys.argv[1])
    args = sys.argv[2:]
    if not args:
        print(
            f"usage: {prog()} TARGET_NUM [-f LISTFILE] [FILE ...]",
            file=sys.stderr,
        )
        print(f"try '{prog()} --help' for more information", file=sys.stderr)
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
        if a in ("-h", "--help"):
            print_help()
            raise SystemExit(0)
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
