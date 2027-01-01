#!/data/data/com.termux/files/usr/bin/env python
"""cssopt — beautify or minify .css files in place with the `cleancss` CLI.

Consolidates bcss.py (beautify; skips single-line files) and ccss.py
(minify with duplicate-rule removal).  cleancss is an external binary
(``npm install -g clean-css-cli``) — this tool only orchestrates it and
reports the space saved per file.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from novutil import cprint, fsz, gsz, get_files, mpf, runcmd

MODES = {
    "beautify": "cleancss --format beautify {file} -o {file}",
    "minify": "cleancss -O2 all:off;removeDuplicateRules:on {file} -o {file}",
}


def process_file(job) -> tuple[Path, bool]:
    path, mode = job
    path = Path(path)
    if not path.exists():
        return (path, False)
    print(f"{path.name} ", end="", flush=True)
    before = gsz(path)
    if mode == "beautify":
        try:
            if len(path.read_text(encoding="utf-8", errors="ignore").splitlines()) == 1:
                return (path, True)  # single-line css is left alone (bcss rule)
        except OSError:
            return (path, False)
    code, _, _ = runcmd(MODES[mode].format(file=path).split(), show_output=False)
    if code != 0:
        cprint("[ERROR]", "red")
        return (path, False)
    after = gsz(path)
    diff = before - after
    if not diff:
        cprint("[NO CHANGE]", "white")
    else:
        ratio = abs(diff / before * 100) if before else 0.0
        cprint(f"[OK] - {fsz(diff)} {ratio:.1f}%", color="cyan")
    return (path, True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="cssopt", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("files", nargs="*", help="css files (default: all under cwd)")
    ap.add_argument("-b", "--beautify", action="store_true", help="beautify instead of minify")
    args = ap.parse_args(argv)

    mode = "beautify" if args.beautify else "minify"
    files = [Path(f) for f in args.files] or get_files(".", ext=["css"])
    if not files:
        print("no css files found")
        return 0

    before_total = sum(gsz(f) for f in files)
    results = mpf(lambda p: process_file((p, mode)), files)
    failed = [o.item for o in results if not o.ok or not o.value[1]]
    after_total = sum(gsz(f) for f in files)
    cprint(f"space freed : {fsz(max(0, before_total - after_total))}", color="green")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
