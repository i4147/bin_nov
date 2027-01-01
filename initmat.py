#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement initmat.py, a Termux CLI that scaffolds a maturin mixed Rust/Python project in the current directory and commits it to git.

## Goal
Create the full file set for a pyo3-based Rust extension package (package name from argv[1] or the directory name), then initialize a git repository with an initial commit.

## Interface
- get_pkgname() -> str: argv[1] when present, else the current directory's name; every character outside 0-9, A-Z, a-z, underscore becomes an underscore; the result must be a valid identifier, else raise SystemExit("Invalid package name derived: <name>").
- write(path: Path, content: str) -> None: creates parent directories, writes the text, prints "  wrote <path relative to cwd>".
- main() -> None; entry under the main guard via raise SystemExit(main()).

## Behavior & Invariants
Files written (f-string templates parameterized by pkgname):
- Cargo.toml: package name/version 0.1.0/edition 2021; lib named "_<pkgname>" with crate-type cdylib and rlib; dependency pyo3 version 0.22 with the extension-module feature.
- src/lib.rs: a sum_as_string pyfunction returning (a + b).to_string() and a pymodule named _<pkgname> registering it.
- pyproject.toml: maturin build backend requiring maturin >=1.5,<2.0; project name/version/description/readme/requires-python >=3.8 and Rust classifiers; tool.maturin with python-source "python", module-name "<pkgname>._<pkgname>", features pyo3/extension-module.
- python/<pkgname>/__init__.py re-exporting sum_as_string in __all__; python/<pkgname>/py.typed empty.
- README.md with a one-line project blurb; .gitignore covering target, *.so, caches, venvs, egg-info, dist, build.
- tests/test_pkgname.py asserting sum_as_string(1, 2) == "3"; benchmarks/bench.py timing sum_as_string with timeit.
Then: print the git banner, run git init and git add -A (check=True, cwd=root), and git commit -m initial without check; a failed commit raises SystemExit advising the user to configure git user.name and user.email and re-run the commit. Finish with "Done. Project '<pkgname>' initialized."

## Constraints
Termux shebang; from __future__ import annotations; stdlib only (pathlib, re, subprocess, sys).
"""

from __future__ import annotations
from pathlib import Path
import re
import subprocess
import sys


def get_pkgname() -> str:
    raw = sys.argv[1] if len(sys.argv) > 1 else Path.cwd().name

    pkgname = re.sub(r"[^0-9A-Za-z_]", "_", raw)
    if not pkgname.isidentifier():
        raise SystemExit(f"Invalid package name derived: {pkgname!r}")
    return pkgname


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    print(f"  wrote {path.relative_to(Path.cwd())}")


def main() -> None:
    pkgname = get_pkgname()
    root = Path.cwd()
    print(f"Initializing maturin project '{pkgname}' in {root}\n")

    write(
        root / "Cargo.toml",
        f"""[package]
name = "{pkgname}"
version = "0.1.0"
edition = "2021"

[lib]
name = "_{pkgname}"
crate-type = ["cdylib", "rlib"]

[dependencies]
pyo3 = {{ version = "0.22", features = ["extension-module"] }}
""",
    )

    write(
        root / "src" / "lib.rs",
        f"""use pyo3::prelude::*;

#[pyfunction]
fn sum_as_string(a: usize, b: usize) -> PyResult<String> {{
    Ok((a + b).to_string())
}}

#[pymodule]
fn _{pkgname}(m: &Bound<'_, PyModule>) -> PyResult<()> {{
    m.add_function(wrap_pyfunction!(sum_as_string, m)?)?;
    Ok(())
}}
""",
    )

    write(
        root / "pyproject.toml",
        f"""[build-system]
requires = ["maturin>=1.5,<2.0"]
build-backend = "maturin"

[project]
name = "{pkgname}"
version = "0.1.0"
description = "Add your description here"
readme = "README.md"
requires-python = ">=3.8"
classifiers = [
    "Programming Language :: Rust",
    "Programming Language :: Python :: Implementation :: CPython",
]

[tool.maturin]
python-source = "python"
module-name = "{pkgname}._{pkgname}"
features = ["pyo3/extension-module"]
""",
    )

    write(
        root / "python" / pkgname / "__init__.py",
        f"""from ._{pkgname} import sum_as_string

__all__ = ["sum_as_string"]
""",
    )

    write(root / "python" / pkgname / "py.typed", "")

    write(root / "README.md", f"# {pkgname}\n\nA maturin-based Rust/Python project.\n")

    write(
        root / ".gitignore",
        """/target
**/*.rs.bk
*.so
__pycache__/
*.py[cod]
.venv/
venv/
*.egg-info/
dist/
build/
.pytest_cache/
.maturin/
""",
    )

    write(
        root / "tests" / "test_pkgname.py",
        f"""from {pkgname} import sum_as_string

def test_sum_as_string():
    assert sum_as_string(1, 2) == "3"
""",
    )

    write(
        root / "benchmarks" / "bench.py",
        f"""import timeit

from {pkgname} import sum_as_string

def main() -> None:
    n = 100_000
    t = timeit.timeit(lambda: sum_as_string(1, 2), number=n)
    print(f"sum_as_string x{{n}}: {{t:.4f}}s")

if __name__ == "__main__":
    raise SystemExit(main())
""",
    )

    print("\nInitializing git repository...")
    subprocess.run(["git", "init"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    result = subprocess.run(["git", "commit", "-m", "initial"], cwd=root, check=False)
    if result.returncode != 0:
        raise SystemExit(
            "\n`git commit` failed. Configure your identity first:\n"
            "    git config --global user.name  'Your Name'\n"
            "    git config --global user.email 'you@example.com'\n"
            "then re-run `git commit -m initial` in the project directory."
        )

    print(f"\nDone. Project '{pkgname}' initialized.")


if __name__ == "__main__":
    raise SystemExit(main())
