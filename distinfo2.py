#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations

import shutil
import sys
from pathlib import Path

from dh import cprint

major, minor, _, _, _ = sys.version_info
py_version = f"{major}.{minor}"
ALLOWED = ["METADATA", "RECORD", "WHEEL", "top_level.txt"]
NOT_ALLOWED = [
    "REQUESTED",
    "INSTALLER",
    "direct_url.json",
    "AUTHORS",
    "AUTHORS.md",
    "AUTHORS.rst",
    "AUTHORS.txt",
    "BSD-0-Clause.rst",
    "BSD-2-Clause.rst",
    "CONTRIBUTORS.txt",
    "COPYING",
    "COPYING.GPL",
    "COPYING.LESSER",
    "COPYING.LGPL",
    "COPYING.MPL",
    "COPYING.rst",
    "COPYING.txt",
    "DESCRIPTION.rst",
    "LICENCE",
    "LICENCE.rst",
    "LICENSE",
    "LICENSE-APACHE",
    "LICENSE.APACHE2",
    "LICENSE.markdown-it",
    "LICENSE.md",
    "LICENSE.rst",
    "LICENSE.txt",
    "LICENSE_numpy.txt",
    "LICENSE_scipy.txt",
    "NOTICE",
    "NOTICE.txt",
    "gpl-3-0.txt",
    "pbr.json",
    "toplevel.txt",
    "LICENSE",
    "LICENSE.md",
    "LICENSE.txt",
]


def process_lic(path: Path) -> None:
    lic_dir = path / "licenses"
    if lic_dir.exists() and "dist-info" in lic_dir.parent.name:
        shutil.rmtree(lic_dir)
        print(f"{lic_dir} removed.")
    for k in NOT_ALLOWED:
        nap = path / k
        if nap.exists():
            print(nap)
            nap.unlink()


def main() -> None:
    cwd = Path.cwd()
    for path in cwd.rglob("*"):
        if path.is_dir() and "dist-info" in path.name:
            process_lic(path)
            if len(list(path.iterdir())) < 2:
                cprint(f"{path.name} empty pkg", color="cyan")


if __name__ == "__main__":
    raise SystemExit(main())
