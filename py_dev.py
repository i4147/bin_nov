#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Python project scaffolder that creates a src-layout package with pyproject.toml, gitignore, pre-commit config, pytest test, GitHub Actions CI, requirements files and a Neovim setup guide, then installs pre-commit hooks.

## Goal
Turn an empty (or existing) directory into a ready-to-develop Python project on Termux/Linux: package layout, lint/format/type/test tooling config, CI workflow, and pre-commit hooks installed. Usage: `py_dev [PROJECT_NAME]` — with a first argument that directory is used (created if missing), otherwise an interactive prompt asks for a name (empty answer means current working directory). Runs as a script via `main()` returning None; on setup failure prints "Setup failed..." and exits with status 1. Importable as a module (class usable without CLI).

## Interface
Class `PythonDevSetup`:
- Class attributes: DEV_PACKAGES = ["pre-commit"]; PYTHON_VERSION = "3.12.12"; PRE_COMMIT_CONFIG (YAML string); GITIGNORE_TEMPLATE (string); plus three template methods returning strings.
- `__init__(self, project_path: Path | None = None) -> None` — defaults to Path.cwd(); sets self.project_path, self.venv_path = project_path / ".venv", self.is_windows = (sys.platform == "win32").
- `check_python_version() -> bool` — run the current interpreter with --version, capture output, print "Found Python: ..."; parse the last whitespace token as the version. If major is 3 and minor is at least 11 return True; otherwise print a warning that 3.11+ is recommended and still return True (never blocks). On any exception print "Error checking Python version: ..." and return False.
- `create_project_structure() -> None` — create directories src, tests, docs, scripts, .github/workflows under the project (parents=True, exist_ok=True). tests gets __init__.py and conftest.py touched; every other directory also gets an __init__.py touched. Then, only if absent, create src/main.py, tests/test_main.py and .github/workflows/ci.yml via atomic_write, printing "Created: <relative path>" for each. Printing of created dir entries mirrors what was made.
- `_get_main_template() -> str` — the generated main module: a docstring "Main module for the project.", a `main() -> None` that prints "Hello, Python!", and the standard `if __name__ == "__main__":` guard raising SystemExit(main()).
- `_get_test_template() -> str` — pytest test module: docstring "Tests for the main module.", imports pytest and from src.main import main, and a `test_main(capsys: pytest.CaptureFixture[str]) -> None` that calls main(), reads capsys output and asserts the captured stdout equals "Hello, Python!" (see Known Issues).
- `_get_ci_template() -> str` — GitHub Actions workflow "Python CI": triggers on push to main/develop and pull_request to main; job test on ubuntu-latest with a Python matrix of "3.11" and "3.12"; steps: checkout (v4), setup-python (v5), pip upgrade plus install of ruff black isort mypy pytest pytest-cov, `ruff check .`, `black --check .`, `isort --check-only .`, `mypy src/`, `pip install -e .` then `pytest --cov=src --cov-report=xml tests/`, and upload of coverage.xml via codecov action v3.
- `_get_python_path() -> str` — the .venv interpreter path (Scripts/python on Windows, bin/python elsewhere) if the venv exists, else sys.executable.
- `setup_pre_commit() -> bool` — atomically write .pre-commit-config.yaml (PRE_COMMIT_CONFIG) and .python-version (PYTHON_VERSION, no trailing newline handling beyond the constant); write .gitignore only if absent; run `pre-commit install` in the project with check=True, then `pre-commit run --all-files` (result ignored); return True. Any exception prints an error line and returns False. PRE_COMMIT_CONFIG pins: pre-commit-hooks v4.5.0 with trailing-whitespace, end-of-file-fixer, check-yaml, check-added-large-files, check-merge-conflict, debug-statements, check-ast; ruff-pre-commit v0.3.7 with args fix and exit-non-zero-on-fix; black-pre-commit 24.2.0; isort 5.13.2 with profile black; mirrors-mypy v1.8.0 with additional deps types-requests and types-python-dateutil, args ignore-missing-imports and disallow-untyped-defs, excluding tests.
- `create_pyproject_toml() -> bool` — if pyproject.toml exists, report and return True (no overwrite). Otherwise atomically write a TOML document: setuptools>=61.0 + wheel build backend; project name from the project directory name, version "1.4.7", description "Python project", readme README.md, requires-python ">=3.11", MIT license, placeholder author; dev extras pyright, black, isort, mypy, debugpy, pytest, pytest-cov, pre-commit, pynvim; setuptools package discovery where src; ruff (line-length 120, target py312, select E F I N W UP, ignore E501, isort profile black); black (120, py312); isort (black profile, 120); mypy (python_version 3.12, warn_return_any, warn_unused_configs, disallow_untyped_defs, ignore_missing_imports); pytest (testpaths tests, test_*.py, test_* functions, addopts -v with short traceback); coverage run source src and standard exclude_lines. Print "Created: pyproject.toml"; return True.
- `create_requirements_files() -> bool` — create requirements.txt (a comment placeholder) and requirements-dev.txt (header comment plus DEV_PACKAGES, one per line) only if absent; always return True.
- `generate_neovim_config_info() -> bool` — if absent, write NEOVIM.md: a guide for LazyVim-based Python setup (Neovim install commands per OS, LazyVim starter clone, python.lua plugin file, pip install of pyright black isort debugpy pynvim), a keybinding table (leader-prefixed run/repl/debug/test/venv keys), notes on automatic venv detection, LSP/format/lint/debug/test tool list, and troubleshooting pointers (LspInfo, Mason, ConformInfo, DapInfo). Return True.
- `run() -> bool` — print a 40-char banner, check_python_version (abort False on False), create_project_structure, create_pyproject_toml (abort False on False), create_requirements_files (abort False on False), setup_pre_commit and generate_neovim_config_info with warnings-but-continue on failure, then a closing banner with the project path, interpreter path from _get_python_path, venv path, and next-step hints including the platform-appropriate venv activate command (backslash-path style on Windows, source venv/bin/activate otherwise); return True.

`main() -> None` — optional sys.argv[1] as project name; missing directory is created with parents; interactive fallback prompts "Enter project name (or press Enter for current directory)"; construct PythonDevSetup and call run(); on False print failure message and sys.exit(1).

## Behavior and Invariants
- Never overwrite user files: pyproject.toml, requirements, gitignore, NEOVIM.md, main/test/CI templates and pre-commit config are all written only when missing, except .pre-commit-config.yaml and .python-version which are refreshed every run.
- All file writes go through the dh helper atomic_write (temp file plus rename, never a partial file).
- All subprocess calls run with cwd set to the project directory; a failed pre-commit install aborts setup_pre_commit (check=True), a failed all-files run does not.
- Errors are printed, not raised, wherever recovery is possible; the module is safe to import (no side effects at import).

## Constraints
- Stdlib: pathlib, subprocess, sys, typing (TYPE_CHECKING allowed).
- External: `dh.atomic_write(path, text)` — device-side helper that writes text content atomically; import at module top. No other third-party dependencies (generated artifacts reference tools but never import them).
- Style: shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`; module docstring describing scaffold purpose and usage.

## Known Issues
- The original generated test template contained a stray `raise SystemExit(main())` inside test_main before the assertion, which would terminate the test run instead of verifying output; the fixed template calls main() and asserts the captured stdout, as specified above.
"""

from __future__ import annotations
from pathlib import Path
import subprocess
import sys
from typing import TYPE_CHECKING

from dh import atomic_write


class PythonDevSetup:
    DEV_PACKAGES = ["pre-commit"]
    PRE_COMMIT_CONFIG = """repos:
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: v4.5.0
    hooks:
      - id: trailing-whitespace
      - id: end-of-file-fixer
      - id: check-yaml
      - id: check-added-large-files
      - id: check-merge-conflict
      - id: debug-statements
      - id: check-ast
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.3.7
    hooks:
      - id: ruff
        args: [--fix, --exit-non-zero-on-fix]
  - repo: https://github.com/psf/black-pre-commit
    rev: 24.2.0
    hooks:
      - id: black
  - repo: https://github.com/pycqa/isort
    rev: 5.13.2
    hooks:
      - id: isort
        args: ["--profile", "black"]
  - repo: https://github.com/pre-commit/mirrors-mypy
    rev: v1.8.0
    hooks:
      - id: mypy
        additional_dependencies: [types-requests, types-python-dateutil]
        args: [--ignore-missing-imports, --disallow-untyped-defs]
        exclude: ^tests/
"""
    PYTHON_VERSION = "3.12.12"
    GITIGNORE_TEMPLATE = """# Byte-compiled / optimized / DLL files
__pycache__/
*.py[cod]
*$py.class
*.so
.Python
build/
develop-eggs/
dist/
downloads/
eggs/
.eggs/
lib/
lib64/
parts/
sdist/
var/
wheels/
*.egg-info/
.installed.cfg
*.egg
*.manifest
*.spec
pip-log.txt
pip-delete-this-directory.txt
htmlcov/
.tox/
.nox/
.coverage
.coverage.*
.cache
nosetests.xml
coverage.xml
*.cover
*.py,cover
.hypothesis/
.pytest_cache/
*.mo
*.pot
.env
.venv
env/
venv/
ENV/
env.bak/
venv.bak/
.idea/
.vscode/
*.swp
*.swo
*~
.DS_Store
Thumbs.db
*.log
logs/
.env.local
.env.*.local
"""

    def __init__(self, project_path: Path | None = None) -> None:

        self.project_path = project_path or Path.cwd()
        self.venv_path = self.project_path / ".venv"
        self.is_windows = sys.platform == "win32"

    def check_python_version(self) -> bool:

        try:
            result = subprocess.run([sys.executable, "--version"], capture_output=True, text=True)
            version_str = result.stdout.strip()
            print(f"Found Python: {version_str}")
            version = version_str.split()[-1]
            major, minor, _ = version.split(".")
            if int(major) >= 3 and int(minor) >= 11:
                return True
            else:
                print(f"Warning: Python {major}.{minor} detected. Recommended: Python 3.11+")
                return True
        except Exception as e:
            print(f"Error checking Python version: {e}")
            return False

    def create_project_structure(self) -> None:

        structure = {
            "src": [],
            "tests": ["__init__.py", "conftest.py"],
            "docs": [],
            "scripts": [],
            ".github/workflows": ["ci.yml"],
        }
        print("\nCreating project structure...")
        for dir_path, files in structure.items():
            full_path = self.project_path / dir_path
            full_path.mkdir(parents=True, exist_ok=True)
            for file in files:
                (full_path / file).touch(exist_ok=True)
                print(f"  Created: {dir_path}/{file}")
            if not files:
                (full_path / "__init__.py").touch(exist_ok=True)
                print(f"  Created: {dir_path}/__init__.py")
        main_file = self.project_path / "src" / "main.py"
        if not main_file.exists():
            atomic_write(main_file, self._get_main_template())
            print(f"  Created: src/main.py")
        test_file = self.project_path / "tests" / "test_main.py"
        if not test_file.exists():
            atomic_write(test_file, self._get_test_template())
            print(f"  Created: tests/test_main.py")
        ci_file = self.project_path / ".github" / "workflows" / "ci.yml"
        if not ci_file.exists():
            atomic_write(ci_file, self._get_ci_template())
            print(f"  Created: .github/workflows/ci.yml")

    def _get_main_template(self) -> str:
        return '''"""Main module for the project."""
def main() -> None:
    print("Hello, Python!")
if __name__ == "__main__":
    raise SystemExit(main())
'''

    def _get_test_template(self) -> str:
        return '''"""Tests for the main module."""
import pytest
from src.main import main
def test_main(capsys: pytest.CaptureFixture[str]) -> None:
    raise SystemExit(main())
    captured = capsys.readouterr()
    assert captured.out.strip() == "Hello, Python!"
'''

    def _get_ci_template(self) -> str:
        return """name: Python CI
on:
  push:
    branches: [main, develop]
  pull_request:
    branches: [main]
jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python-version: ["3.11", "3.12"]
    steps:
      - uses: actions/checkout@v4
      - name: Set up Python ${{ matrix.python-version }}
        uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}
      - name: Install dependencies
        run: |
          python -m pip install --upgrade pip
          pip install ruff black isort mypy pytest pytest-cov
      - name: Lint with ruff
        run: ruff check .
      - name: Format check with black
        run: black --check .
      - name: Import sort check
        run: isort --check-only .
      - name: Type check with mypy
        run: mypy src/
      - name: Test with pytest
        run: |
          pip install -e .
          pytest --cov=src --cov-report=xml tests/
      - name: Upload coverage
        uses: codecov/codecov-action@v3
        with:
          file: ./coverage.xml
"""

    def _get_python_path(self) -> str:

        if self.venv_path.exists():
            if self.is_windows:
                return str(self.venv_path / "Scripts" / "python")
            else:
                return str(self.venv_path / "bin" / "python")
        return sys.executable

    def setup_pre_commit(self) -> bool:

        print("\nSetting up pre-commit hooks...")
        try:
            pre_commit_file = self.project_path / ".pre-commit-config.yaml"
            atomic_write(pre_commit_file, self.PRE_COMMIT_CONFIG)
            print("  Created: .pre-commit-config.yaml")
            python_version_file = self.project_path / ".python-version"
            atomic_write(python_version_file, self.PYTHON_VERSION)
            print(f"  Created: .python-version ({self.PYTHON_VERSION})")
            gitignore_file = self.project_path / ".gitignore"
            if not gitignore_file.exists():
                atomic_write(gitignore_file, self.GITIGNORE_TEMPLATE)
                print("  Created: .gitignore")
            subprocess.run(["pre-commit", "install"], cwd=self.project_path, check=True)
            print("  Pre-commit hooks installed")
            subprocess.run(["pre-commit", "run", "--all-files"], cwd=self.project_path)
            return True
        except Exception as e:
            print(f"  Error setting up pre-commit: {e}")
            return False

    def create_pyproject_toml(self) -> bool:

        print("\nCreating pyproject.toml...")
        pyproject_path = self.project_path / "pyproject.toml"
        if pyproject_path.exists():
            print("  pyproject.toml already exists")
            return True
        content = f"""[build-system]
requires = ["setuptools>=61.0", "wheel"]
build-backend = "setuptools.build_meta"
[project]
name = "{self.project_path.name}"
version = "1.4.7"
description = "Python project"
readme = "README.md"
requires-python = ">=3.11"
license = {{text = "MIT"}}
authors = [
    {{name = "Your Name", email = "your.email@example.com"}}
]
[project.optional-dependencies]
dev = [
    "pyright",
    "black",
    "isort",
    "mypy",
    "debugpy",
    "pytest",
    "pytest-cov",
    "pre-commit",
    "pynvim",
]
[tool.setuptools.packages.find]
where = ["src"]
[tool.ruff]
line-length = 120
target-version = "py312"
select = ["E", "F", "I", "N", "W", "UP"]
ignore = ["E501"]
[tool.ruff.isort]
profile = "black"
[tool.black]
line-length = 120
target-version = ["py312"]
[tool.isort]
profile = "black"
line_length = 120
[tool.mypy]
python_version = "3.12"
warn_return_any = true
warn_unused_configs = true
disallow_untyped_defs = true
ignore_missing_imports = true
[tool.pytest.ini_options]
testpaths = ["tests"]
python_files = ["test_*.py"]
python_functions = ["test_*"]
addopts = "-v --tb=short"
[tool.coverage.run]
source = ["src"]
[tool.coverage.report]
exclude_lines = [
    "pragma: no cover",
    "def __repr__",
    "raise NotImplementedError",
    "if TYPE_CHECKING:",
]
"""
        atomic_write(pyproject_path, content)
        print("  Created: pyproject.toml")
        return True

    def create_requirements_files(self) -> bool:

        print("\nCreating requirements files...")
        req_path = self.project_path / "requirements.txt"
        if not req_path.exists():
            atomic_write(req_path, "# Add your production dependencies here\n")
            print("  Created: requirements.txt")
        req_dev_path = self.project_path / "requirements-dev.txt"
        if not req_dev_path.exists():
            dev_deps = "\n".join(self.DEV_PACKAGES)
            atomic_write(req_dev_path, f"# Development dependencies\n{dev_deps}\n")
            print("  Created: requirements-dev.txt")
        return True

    def generate_neovim_config_info(self) -> bool:

        print("\nCreating Neovim configuration info...")
        neovim_file = self.project_path / "NEOVIM.md"
        if not neovim_file.exists():
            content = f"""# Neovim Configuration for Python Development
This project uses **LazyVim** with a custom Python configuration.
1. **Install Neovim** (v0.9+ recommended):
   Linux/macOS:
   brew install neovim  (macOS)
   sudo apt install neovim  (Ubuntu/Debian)
   Windows:
   choco install neovim
2. **Install LazyVim**:
   mv ~/.config/nvim ~/.config/nvim.bak
   git clone https://github.com/LazyVim/starter ~/.config/nvim
   rm -rf ~/.config/nvim/.git
3. **Add Python Configuration**:
   Create ~/.config/nvim/lua/plugins/python.lua with the configuration.
4. **Install Python LSP Tools**:
   pip install pyright black isort debugpy pynvim
| Key | Action |
|-----|--------|
| <leader>rp | Run current Python file |
| <leader>rv | Run Python file (vertical split) |
| <leader>rh | Run Python file (horizontal split) |
| <leader>pi | Open Python REPL |
| <leader>dc | Debug: Continue |
| <leader>db | Debug: Toggle breakpoint |
| <leader>dr | Debug: Open REPL |
| <leader>di | Debug: Toggle UI |
| <leader>tr | Run tests |
| <leader>tf | Run tests for current file |
| <leader>tt | Run all tests |
| <leader>td | Debug tests |
| <leader>cv | Create virtualenv |
The configuration automatically detects and uses virtual environments.
To create a virtual environment:
python -m venv .venv
source .venv/bin/activate
The Python configuration includes:
- LSP: Pyright + Ruff LSP
- Formatting: Black + isort (via Conform.nvim)
- Linting: Ruff (via nvim-lint)
- Debugging: debugpy with DAP UI
- Testing: neotest with pytest
- Snippets: Python docstring and code snippets
- Virtualenv: Automatic venv detection and creation
LSP not working?
:LspInfo
:Mason
Formatting not working?
:ConformInfo
Debugging not working?
:DapInfo
"""
            atomic_write(neovim_file, content)
            print("  Created: NEOVIM.md")
        return True

    def run(self) -> bool:
        print("=" * 40)
        print("  Python Development Environment Setup")
        print("=" * 40)
        if not self.check_python_version():
            return False
        self.create_project_structure()
        if not self.create_pyproject_toml():
            return False
        if not self.create_requirements_files():
            return False
        if not self.setup_pre_commit():
            print("  Warning: Pre-commit setup failed, continuing...")
        if not self.generate_neovim_config_info():
            print("  Warning: Neovim info generation failed, continuing...")
        print("\n" + "=" * 40)
        print("  Setup Complete!")
        print("=" * 40)
        print(f"\nProject: {self.project_path}")
        print(f"Python: {self._get_python_path()}")
        print(f"Venv: {self.venv_path}")
        print("\nNext steps:")
        print("  1. Activate virtual environment:")
        if self.is_windows:
            print(f"     .\\{self.venv_path.name}\\Scripts\\activate")
        else:
            print(f"     source {self.venv_path.name}/bin/activate")
        print("  2. Start coding!")
        print("  3. Use pre-commit run --all-files to check everything")
        return True


def main() -> None:

    project_name = None
    if len(sys.argv) > 1:
        project_name = sys.argv[1]
    if project_name:
        project_path = Path(project_name)
        if not project_path.exists():
            project_path.mkdir(parents=True)
            print(f"Created project directory: {project_path}")
    else:
        print("Python Development Environment Setup")
        print("-" * 40)
        project_name = input("Enter project name (or press Enter for current directory): ").strip()
        if project_name:
            project_path = Path(project_name)
            if not project_path.exists():
                project_path.mkdir(parents=True)
                print(f"Created project directory: {project_path}")
        else:
            project_path = Path.cwd()
            print(f"Using current directory: {project_path}")
    setup = PythonDevSetup(project_path)
    success = setup.run()
    if not success:
        print("\nSetup failed. Check the error messages above.")
        sys.exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
