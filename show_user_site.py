#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Print the interpreter's user site configuration and sys.path.

## Goal
Diagnostic tool reporting the running Python executable, the user base directory, the user site-packages path, whether user site is enabled, and the current sys.path, one item per line. Termux use case: checking where pip user installs land.

## Interface
- main() -> None: prints the entire report.
Entry: the main guard runs raise SystemExit(main()); main returns None so the exit status is 0. No arguments or flags.

## Behavior
The report consists of exactly these steps, in order:
- print "Python: {sys.executable}"
- print "user base: {site.getuserbase()}"
- print "user site-packages: {site.getusersitepackages()}"
- print "user site enabled: {site.ENABLE_USER_SITE}"
- print an empty line, then "sys.path:", then the sys.path entries joined by newline characters, one per line.
main() must be the only printer: the report must appear exactly once per script run, and importing the module must produce no output at all.

## Known Issues
The original executed the same five print statements at module level as well as in main(), so running the script emitted the whole report twice, and merely importing the module had output side effects. Fixed behavior: all reporting lives inside main(); module import is silent.

## Constraints
- stdlib only: site, sys.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
import site
import sys


print("Python:", sys.executable)
print("user base:", site.getuserbase())
print("user site-packages:", site.getusersitepackages())
print("user site enabled:", site.ENABLE_USER_SITE)
print("\nsys.path:")
print("\n".join(sys.path))


def main() -> None:
    print("Python:", sys.executable)
    print("user base:", site.getuserbase())
    print("user site-packages:", site.getusersitepackages())
    print("user site enabled:", site.ENABLE_USER_SITE)
    print("\nsys.path:")
    print("\n".join(sys.path))


if __name__ == "__main__":
    raise SystemExit(main())
