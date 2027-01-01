#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Extract every .whl archive in a directory in place and delete the archive only after successful extraction.

## Goal
Python equivalent of unzipping each wheel and removing it. Iterate the .whl files of a target directory (default current), extract each ZIP into the directory containing it, then unlink the .whl. Any failure logs via loguru and preserves the original file.

## Interface
- process_wheels(directory: Path = Path(".")) -> None: the whole workflow. zip.ZipFile and loguru logger are imported inside it.
- CLI (no argparse): optional first positional argument is the target directory, default ".".

## Behavior & Invariants
- Non-recursive glob "*.whl" of the directory. None found: loguru warning "No .whl files found in {resolved directory}" and return.
- Before processing, log info with the file count and resolved directory.
- Per wheel: skip non-file entries with a debug log; log "Processing {name}"; extract with ZipFile(extractall to the wheel's parent); on success unlink the wheel and log success "Extracted and removed {name}".
- Failure handling preserves the original wheel and logs with full traceback (logger.exception) for: BadZipFile ("not a valid ZIP/wheel file"), PermissionError, any other OSError, and any unexpected Exception — each with its own message ending in "original kept".
- Always finish with info "Done." Exceptions never propagate.

## Constraints
Stdlib: pathlib, zipfile (BadZipFile, ZipFile), sys (CLI only). Third-party: loguru (logger.warning/info/debug/success/exception with brace formatting). This module has NO from __future__ import annotations. Termux shebang.
"""

from pathlib import Path


def process_wheels(directory: Path = Path(".")) -> None:

    from zipfile import BadZipFile, ZipFile
    from loguru import logger

    wheel_files = list(directory.glob("*.whl"))

    if not wheel_files:
        logger.warning("No .whl files found in {}", directory.resolve())
        return

    logger.info("Found {} .whl file(s) in {}", len(wheel_files), directory.resolve())

    for wheel_path in wheel_files:
        if not wheel_path.is_file():
            logger.debug("Skipping non-file entry: {}", wheel_path)
            continue

        logger.info("Processing {}", wheel_path.name)

        try:
            with ZipFile(wheel_path, "r") as archive:
                archive.extractall(path=wheel_path.parent)

            wheel_path.unlink()
            logger.success("Extracted and removed {}", wheel_path.name)

        except BadZipFile:
            logger.exception("{} is not a valid ZIP/wheel file; original kept", wheel_path)

        except PermissionError:
            logger.exception("Permission error on {}; original kept", wheel_path)

        except OSError:
            logger.exception("OS error while processing {}; original kept", wheel_path)

        except Exception:
            logger.exception("Unexpected error on {}; original kept", wheel_path)

    logger.info("Done.")


if __name__ == "__main__":
    import sys

    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    process_wheels(target)
