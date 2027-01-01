#!/data/data/com.termux/files/usr/bin/env python
"""rmc — remove comments and/or docstrings from Python sources, in place.

One stdlib-only tool for the whole former rmc* family (rmc3, rmcts,
rmc-ts, rmc_termux, rmc_c, rmcomdocs, rmcst, srmc1, armc, brmc, crmc,
felormc, frmc, grmc, grmcst, rmca, rmcco and their benchmark harness).
The engine (novutil.strip_source) splices bytes located by tokenize/ast,
so untouched code stays byte-for-byte; every result must compile before
it replaces the original, and .whl members are stripped too.

Usage
    rmc.py [paths...]              # default: cwd, strip comments only
    rmc.py -d src/                 # also strip function/class docstrings
    rmc.py -a -D .                 # strip everything, dry run
    rmc.py -b src/ && rmc.py --reverse src/
"""

from __future__ import annotations

import argparse
import io
import os
import tempfile
import tokenize
import zipfile
from pathlib import Path

from novutil import MAX_WORKERS, Walker, cprint, collapse_blank_runs, mpf, strip_source


class Skip(Exception):
    """File is not processable here (not python, budget exceeded, ...)."""


# ---------------------------------------------------------------------------
# file processing
# ---------------------------------------------------------------------------
def process_file(path: Path, opts) -> tuple[str, int, int, str | None]:
    """Return (relname, bytes_removed, c+d removed, error)."""
    try:
        if path.suffix.lower() == ".whl":
            return _process_wheel(path, opts)
        raw = path.read_bytes()
        crlf = b"\r\n" in raw
        try:
            encoding = tokenize.detect_encoding(io.BytesIO(raw).readline)[0]
        except SyntaxError:
            encoding = "utf-8"
        text = raw.decode(encoding)
        if crlf:
            text = text.replace("\r\n", "\n")
        new, nc, nd = strip_source(
            text,
            comments=opts.comments,
            docstrings=opts.docstrings,
            module_doc=opts.module_docstring,
            all_mode=opts.all,
        )
        if opts.remove_blank_lines:
            new = collapse_blank_runs(new)
        if new == text:
            return (path.name, 0, 0, None)
        compile(new, str(path), "exec")  # never ship a broken file
        if opts.dry_run:
            return (path.name, len(text) - len(new), nc + nd, None)
        if opts.backup:
            path.with_name(path.name + ".bak").write_bytes(raw)
        out = new.encode(encoding)
        if crlf:
            out = out.replace(b"\n", b"\r\n")
        path.write_bytes(out)
        return (path.name, len(raw) - len(out), nc + nd, None)
    except Skip:
        return (path.name, 0, 0, None)
    except Exception as exc:
        return (path.name, 0, 0, f"{type(exc).__name__}: {exc}")


def _process_wheel(path: Path, opts) -> tuple[str, int, int, str | None]:
    with zipfile.ZipFile(path) as zf:
        infos = zf.infolist()
        data = {i.filename: zf.read(i.filename) for i in infos}
    total = removed = 0
    for name in list(data):
        if not name.endswith(".py") or ".dist-info" in name:
            continue
        raw = data[name]
        try:
            encoding = tokenize.detect_encoding(io.BytesIO(raw).readline)[0]
            text = raw.decode(encoding)
            new, nc, nd = strip_source(
                text,
                comments=opts.comments,
                docstrings=opts.docstrings,
                module_doc=opts.module_docstring,
                all_mode=opts.all,
            )
            if opts.remove_blank_lines:
                new = collapse_blank_runs(new)
        except Exception:
            continue
        if new != text:
            compile(new, name, "exec")
            data[name] = new.encode(encoding)
            total += len(raw) - len(data[name])
            removed += nc + nd
    if not total or opts.dry_run:
        return (path.name, total, removed, None)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".whl.tmp")
    with os.fdopen(fd, "wb") as fh, zipfile.ZipFile(fh, "w", zipfile.ZIP_DEFLATED) as zf:
        for info in infos:
            zf.writestr(info, data[info.filename])
    os.replace(tmp, path)
    return (path.name, total, removed, None)


def restore_backups(paths: list[Path]) -> int:
    restored = 0
    for root in paths:
        for py in Walker(root, ext=[".py"]).list():
            bak = py.with_name(py.name + ".bak")
            if bak.is_file():
                bak.replace(py)
                restored += 1
    print(f"Restored {restored} file(s).")
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="rmc", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*", default=["."], help="files/dirs (default: cwd)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument(
        "-c", "--comments", action="store_true", help="strip comments (default when no mode flag is given)"
    )
    mode.add_argument("-d", "--docstrings", action="store_true", help="strip comments + function/class docstrings")
    mode.add_argument(
        "-a",
        "--all",
        action="store_true",
        help="strip everything: shebang, directives, module docstring, commented-out code",
    )
    ap.add_argument("-r", "--module-docstring", action="store_true", help="also strip the module docstring")
    ap.add_argument("--remove-blank-lines", action="store_true", help="collapse runs of blank lines (AST-verified)")
    ap.add_argument("-D", "--dry-run", action="store_true")
    ap.add_argument("-b", "--backup", action="store_true", help="keep a <file>.bak sidecar before writing")
    ap.add_argument("--reverse", action="store_true", help="restore files from their .bak sidecars")
    ap.add_argument("-e", "--exclude", action="append", default=[], help="extra directory name to skip (repeatable)")
    ap.add_argument("-w", "--workers", type=int, default=MAX_WORKERS)
    ap.add_argument("-s", "--serial", action="store_true", help="no process pool")
    args = ap.parse_args(argv)

    paths = [Path(p) for p in args.paths] or [Path(".")]
    if args.reverse:
        return restore_backups(paths)

    if not (args.comments or args.docstrings or args.all or args.remove_blank_lines):
        args.comments = True
    args.module_docstring = args.module_docstring or args.all

    targets: list[Path] = []
    for root in paths:
        if root.is_file():
            targets.append(root)
            continue
        skip = set(args.exclude)
        targets.extend(Walker(root, ext=["py", "whl"], skip_dirs=skip or None).list())
    if not targets:
        print("no python files found")
        return 0

    work = mpf if not args.serial else (lambda f, items: [_mp_inline(f, i) for i in items])
    results = work(lambda p: process_file(Path(p), args), targets)

    changed = errors = freed = 0
    for i, outcome in enumerate(results, 1):
        name, delta, removed, error = outcome.value if outcome.ok else (outcome.item, 0, 0, outcome.error)
        if error:
            errors += 1
            cprint(f"[{i}] {name}  ERROR {error}", color="red")
        elif delta:
            changed += 1
            freed += delta
            cprint(f"[{i}] {name}  -{delta} bytes ({removed} removed)", color="green")
        else:
            cprint(f"[{i}] {name}  (unchanged)", color="yellow", dim=True)
    print(f"\n{changed}/{len(targets)} changed, {freed} bytes freed, {errors} error(s)")
    return 1 if errors else 0


def _mp_inline(func, item):
    try:
        from novutil import Outcome

        return Outcome(0, item, value=func(item))
    except Exception as exc:
        return Outcome(0, item, error=f"{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    raise SystemExit(main())
