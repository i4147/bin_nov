#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Run the external srp command once for every ASCII letter, lowercase then uppercase.

## Goal
Calls the srp executable 52 times — first with each lowercase letter a through z, then with each uppercase A through Z as its single argument — streaming each run's output, and prints "done" at the end. It is a wrapper around a device-side tool and does nothing useful without it. Importing the module does nothing.

## Interface
No functions; script contract only. No arguments and no flags (argv is ignored). Output: whatever the 52 srp runs emit, followed by the line "done".

## Behavior
- string.ascii_lowercase and string.ascii_uppercase are imported inside the main guard and iterated in order.
- For each character: cmd = ["srp", char]; call dh.runcmd(cmd, show_output=True).
- dh.runcmd contract: runs the command list and returns (rc, stdout, stderr); with show_output=True the output is displayed as it runs.
- Return codes are ignored — a failing srp run never stops the loop.
- After all 52 runs print "done" and terminate with exit status 0.

## Constraints
- stdlib: string (ascii_lowercase, ascii_uppercase), imported inside the main guard only.
- External: dh.runcmd(cmd: list[str], show_output: bool = False) -> tuple[int, str, str] returning (rc, stdout, stderr).
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations

from dh import runcmd


if __name__ == "__main__":
    from string import ascii_lowercase, ascii_uppercase

    for char in ascii_lowercase:
        cmd = ["srp", char]
        runcmd(cmd, show_output=True)
    for char in ascii_uppercase:
        cmd = ["srp", char]
        runcmd(cmd, show_output=True)
    print("done")
