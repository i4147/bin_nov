#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a dotfiles bootstrap script that verifies git and age, generates an age keypair, installs a git clean/smudge encryption filter, writes .gitattributes and .gitignore in HOME, and initializes a bare repo with work-tree HOME.

## Goal
One-shot setup for an encrypted dotfiles workflow on Termux: tool check, keypair under ~/.config/age/ (public key extracted to its own file), filter script in ~/.local/bin, attribute and ignore files in $HOME, a bare repo at ~/dotfiles.git with the filter registered, and printed next steps.

## Interface
Constants: HOME (expanded user home); AGE_DIR = HOME/.config/age; AGE_KEY = AGE_DIR/keys.txt; AGE_PUB = AGE_DIR/public.key; FILTER_PATH = HOME/.local/bin/git-age-filter; REPO_DIR = HOME/dotfiles.git; GITATTRIBUTES = HOME/.gitattributes; GITIGNORE = HOME/.gitignore; SECRET_PATTERNS = ["secrets/**", "*.secret", ".env", "*.token"]; IGNORE_PATTERNS = [".config/age/", "dotfiles.git/", "storage/", "*.log", ".cache/"]; FILTER_SOURCE = the embedded filter script text (see Behavior).
Functions:
- run(cmd: list[str], **kw) -> subprocess.CompletedProcess — subprocess.run with check=True.
- which(binary: str) -> str | None — shutil.which, else the Termux prefix path /data/data/com.termux/files/usr/bin/{binary} when it exists; falsy otherwise.
- ensure_tools() -> None
- ensure_age_key() -> str
- write_filter() -> None
- write_gitattributes() -> None
- write_gitignore() -> None
- git(*args: str, cwd: str | None = None) -> None — runs git with --git-dir=REPO_DIR and --work-tree=HOME followed by args, check=True.
- init_repo() -> None
- main() -> None

## Behavior & Invariants
- ensure_tools: any of age, age-keygen, git missing prints "Missing tools: {names}" then "Install with:  pkg install age git" and exits 1.
- ensure_age_key: create AGE_DIR with mode 0o700 (exist_ok); when the private key is missing print "Generating age keypair...", run age-keygen -o AGE_KEY (print decoded stderr and exit 1 on failure) and chmod 600; parse the "# public key:" comment line from keys.txt (absent prints to stderr and exits 1); write the public key alone to AGE_PUB with mode 0o644; print "age public key: {pubkey}"; return it.
- The embedded filter is a standalone Termux-python script managed by this tool: clean encrypts stdin with age -r PUBKEY -a and dies when the public key file is missing; smudge decrypts stdin with age -d -i KEYFILE only when the input begins with the age armor header line and the private key exists, otherwise passes the bytes through unchanged; wrong usage prints a usage message and exits 1; all failures print "git-age-filter: {msg}" to stderr. write_filter creates the parent directory, writes FILTER_SOURCE, chmod 0o755, prints "wrote filter: {path}".
- write_gitattributes overwrites .gitattributes with a managed-by comment line plus one "{pattern} filter=age diff=age" line per secret pattern. write_gitignore appends only the IGNORE_PATTERNS not already present in an existing .gitignore (adding a separating newline when the existing content lacks one) or creates the file, printing "updated: {path}".
- init_repo: bare-init REPO_DIR when absent, printing "initialized bare repo: {path}"; then configure filter.age.clean and filter.age.smudge as FILTER_PATH with the respective argument, filter.age.required true, diff.age.textconv as the smudge command, status.showUntrackedFiles no, core.excludesfile GITIGNORE; print "registered age clean/smudge filters".
- main runs the steps in order and prints a dedented final block: a setup-complete banner, the repo path and work-tree, an alias suggestion for a dot command, example add, commit, remote and push commands, a verification hint that committed secrets should display the age armor header, and a warning to back up the age key file because losing it makes encrypted files unrecoverable.

## Constraints
Shebang; from __future__ import annotations; stdlib only: os, shutil, subprocess, sys, textwrap. No third-party imports.
"""

from __future__ import annotations
import os
import shutil
import subprocess
import sys
import textwrap


HOME = os.path.expanduser("~")
AGE_DIR = os.path.join(HOME, ".config", "age")
AGE_KEY = os.path.join(AGE_DIR, "keys.txt")
AGE_PUB = os.path.join(AGE_DIR, "public.key")
FILTER_PATH = os.path.join(HOME, ".local", "bin", "git-age-filter")
REPO_DIR = os.path.join(HOME, "dotfiles.git")
GITATTRIBUTES = os.path.join(HOME, ".gitattributes")
GITIGNORE = os.path.join(HOME, ".gitignore")

SECRET_PATTERNS = ["secrets/**", "*.secret", ".env", "*.token"]

IGNORE_PATTERNS = [".config/age/", "dotfiles.git/", "storage/", "*.log", ".cache/"]


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, **kw)


def which(binary: str) -> str | None:
    return shutil.which(binary) or (
        os.path.exists(f"/data/data/com.termux/files/usr/bin/{binary}")
        and f"/data/data/com.termux/files/usr/bin/{binary}"
    )


def ensure_tools() -> None:
    missing = [b for b in ("age", "age-keygen", "git") if not which(b)]
    if missing:
        print(f"Missing tools: {', '.join(missing)}")
        print("Install with:  pkg install age git")
        sys.exit(1)


def ensure_age_key() -> str:
    os.makedirs(AGE_DIR, mode=0o700, exist_ok=True)
    if not os.path.exists(AGE_KEY):
        print("Generating age keypair...")

        out = subprocess.run([which("age-keygen") or "age-keygen", "-o", AGE_KEY], capture_output=True)
        if out.returncode != 0:
            print(out.stderr.decode(), file=sys.stderr)
            sys.exit(1)
        os.chmod(AGE_KEY, 0o600)

    pubkey = None
    with open(AGE_KEY) as f:
        for line in f:
            if line.startswith("# public key:"):
                pubkey = line.split(":", 1)[1].strip()
                break
    if not pubkey:
        print("Could not find public key in keys.txt", file=sys.stderr)
        sys.exit(1)
    with open(AGE_PUB, "w") as f:
        f.write(pubkey + "\n")
    os.chmod(AGE_PUB, 0o644)
    print(f"age public key: {pubkey}")
    return pubkey


FILTER_SOURCE = r'''#!/data/data/com.termux/files/usr/bin/python
"""Git clean/smudge filter using age. Managed by setup_dotfiles.py."""
import os, subprocess, sys

AGE_BIN = "age"
AGE_KEY_FILE = os.path.expanduser("~/.config/age/keys.txt")
AGE_PUBKEY_FILE = os.path.expanduser("~/.config/age/public.key")


def die(msg, code=1):
    print(f"git-age-filter: {msg}", file=sys.stderr)
    sys.exit(code)


def clean():
    if not os.path.exists(AGE_PUBKEY_FILE):
        die(f"missing public key: {AGE_PUBKEY_FILE}")
    pubkey = open(AGE_PUBKEY_FILE).read().strip()
    p = subprocess.run([AGE_BIN, "-r", pubkey, "-a"],
                       input=sys.stdin.buffer.read(),
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        die(f"encrypt failed: {p.stderr.decode(errors='replace')}")
    sys.stdout.buffer.write(p.stdout)


def smudge():
    data = sys.stdin.buffer.read()
    if not data.lstrip().startswith(b"-----BEGIN AGE ENCRYPTED FILE-----"):
        sys.stdout.buffer.write(data); return
    if not os.path.exists(AGE_KEY_FILE):
        print("git-age-filter: no private key; leaving ciphertext", file=sys.stderr)
        sys.stdout.buffer.write(data); return
    p = subprocess.run([AGE_BIN, "-d", "-i", AGE_KEY_FILE],
                       input=data,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        die(f"decrypt failed: {p.stderr.decode(errors='replace')}")
    sys.stdout.buffer.write(p.stdout)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("clean", "smudge"):
        die("usage: git-age-filter {clean|smudge}")
    (clean if sys.argv[1] == "clean" else smudge)()
'''


def write_filter() -> None:
    os.makedirs(os.path.dirname(FILTER_PATH), exist_ok=True)
    with open(FILTER_PATH, "w") as f:
        f.write(FILTER_SOURCE)
    os.chmod(FILTER_PATH, 0o755)
    print(f"wrote filter: {FILTER_PATH}")


def write_gitattributes() -> None:
    lines = ["# Managed by setup_dotfiles.py — encrypted via age filter"]
    lines += [f"{p} filter=age diff=age" for p in SECRET_PATTERNS]
    with open(GITATTRIBUTES, "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"wrote: {GITATTRIBUTES}")


def write_gitignore() -> None:
    existing = ""
    if os.path.exists(GITIGNORE):
        existing = open(GITIGNORE).read()
    lines = ["# Managed by setup_dotfiles.py"]
    lines += [p for p in IGNORE_PATTERNS if p not in existing]
    mode = "a" if existing else "w"
    with open(GITIGNORE, mode) as f:
        if existing and not existing.endswith("\n"):
            f.write("\n")
        f.write("\n".join(lines) + "\n")
    print(f"updated: {GITIGNORE}")


def git(*args: str, cwd: str | None = None) -> None:
    cmd = ["git", f"--git-dir={REPO_DIR}", f"--work-tree={HOME}", *args]
    subprocess.run(cmd, check=True, cwd=cwd)


def init_repo() -> None:
    if not os.path.isdir(REPO_DIR):
        run(["git", "init", "--bare", REPO_DIR])
        print(f"initialized bare repo: {REPO_DIR}")

    git("config", "filter.age.clean", FILTER_PATH + " clean")
    git("config", "filter.age.smudge", FILTER_PATH + " smudge")
    git("config", "filter.age.required", "true")
    git("config", "diff.age.textconv", FILTER_PATH + " smudge")
    git("config", "status.showUntrackedFiles", "no")
    git("config", "core.excludesfile", GITIGNORE)
    print("registered age clean/smudge filters")


def main() -> None:
    ensure_tools()
    ensure_age_key()
    write_filter()
    write_gitattributes()
    write_gitignore()
    init_repo()

    print(
        textwrap.dedent(f"""
    ✅ Setup complete.

    Your repo is a bare repo at:
        {REPO_DIR}
    with work-tree = {HOME}

    Add this alias to ~/.bashrc (or ~/.zshrc):

        alias dot='git --git-dir=$HOME/dotfiles.git --work-tree=$HOME'

    Then:

        dot add .gitattributes .gitignore
        dot add .bashrc .zshrc .config/nvim secrets/api-keys.env
        dot commit -m "initial dotfiles (encrypted secrets)"
        dot remote add origin <your-repo-url>
        dot push -u origin main

    Verify a secret is encrypted before pushing:

        dot show HEAD:secrets/api-keys.env
        # should print -----BEGIN AGE ENCRYPTED FILE-----

    🔑 BACK UP {AGE_KEY} somewhere safe (password manager).
    Lose it and the encrypted files are unrecoverable.
    """)
    )


if __name__ == "__main__":
    raise SystemExit(main())
