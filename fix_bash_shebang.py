#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement fix_bash_shebang.py, a Termux CLI script that rewrites the first line of every shell script under the current directory to a fixed Termux bash shebang.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, stdlib fnmatch/os/pathlib only.

Provide the shared rglob helper (used across sibling scripts):
- Constant `_RGLIB_SKIP_DIRS`: set of skipped directory names: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle.
- `rglob(root, pattern="*", skip_dirs=None)` — recursive file matcher built on os.scandir, replacing Path.rglob: matches fnmatch-case of entry names against pattern; skips symlinked entries entirely; recurses into real directories whose names are not in skip_dirs (default _RGLIB_SKIP_DIRS); unreadable dirs are silently ignored; patterns containing a slash fall back to Path.rglob; returns a list of Paths.

Constants: `TARGET_SHEBANG` = "#!/data/data/com.termux/files/usr/bin/bash"; module-level `cwd` = Path.cwd().

Function:
- `process_file(path: Path) -> None` — rewrite the file in place (open r+, UTF-8): if the first line starts with a hash-bang, replace it with TARGET_SHEBANG plus newline; otherwise insert that line at the top. In both cases, if the following line is non-blank, insert a blank line after the shebang. Seek to start, write, truncate; the file must remain non-empty-safe (an empty file is left untouched). Print `processing <name>` before and `<name> updated` after. If the literal string bin appears in the path parts, chmod the file to 0o755.

## Behavior
Under the main guard only (no function wrapper): for each path from rglob(cwd, "*.sh") call process_file. Missing/unreadable files surface as exceptions; that is acceptable.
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


TARGET_SHEBANG = "#!/data/data/com.termux/files/usr/bin/bash"
cwd = Path.cwd()


def process_file(path: Path) -> None:
    path = Path(path)
    print(f"processing {path.name}")
    with path.open("r+", encoding="utf-8") as f:
        lines = f.readlines()
        if not lines:
            return
        if lines[0].startswith("#!"):
            lines[0] = TARGET_SHEBANG + "\n"
            if len(lines) > 1 and lines[1].strip() != "":
                lines.insert(1, "\n")
        else:
            lines.insert(0, TARGET_SHEBANG + "\n")
            if len(lines) > 1 and lines[1].strip() != "":
                lines.insert(1, "\n")
        f.seek(0)
        f.writelines(lines)
        f.truncate()
        print(f"{path.name} updated")
    if "bin" in path.parts:
        path.chmod(0o755)


if __name__ == "__main__":
    for path in rglob(cwd, "*.sh"):
        process_file(path)
