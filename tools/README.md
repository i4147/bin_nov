# tools/

Helper scripts used to type-check and verify the root-level utility scripts
with [`ty`](https://github.com/astral-sh/ty). They are development aids, not
part of the utilities themselves — nothing in this folder is imported by the
scripts in the repository root.

Result of the run these were built for: **148 diagnostics → 0** across 731
files. See [`../TY_REPORT.md`](../TY_REPORT.md) for the full breakdown.

## Why a separate environment

Most scripts import third-party packages at the top level or inside functions
(`libcst`, `zstandard`, `py7zr`, `rich`, …), and nearly all of them use the
`dh` helper package. Those are optional per-script dependencies, so
`ty.toml` disables `import-not-found` to stop environmental gaps drowning out
real code defects. Installing the common ones makes the remaining checks much
more meaningful.

`dh` must come from its **GitHub repository**, not the PyPI `dh-slim`
release: the scripts use `dh.contains_asian`, which is absent from
`dh-slim` 1.4.8, and the repository version types `runcmd()` as returning
`tuple[int, str, str]` rather than a `RunResult` NamedTuple.

## Scripts

| Script | Purpose |
| --- | --- |
| `setup_ty_env.sh` | Create a venv with `ty`, the common dependencies, and `dh` from GitHub. |
| `make_batches.py` | Split the root `*.py` files into `batch_NN` lists (default 50 per batch). |
| `ty_batches.sh` | Run `ty` one batch at a time and print each batch's diagnostic count. |
| `ty_summary.sh` | Total counts plus a breakdown by rule and by file; also summarises a saved log. |
| `parse_check.py` | `ast.parse` the files a change touched, so a fix cannot leave a file unparseable. |
| `runtime_smoke.sh` | Run `--help` on changed scripts and report exit codes, catching import-time breakage. |

## Workflow

```sh
# 1. One-time environment setup (ty + dependencies + dh from GitHub)
tools/setup_ty_env.sh                  # creates /tmp/tyenv by default

# 2. Split the root scripts into batches of 50
tools/make_batches.py                  # writes /tmp/tywork/batch_00 ... batch_14

# 3. Work through the batches, then verify
tools/ty_batches.sh                    # per-batch: "All checks passed!" or a count
tools/ty_summary.sh                    # totals, by-rule and by-file breakdown

# 4. Before committing, check the files you edited
tools/parse_check.py --modified
tools/runtime_smoke.sh
```

To capture a "before" figure for comparison, check out the pristine tree
elsewhere and point `ty` at it:

```sh
mkdir -p /tmp/pristine
git archive HEAD | tar -x -C /tmp/pristine
cd /tmp/pristine && /tmp/tyenv/bin/ty check --python /tmp/tyenv --output-format concise *.py \
    > /tmp/tywork/before.txt
tools/ty_summary.sh /tmp/tywork/before.txt
```

## Notes

- `ty.toml` pins `python-version = "3.12"`; several scripts call
  `Path.walk()` / `Path.is_junction()`, which do not type-check under 3.11.
  A few go further and require 3.14 (`InterpreterPoolExecutor`,
  `tarfile`'s `"r:zst"` mode); those are gated on `sys.version_info` in the
  source, so they check cleanly at 3.12.
- The batch lists live outside the repository by default (`/tmp/tywork`) so
  they never show up as untracked files. Use `-d` to put them elsewhere.
- Running the utilities can leave artefacts in the working tree (for example
  `class.json` / `func.json` from `funclass_names.py`). Check `git status`
  before committing.
