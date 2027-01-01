#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Report Vim plugin directories in the current folder that contain no Lua files.

## Goal
Run inside a directory of Vim/Neovim plugin folders. For each immediate subdirectory of the cwd the script checks whether its subtree holds any .lua file and prints the names of the ones that do not (candidates for pruning from a Lua-less setup). The script is read-only.

## Interface
- has_lua(root_dir) -> bool: True when at least one .lua file exists anywhere under root_dir; implemented via dh.get_files(root_dir, ext=[".lua"]).
- move_to_start(src): copies the directory src to /data/data/com.termux/files/home/.vim/pack/plugins/start (creating that directory with mkdir(exist_ok=True) when missing, keeping src's name) and then deletes src. It is not invoked by the script run itself; it exists for manual use.
Entry: the main guard; no orchestration function.

## Behavior
- Iterate Path.cwd().iterdir(); skip anything that is not a directory.
- For each directory where has_lua is false, print " - {dir.name}". Directories containing Lua files print nothing. Top-level plain files are ignored entirely.
- Directory iteration order is whatever iterdir yields; no sorting is required.
- Errors from unreadable subtrees propagate from get_files unhandled. Exit status 0 on normal completion.

## Constraints
- stdlib: pathlib, shutil. External: dh.get_files(root, ext=list of suffixes) -> recursive list of Path objects for matching files.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import shutil

from dh import get_files


def has_lua(root_dir):
    lua_files = []
    lua_files = get_files(root_dir, ext=[".lua"])
    return bool(lua_files)


def move_to_start(src):
    dest = "/data/data/com.termux/files/home/.vim/pack/plugins/start"
    if not Path(dest).exists():
        Path(dest).mkdir(exist_ok=True)

    target_path = f"{dest}/{src.name}"
    shutil.copytree(str(src), target_path)
    shutil.rmtree(src)


if __name__ == "__main__":
    cwd = Path.cwd()
    for dirpath in cwd.iterdir():
        if not dirpath.is_dir():
            continue
        if not has_lua(dirpath):
            print(f" - {dirpath.name}")
