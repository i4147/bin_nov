#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement gitreport.py, a script that reports which files were added in every commit of a git repository, as JSON, using pure-Python git access.

## Goal
Walk the full commit history of a repository, compute per-commit the set of file paths present in that commit's tree but not in its parents' trees, and dump a JSON object mapping short commit hash to a sorted list of added file base names.

## Interface
- get_added_files_per_commit(repo_path: str) -> dict: keys are the first 8 hex characters of each commit id (walker order, latest first), values are sorted lists of added file names.
- main(): argv-driven; argv[1] is the repo path (default .), argv[2] the output file (default added_files.json).
Script entry: run main() and exit with its return.

## Behavior and Invariants
- Use dulwich.repo.Repo (import inside the function); never shell out to git. Always close the repo, even on errors.
- Enumerate commits with repo.get_walker(); for each commit expand its tree into a set of full slash-joined file paths via a memoized recursive tree walk keyed by tree hash: directory entries (mode's file-type bits equal directory) are descended with the directory prefixed, everything else counts as a file; entry paths are decoded from bytes when needed.
- Added files = commit tree files minus the union of all parent trees' files; a root commit (no parents) counts every file as added. Report only base names (text after the last slash), deduplicated and sorted.
- Write the result JSON with indent 2 to the output path and print Wrote <N> commits to <path>.

## Constraints
Shebang: Termux env python. No __future__ import. Stdlib: json, sys. Third-party pinned dependency: dulwich — used only for Repo, get_walker, tree iteration, and object lookup by hash as described. Keep the two-function split and the memoized tree walk.

## Known Issues
The original entry wrapped the exit value in a second SystemExit only indirectly is not present here; main exits via its return normally.
"""

import json
import sys


def get_added_files_per_commit(repo_path: str) -> dict:
    from dulwich.repo import Repo

    repo = Repo(repo_path)
    result = {}

    try:
        walker = repo.get_walker()
        commits = list(walker)

        tree_files_cache = {}

        def tree_files(tree_sha):
            if tree_sha in tree_files_cache:
                return tree_files_cache[tree_sha]
            files = set()
            tree = repo[tree_sha]
            stack = [("", tree)]
            while stack:
                prefix, t = stack.pop()
                for item in t.iteritems():
                    name = item.path.decode() if isinstance(item.path, bytes) else item.path
                    full = f"{prefix}{name}"
                    if item.mode & 0o170000 == 0o040000:  # directory
                        stack.append((full + "/", repo[item.sha]))
                    else:
                        files.add(full)
            tree_files_cache[tree_sha] = files
            return files

        for entry in commits:
            commit = entry.commit
            commit_sha = commit.id.decode()
            short = commit_sha[:8]

            current_files = tree_files(commit.tree)

            parent_files = set()
            for parent_sha in commit.parents:
                parent = repo[parent_sha]
                parent_files |= tree_files(parent.tree)

            added = current_files - parent_files
            added_names = sorted({f.split("/")[-1] for f in added})

            result[short] = added_names

    finally:
        repo.close()

    return result


def main():
    repo_path = sys.argv[1] if len(sys.argv) > 1 else "."
    output_path = sys.argv[2] if len(sys.argv) > 2 else "added_files.json"

    data = get_added_files_per_commit(repo_path)

    with open(output_path, "w") as f:
        json.dump(data, f, indent=2)

    print(f"Wrote {len(data)} commits to {output_path}")


if __name__ == "__main__":
    raise SystemExit(main())
