#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations
from pathlib import Path
import re


if __name__ == "__main__":
    cwd = Path.cwd()

    env_vars = set()
    env_var_pattern = re.compile("^([A-Z_0-9]+)=")
    for path in Path().rglob("*"):
        if path.is_file():
            try:
                with open(path, encoding="utf-8") as f:
                    for line in f:
                        match = env_var_pattern.match(line)
                        if match:
                            env_vars.add(match.group(1))
            except Exception as e:
                print(f"Could not process file {path}: {e}")
    output_filename = "env_vars.txt"
    with open(output_filename, "w", encoding="utf-8") as f:
        f.writelines(var + "\n" for var in sorted(env_vars))
    print(f"Found {len(env_vars)} unique environment variable names. Saved to {output_filename}")
