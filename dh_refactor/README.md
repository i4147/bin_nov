# `dh_refactor/` — root scripts rewritten to reuse `dh`

Originals in the repo root are **unchanged**. This directory holds only the files
that were actually refactored (untouched files are not copied).

Produced by `tools/refactor_to_dh.py` against `i4147/dh` @ `41f20bf`.

| file | helper removed | imported from `dh` | lines removed |
|---|---|---|---|
| `binarytools.py` | `should_skip` (dead code, 0 call sites) | `should_skip` | 3 |
| `extz.py` | `should_skip` | `should_skip` | 5 |
| `ll.py` | `gsz` (byte-identical body) | `gsz` | 32 |
| `migrate_git_user.py` | `should_skip_dir` | `should_skip as should_skip_dir` | 4 |
| `nr.py` | `is_git_repo` | `is_git_repo` | 2 |
| `re2regex.py` | `get_pyfiles` | `get_pyfiles` | 2 |
| `srmc1.py` | `is_within` | `is_within` | 6 |

## Validation applied to every file

1. `ast.parse` + `compile()` — still valid Python.
2. Removed names are still bound — no dangling references.
3. `ty check` must not regress versus the *original* file's diagnostics (all 0 -> 0;
   the full 731-file run is still `All checks passed!`).
4. Behavioural equivalence on a probe set (paths in a throw-away tree, symlinks,
   missing files, ints for size formatters) — original vs `dh`, all equal.

## Deliberately not refactored

`tools/refactor_to_dh.py --verbose` prints the full list with reasons. Highlights:

* **`unique_path` (21 sites)** — `dh.unique_path` calls `clean_fname()` first, which
  splits at the *first* dot and strips a trailing `_N`. The local `Path.stem`/`Path.suffix`
  loops disagree: `report_1.pdf` -> local `report_1_1.pdf`, `dh` reuses `report.pdf`.
* **`is_binary` / `is_text_file` (18)**, **`get_sha256` family (8)** — differ in
  `OSError` handling (locals return `True`/`None`, `dh` returns `False`/raises).
* **`colortools.py`, `compare_files_dirs.py`, `dduper.py`, `fast_compress.py`** — the
  "duplicates" are `try: from dh import X / except ImportError:` **fallback shims**, i.e.
  they only exist when `dh` is absent. Removing them would break `dh`-less runs.

## Re-run

```bash
python tools/refactor_to_dh.py --outdir dh_refactor --verbose
```
