#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Build a wheel for every setup.py under the current tree in parallel, then list the produced wheels.

## Goal
Recursively finds setup.py files below the cwd, builds a wheel for each project with python setup.py bdist_wheel, running the builds through dh's parallel mapper, then prints the paths of all .whl files found afterwards. No arguments or flags.

## Interface
- process_file(path_str: str) -> None: builds the wheel for the project directory containing path_str; the only public function.
Entry: all orchestration under the main guard: enumerate targets, map process_file over them with dh.mpf, then collect and print wheels.

## Behavior
- files = dh.get_files(cwd) (recursive); targets = the str() of every found path whose .name is exactly "setup.py".
- dh.mpf(process_file, targets) runs process_file once per target using dh's parallel map over worker units; the work must tolerate workers that change directory.
- process_file: chdir (os import aliased os_chdir) to the target's parent directory, then ret, _, _ = dh.runcmd(["python", "setup.py", "bdist_wheel"]). If ret is nonzero print "Error building wheel for {path}" using the original Path object; a zero return code prints nothing.
- After building: whl_files = dh.get_files(cwd, ext=[".whl"]); if any exist print each path, one per line; if none, print nothing.
- Individual build failures are reported and must not abort the remaining builds.

## Constraints
- stdlib: os (chdir aliased os_chdir), pathlib.
- External: dh.get_files(root, ext=None) -> recursive list[Path]; dh.runcmd(cmd: list[str]) -> (rc, stdout, stderr) with output not shown; dh.mpf(func, targets) parallel map.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from os import chdir as os_chdir
from pathlib import Path

from dh import get_files, mpf, runcmd


def process_file(path_str: str) -> None:
    path = Path(path_str)
    os_chdir(path.parent)
    cmd = ["python", "setup.py", "bdist_wheel"]
    ret, _, _ = runcmd(cmd)
    if ret != 0:
        print(f"Error building wheel for {path}")


if __name__ == "__main__":
    cwd = Path.cwd()
    files = get_files(cwd)
    targets = [str(path) for path in files if path.name == "setup.py"]
    mpf(process_file, targets)
    whl_files = get_files(cwd, ext=[".whl"])
    if whl_files:
        for k in whl_files:
            print(k)
