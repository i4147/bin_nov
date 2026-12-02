# ty check — root-level Python files

`ty` 1.0.0, run over all 731 `*.py` files in the repository root in batches of 50.

Setup used for the run:

```sh
tools/setup_ty_env.sh            # venv + ty + deps + dh from GitHub
tools/make_batches.py            # split root *.py into batches of 50
tools/ty_batches.sh              # per-batch diagnostic counts
```

equivalently, by hand:

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install ty git+https://github.com/i4147/dh.git \
    loguru libcst brotli brotlicffi zstandard lz4 py7zr rich
ty check --output-format concise $(ls *.py)
```

The helper scripts themselves live in [`tools/`](tools/README.md).

`dh` is installed from its own repository (`i4147/dh`), not the older PyPI
release: the scripts rely on `dh.contains_asian`, which is present in the
repository HEAD but missing from `dh-slim` 1.4.8. The repository version also
types `runcmd()` as returning a plain `tuple[int, str, str]`.

`ty.toml` pins `python-version = "3.12"` (the scripts use `Path.walk`,
`Path.is_junction`, …) and disables `import-not-found`, since most third-party
imports are optional per-script dependencies that are not installed.

## Result

| | before | after |
| --- | --- | --- |
| diagnostics | 148 (106 errors, 42 warnings) | **0** |

With `import-not-found` re-enabled the only remaining output is 1038
unresolvable third-party imports — no code issues.

## Per-batch

| batch | files | before | after |
| --- | --- | --- | --- |
| 00 | 50 | 22 | 0 |
| 01 | 50 | 7 | 0 |
| 02 | 50 | 11 | 0 |
| 03 | 50 | 2 | 0 |
| 04 | 50 | 5 | 0 |
| 05 | 50 | 2 | 0 |
| 06 | 50 | 8 | 0 |
| 07 | 50 | 55 | 0 |
| 08 | 50 | 4 | 0 |
| 09 | 50 | 8 | 0 |
| 10 | 50 | 8 | 0 |
| 11 | 50 | 5 | 0 |
| 12 | 50 | 0 | 0 |
| 13 | 50 | 8 | 0 |
| 14 | 31 | 3 | 0 |

## Before: rules hit

```
25 invalid-argument-type        9  missing-attribute          5 redundant-condition
16 deprecated                  9  invalid-explicit-return    5 unsupported-operator
12 unused-ignore-comment       7  missing-module-member       4 possibly-missing-submodule
12 missing-union-attribute     7  incompatible-method-override 4 no-matching-overload
11 unknown-argument            6  invalid-assignment          3 lost-keyword-for-regular-parameter
2 not-subscriptable            2 not-iterable               1 invalid-yield
1 index-out-of-bounds          1 incompatible-attribute-override
1 too-many-positional-arguments
```

## Real bugs found and fixed

Several diagnostics were not annotation noise but latent runtime failures:

- **`sanity-check.py`** — `check_package_health()` returns `tuple | None` yet was
  unpacked unconditionally; the `None` path (package not in `dpkg -l` output)
  would raise `TypeError`.
- **`pret.py`** — `if not ret:` on `runcmd()`'s result tuple is always true, so
  `process_file()` reported every success/failure inverted. Now unpacks
  `(code, out, err)` and tests `code == 0`.
- **`vidsize.py`** — `fsz(None)` raises `ValueError`; three call sites passed a
  possibly-`None` size. They now use the file's own `human_size()` helper.
- **`7ziper.py`** — `py7zr` 1.x dropped the `dictionary_size` / `solid` /
  `header_compression` constructor arguments, so every 7z write raised
  `TypeError`. The settings now go through `filters=[{..., "dict_size": ...}]`
  plus `blocksize`.
- **`lz4er.py`** — `lz4.frame.BLOCKSIZE_MAX` no longer exists; the module failed
  at import time. Uses `BLOCKSIZE_MAX4MB`.
- **`dhtools.py`** — `ast.FunctionDef(...)` omitted `type_params`, a TypeError on
  Python 3.12+.
- **`py3migrate.py`** — `tempfile.mktemp()` (deprecated, race-prone) replaced
  with `mkstemp()` + cleanup.
- **`funclass_names.py` / `noreq.py`** — `tarfile.open(path, "r:zst")` only
  exists on Python 3.14+; both now fall back to `zstandard`.
- **`gext.py`** — `CSTVisitor` `leave_*` overrides renamed their parameter away
  from `original_node`, breaking keyword dispatch.
- **`nno.py`** — 40 diagnostics, all fixed: `lex_line()` was annotated
  `tuple[None]` while returning `(attrs, state)`; `search()` was annotated
  `tuple[None, bool] | None` while returning a 3-tuple (the `search_next()`
  caller unpacked three values); `Editor.draw()` declared `prompt: str | None`
  but only ever receives `tuple[str, str, int]`; plus `None`-unsafe
  debugger-snapshot access and `builtins.input` replacement.

Three `# ty: ignore` comments remain, each for a libcst stub limitation
(`leave_Comment` may return `RemovalSentinel` at runtime although the stub
declares `Comment`), and `builtins.input = cast(Any, ...)` in `nno.py`.
