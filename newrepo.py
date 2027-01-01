#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI tool that turns the current directory into a git repository, creates a matching public GitHub repository for it, commits everything as "initial", and pushes the current branch to origin, using one of several pluggable git backends with automatic fallback on failure.

## Goal

newrepo.py bootstraps a project onto GitHub from an Android/Termux shell. Run with no arguments inside any project directory (repository name = basename of the current working directory). It ensures a local git repo exists, creates a public GitHub repo named after the directory when origin is missing, stages and commits all files, and pushes the current branch with upstream tracking. Transient network push failures trigger retries with alternative backends; a rejected non-fast-forward triggers pull --rebase then re-push. Exit 0 on success, 1 on any fatal failure.

## Interface

CLI (argparse; description "Git repository initialization and GitHub push"):
- -b / --backend, choices ["subprocess", "gitpython", "pygithub", "typer", "libgit2", "dulwich", "gh"], default "subprocess" — backend used for git operations.

Module-level API:
- class GitBackend(ABC) — abstract base declaring exactly these abstractmethods: run_command(cmd, check=True); is_git_repo() -> bool; get_dir_name() -> str; init_repo(); get_remote_url() -> Optional[str]; create_remote_repo(repo_name: str); fetch_origin() -> bool; add_all_files(); has_changes() -> bool; commit(message: str); get_current_branch() -> str; push_upstream(branch: str) -> tuple[bool, Optional[str]]; pull_rebase(branch: str).
- class SubprocessBackend(GitBackend) — reference implementation, everything via the git and gh CLIs.
- class GitpythonBackend(GitBackend) — GitPython-based.
- class LibGit2Backend(GitBackend) — pygit2-based.
- class DulwichBackend(GitBackend) — dulwich for repo detect/init/remote/fetch, git CLI for staging/commit/push.
- class PyGithubBackend(GitBackend) — CLI-identical to SubprocessBackend.
- class TyperBackend(SubprocessBackend) — empty alias subclass (typer is a CLI framework, not a git backend; it maps to subprocess behavior).
- class GhBackend(GitBackend) — CLI-identical to SubprocessBackend.
- is_transient_error(error_message: str) -> bool
- get_backend(backend_name: str) -> GitBackend
- get_available_backends(preferred_backend: str) -> list[str]
- main() -> no explicit return (None).

## Behavior and Invariants

Common contract for every backend:
- run_command(cmd, check=True): print "Running: " plus the command tokens joined by spaces, run the command capturing stdout and stderr as text; when check is true and the exit code is nonzero, print "Error: " plus stderr and terminate the process with exit code 1; return the completed-process object. All run_command implementations (including the library backends) use this exact CLI wrapper.
- is_git_repo: true iff the current directory is inside a git work tree (probe via git rev-parse --git-dir, or the library's repository-open call catching its not-a-repo error).
- get_dir_name: basename of the current working directory.
- init_repo: git init (or library equivalent); the backend keeps the opened repo object for later calls.
- get_remote_url: stripped URL of remote "origin", or None when absent/unreadable.
- create_remote_repo(repo_name): run gh repo create <repo_name> --public --source=. The GitPython variant additionally queries gh repo view --json url -q .url (check=False) and registers that URL as remote "origin" when get_remote_url() is still None.
- fetch_origin: git fetch origin (or library fetch of origin); return success as bool, swallowing errors.
- add_all_files: stage everything (git add -A; GitPython: index.add(["."]); pygit2: index.add_all() then index.write()).
- has_changes: true when there is anything to commit (non-empty git status --porcelain; GitPython: diff against HEAD or untracked files; pygit2: re-read index then truthy status flags).
- commit(message): commit staged changes (git commit -m; GitPython: index.commit; pygit2: write index, write_tree, then create_commit on HEAD with author and committer Signature("User", "user@example.com") and the current head as parent).
- get_current_branch: name of the checked-out branch, falling back to "main" when it cannot be determined (detached head, error, empty output).
- push_upstream(branch): push the branch setting upstream to origin; return (True, None) on success, (False, stderr-or-exception-text) on failure. pygit2 pushes the refspec refs/heads/<branch>:refs/heads/<branch>.
- pull_rebase(branch): git pull origin <branch> --rebase (library backends delegate this to the CLI too).
- Constructor dependency rule: each library backend imports its library in its constructor (GitPython, pygit2, dulwich.repo, PyGithub's Github class respectively) and must raise ImportError naming the missing library when that import fails; GhBackend never requires anything beyond the standard library and always constructs. PyGithubBackend and GhBackend never call the GitHub API — all operations go through the git CLI.

Backend resolution:
- get_backend maps the seven names to the classes above. Unknown name: print "Unknown backend: <name>. Available: <comma-separated names>" and exit 1. If the chosen class raises ImportError on construction: print "Backend <name> not available: <error>" and "Falling back to subprocess backend", then return SubprocessBackend().
- get_available_backends(preferred): the ordered master list ["subprocess", "gitpython", "pygithub", "typer", "libgit2", "dulwich", "gh"] with the preferred name moved to the front when it is a member; an unknown preferred name leaves the list unchanged.

is_transient_error: case-insensitive substring test of the message against "RPC failed", "curl", "HTTP2 framing", "send-pack", "disconnect", "hung up", "Connection reset", "Connection refused", "timeout", "temporarily unavailable", "try again".

main flow, in order:
1. Parse args; build the candidate backend list with the preferred backend first.
2. Iterate candidates, construct each via get_backend; the first that constructs is adopted and announced with "Using backend: <name>". If nothing constructs, print "No available backends found" and exit 1.
3. Print "Repository name: <name>". If not a git repo, print "Initializing git repository..." and init; otherwise print "Git repository already initialized.".
4. Get the origin URL. If None: print "Creating GitHub repository '<name>'..." and create_remote_repo(name). Otherwise print that origin exists; if fetch_origin() succeeds print "GitHub repository exists. Will push changes.", else warn that the remote seems inaccessible (authentication may be needed) and print the remote URL.
5. Print "Adding all files..." and add_all_files. If has_changes(), print "Committing changes..." and commit("initial"); otherwise print "No changes to commit.".
6. Print "Pushing to GitHub..."; push_upstream(current_branch).
7. On push failure: if the error is transient, print "Transient error detected: <error>" and "Attempting with alternative backends...", then retry push_upstream with each remaining candidate backend (remaining = candidates minus the current backend, identified by its class name lowercased with the suffix Backend stripped), printing a blank line plus "Retrying with backend: <name>" before each attempt; a success prints "✅ Push succeeded with <name> backend" and stops the loop; further transient errors continue; other errors print "Failed with <name>: <error>" and continue. If every retry fails, print "All backends failed. Manual push required." and exit 1. Else if the error contains "remote contains work that you do not have", print "Remote has changes. Pulling first...", pull_rebase(branch), print "Pushing again...", re-push with the original backend, and exit 1 printing "Push still failed: <error>" if that also fails. Any other error prints "Push failed: <error>" and exits 1.
8. On success print a blank line, "✅ Success! Repository '<name>' is now on GitHub." and "View it at: https://github.com/<name>".

## Constraints

- First line exactly: #!/data/data/com.termux/files/usr/bin/env python
- No __future__ import. Stdlib: abc, argparse, os, subprocess (also aliased as sp), sys, typing (Optional, List, Tuple used in annotations).
- Third-party libraries are lazy imports inside backend constructors only: GitPython (git), pygit2, dulwich, PyGithub (github). The default subprocess backend must work with none of them installed. gh CLI and git CLI must exist on PATH for remote creation and all operations.
- Keep the design: one abstract base with the 13-method interface; CLI-wrapper run_command shared by all backends; backend selection by name with subprocess as universal fallback; availability-ordered retry loop for transient push errors; simple printed progress lines (no logging framework). Guard the entry point with if __name__ == "__main__" and raise SystemExit(main()).

## Known Issues

- The original wraps the constructor assignment in try/except ImportError AFTER the import statement, so the guard never fires and a missing library surfaces as an uncaught ImportError from the import line itself. The specified contract makes the intent explicit: the constructor must raise ImportError with a "<library> not installed" message when its import fails, which get_backend then converts into the subprocess fallback.
- get_backend already converts ImportError into a subprocess fallback, so main's per-candidate try/except ImportError rarely triggers; keep both layers as specified (fallback inside get_backend, belt-and-braces loop in main).
"""

from abc import ABC, abstractmethod
import argparse
import os
import subprocess
import subprocess as sp
import sys
from typing import List, Optional, Tuple


class GitBackend(ABC):
    @abstractmethod
    def run_command(self, cmd, check=True):
        pass

    @abstractmethod
    def is_git_repo(self) -> bool:
        pass

    @abstractmethod
    def get_dir_name(self) -> str:
        pass

    @abstractmethod
    def init_repo(self):
        pass

    @abstractmethod
    def get_remote_url(self) -> Optional[str]:
        pass

    @abstractmethod
    def create_remote_repo(self, repo_name: str):
        pass

    @abstractmethod
    def fetch_origin(self) -> bool:
        pass

    @abstractmethod
    def add_all_files(self):
        pass

    @abstractmethod
    def has_changes(self) -> bool:
        pass

    @abstractmethod
    def commit(self, message: str):
        pass

    @abstractmethod
    def get_current_branch(self) -> str:
        pass

    @abstractmethod
    def push_upstream(self, branch: str) -> tuple[bool, Optional[str]]:
        pass

    @abstractmethod
    def pull_rebase(self, branch: str):
        pass


class SubprocessBackend(GitBackend):
    def run_command(self, cmd, check=True):
        print(f"Running: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True)
        if check and result.returncode != 0:
            print(f"Error: {result.stderr}")
            sys.exit(1)
        return result

    def is_git_repo(self) -> bool:
        result = subprocess.run(["git", "rev-parse", "--git-dir"], capture_output=True, text=True)
        return result.returncode == 0

    def get_dir_name(self) -> str:
        return os.path.basename(os.getcwd())

    def init_repo(self):
        self.run_command(["git", "init"])

    def get_remote_url(self) -> Optional[str]:
        result = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True)
        return result.stdout.strip() if result.returncode == 0 else None

    def create_remote_repo(self, repo_name: str):
        self.run_command(["gh", "repo", "create", repo_name, "--public", "--source=."])

    def fetch_origin(self) -> bool:
        result = subprocess.run(["git", "fetch", "origin"], capture_output=True, text=True)
        return result.returncode == 0

    def add_all_files(self):
        self.run_command(["git", "add", "-A"])

    def has_changes(self) -> bool:
        status = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True)
        return bool(status.stdout.strip())

    def commit(self, message: str):
        self.run_command(["git", "commit", "-m", message])

    def get_current_branch(self) -> str:
        branch_result = subprocess.run(["git", "branch", "--show-current"], capture_output=True, text=True)
        return branch_result.stdout.strip() if branch_result.returncode == 0 else "main"

    def push_upstream(self, branch: str) -> tuple[bool, Optional[str]]:
        push_result = subprocess.run(
            ["git", "push", "--set-upstream", "origin", branch], capture_output=True, text=True
        )
        if push_result.returncode == 0:
            return True, None
        return False, push_result.stderr

    def pull_rebase(self, branch: str):
        self.run_command(["git", "pull", "origin", branch, "--rebase"])


class GitpythonBackend(GitBackend):
    def __init__(self):
        import git

        try:
            self.git = git
        except ImportError:
            raise ImportError("GitPython not installed")
        self.repo = None

    def run_command(self, cmd, check=True):
        print(f"Running: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True)
        if check and result.returncode != 0:
            print(f"Error: {result.stderr}")
            sys.exit(1)
        return result

    def is_git_repo(self) -> bool:
        try:
            self.repo = self.git.Repo(".")
            return True
        except self.git.InvalidGitRepositoryError:
            return False

    def get_dir_name(self) -> str:
        return os.path.basename(os.getcwd())

    def init_repo(self):
        self.repo = self.git.Repo.init(".")

    def get_remote_url(self) -> Optional[str]:
        try:
            return self.repo.remote("origin").url
        except (ValueError, AttributeError):
            return None

    def create_remote_repo(self, repo_name: str):
        self.run_command(["gh", "repo", "create", repo_name, "--public", "--source=."])
        remote_url = self.run_command(["gh", "repo", "view", "--json", "url", "-q", ".url"], check=False).stdout.strip()
        if not self.get_remote_url():
            self.repo.create_remote("origin", remote_url)

    def fetch_origin(self) -> bool:
        try:
            self.repo.remotes.origin.fetch()
            return True
        except Exception:
            return False

    def add_all_files(self):
        self.repo.index.add(["."])

    def has_changes(self) -> bool:
        return bool(self.repo.index.diff("HEAD")) or bool(self.repo.untracked_files)

    def commit(self, message: str):
        self.repo.index.commit(message)

    def get_current_branch(self) -> str:
        try:
            return self.repo.active_branch.name
        except TypeError:
            return "main"

    def push_upstream(self, branch: str) -> tuple[bool, Optional[str]]:
        try:
            self.repo.remotes.origin.push(branch)
            return True, None
        except Exception as e:
            return False, str(e)

    def pull_rebase(self, branch: str):
        self.run_command(["git", "pull", "origin", branch, "--rebase"])


class LibGit2Backend(GitBackend):
    def __init__(self):
        import pygit2

        try:
            self.pygit2 = pygit2
        except ImportError:
            raise ImportError("pygit2 not installed")
        self.repo = None

    def run_command(self, cmd, check=True):
        print(f"Running: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True)
        if check and result.returncode != 0:
            print(f"Error: {result.stderr}")
            sys.exit(1)
        return result

    def is_git_repo(self) -> bool:
        try:
            self.repo = self.pygit2.Repository(".")
            return True
        except KeyError:
            return False

    def get_dir_name(self) -> str:
        return os.path.basename(os.getcwd())

    def init_repo(self):
        self.repo = self.pygit2.init_repository(".")

    def get_remote_url(self) -> Optional[str]:
        try:
            return self.repo.remotes["origin"].url
        except KeyError:
            return None

    def create_remote_repo(self, repo_name: str):
        self.run_command(["gh", "repo", "create", repo_name, "--public", "--source=."])

    def fetch_origin(self) -> bool:
        try:
            self.repo.remotes["origin"].fetch()
            return True
        except Exception:
            return False

    def add_all_files(self):
        self.repo.index.add_all()
        self.repo.index.write()

    def has_changes(self) -> bool:
        self.repo.index.read()
        return bool(self.repo.status_file_flags())

    def commit(self, message: str):
        self.repo.index.write()
        tree = self.repo.index.write_tree()
        author = self.pygit2.Signature("User", "user@example.com")
        self.repo.create_commit("HEAD", author, author, message, tree, [self.repo.head.target])

    def get_current_branch(self) -> str:
        try:
            return self.repo.active_branch.shorthand
        except Exception:
            return "main"

    def push_upstream(self, branch: str) -> tuple[bool, Optional[str]]:
        try:
            self.repo.remotes["origin"].push([f"refs/heads/{branch}:refs/heads/{branch}"])
            return True, None
        except Exception as e:
            return False, str(e)

    def pull_rebase(self, branch: str):
        self.run_command(["git", "pull", "origin", branch, "--rebase"])


class DulwichBackend(GitBackend):
    def __init__(self):
        import dulwich.repo

        try:
            self.dulwich = dulwich
        except ImportError:
            raise ImportError("dulwich not installed")
        self.repo = None

    def run_command(self, cmd, check=True):
        print(f"Running: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True)
        if check and result.returncode != 0:
            print(f"Error: {result.stderr}")
            sys.exit(1)
        return result

    def is_git_repo(self) -> bool:
        try:
            self.repo = self.dulwich.repo.Repo(".")
            return True
        except self.dulwich.repo.NotGitRepository:
            return False

    def get_dir_name(self) -> str:
        return os.path.basename(os.getcwd())

    def init_repo(self):
        self.repo = self.dulwich.repo.Repo.init(".")

    def get_remote_url(self) -> Optional[str]:
        try:
            config = self.repo.get_config()
            return config.get((b"remote", b"origin"), b"url").decode()
        except Exception:
            return None

    def create_remote_repo(self, repo_name: str):
        self.run_command(["gh", "repo", "create", repo_name, "--public", "--source=."])

    def fetch_origin(self) -> bool:
        try:
            self.repo.fetch("origin")
            return True
        except Exception:
            return False

    def add_all_files(self):
        self.run_command(["git", "add", "-A"])

    def has_changes(self) -> bool:
        self.run_command(["git", "status", "--porcelain"], check=False)
        status = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True)
        return bool(status.stdout.strip())

    def commit(self, message: str):
        self.run_command(["git", "commit", "-m", message])

    def get_current_branch(self) -> str:
        branch_result = subprocess.run(["git", "branch", "--show-current"], capture_output=True, text=True)
        return branch_result.stdout.strip() if branch_result.returncode == 0 else "main"

    def push_upstream(self, branch: str) -> tuple[bool, Optional[str]]:
        push_result = subprocess.run(
            ["git", "push", "--set-upstream", "origin", branch], capture_output=True, text=True
        )
        if push_result.returncode == 0:
            return True, None
        return False, push_result.stderr

    def pull_rebase(self, branch: str):
        self.run_command(["git", "pull", "origin", branch, "--rebase"])


class PyGithubBackend(GitBackend):
    def __init__(self):
        from github import Github

        try:
            self.Github = Github
        except ImportError:
            raise ImportError("PyGithub not installed")
        self.repo = None

    def run_command(self, cmd, check=True):
        print(f"Running: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True)
        if check and result.returncode != 0:
            print(f"Error: {result.stderr}")
            sys.exit(1)
        return result

    def is_git_repo(self) -> bool:
        result = subprocess.run(["git", "rev-parse", "--git-dir"], capture_output=True, text=True)
        return result.returncode == 0

    def get_dir_name(self) -> str:
        return os.path.basename(os.getcwd())

    def init_repo(self):
        self.run_command(["git", "init"])

    def get_remote_url(self) -> Optional[str]:
        result = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True)
        return result.stdout.strip() if result.returncode == 0 else None

    def create_remote_repo(self, repo_name: str):
        self.run_command(["gh", "repo", "create", repo_name, "--public", "--source=."])

    def fetch_origin(self) -> bool:
        result = subprocess.run(["git", "fetch", "origin"], capture_output=True, text=True)
        return result.returncode == 0

    def add_all_files(self):
        self.run_command(["git", "add", "-A"])

    def has_changes(self) -> bool:
        status = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True)
        return bool(status.stdout.strip())

    def commit(self, message: str):
        self.run_command(["git", "commit", "-m", message])

    def get_current_branch(self) -> str:
        branch_result = subprocess.run(["git", "branch", "--show-current"], capture_output=True, text=True)
        return branch_result.stdout.strip() if branch_result.returncode == 0 else "main"

    def push_upstream(self, branch: str) -> tuple[bool, Optional[str]]:
        push_result = subprocess.run(
            ["git", "push", "--set-upstream", "origin", branch], capture_output=True, text=True
        )
        if push_result.returncode == 0:
            return True, None
        return False, push_result.stderr

    def pull_rebase(self, branch: str):
        self.run_command(["git", "pull", "origin", branch, "--rebase"])


class TyperBackend(SubprocessBackend):
    """Alias backend: typer is a CLI framework, not a git backend -> subprocess."""


class GhBackend(GitBackend):
    def __init__(self):
        try:
            self.sp = sp
        except ImportError:
            raise ImportError("gh cli not installed")

    def run_command(self, cmd, check=True):
        print(f"Running: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True)
        if check and result.returncode != 0:
            print(f"Error: {result.stderr}")
            sys.exit(1)
        return result

    def is_git_repo(self) -> bool:
        result = subprocess.run(["git", "rev-parse", "--git-dir"], capture_output=True, text=True)
        return result.returncode == 0

    def get_dir_name(self) -> str:
        return os.path.basename(os.getcwd())

    def init_repo(self):
        self.run_command(["git", "init"])

    def get_remote_url(self) -> Optional[str]:
        result = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True)
        return result.stdout.strip() if result.returncode == 0 else None

    def create_remote_repo(self, repo_name: str):
        self.run_command(["gh", "repo", "create", repo_name, "--public", "--source=."])

    def fetch_origin(self) -> bool:
        result = subprocess.run(["git", "fetch", "origin"], capture_output=True, text=True)
        return result.returncode == 0

    def add_all_files(self):
        self.run_command(["git", "add", "-A"])

    def has_changes(self) -> bool:
        status = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True)
        return bool(status.stdout.strip())

    def commit(self, message: str):
        self.run_command(["git", "commit", "-m", message])

    def get_current_branch(self) -> str:
        branch_result = subprocess.run(["git", "branch", "--show-current"], capture_output=True, text=True)
        return branch_result.stdout.strip() if branch_result.returncode == 0 else "main"

    def push_upstream(self, branch: str) -> tuple[bool, Optional[str]]:
        push_result = subprocess.run(
            ["git", "push", "--set-upstream", "origin", branch], capture_output=True, text=True
        )
        if push_result.returncode == 0:
            return True, None
        return False, push_result.stderr

    def pull_rebase(self, branch: str):
        self.run_command(["git", "pull", "origin", branch, "--rebase"])


def is_transient_error(error_message: str) -> bool:
    transient_errors = [
        "RPC failed",
        "curl",
        "HTTP2 framing",
        "send-pack",
        "disconnect",
        "hung up",
        "Connection reset",
        "Connection refused",
        "timeout",
        "temporarily unavailable",
        "try again",
    ]
    return any(err.lower() in error_message.lower() for err in transient_errors)


def get_backend(backend_name: str) -> GitBackend:
    backends = {
        "subprocess": SubprocessBackend,
        "gitpython": GitpythonBackend,
        "pygithub": PyGithubBackend,
        "typer": TyperBackend,
        "libgit2": LibGit2Backend,
        "dulwich": DulwichBackend,
        "gh": GhBackend,
    }

    if backend_name not in backends:
        print(f"Unknown backend: {backend_name}. Available: {', '.join(backends.keys())}")
        sys.exit(1)

    try:
        return backends[backend_name]()
    except ImportError as e:
        print(f"Backend {backend_name} not available: {e}")
        print(f"Falling back to subprocess backend")
        return SubprocessBackend()


def get_available_backends(preferred_backend: str) -> list[str]:
    all_backends = ["subprocess", "gitpython", "pygithub", "typer", "libgit2", "dulwich", "gh"]

    if preferred_backend in all_backends:
        all_backends.remove(preferred_backend)
        all_backends.insert(0, preferred_backend)

    return all_backends


def main():
    parser = argparse.ArgumentParser(description="Git repository initialization and GitHub push")
    parser.add_argument(
        "-b",
        "--backend",
        choices=["subprocess", "gitpython", "pygithub", "typer", "libgit2", "dulwich", "gh"],
        default="subprocess",
        help="Backend to use for git operations (default: subprocess)",
    )

    args = parser.parse_args()
    available_backends = get_available_backends(args.backend)

    backend = None
    for backend_name in available_backends:
        try:
            backend = get_backend(backend_name)
            print(f"Using backend: {backend_name}")
            break
        except ImportError:
            continue

    if backend is None:
        print("No available backends found")
        sys.exit(1)

    repo_name = backend.get_dir_name()
    print(f"Repository name: {repo_name}")

    if not backend.is_git_repo():
        print("Initializing git repository...")
        backend.init_repo()
    else:
        print("Git repository already initialized.")

    remote_url = backend.get_remote_url()
    if remote_url is None:
        print(f"Creating GitHub repository '{repo_name}'...")
        backend.create_remote_repo(repo_name)
    else:
        print("Remote 'origin' already exists. Checking if repo exists on GitHub...")
        if backend.fetch_origin():
            print("GitHub repository exists. Will push changes.")
        else:
            print("Remote exists but seems inaccessible. You might need to authenticate.")
            print(f"Remote URL: {remote_url}")

    print("Adding all files...")
    backend.add_all_files()

    if backend.has_changes():
        print("Committing changes...")
        backend.commit("initial")
    else:
        print("No changes to commit.")

    print("Pushing to GitHub...")
    current_branch = backend.get_current_branch()
    success, error = backend.push_upstream(current_branch)

    if not success:
        if error and is_transient_error(error):
            print(f"Transient error detected: {error}")
            print("Attempting with alternative backends...")

            remaining_backends = [
                b for b in available_backends if b != type(backend).__name__.replace("Backend", "").lower()
            ]

            push_succeeded = False
            for alt_backend_name in remaining_backends:
                try:
                    alt_backend = get_backend(alt_backend_name)
                    print(f"\nRetrying with backend: {alt_backend_name}")
                    success, error = alt_backend.push_upstream(current_branch)
                    if success:
                        print(f"✅ Push succeeded with {alt_backend_name} backend")
                        push_succeeded = True
                        break
                    elif error and is_transient_error(error):
                        print(f"Transient error with {alt_backend_name}: {error}")
                        continue
                    else:
                        print(f"Failed with {alt_backend_name}: {error}")
                        continue
                except ImportError:
                    print(f"Backend {alt_backend_name} not available")
                    continue

            if not push_succeeded:
                print("All backends failed. Manual push required.")
                sys.exit(1)
        elif error and "remote contains work that you do not have" in error:
            print("Remote has changes. Pulling first...")
            backend.pull_rebase(current_branch)
            print("Pushing again...")
            success, error = backend.push_upstream(current_branch)
            if not success:
                print(f"Push still failed: {error}")
                sys.exit(1)
        else:
            print(f"Push failed: {error}")
            sys.exit(1)

    print(f"\n✅ Success! Repository '{repo_name}' is now on GitHub.")
    print(f"View it at: https://github.com/{repo_name}")


if __name__ == "__main__":
    raise SystemExit(main())
