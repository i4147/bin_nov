# `dh` reuse audit — root Python scripts

_Generated 2026-12-02 against `i4147/dh` @ `41f20bf` (v1.4.9), installed with `pip install git+https://github.com/i4147/dh.git`._

## TL;DR

| question | answer |
|---|---|
| root `.py` scripts scanned | **731** |
| scripts that import `dh` | **501** (69%) |
| `dh` public names (`__all__`) | **121** — 81 functions, 10 classes, 30 constants |
| `dh` names redefined locally somewhere | **28** (108 definition sites) |
| confirmed reimplementations of a `dh` helper | **77 sites in 69 files** (§3) |
| of those sites, file already had a `from dh import …` line | **70 / 77 (91%)** → mostly a one-line import swap |
| unused `dh` imports | **2** |

**Bottom line:** the root scripts are already a heavy `dh` consumer, but ~77 hand-rolled copies of `dh` helpers survive,
overwhelmingly `unique_path`, binary sniffing, `should_skip`, `fsz` and `get_sha256`. Because 90% of the offending
files already import `dh`, deleting the local copy and adding the name to the existing `from dh import (...)` line is
usually the whole fix — no new dependency, no call-site rewrite.

Method: `ast` scan of every root script + runtime introspection of the installed `dh`. Name collisions are exact;
"reimplementation" additionally requires a behavioural match (checked by reading every candidate body — the regex-only
hits were 60–75% false positives, e.g. `is_within` matched any function calling `relative_to`).

---

## 1. The `dh` surface actually in use

`dh` exports **121** names (81 functions, 10 classes, 30 constants). Usage across the 731 root scripts:

| rank | symbol | importing files |
|---|---|---|
| 1 | `atomic_write` | 607 |
| 2 | `MAX_WORKERS` | 315 |
| 3 | `fsz` | 146 |
| 4 | `SKIP_DIRS` | 111 |
| 5 | `cprint` | 42 |
| 6 | `gsz` | 37 |
| 7 | `get_files` | 35 |
| 8 | `mpf` | 26 |
| 9 | `runcmd` | 22 |
| 10 | `is_binary` | 20 |
| 11 | `unique_path` | 19 |

**85 of the 121 exports are never imported by any root script**, including some that duplicate local helpers:
`is_text_file`, `is_real_text`, `is_python_file`, `is_within`, `should_skip`, `walk_files`, `get_pyfiles`,
`get_sha256`, `normalize_filename`, `slugify`, `to_snake`, `to_camel`, `safe_delete`, `copy_dir`, `move_dir`,
`is_empty`, `is_git_repo`, `get_mime_type`, `is_image`, `remove_blank_lines`, plus the whole `Outcome`/`mpf` task API.

> The heavy hitters (`atomic_write`, `fsz`, `MAX_WORKERS`, `SKIP_DIRS`) are already consolidated. What remains
> is exactly the long tail below.

---

## 2. Exact name collisions (28 distinct `dh` names, 108 definition sites)

These are functions/classes in root scripts whose name is byte-identical to an exported `dh` callable. Same name does
**not** mean same behaviour — the third column is the verified verdict.

| `dh` name | local defs | verdict |
|---|---|---|
| `unique_path` | 21 | **true duplicate** — same intent; 16 are 1-arg drop-ins, 5 take `(dir, name)` |
| `walk_files` | 10 | mostly *different*: local ones are lazy `Iterator`/`os.DirEntry` generators; `dh.walk_files` returns `list[Path]`. Only `dupeguru.py:37` is close but it is streamed. |
| `get_installed_packages` | 8 | **mixed** — `piu.py:16` (`importlib.metadata`) returns `list[str]`, `dh` returns `dict[str, str]`; `ewhl2.py:61` shells out to `pip list`. Adopt `dh.get_installed_packages` and adapt the 2–3 call sites. |
| `should_skip` | 8 | **7 true duplicates** (`binarytools.py:83`, `extz.py:25`, `dduper.py:388`, `deduper.py:98`, `migrate_git.py:99`, `migrate_git_user.py:125`, `migrate_repos.py:99` all inline `path.name in SKIP_DIRS`); `colortools.py:75` is an unrelated no-op stub returning `False`. |
| `is_binary` | 7 | **true duplicate** — all are NUL-byte probes, which is exactly `dh.is_binary`'s content check (sans the extension table). |
| `worker` | 7 | **false positive** — translation-word workers (`ctrans.py:634`), task workers (`sql2json.py:364`), regex workers. Unrelated to `dh.worker`. |
| `is_python_file` | 6 | **true duplicate** — all check `.py` + shebang; `dh.is_python_file` additionally AST-parses extensionless files. |
| `cprint` | 5 | **near duplicate** — local ones are 4–8 line `print`/`isatty` wrappers; `dh.cprint` is Rich-based with `color`/`bg`/`bold`/… keywords. Behaviour-compatible for `cprint(msg, color="red")` but not for positional style args. |
| `get_files` | 5 | **not drop-in** — local signatures are `(root, exts)`, `(paths)`; `dh.get_files` is `(path, ext=None, nobinary=False, pyfiles=False, skip_dirs=None, dirs_only=False)`. |
| `is_text_file` | 4 | **true duplicate** — NUL/UTF-8 probe; `dh.is_text_file` adds `BINARY_EXT`/`TEXT_EXT` hints. |
| `read_lines` | 4 | **true duplicate** — `dh.read_lines(path, ke=True) -> list[str]`; local ones differ only in `keepends`. |
| `is_git_repo` | 3 | **true duplicate** — `.git` existence check. `dj2.py` has the same idea under `is_git_repo_simple`. |
| `atomic_write` | 2 | shadowing a *used* helper — check before deleting (`annot.py:4204`, `dduper.py:45`). |
| `colored` | 2 | **not drop-in** — local API is `(text, color=None, attrs=[...])` / `(text, fg, bg, attrs)`; `dh.colored` is keyword-only with `bg/bold/dim/…`. |
| `fsz` | 2 | **true duplicate** — `fast_compress.py:44`, `ll.py:57` (and 8 more size formatters under other names, §3). |
| `remove_blank_lines` | 2 | **not drop-in** — `delemp.py:81` is `remove_blank_lines(path, remove_spaces)` (file-oriented); `dh.remove_blank_lines(text)` takes `str`. `rmc_termux.py:85` is text-based → drop-in. |
| `Outcome` | 1 | `pyrun.py:37` — local dataclass; `dh.Outcome(index, item, result|error)` is the `mpf` result type. Same concept, different fields. |
| `format_time` | 1 | **not drop-in** — `list_dir.py:127` `format_time(ts, fmt)` formats a timestamp; `dh` formatting targets durations. |
| `get_installed_pkgs` | 1 | `reqtools.py:40` — alias of the above cluster. |
| `get_mime_type` | 1 | **true duplicate** — `mkstand.py:64` `mimetypes.guess_type` + a `.woff2`/`.woff` fallback; `dh.get_mime_type` returns `str | None`. |
| `get_pyfiles` | 1 | **true duplicate, weaker** — `re2regex.py:45` is `root.rglob("*.py")`; `dh.get_pyfiles` is shebang-aware. |
| `gsz` | 1 | `ll.py:22` — check before deleting. |
| `is_image` | 1 | **not drop-in** — `mkstand.py:57` takes a *URL*, not a path. |
| `is_within` | 1 | **true duplicate** — `srmc1.py:426` is character-for-character `dh.is_within`'s `relative_to`/`ValueError` logic. |
| `mpf` | 1 | **not drop-in** — `img2txt.py:26` is a 3-line joblib `Parallel` wrapper; `dh.mpf` returns `list[Outcome]`. |
| `normalize_filename` | 1 | **not drop-in** — `dupeguru_textual.py:79` returns `list[str]` (tokenisation); `dh.normalize_filename` returns `str`. |
| `runcmd` | 1 | **not drop-in** — `merger.py:14` returns `int`; `dh.runcmd` returns `tuple[int, str, str]`. |
| `to_snake` | 1 | **not drop-in** — `camel2snake.py:45` returns `str | None` and rejects dunders; `dh.to_snake` always returns `str`. |

---

## 3. Confirmed reimplementations worth deleting

77 sites in 69 files. "already imports `dh`" means the file has a `from dh import …` line today, so the fix is
**delete the local def + add one name to that import**.

### `dh.unique_path`

**21 reimplementations in 21 files** — every one is the same `stem_N.suffix` loop.

| file:line | local name | file already imports `dh` |
|---|---|---|
| `artools.py:111` | `unique_path` | yes |
| `binarytools.py:89` | `unique_path` | yes |
| `clipboard_tool.py:155` | `unique_path` | yes |
| `dirtools.py:105` | `unique_path` | yes |
| `dl.py:112` | `unique_path` | yes |
| `doctools.py:80` | `unique_path` | yes |
| `filename_translate_tool.py:72` | `unique_path` | yes |
| `fontconverter.py:64` | `unique_path` | yes |
| `htmltools.py:137` | `unique_path` | yes |
| `imgco.py:110` | `unique_path` | yes |
| `langtools.py:142` | `unique_path(directory, name)` | yes |
| `mergedic.py:56` | `unique_path` | yes |
| `mkt.py:246` | `unique_path(directory, base_name, ext)` | yes |
| `pret2.py:70` | `unique_path` | yes |
| `pycurl_downloader.py:36` | `unique_path(directory, name)` | yes |
| `pyget.py:537` | `unique_path` | yes |
| `python_bundle_tool.py:275` | `unique_path` | yes |
| `renametools.py:109` | `unique_path` | yes |
| `transliterate_fnames2.py:133` | `unique_path(path, reserved)` | **no** |
| `wheel_cleaner.py:151` | `unique_path(directory, name)` | **no** |
| `xm.py:88` | `unique_path` | yes |

16 are exact 1-arg drop-ins. The 5 multi-arg ones just do `dh.unique_path(dir / f"{base}{ext}")`.

### `dh.is_binary` / `dh.is_text_file`

**18 reimplementations in 18 files** — all read a head chunk and test for `b"\x00"` (several add a UTF-8 decode check,
which `dh.is_binary` also does, plus an extension table).

| file:line | local name | file already imports `dh` |
|---|---|---|
| `binarytools.py:128` | `is_binary_file` | yes |
| `bnn.py:58` | `is_text_file` | yes |
| `colortools.py:68` | `is_binary` | yes |
| `file_mover_tool.py:104` | `is_binary` | yes |
| `filefixer.py:457` | `is_binary_file` | yes |
| `fixshebang.py:125` | `sniff_binary` | yes |
| `line_endings_tool.py:31` | `is_binary` | yes |
| `migrate_git.py:90` | `is_probably_text_file` | yes |
| `migrate_repos.py:90` | `is_probably_text_file` | yes |
| `mkx.py:32` | `is_binary` | yes |
| `pysearch.py:104` | `is_binary` | yes |
| `pytokei.py:69` | `is_binary` | yes |
| `rlic.py:138` | `_is_binary` | yes |
| `stripper.py:156` | `is_valid_text_head` | yes |
| `textclean.py:100` | `is_binary` | yes |
| `translate_files.py:64` | `is_text_file` | yes |
| `wfreq.py:84` | `_is_binary` | yes |
| `xcolors.py:159` | `_is_binary` | yes |

Note `colortools.py:68` returns `True` on `OSError` while `dh.is_binary` returns `False` — check that caller.

### `dh.get_sha256`

**8 whole-file hashers in 8 files.** (`dh.get_sha256` uses 512 KiB chunks; local chunk sizes are 32 KiB–1 MiB — same
digest, so this is a pure dedupe.) Content-level hashers (`sha256_hex(content)`, AST/function hashes, `md5`, base64
digests, `xxhash`, phash/minhash/simhash, `ppdeep`) were **excluded as not equivalent**.

| file:line | local name | file already imports `dh` |
|---|---|---|
| `compare_files_dirs.py:74` | `_sha256_file` | yes |
| `dupeguru_textual.py:69` | `compute_file_hash` | yes |
| `file_mover_tool.py:111` | `sha256_of` | yes |
| `pkgtools2.py:119` | `sha256_file` | yes |
| `pydiff.py:18` | `file_hash` | yes |
| `pyfslint.py:102` | `_file_hash` | **no** |
| `update_record.py:42` | `hash_file` | **no** |
| `xcompress.py:256` | `sha256_file` | yes |

(`pkgtools2.py:119` and `pyfslint.py:102` swallow `OSError` and return `None`; `dh.get_sha256` raises. Check callers.)

### `dh.should_skip`

**7 reimplementations in 7 files.** `dh.should_skip` is `path.is_symlink() or not SKIP_DIRS.isdisjoint(path.parts)`.

| file:line | local name | file already imports `dh` |
|---|---|---|
| `binarytools.py:83` | `should_skip` | yes |
| `dduper.py:388` | `should_skip_dir` | yes |
| `deduper.py:98` | `should_skip_dir` | yes |
| `extz.py:25` | `should_skip` | yes |
| `migrate_git.py:99` | `should_skip_dir` | yes |
| `migrate_git_user.py:125` | `should_skip_dir` | yes |
| `migrate_repos.py:99` | `should_skip_dir` | yes |

All seven take a `Path`/`str` and check against `SKIP_DIRS`; the three `*_dir` variants take a bare **name** `str`, so
they need `dh.should_skip` only after wrapping (`skip_dir(name) ⇔ name in SKIP_DIRS`).
`deduplicate_python.py:260`, `furls.py:61`, `xembed.py:174`, `move_pkg_files.py:173`, `ocr_ready.py:183`,
`pnr2.py:39`, `spl.py:485`, `symlink_so.py:18` use their own skip sets — **not** `SKIP_DIRS`-based, leave them.

### `dh.is_python_file`

**6 reimplementations in 6 files.**

| file:line | local name | file already imports `dh` |
|---|---|---|
| `felormc.py:92` | `is_python_file` | yes |
| `grmc.py:430` | `is_python_file` | yes |
| `py_clean.py:443` | `is_python_file` | yes |
| `rmc3.py:670` | `is_python_file` | yes |
| `rmc_termux.py:273` | `is_python_file` | yes |
| `yap2.py:66` | `is_python_file` | yes |

`yap2.py` takes an extra `include_exts` tuple and `py_clean.py` uses a local `SUPPORTED_EXT` — those two are
wider than `.py`; the other four are `.py` + shebang, i.e. a subset of `dh.is_python_file`.

### `dh.fsz`

**10 reimplementations in 10 files** — all do base-1024 with a `B/KB/MB/GB` tuple. Output differs: `dh.fsz` is
`f"{n:.1f} {unit}"` (and `rounded=True` gives `f"{n:.0f} {unit}"`), while several locals use 2 decimals.

| file:line | local name | file already imports `dh` |
|---|---|---|
| `dirtools.py:53` | `human_size` | yes |
| `fast_compress.py:44` | `fsz` | yes |
| `gsz.py:29` | `human_size` | yes |
| `ncdu.py:68` | `fmt_size` | yes |
| `pyget.py:51` | `fmt_size` | yes |
| `python_downloader.py:45` | `fmt_size` | yes |
| `reformat_txt.py:695` | `human_size` | yes |
| `sorted_pkgs.py:21` | `human_size` | yes |
| `vidsize.py:191` | `human_size` | yes |
| `ll.py:57` | `fsz` | **no** |

### `dh.is_within`

**3 reimplementations in 3 files.**

| file:line | local name | file already imports `dh` |
|---|---|---|
| `deduper.py:438` | `file_is_under_base` | yes |
| `srmc1.py:426` | `is_within` | yes |
| `xembed.py:157` | `safe_relative_to` | yes |

Only `srmc1.py:426` is identical. `deduper.py:438` catches `OSError` instead of `ValueError` and resolves first.
`xembed.py:157` is a *path-returning* helper (`relative_to(walk_up=True)`), not a predicate — leave it.
The other 23 `relative_to` hits (`display_path`, `relpath`, `_rel`, …) are relative-path formatters — **not**
equivalents.

### `dh.get_pyfiles`

| file:line | local name | file already imports `dh` |
|---|---|---|
| `re2regex.py:45` | `get_pyfiles` | yes |

`re2regex.py:45` is `rglob("*.py")` — `dh.get_pyfiles` additionally finds extensionless shebang scripts. Strict
improvement. `mkpik.py:34` and `dup_detector.py:39` use a different contract (single-file passthrough / excludes
`utils.py`) — leave them.

### `dh.is_git_repo`

| file:line | local name | file already imports `dh` |
|---|---|---|
| `clean_gitignore_github.py:19` | `is_git_repo` | yes |
| `git_squash_n.py:49` | `is_git_repo` | **no** |
| `nr.py:208` | `is_git_repo` | **no** |

`git_squash_n.py:49` shells out to `git rev-parse`; `nr.py:208` is `(cwd / ".git").exists()` — `dh.is_git_repo`
resolves and requires `.git` to be a **directory** (so it is stricter for worktrees/submodules).

---

## 4. Unused `dh` imports (2)

| file | symbol |
|---|---|
| `dt2.py` | `atomic_write` |
| `file_mover_tool.py` | `SKIP_DIRS` |

Both pass `ty` because unused imports are not errors; they are dead weight from a refactor.

---

## 5. Suggested order of work

1. **`unique_path` × 21** — highest count, lowest risk, 19 of 21 files already `import dh`.
2. **`should_skip` × 7** — the local copies *re-import `SKIP_DIRS` inside the function body*, so they exist purely
   because `dh.should_skip` was not known.
3. **`is_python_file` × 6**, **`is_within` × 1**, **`get_pyfiles` × 1**, **`is_git_repo` × 3** — small, mechanical.
4. **`fsz` × 10** — cheap but changes displayed output (`1.00 MB` → `1.0 MB`); decide if that is acceptable
   (or pass through `dh.fsz(x, rounded=True)`).
5. **`is_binary` × 17**, **`get_sha256` × 8** — mechanical, but `colortools.py:68`, `pkgtools2.py:119`,
   `pyfslint.py:102` change error behaviour on `OSError`; check callers.
6. **Leave alone:** `worker` × 7 (unrelated), `cprint`/`colored` positional-style callers, `runcmd`, `mpf`,
   `normalize_filename`, `to_snake`, `format_time`, `is_image`, `get_files`, `walk_files`, `Outcome`.

Doing 1–3 removes **38** local helpers with essentially zero behaviour change.

---

## 6. Reproducing

```bash
python -m venv /tmp/dhvenv
/tmp/dhvenv/bin/pip install git+https://github.com/i4147/dh.git loguru rich tqdm pyyaml
/tmp/dhvenv/bin/python - <<'PY'
import ast, pathlib, dh
names = {n for n in dh.__all__ if callable(getattr(dh, n, None))}
hits = {}
for p in sorted(pathlib.Path('.').glob('*.py')):
    tree = ast.parse(p.read_text(encoding='utf-8', errors='ignore'))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name in names:
            hits.setdefault(node.name, []).append(f"{p.name}:{node.lineno}")
for name, where in sorted(hits.items(), key=lambda kv: -len(kv[1])):
    print(f"{name:24} {len(where):3}  {', '.join(where[:4])}")
PY
```

Note: the audit venv needs `dh`'s runtime deps (`rich`, `tqdm`, `loguru`, `pyyaml`); `ty`'s `import-not-found` rule is
`ignore` in `ty.toml`, so a missing dep does not surface during type checking.
