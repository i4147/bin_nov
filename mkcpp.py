#!/data/data/com.termux/files/usr/bin/env python
import shutil
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CARGO_BIN = Path.home() / ".cargo" / "bin"
SOURCE_SUFFIXES = {".cpp", ".c"}


def build_command(src: Path, out: Path) -> list[str]:
    if src.suffix == ".c":
        return ["clang", "-O2", str(src), "-o", str(out)]
    return [
        "clang++",
        "-std=c++17",
        "-O3",
        "-flto",
        "-march=native",
        "-s",
        str(src),
        "-o",
        str(out),
    ]


def collect_sources(args: list[str]) -> list[Path]:
    roots = [Path(a) for a in args] if args else [Path(".")]
    found: list[Path] = []

    for root in roots:
        if root.is_dir():
            found.extend(p for p in root.rglob("*") if p.is_file() and p.suffix in SOURCE_SUFFIXES)
        elif root.is_file() and root.suffix in SOURCE_SUFFIXES:
            found.append(root)
        else:
            print(f"[SKIP] {root}: not a directory or a .c/.cpp file", file=sys.stderr)

    # Remove duplicates while keeping order
    return list(dict.fromkeys(p.resolve() for p in found))


def compile_source(src: Path) -> tuple[Path, bool, str]:
    out = Path(src.stem)
    try:
        result = subprocess.run(build_command(src, out), capture_output=True, text=True)
    except OSError as e:  # e.g. compiler not installed
        return src, False, str(e)

    if result.returncode != 0:
        return src, False, result.stderr

    CARGO_BIN.mkdir(parents=True, exist_ok=True)
    shutil.move(str(out), str(CARGO_BIN / out.name))
    return src, True, ""


def main() -> None:
    sources = collect_sources(sys.argv[1:])
    if not sources:
        print("No .c or .cpp files found.", file=sys.stderr)
        sys.exit(1)

    # Files with the same stem (e.g. foo.c and foo.cpp) would produce the same
    # binary name and race in parallel, so skip those and report them.
    stems = Counter(p.stem for p in sources)
    clashing = [p for p in sources if stems[p.stem] > 1]
    sources = [p for p in sources if stems[p.stem] == 1]

    all_ok = True
    for p in clashing:
        all_ok = False
        print(f"[FAIL] {p}: another source has the same stem, output would clash", file=sys.stderr)

    with ThreadPoolExecutor() as pool:
        results = list(pool.map(compile_source, sources))

    for src, ok, err in results:
        if ok:
            print(f"[OK]   {src} -> {CARGO_BIN / src.stem}")
        else:
            all_ok = False
            print(f"[FAIL] {src}", file=sys.stderr)
            if err:
                print(err, file=sys.stderr)

    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
