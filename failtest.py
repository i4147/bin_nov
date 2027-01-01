#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Re-run a shell command until it exits with a disallowed status.

## Goal
Loop the given command line through the shell until one run finishes with an exit code outside the allowed set, then terminate with that code; successful runs pause between iterations; Ctrl-C exits 0; parallel mode keeps several copies running and stops everything on the first failure.

## Interface
- run_command(command: str, allowed_codes: tuple[int, ...], sleep: float, iteration: int) -> tuple[int, int]: Popen(command, shell=True) with piped stdout and stderr, then communicate(); prints "Iteration {n}"; returns (returncode, iteration) when the code is disallowed, otherwise sleeps and returns (0, iteration).
- main(args: Optional[Sequence[str]] = None) -> int: the process exit status.

## argparse contract
description "run a program until it fails"; positional command (str, one shell command line); -c/--code dest=codes nargs="+" type=int default (0,) — allowed exit codes; -s/--sleep dest=sleep type=float default 1.0; -p/--parallel dest=parallel type=int default 1. ProcessPoolExecutor and as_completed are imported lazily inside main.

## Behavior
parallel <= 1: an unbounded while loop; the first disallowed code becomes the process exit status. parallel > 1: submit exactly `parallel` initial jobs to ProcessPoolExecutor(max_workers=parallel); as each completes, a failing run cancels all pending futures and returns its code, while a passing run triggers a resubmission that keeps the pool saturated. KeyboardInterrupt → return 0.

## Constraints
 with the annotations future import; stdlib only: argparse, subprocess, time, typing, concurrent.futures.
"""

from __future__ import annotations
import argparse
import subprocess
import time
from typing import TYPE_CHECKING, Optional, Sequence


def run_command(command: str, allowed_codes: tuple[int, ...], sleep: float, iteration: int) -> tuple[int, int]:

    process = subprocess.Popen(command, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    _stdout, _stderr = process.communicate()
    print(f"Iteration {iteration}")
    if process.returncode not in allowed_codes:
        return process.returncode, iteration
    time.sleep(sleep)
    return 0, iteration


def main(args: Optional[Sequence[str]] = None) -> int:

    from concurrent.futures import ProcessPoolExecutor, as_completed

    parser = argparse.ArgumentParser(description="run a program until it fails")
    parser.add_argument("command", type=str, help="command to run")
    parser.add_argument(
        "-c", "--code", dest="codes", default=(0,), nargs="+", type=int, help="allowed exit codes [DEFAULT: 0]"
    )
    parser.add_argument(
        "-s", "--sleep", dest="sleep", type=float, default=1.0, help="sleep between iterations [DEFAULT: %(default)s]"
    )
    parser.add_argument(
        "-p",
        "--parallel",
        dest="parallel",
        type=int,
        default=1,
        help="number of parallel processes [DEFAULT: %(default)s]",
    )
    options = parser.parse_args(args)
    allowed_codes: tuple[int, ...] = tuple(options.codes)
    ctr: int = 0
    start_loop: float = time.time()
    try:
        if options.parallel <= 1:
            while True:
                ctr += 1
                returncode, _ = run_command(options.command, allowed_codes, options.sleep, ctr)
                if returncode != 0:
                    return returncode
        else:
            with ProcessPoolExecutor(max_workers=options.parallel) as executor:
                futures = {}
                for i in range(options.parallel):
                    ctr += 1
                    future = executor.submit(run_command, options.command, allowed_codes, options.sleep, ctr)
                    futures[future] = ctr
                while futures:
                    for future in as_completed(futures):
                        iteration = futures.pop(future)
                        returncode, _ = future.result()
                        if returncode != 0:
                            for pending in futures:
                                pending.cancel()
                            return returncode
                        ctr += 1
                        new_future = executor.submit(run_command, options.command, allowed_codes, options.sleep, ctr)
                        futures[new_future] = ctr
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
