#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement site_check.py, a Termux diagnostics script that byte-compiles every .py file under all site-packages directories, imports every top-level module found there, and writes a JSON report of failures.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, docstring describing usage `python site_check.py` and warning it can take a while; stdlib importlib/json/os/pathlib/pkgutil/py_compile/site/typing only.

Function:
- `run_sanity_check() -> dict[str, list[Any]]` — returns a dict with exactly two keys: `compilation_errors` and `import_errors`, each a list of dicts. Build the directory list from site.getsitepackages(), appending site.getusersitepackages() when that function exists and the path exists. Print `Scanning site-packages directories: <list>`. For each existing directory: os.walk it and for every file ending .py run py_compile.compile with doraise=True; on any exception append `{"file": full Path, "error": str(e)}` to compilation_errors. Then via pkgutil.iter_modules([site_dir]) import each top-level module name with importlib.import_module, de-duplicating names across directories with a seen set; on any exception append `{"module": name, "error": str(e)}` to import_errors. Continue past all failures; the scan never aborts.

## Behavior
Under the main guard: print `Starting package sanity check...`, run the check, json.dump the report with indent 4 to site_packages_sanity_report.json (UTF-8, created in the current directory), then print a blank line plus `Sanity check complete. Report saved to 'site_packages_sanity_report.json'.`, the count line `- Compilation Errors Found: N`, and `- Import/Dependency Errors Found: N`.
"""

from __future__ import annotations
import importlib
import json
import os
from pathlib import Path
import pkgutil
import py_compile
import site
from typing import TYPE_CHECKING, Any


def run_sanity_check() -> dict[str, list[Any]]:

    issues = {"compilation_errors": [], "import_errors": []}
    site_dirs = site.getsitepackages()
    if hasattr(site, "getusersitepackages"):
        user_site = site.getusersitepackages()
        if Path(user_site).exists():
            site_dirs.append(user_site)
    print(f"Scanning site-packages directories: {site_dirs}")
    seen_modules = set()
    for site_dir in site_dirs:
        if not Path(site_dir).exists():
            continue
        for root, dirs, files in os.walk(site_dir):
            for file in files:
                if file.endswith(".py"):
                    full_path = Path(root).joinpath(file)
                    try:
                        py_compile.compile(str(full_path), doraise=True)
                    except Exception as e:
                        issues["compilation_errors"].append({"file": full_path, "error": str(e)})
        for finder, name, ispkg in pkgutil.iter_modules([site_dir]):
            if name in seen_modules:
                continue
            seen_modules.add(name)
            try:
                importlib.import_module(name)
            except Exception as e:
                issues["import_errors"].append({"module": name, "error": str(e)})
    return issues


if __name__ == "__main__":
    print("Starting package sanity check...")
    report = run_sanity_check()
    report_filename = "site_packages_sanity_report.json"
    with open(report_filename, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=4)
    print(f"\nSanity check complete. Report saved to '{report_filename}'.")
    print(f"- Compilation Errors Found: {len(report['compilation_errors'])}")
    print(f"- Import/Dependency Errors Found: {len(report['import_errors'])}")
