#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI script that prints the machine's public IP address, country, and city via the ipinfo service.

## Goal
Load an IPINFO_TOKEN from ~/.env, query ipinfo, and print three colored lines: ip, country, city.

## Interface
- No functions or classes; the whole flow runs under the if __name__ == "__main__" guard at invocation time.
- env_path = Path.home() / ".env"; token = os.environ.get("IPINFO_TOKEN") after loading that file.

## Behavior & Invariants
- Load environment variables from ~/.env with python-dotenv's load_dotenv(env_path) before reading IPINFO_TOKEN; the token may be absent, in which case None is handed to ipinfo.
- handler = ipinfo.getHandler(token); details = handler.getDetails() (network access required; failures propagate uncaught).
- Print exactly three lines via dh.cprint: "ip: <details.ip>" in cyan; "country: <details.country>" in RGB color (189, 239, 67); "city: <details.city>" in the hex color "#c7a8fa".
- No CLI arguments and no usage guard; the only output is these three lines.

## Constraints
Stdlib: os, pathlib. Third-party: dh.cprint(text, color=...) supporting named, RGB-tuple, and hex colors; python-dotenv load_dotenv(path); ipinfo getHandler(token).getDetails().  and from __future__ import annotations required.
"""

from __future__ import annotations
import os
from pathlib import Path

from dh import cprint
from dotenv import load_dotenv
import ipinfo


if __name__ == "__main__":
    env_path = Path.home() / ".env"
    load_dotenv(env_path)
    token = os.environ.get("IPINFO_TOKEN")
    handler = ipinfo.getHandler(token)
    details = handler.getDetails()
    cprint(f"ip: {details.ip}", color="cyan")
    cprint(f"country: {details.country}", color=(189, 239, 67))
    cprint(f"city: {details.city}", color="#c7a8fa")
