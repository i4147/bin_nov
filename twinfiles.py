#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement twinfiles.py, an interactive CLI script that finds pairs of files differing only by extension (for example foo.py and foo.pyc) and deletes the one of the pair the user chooses, keeping its twin.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`; stdlib fnmatch (fnmatchcase), os, pathlib.

Provide the shared rglob helper:
- Constant `_RGLIB_SKIP_DIRS`: set of skipped directory names: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle.
- `rglob(root, pattern="*", skip_dirs=None)` — recursive matcher built on os.scandir replacing Path.rglob: fnmatch-case name matching; symlinks are never followed or yielded; recursion skips directories in skip_dirs (default the constant above); unreadable directories are silently ignored; patterns containing a slash delegate to Path.rglob; returns a list of Paths.
- `main() -> None`.

## Behavior
main prompts interactively on stdin: `ext 1 :`, `ext 2 :`, `remove which one: 1 or 2: `, stripping whitespace; each extension gains a leading dot when missing. The delete target is extension 1 when the choice is exactly 1, otherwise extension 2. Walk the cwd with pattern `<star><ext1>`; for each real file whose suffix equals ext1, form the twin path by replacing the suffix with ext2; when the twin exists, unlink the chosen one and print a cross-mark line `[x-mark] <deleted path>  (keeping <kept path>)` where the parenthetical always names the survivor. Non-existent twins are skipped silently. Entry: under main guard `raise SystemExit(main())`.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


def main() -> None:
    cwd = Path.cwd()
    ext1 = input("ext 1 :").strip()
    ext2 = input("ext 2 :").strip()
    choice = input("remove which one: 1 or 2: ").strip()
    if not ext1.startswith("."):
        ext1 = "." + ext1
    if not ext2.startswith("."):
        ext2 = "." + ext2
    todel = ext1 if choice == "1" else ext2
    for path in rglob(cwd, f"*{ext1}"):
        if path.is_file() and path.suffix == ext1:
            twin = path.with_suffix(ext2)
            if twin.exists():
                if todel == ext1:
                    print(f"[✖] {path}  (keeping {twin})")
                    path.unlink()
                else:
                    print(f"[✖] {twin}  (keeping {path})")
                    twin.unlink()


if __name__ == "__main__":
    raise SystemExit(main())
