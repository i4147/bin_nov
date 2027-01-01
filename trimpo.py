#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that checks which packages can actually be imported and logs the failures.

## Goal
Import-test one or more packages (or every installed distribution when called without arguments), printing one success line per package to stdout and recording failures in a log file.

## Interface
- A loguru logger is configured at import time with logger.add("/sdcard/allimport.log", diagnose=True).
- def tryimport(package: str) -> bool | str: import the package; on success print "✓ <package>" and return True; on any exception log "X <package>" via logger.debug and return the formatted traceback string.
- def tryallimport() -> None: iterate importlib.metadata.distributions(), take each distribution's metadata "name", and import-test it the same way.
- CLI: with arguments, run tryimport on each argument in order; without arguments, run tryallimport(); always exits 0 via sys.exit(0).

## Behavior & Invariants
- Import failures are never raised; every exception is caught, so the script always completes with exit status 0.
- stdout shows only success lines; failures appear only in the log file.
- Distribution names are used verbatim, even when the importable module name differs from the package name.

## Constraints
Stdlib: importlib.import_module, importlib.metadata.distributions, sys, traceback. Third-party loguru: logger.add(path, diagnose=True) and logger.debug.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from importlib import import_module
import sys
import traceback

from loguru import logger


logger.add("/sdcard/allimport.log", diagnose=True)


def tryimport(package: str) -> bool | str:
    try:
        import_module(package)
        print(f"✓ {package}")
        return True
    except Exception:
        logger.debug(f"X {package}")
        return traceback.format_exc()


def tryallimport() -> None:
    from importlib.metadata import distributions

    for pkg in distributions():
        pkn = pkg.metadata["name"]
        try:
            import_module(pkn)
            print(f"✓ {pkn}")
        except Exception:
            logger.debug(f"X {pkn}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args:
        pkgs = list(args)
        for pkg in pkgs:
            tryimport(pkg)
    else:
        tryallimport()
    sys.exit(0)
