#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement pdf2png.py, a Termux CLI tool that renders a PDF to PNG pages using poppler's pdftoppm and normalizes the output filenames.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, docstring describing usage `pdf2png FILE.pdf [OUTPUT_DIR] [DPI]` and default dpi 200; stdlib os/pathlib/shutil/subprocess/sys/typing only.

Function:
- `pdf_to_png(pdf_path: str | Path, output_dir: str | Path | None = None, dpi: int = 200) -> None`. Guards: if the PDF is not an existing file, print `Error: file not found: <path>` to stderr and exit status 1; if shutil.which finds no pdftoppm, print `Error: 'pdftoppm' not found. Install with: pkg install poppler` to stderr and exit 1. base_name is the PDF stem (name without suffix). If output_dir is None it defaults to base_name; create it with makedirs exist_ok. Output prefix is <output_dir>/<base_name>_page; run `pdftoppm -png -r <dpi> <pdf> <prefix>` capturing output; print `Running: <space-joined command>` first, and on nonzero returncode print `pdftoppm failed:` plus the captured stderr to stderr and exit 1. Then list output_dir files starting with <base_name>_page-, sorted; for each, parse the integer page number from the segment after the last hyphen before the extension (skip non-numeric), rename to <base_name>_page_<NNN>.png (zero-padded to 3 digits) and print `  <new name>`. Finish with `Done. N image(s) saved to '<output_dir>/'`.

## Behavior
Script mode: no args or one arg means print the module docstring and exit 1; argv[2] optional output dir, argv[3] optional dpi as int (default 200); module stays importable.
"""

from __future__ import annotations
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import TYPE_CHECKING


def pdf_to_png(pdf_path: str | Path, output_dir: str | Path | None = None, dpi: int = 200) -> None:

    if not Path(pdf_path).is_file():
        print(f"Error: file not found: {pdf_path}", file=sys.stderr)
        sys.exit(1)
    if shutil.which("pdftoppm") is None:
        print("Error: 'pdftoppm' not found. Install with: pkg install poppler", file=sys.stderr)
        sys.exit(1)
    base_name = (str(Path(Path(pdf_path).name).with_suffix("")), Path(Path(pdf_path).name).suffix)[0]
    if output_dir is None:
        output_dir = base_name
    os.makedirs(output_dir, exist_ok=True)
    prefix = Path(output_dir).joinpath(f"{base_name}_page")
    cmd = ["pdftoppm", "-png", "-r", str(dpi), pdf_path, prefix]
    print(f"Running: {' '.join(str(part) for part in cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print("pdftoppm failed:", file=sys.stderr)
        print(result.stderr, file=sys.stderr)
        sys.exit(1)
    generated = sorted(f for f in os.listdir(output_dir) if f.startswith(f"{base_name}_page-"))
    for f in generated:
        num_part = f.rsplit("-", 1)[-1].split(".")[0]
        try:
            num = int(num_part)
        except ValueError:
            continue
        new_name = f"{base_name}_page_{num:03d}.png"
        os.rename(Path(output_dir).joinpath(f), Path(output_dir).joinpath(new_name))
        print(f"  {new_name}")
    print(f"Done. {len(generated)} image(s) saved to '{output_dir}/'")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    input_pdf = sys.argv[1]
    output_directory = sys.argv[2] if len(sys.argv) > 2 else None
    dpi_value = int(sys.argv[3]) if len(sys.argv) > 3 else 200
    pdf_to_png(input_pdf, output_directory, dpi_value)
