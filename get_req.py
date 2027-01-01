#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement get_req.py, a stdlib-only CLI over importlib.metadata that prints the declared dependencies (Requires-Dist) of an installed package, or dumps the dependency map of every installed distribution to requirements.json.

## Interface
- def get_requires_dist(pkgname: Any): return the list of Requires-Dist strings for the named distribution via importlib.metadata.metadata(pkgname).get_all("Requires-Dist"), or an empty list when PackageNotFoundError is raised.
- def main() -> None; wrapped in raise SystemExit(main()).

## Behavior and invariants
With a package name argument (sys.argv[1]): print the dependency strings joined by newlines; when the list is empty (unknown package or no Requires-Dist) print "No Requires-Dist entries found for NAME". Without arguments: iterate importlib.metadata.distributions(), key each distribution by its metadata Name (skip any without a name), map the name to its Requires-Dist list or an empty list, and write a single JSON object to requirements.json in the current directory using json.dump with indent=2 and sort_keys=True; then print "Saved dependencies for N packages to requirements.json".

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib json, sys, typing.Any, with importlib.metadata imported inside the functions. No third-party dependencies.

## Spec Gaps
Only sys.argv[1] is consulted when arguments are given; extra arguments are ignored. Behavior for a package that exists but declares no dependencies is the same "No Requires-Dist entries" message as an unknown package.
"""

from __future__ import annotations
import json
import sys
from typing import TYPE_CHECKING, Any


def get_requires_dist(pkgname: Any):

    from importlib.metadata import PackageNotFoundError, metadata

    try:
        return metadata(pkgname).get_all("Requires-Dist") or []
    except PackageNotFoundError:
        return []


def main() -> None:

    from importlib.metadata import distributions

    if len(sys.argv) > 1:
        pkgname = sys.argv[1]
        deps = get_requires_dist(pkgname)

        if not deps:
            print(f"No Requires-Dist entries found for {pkgname}")
        else:
            print("\n".join(deps))
    else:
        requirements = {}

        for dist in distributions():
            name = dist.metadata.get("Name")
            if name:
                requirements[name] = dist.metadata.get_all("Requires-Dist") or []

        with open("requirements.json", "w", encoding="utf-8") as f:
            json.dump(requirements, f, indent=2, sort_keys=True)

        print(f"Saved dependencies for {len(requirements)} packages to requirements.json")


if __name__ == "__main__":
    raise SystemExit(main())
