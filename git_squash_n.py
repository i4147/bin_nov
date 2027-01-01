#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux command-line git tool that squashes the last N commits of the current branch into one commit via a saved combined patch plus a metadata JSON, a hard reset, and a single re-commit, with dry-run planning and automatic state restore on failure.

## Goal
The module rewrites git history safely: it combines the patches of the newest N commits on the current branch into one patch file and one JSON metadata file, resets the branch to the revision before those commits, re-applies the patch staged, and creates a single commit whose message summarizes the squashed commits. It targets Termux/Android terminals where the git CLI is available and repos are small. A dry-run mode prints the plan without mutating history (beyond what a forced stash of dirty worktrees does), and any failure during reset/apply/commit attempts to restore the original HEAD and pop an auto-created stash before exiting.

## Interface
Module functions:
- run(cmd: str | Sequence[str | Path], cwd: str | Path | None = None, capture: bool = False, check: bool = True) -> subprocess.CompletedProcess[str]: run a command in text mode; when capture is true, pipe both stdout and stderr (and attach them to the raised error); when check is true and the return code is nonzero, raise subprocess.CalledProcessError.
- is_git_repo(path: str = ".") -> bool: True iff git rev-parse --git-dir succeeds in path; any exception counts as False.
- create_backend(name: str, repo_path: str = "."): lowercase the name; "subprocess" or "git" yields SubprocessBackend, any other accepted name yields GenericBackend(name, repo_path).

Classes:
- Backend: base class. __init__(repo_path: str | Path = ".") stores the absolute repo path and creates a SubprocessBackend fallback; every operation method delegates to that fallback.
- SubprocessBackend(Backend): __init__(repo_path: str | Path = ".") sets only its own absolute repo path and must not invoke the base initializer (avoiding a delegation loop). Methods, all run with cwd set to the repo path: ensure_clean_worktree(force: bool = False) -> tuple[bool, bool] returning (clean, stash_made); get_head() -> str; rev_parse(rev: str) -> str (raises CalledProcessError for unknown revs); get_last_n_commits(n: int) -> list[str] of SHAs oldest to newest, [] when n <= 0; write_combined_diff(base_rev, head_rev, out_patch_path: Path) -> Path; write_commits_metadata(base_rev, head_rev, out_meta_path: Path) -> Path; reset_hard(rev: str) -> bool; apply_patch_index(patch_path: Path) -> bool; add_all() -> None; commit(message: str, allow_empty: bool = False) -> None.
- GenericBackend(Backend): __init__(name: str, repo_path: str | Path = ".") lazily imports optional backend libraries and records availability in a dict; GitPython is used only for get_head, get_last_n_commits, and reset_hard, each announcing and falling back to the subprocess implementation on any error; rev_parse and every other operation (ensure_clean_worktree, write_combined_diff, write_commits_metadata, apply_patch_index, add_all, commit) always announce fallback and delegate. _announce_fallback(op) prints "[name] operation 'op' not fully supported by this backend or module not installed; falling back to git CLI (subprocess)."

CLI contract (argparse): description "Squash last N commits into one via saved patch + reset + apply."; positional N (int). Flags: -b/--backend choices subprocess, pygithub, gitpython, libgit2, dulwich, typer, default subprocess; -p/--patch-file default saved_patch.diff; -m/--meta-file default saved_patch.meta.json; -f/--force store_true; -d/--dry-run store_true. Entry: under a main guard, raise SystemExit(main()). Exit codes: 0 success including dry run; 2 when the directory is not a git repository or N <= 0 (argparse usage errors also exit 2); 1 for operational failures.

## Behavior and Invariants
- Clean-tree gate: git status --porcelain captured; the tree is dirty iff the output has nonblank content. Dirty without --force raises RuntimeError with the message "Working tree is dirty. Commit or use --force to stash changes before running."; dirty with --force runs git stash push --include-untracked with message "git_squash_n auto-stash" and reports stash_made True.
- Planning order: capture original HEAD, print it; reject N <= 0 with exit 2; list the last N commits oldest to newest (git rev-list --max-count=N --reverse HEAD); compute the base revision as HEAD~N, falling back to the parent of the oldest listed commit; print the base revision and the commit list.
- Patch writing: git diff --binary <base>..<head> streamed into the patch file opened in binary mode; a nonzero child exit raises CalledProcessError. Patch and metadata paths are resolved to absolute paths.
- Metadata JSON: top-level keys base, head, generated_at (UTC ISO-8601 with trailing Z), commit_count, and commits; each commit carries sha, author_name, author_email, date, subject, and files (changed paths in log order). Parsed from a git log with reversed order, name-only file listing, and a "---" prefixed header line whose pipe-separated fields are sha, author name, author email, date, subject. Written with indent=2 in UTF-8.
- Re-commit: reset --hard to base, apply the patch (first git apply --index; on failure plain git apply; if both fail raise RuntimeError embedding both streams), git add -A, then commit "Squash <commit_count> commits: " followed by semicolon-joined entries of the form "<7-char sha> - <subject>" taken from the metadata JSON; commit with --allow-empty when the summary list is empty. Print the new HEAD and a completion line.
- Dry run: performs only the clean-tree gate and read-only planning, printing bracketed [dry-run] lines for would-be writes, reset, commit, and stash pop, then returns with exit 0.
- Failure recovery: on any exception during reset, apply, or commit, print the error, attempt git reset --hard to the original HEAD, pop the stash if one was made, and exit 1; if restoration itself fails, print that manual recovery may be necessary. Earlier failures (commit listing, base revision, patch creation) pop the stash and exit 1.
- The backend flag choices pygithub and typer are accepted but never provide native operations; all such backends must degrade gracefully to the git CLI without crashing.

## Constraints
Stdlib only plus git CLI: argparse, datetime (timezone-aware timestamps), json, pathlib, subprocess, sys, typing. GitPython may be imported lazily and is strictly optional. Preserve the delegation architecture: one subprocess implementation used directly and as universal fallback. Keep streaming (non-captured) runs for mutating git commands and captured runs for output-parsing commands.  and from __future__ import annotations are required.

## Known Issues
The original module imports the optional backend libraries unguarded inside GenericBackend construction, so a missing library crashes the tool even though the design treats backends as optional; the fixed behavior treats an import failure as backend-unavailable and continues with fallback. Dry-run with --force stashes real changes and then leaves them stashed while printing that it would pop the stash, and an early N <= 0 exit also abandons an auto-created stash; the correct behavior is that a dry run and every early exit leave the repository untouched, popping any stash the tool itself created.
"""

from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from typing import TYPE_CHECKING, Any, Sequence


def run(
    cmd: str | Sequence[str | Path], cwd: str | Path | None = None, capture: bool = False, check: bool = True
) -> subprocess.CompletedProcess[str]:

    if capture:
        res = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if check and res.returncode != 0:
            raise subprocess.CalledProcessError(res.returncode, cmd, output=res.stdout, stderr=res.stderr)
        return res
    else:
        res = subprocess.run(cmd, cwd=cwd, text=True)
        if check and res.returncode != 0:
            raise subprocess.CalledProcessError(res.returncode, cmd)
        return res


def is_git_repo(path: str = ".") -> bool:
    try:
        run(["git", "rev-parse", "--git-dir"], cwd=path, capture=True)
        return True
    except Exception:
        return False


class Backend:
    def __init__(self, repo_path: str | Path = ".") -> None:

        self.repo_path = Path(repo_path).absolute()
        self.fallback = SubprocessBackend(self.repo_path)

    def ensure_clean_worktree(self, force: bool = False) -> tuple[bool, ...]:
        return self.fallback.ensure_clean_worktree(force)

    def get_head(self) -> str:
        return self.fallback.get_head()

    def get_last_n_commits(self, n: int):
        return self.fallback.get_last_n_commits(n)

    def write_combined_diff(self, base_rev: Any, head_rev: Any, out_patch_path: Path):
        return self.fallback.write_combined_diff(base_rev, head_rev, out_patch_path)

    def write_commits_metadata(self, base_rev: Any, head_rev: Any, out_meta_path: Path):
        return self.fallback.write_commits_metadata(base_rev, head_rev, out_meta_path)

    def reset_hard(self, rev: str) -> bool:
        return self.fallback.reset_hard(rev)

    def apply_patch_index(self, patch_path: Path) -> bool:
        return self.fallback.apply_patch_index(patch_path)

    def add_all(self):
        return self.fallback.add_all()

    def commit(self, message: str, allow_empty: bool = False):
        return self.fallback.commit(message, allow_empty)

    def rev_parse(self, rev: str) -> str:
        return self.fallback.rev_parse(rev)


class SubprocessBackend(Backend):
    def __init__(self, repo_path: str | Path = ".") -> None:

        self.repo_path = Path(repo_path).absolute()

    def ensure_clean_worktree(self, force: bool = False) -> tuple[bool, bool]:
        st = run(["git", "status", "--porcelain"], cwd=self.repo_path, capture=True)
        dirty = bool(st.stdout.strip())
        stash_made = False
        if dirty and not force:
            msg = "Working tree is dirty. Commit or use --force to stash changes before running."
            raise RuntimeError(msg)
        if dirty and force:
            run(["git", "stash", "push", "--include-untracked", "-m", "git_squash_n auto-stash"], cwd=self.repo_path)
            stash_made = True
        return (not dirty, stash_made)

    def get_head(self) -> str:
        res = run(["git", "rev-parse", "HEAD"], cwd=self.repo_path, capture=True)
        return res.stdout.strip()

    def rev_parse(self, rev: str) -> str:
        res = run(["git", "rev-parse", rev], cwd=self.repo_path, capture=True)
        return res.stdout.strip()

    def get_last_n_commits(self, n: int) -> list[str]:
        if n <= 0:
            return []
        res = run(
            ["git", "rev-list", "--max-count={}".format(n), "--reverse", "HEAD"], cwd=self.repo_path, capture=True
        )
        shas = [s.strip() for s in res.stdout.splitlines() if s.strip()]
        if len(shas) < n:
            msg = f"Repository has fewer than {n} commits."
            raise RuntimeError(msg)
        return shas

    def write_combined_diff(self, base_rev: str, head_rev: str, out_patch_path: Path) -> Path:

        with open(out_patch_path, "wb") as f:
            p = subprocess.Popen(
                ["git", "diff", "--binary", f"{base_rev}..{head_rev}"], cwd=self.repo_path, stdout=subprocess.PIPE
            )
            out, _ = p.communicate()
            if p.returncode != 0:
                raise subprocess.CalledProcessError(
                    p.returncode, ["git", "diff", "--binary", f"{base_rev}..{head_rev}"]
                )
            f.write(out)
        return out_patch_path

    def write_commits_metadata(self, base_rev: str, head_rev: str, out_meta_path: Path) -> Path:

        git_log_fmt = "---%n%H|%an|%ae|%ad|%s"
        res = run(
            ["git", "log", "--reverse", f"--pretty=format:{git_log_fmt}", "--name-only", f"{base_rev}..{head_rev}"],
            cwd=self.repo_path,
            capture=True,
        )
        text = res.stdout
        commits = []
        current = None
        for line in text.splitlines():
            if line.startswith("---"):
                if current:
                    commits.append(current)
                current = {}
                continue
            if current is not None and "|" in line and current.get("sha") is None:
                parts = line.split("|", 4)
                current["sha"] = parts[0]
                current["author_name"] = parts[1]
                current["author_email"] = parts[2]
                current["date"] = parts[3]
                current["subject"] = parts[4] if len(parts) > 4 else ""
                current["files"] = []
            elif current is not None and line.strip():
                current["files"].append(line.strip())
        if current:
            commits.append(current)
        meta = {
            "base": base_rev,
            "head": head_rev,
            "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "commit_count": len(commits),
            "commits": commits,
        }
        with open(out_meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2)
        return out_meta_path

    def reset_hard(self, rev: str) -> bool:
        run(["git", "reset", "--hard", rev], cwd=self.repo_path)
        return True

    def apply_patch_index(self, patch_path: Path) -> bool:
        res = run(["git", "apply", "--index", patch_path], cwd=self.repo_path, capture=True, check=False)
        if res.returncode == 0:
            return True
        res2 = run(["git", "apply", patch_path], cwd=self.repo_path, capture=True, check=False)
        if res2.returncode == 0:
            return True
        msg = f"Failed to apply patch: git apply failed. stdout:\n{res.stdout}\nstderr:\n{res.stderr}"
        raise RuntimeError(msg)

    def add_all(self) -> None:
        run(["git", "add", "-A"], cwd=self.repo_path)

    def commit(self, message: str, allow_empty: bool = False) -> None:
        cmd = ["git", "commit", "-m", message]
        if allow_empty:
            cmd.append("--allow-empty")
        run(cmd, cwd=self.repo_path)


class GenericBackend(Backend):
    def __init__(self, name: str, repo_path: str | Path = ".") -> None:

        import dulwich
        import git as gitpy
        import pygit2

        super().__init__(repo_path)
        self.name = name
        self.repo_path = Path(repo_path).absolute()
        self.subprocess = SubprocessBackend(self.repo_path)
        self._available = {}
        if name == "gitpython":
            try:
                self.gitpy = gitpy
                self._available["gitpython"] = True
            except Exception:
                self._available["gitpython"] = False
        elif name in {"libgit2", "pygit2"}:
            try:
                self.pygit2 = pygit2
                self._available["pygit2"] = True
            except Exception:
                self._available["pygit2"] = False
        elif name == "dulwich":
            try:
                self.dulwich = dulwich
                self._available["dulwich"] = True
            except Exception:
                self._available["dulwich"] = False
        elif name == "pygithub":
            self._available["pygithub"] = False
        elif name == "typer":
            self._available["typer"] = False

    def _announce_fallback(self, op: str) -> None:
        print(
            f"[{self.name}] operation '{op}' not fully supported by this backend or module not installed; falling back to git CLI (subprocess)."
        )

    def ensure_clean_worktree(self, force: bool = False):
        if not any(self._available.values()):
            self._announce_fallback("ensure_clean_worktree")
            return self.subprocess.ensure_clean_worktree(force)
        self._announce_fallback("ensure_clean_worktree")
        return self.subprocess.ensure_clean_worktree(force)

    def get_head(self):
        if self._available.get("gitpython"):
            try:
                repo = self.gitpy.Repo(self.repo_path)
                return repo.head.commit.hexsha
            except Exception:
                self._announce_fallback("get_head")
        return self.subprocess.get_head()

    def rev_parse(self, rev: str) -> str:
        return self.subprocess.rev_parse(rev)

    def get_last_n_commits(self, n: int):
        if self._available.get("gitpython"):
            try:
                repo = self.gitpy.Repo(self.repo_path)
                commits = list(repo.iter_commits("HEAD", max_count=n))
                if len(commits) < n:
                    msg = f"Repository has fewer than {n} commits."
                    raise RuntimeError(msg)
                return [c.hexsha for c in reversed(commits)]
            except Exception:
                self._announce_fallback("get_last_n_commits")
        return self.subprocess.get_last_n_commits(n)

    def write_combined_diff(self, base_rev: Any, head_rev: Any, out_patch_path: Path):
        self._announce_fallback("write_combined_diff")
        return self.subprocess.write_combined_diff(base_rev, head_rev, out_patch_path)

    def write_commits_metadata(self, base_rev: Any, head_rev: Any, out_meta_path: Path):
        self._announce_fallback("write_commits_metadata")
        return self.subprocess.write_commits_metadata(base_rev, head_rev, out_meta_path)

    def reset_hard(self, rev: str) -> bool:
        if self._available.get("gitpython"):
            try:
                repo = self.gitpy.Repo(self.repo_path)
                repo.git.reset("--hard", rev)
                return True
            except Exception:
                self._announce_fallback("reset_hard")
        return self.subprocess.reset_hard(rev)

    def apply_patch_index(self, patch_path: Path) -> bool:
        self._announce_fallback("apply_patch_index")
        return self.subprocess.apply_patch_index(patch_path)

    def add_all(self):
        self._announce_fallback("add_all")
        return self.subprocess.add_all()

    def commit(self, message: str, allow_empty: bool = False):
        self._announce_fallback("commit")
        return self.subprocess.commit(message, allow_empty)


def create_backend(name: str, repo_path: str = "."):
    name = (name or "subprocess").lower()
    if name in ("subprocess", "git"):
        return SubprocessBackend(repo_path)
    else:
        return GenericBackend(name, repo_path)


def main() -> None:

    parser = argparse.ArgumentParser(description="Squash last N commits into one via saved patch + reset + apply.")
    parser.add_argument("N", type=int, help="Number of commits to squash (e.g., 3)")
    parser.add_argument(
        "-b",
        "--backend",
        default="subprocess",
        choices=["subprocess", "pygithub", "gitpython", "libgit2", "dulwich", "typer"],
        help="Backend to use (some backends will fall back to subprocess for missing features)",
    )
    parser.add_argument("-p", "--patch-file", default="saved_patch.diff", help="Path to write combined patch")
    parser.add_argument("-m", "--meta-file", default="saved_patch.meta.json", help="Path to write metadata JSON")
    parser.add_argument("-f", "--force", action="store_true", help="Stash uncommitted changes and proceed")
    parser.add_argument("-d", "--dry-run", action="store_true", help="Show actions without making changes")
    args = parser.parse_args()
    repo_path = "."
    if not is_git_repo(repo_path):
        print("This directory doesn't look like a git repository (no .git).", file=sys.stderr)
        sys.exit(2)
    backend = create_backend(args.backend, repo_path)
    try:
        _was_clean, stash_made = backend.ensure_clean_worktree(force=args.force)
    except Exception as e:
        print("Error: working tree check failed:", e, file=sys.stderr)
        sys.exit(1)
    orig_head = backend.get_head()
    print("Original HEAD:", orig_head)
    if args.N <= 0:
        print("N must be > 0", file=sys.stderr)
        sys.exit(2)
    try:
        commits = backend.get_last_n_commits(args.N)
    except Exception as e:
        print("Error getting last N commits:", e, file=sys.stderr)
        if stash_made:
            run(["git", "stash", "pop"], cwd=repo_path)
        sys.exit(1)
    head_rev = orig_head
    try:
        base_rev = backend.rev_parse(f"HEAD~{args.N}")
    except subprocess.CalledProcessError:
        try:
            base_rev = backend.rev_parse(f"{commits[0]}^")
        except Exception as e:
            print("Cannot identify base revision:", e, file=sys.stderr)
            if stash_made:
                run(["git", "stash", "pop"], cwd=repo_path)
            sys.exit(1)
    print(f"Base rev (state before last {args.N} commits): {base_rev}")
    print("Commits to squash (oldest->newest):")
    for c in commits:
        print("  ", c)
    patch_path = Path(args.patch_file).absolute()
    meta_path = Path(args.meta_file).absolute()
    if args.dry_run:
        print("[dry-run] Would write combined diff and metadata here:", patch_path, meta_path)
    else:
        try:
            backend.write_combined_diff(base_rev, head_rev, patch_path)
            backend.write_commits_metadata(base_rev, head_rev, meta_path)
            print("Wrote patch to", patch_path)
            print("Wrote metadata to", meta_path)
        except Exception as e:
            print("Error creating patch/metadata:", e, file=sys.stderr)
            if stash_made:
                run(["git", "stash", "pop"], cwd=repo_path)
            sys.exit(1)
    if args.dry_run:
        print("[dry-run] Would reset hard to", base_rev)
        print("[dry-run] Would apply patch and commit a single commit summarizing these commits")
        if stash_made:
            print("[dry-run] Would pop stash")
        return
    backup_head = orig_head
    try:
        print("Resetting repo to base_rev:", base_rev)
        backend.reset_hard(base_rev)
        print("Applying patch:", patch_path)
        backend.apply_patch_index(patch_path)
        backend.add_all()
        with open(meta_path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        commit_msgs = []
        for c in meta.get("commits", []):
            commit_msgs.append(f"{c.get('sha')[:7]} - {c.get('subject')}")
        summary_msg = f"Squash {meta.get('commit_count', args.N)} commits: " + "; ".join(commit_msgs)
        backend.commit(summary_msg, allow_empty=(len(commit_msgs) == 0))
        new_head = backend.get_head()
        print("Created new single commit:", new_head)
        if stash_made:
            print("Restoring stashed uncommitted changes (pop stash)")
            run(["git", "stash", "pop"], cwd=repo_path)
        print("Done. The last {} commits were replaced by a single commit {}.".format(args.N, new_head))
    except Exception as e:
        print("Error during apply/reset/commit:", e, file=sys.stderr)
        print("Attempting to restore original state (reset --hard {})".format(backup_head))
        try:
            run(["git", "reset", "--hard", backup_head], cwd=repo_path)
            if stash_made:
                run(["git", "stash", "pop"], cwd=repo_path)
        except Exception as e2:
            print("Error while trying to restore repository. Manual recovery may be necessary.", e2, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
