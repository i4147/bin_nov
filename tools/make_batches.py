from __future__ import annotations
import argparse
import pathlib
import sys
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-n", "--size", type=int, default=50, help="files per batch (default: 50)")
    parser.add_argument(
        "-d",
        "--outdir",
        default="#!/data/data/com.termux/files/usr/tmp/tywork",
        help="where to write the lists (default: $PREFIX/tmp/tywork)",
    )
    parser.add_argument(
        "--glob",
        default="*.py",
        help="glob for the files to batch, relative to the repo root (default: *.py)",
    )
    parser.add_argument(
        "--root",
        default=pathlib.Path(__file__).resolve().parent.parent,
        type=pathlib.Path,
        help="directory to scan (default: the repository root)",
    )
    args = parser.parse_args(argv)
    if args.size < 1:
        parser.error("--size must be at least 1")
    root: pathlib.Path = args.root
    files = sorted(p.name for p in root.glob(args.glob) if p.is_file())
    if not files:
        print(f"no files matched {args.glob!r} in {root}", file=sys.stderr)
        return 1
    outdir = pathlib.Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "all_files.txt").write_text("\n".join(files) + "\n", encoding="utf-8")
    for stale in outdir.glob("batch_*"):
        stale.unlink()
    batch_count = 0
    for start in range(0, len(files), args.size):
        chunk = files[start : start + args.size]
        (outdir / f"batch_{batch_count:02d}").write_text("\n".join(chunk) + "\n", encoding="utf-8")
        batch_count += 1
    print(f"{len(files)} files in {batch_count} batches of up to {args.size} -> {outdir}")
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
