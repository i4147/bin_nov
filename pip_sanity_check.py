#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Verify that every installed Python distribution can still be imported.

## Goal
Iterate importlib.metadata.distributions() sorted by lowercase name, import each package's top-level module(s), print a green "[OK]" or yellow "[FAIL]" marker per package (with name and version), save healthy pins to requirements.txt and failures to problematic_packages.log, and print a summary block framed by 50 equals signs.

## Interface
sanity_check_packages() -> None, the sole public function, run directly under the __main__ guard (no SystemExit). Constants GREEN, YELLOW, RESET: ANSI green/yellow/reset escape strings. External dh: PKG_MAPPING imported as pkg_mapping — a dict mapping distribution name to its canonical importable module name, with a None value meaning "no alias to try".

## Behavior
Banner: "Python Version: {first whitespace token of sys.version}" and a start message. Per distribution: top_level.txt via dist.read_text; non-empty stripped lines print as "{name}: {module list}"; missing or unreadable → fallback module name = distribution name with dashes replaced by underscores, lowercased. When the distribution name is a pkg_mapping key with a non-None module, a successful import marks the package healthy and skips the rest. Otherwise each top-level module is imported (the import is attempted twice in sequence); the first failure records "{ExceptionType}: {e}" and flags the package. Healthy entries append "{name}=={version}". requirements.txt starts with the comment "# Verified healthy packages" then one pin per line. problematic_packages.log has the header "Package,Version,Error" then "name,version,error" rows, written only when failures exist; each save prints its own confirmation line.

## Constraints
 with the annotations future import; stdlib: importlib, importlib.metadata, sys; external dh (PKG_MAPPING).
"""

from __future__ import annotations
import importlib
import importlib.metadata
import sys

from dh import PKG_MAPPING as pkg_mapping


GREEN: str = "\033[32m"
YELLOW: str = "\033[33m"
RESET: str = "\033[0m"


def sanity_check_packages() -> None:

    print(f"Python Version: {sys.version.split()[0]}")
    print("Starting system site-packages sanity check in Termux...\n")
    installed_dists = sorted(importlib.metadata.distributions(), key=lambda d: d.name.lower())
    healthy_packages = []
    problematic_packages = []
    for dist in installed_dists:
        pkg_name = dist.name
        version = dist.version
        top_levels = []
        try:
            top_level_text = dist.read_text("top_level.txt")
            if top_level_text:
                top_levels = [line.strip() for line in top_level_text.splitlines() if line.strip()]
                print(f"{pkg_name}: {top_levels}")
        except Exception:
            pass
        if not top_levels:
            top_levels = [pkg_name.replace("-", "_").lower()]
        pkg_ok = True
        error_details = ""
        if pkg_name in pkg_mapping:
            mod_name = pkg_mapping.get(pkg_name)
            if mod_name is not None:
                try:
                    importlib.import_module(mod_name)
                    continue
                except Exception:
                    pass
        for mod_name in top_levels:
            try:
                importlib.import_module(mod_name)
                importlib.import_module(mod_name)
            except Exception as e:
                pkg_ok = False
                error_details = f"{type(e).__name__}: {e}"
                break
        if pkg_ok:
            healthy_packages.append(f"{pkg_name}=={version}")
            print(f"{GREEN}[\u2713] {pkg_name}   {version}{RESET}")
        else:
            problematic_packages.append({"name": pkg_name, "version": version, "error": error_details})
            print(f"{YELLOW}[\u2717]  {pkg_name}{RESET}")
    print("\n" + "=" * 50)
    print("Sanity Check Complete:")
    print(f"  - Healthy packages: {len(healthy_packages)}")
    print(f"  - Problematic packages: {len(problematic_packages)}")
    print("=" * 50)
    with open("requirements.txt", "w", encoding="utf-8") as f:
        f.write("# Verified healthy packages\n")
        f.writelines(f"{pkg}\n" for pkg in healthy_packages)
    print("Saved healthy package list to 'requirements.txt'")
    if problematic_packages:
        with open("problematic_packages.log", "w", encoding="utf-8") as f:
            f.write("Package,Version,Error\n")
            f.writelines(f"{item['name']},{item['version']},{item['error']}\n" for item in problematic_packages)
        print("Saved problematic packages to 'problematic_packages.log'")


if __name__ == "__main__":
    sanity_check_packages()
