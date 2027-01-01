#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement apply_tspack.py as a stdlib-only, argument-less migration script that applies a fixed table of exact old-to-new text replacements to named Python scripts in the user's home bin directory, converting their tree-sitter language and parser setup to prefer the tspack bridge with fallback to the per-language grammar packages.

## Goal
The user keeps a corpus of CLI scripts directly under Path.home() / "bin" (constant ROOT). Historically each script imported a tree_sitter_<lang> binding and built its Parser from Language(<binding>.language()). This one-shot tool rewrites those scripts in place so parser construction first tries the tspack bridge (tspack.get_language(name) for language objects, tspack.get_parser(name) for ready parsers) and falls back to the original binding only on ImportError or LookupError; a few sites additionally catch NameError where the fallback import may be unbound. Input: none, the edit table is embedded module data. Output: rewritten files (full-content overwrite via Path.write_text, default platform encoding) plus a stdout report. Exit 0 when every edit's search text occurred exactly once; exit 1 otherwise.

## Interface
- No argparse and no CLI arguments. . Imports only pathlib (Path) and sys. No __future__ import.
- ROOT: Path equal to the home bin directory.
- EX_FAMILY_OLD / EX_FAMILY_NEW: the shared replacement pair used for the ex-family scripts (a module-level parser-construction block).
- EDITS: dict built at import time mapping a relative script filename to an ordered list of (old, new) exact-string pairs; iteration follows definition order.
- main() -> int; entry point sys.exit(main()) guarded by if __name__ == "__main__".

## Behavior & Invariants
Core loop: for each file in EDITS order, read the file text once; for each numbered (old, new) pair, count occurrences of old in the working text; when the count is not exactly 1, record the failure line "relpath edit#i: old text found N times" (N is the actual count, 0 included) and leave that edit unapplied without aborting the file or the run; when it is exactly 1, splice in new. After all pairs for a file, re-read the file from disk and write back the transformed text only when it differs from the fresh read (a run applying zero edits writes nothing). Failure isolation is absolute: a count mismatch never corrupts a file, later edits in the same file still apply, and the file is still written when any other edit succeeded.
Report: print "changed: N files", then "  ok  {relpath}" per changed file in EDITS order; when failures exist, print "FAILED:" followed by "  !!  {failure line}" per failure; return 1 when any failure exists, else 0.
Idempotence: the old blocks contain the pre-migration direct-binding code, so on an already-migrated tree every count becomes 0, every edit is reported failed, and no file is modified.
Strictly sequential; no threads, subprocesses, or atomic staging (plain write_text overwrite). Comparison and replacement are exact-string only; never regex.
Edit table: 34 target files, 52 edits. Uniform replacement shape at every grammar site: try import tspack; language = tspack.get_language(NAME) (or parser = tspack.get_parser(NAME)); except (ImportError, LookupError) - optionally plus NameError - fall back to the original binding import and Language(<binding>.language()) construction. Per file:
- ex_comments.py, ex_ex.py, ex_func.py, eximports2.py: one edit each, the shared EX_FAMILY pair (module-level tree_sitter_python import plus Parser construction replaced by the tspack-first block).
- ex_imports.py: one edit rewriting the import block (drop the tree_sitter_python import, keep the dh import, keep the OUTPUT_DIR constant after the imports) and the parser init.
- eximports.py: two edits; drop the tree_sitter_python import from the import block; rewrite _make_parser to return tspack.get_parser("python") with the binding fallback.
- armc.py: two edits; the import block, and the PY_LANGUAGE constant becomes a tspack get_language("python") try/except.
- cext.py: two edits; the HAS_TREE_SITTER try/except gains an inner tspack branch before giving up; the parser-construction block tries tspack.get_language("python") first.
- cleanbash.py: one edit; BASH_LANGUAGE via tspack "bash".
- cleanjsts.py: two edits; the javascript/typescript binding imports are replaced by importlib; the three module-level language constants become helper functions _tspack_language(name), _binding_language(module_name, factory_name) and _resolve_language(tspack_name, module_name, factory_name), with the constants resolved through _resolve_language for javascript, typescript (factory language_typescript) and tsx (factory language_tsx).
- cleanlua.py: one edit; LUA_LANGUAGE via tspack "lua".
- cleanrs.py: two edits; the import guard tries tspack first and the install hint becomes tree-sitter plus tspack; RustCommentStripper's init uses tspack.get_language("rust") catching (ImportError, LookupError, NameError).
- cleantoml.py: one edit; the lazy _get_parser builds via tspack.get_language("toml") before trying tree_sitter_toml.
- cleants2.py: one edit; _load_language tries tspack.get_language of the module name with the tree_sitter_ prefix removed and caches the result before the importlib fallback.
- cleanvim.py: two edits; the import block; VimCommentRemover init via tspack "vim".
- deduper.py: two edits; TREE_SITTER_AVAILABLE gains an inner tspack branch; extract_with_tree_sitter builds its parser via tspack.get_parser("python").
- deduplicate_python.py: two edits; the same availability pattern; extract_with_tree_sitter tries tspack.get_parser("python") with a fallback that imports Language locally.
- deduptools.py: three edits; the requirements hint text; _ts_make_parser via tspack.get_parser("python"); the missing-dependency error message text.
- drmc.py: two edits; backend_tree_sitter tries tspack.get_parser("python") while keeping the old Parser(lang) with TypeError fallback to set_language; the backend-selection import guard accepts tspack and its message becomes tree-sitter plus tspack or tree-sitter-python.
- fmt_toml.py: one edit; init_tree_sitter tries tspack.get_language("toml") first, then the shared-library Language path, then tree_sitter_toml, with the error hint mentioning tspack.
- format_svg.py: one edit; build_parser tries tspack.get_language("xml") before tree_sitter_xml.
- grmc.py: two edits; the HAS_TREESITTER guard tries tspack first (the failure branch also binds a tspack placeholder name); the parser line uses tspack.get_language("python") catching (ImportError, LookupError, NameError).
- htmlformat.py: two edits; the import guard tries tspack first with the install hint updated; the class init resolves HTML_LANGUAGE via tspack "html" catching NameError as well.
- importtools.py: two edits; the requirements comment; cmd_find_py2's import block builds the parser via tspack.get_parser("python") and its error message lists tspack or tree-sitter plus tree-sitter-python.
- luaeval.py: one edit; make_parser via tspack.get_parser("lua").
- pyextract.py: two edits; the HAS_TS guard gains an inner tspack branch; the cached _get_ts_parser returns tspack.get_parser("python") before the binding path.
- pyfmt.py: one edit; the class init resolves the html language via tspack with the tree_sitter_html fallback (the RuntimeError-on-missing-imports branch is restructured accordingly).
- rename_html_by_title.py: two edits; TREE_SITTER_AVAILABLE now imports tree_sitter explicitly; _init_parser builds the parser from tspack.get_language("html") or the tree_sitter_html binding inside the existing try/except.
- rmc-ts.py: one edit; the cached ts_parser factory returns tspack.get_parser("python").
- rmc3.py: three edits; the error-hint table entry; the cached tree_sitter_parser factory via tspack; the backend availability check becomes true when either the (tree_sitter, tspack) or the (tree_sitter, tree_sitter_python) module pair is importable via find_spec.
- rmcomdocs.py: one edit; the import guard tries tspack first and exits with status 2 and the updated hint only when both paths fail; _LANGUAGE comes from tspack.get_language("python") catching (ImportError, LookupError, NameError).
- rmcts.py: two edits; the import block drops the tree_sitter_python import; the lazy get_parser uses tspack.get_parser("python").
- syntax_triage_tool.py: one edit; parser setup via tspack.get_parser("lua") with the missing-dependency message updated.
- unnotate.py: one edit; PY_LANGUAGE prefers tspack.get_language("python"), then tree_sitter_languages.get_language, with both failure messages updated to mention tspack.
- annotate.py: one edit; the remove mode's parser-import guard message and the _PY_LANGUAGE resolution (tspack first, then tree_sitter_languages) with updated messages.
- webclean.py: one edit; the language loader first maps html, css, js, and ts (typescript or tsx) to tspack names and only falls back to the per-binding branches when tspack yields nothing (unknown languages still raise ValueError).
- zshfmt.py: two edits; the import guard tries tspack first with the hint updated; ZSH_LANGUAGE via tspack "zsh" catching NameError.

## Constraints
Stdlib-only (pathlib, sys). Deterministic and offline. Exact-match editing only. Keep plain full-content write_text (no temp-plus-rename). read_text and write_text use the default encoding with no explicit encoding argument.

## Known Issues
A missing or unreadable target file raises an unhandled exception and aborts the entire run with a traceback, contradicting the report-and-skip intent for mismatched edits. Specified behavior: treat it like a failed edit (record a failure naming the file) and continue with the remaining files.

## Spec Gaps
The exact old/new payload strings are embedded data and this spec characterizes rather than enumerates them; a faithful re-implementation must derive each search block from the pre-migration tree-sitter setup of the corresponding target script and the replacement shape described above, including the exact catch tuples, helper names, and updated message texts. Per-site syntax details (indentation, untouched surrounding lines) cannot be pinned without that corpus.
"""

from pathlib import Path
import sys


ROOT = Path.home() / "bin"

# Shared pattern for the ex_* family (module-level parser construction).
EX_FAMILY_OLD = """import tree_sitter_python as tsp
from tree_sitter import Language, Parser, Tree

parser = Parser()
parser.language = Language(tsp.language())"""
EX_FAMILY_NEW = """from tree_sitter import Language, Parser, Tree

try:
    import tspack

    _LANGUAGE = tspack.get_language("python")
except (ImportError, LookupError):
    import tree_sitter_python as tsp

    _LANGUAGE = Language(tsp.language())

parser = Parser()
parser.language = _LANGUAGE"""

EDITS = {}

# ---------------------------------------------------------------- ex_* family
for name in ("ex_comments.py", "ex_ex.py", "ex_func.py", "eximports2.py"):
    EDITS[f"{name}"] = [(EX_FAMILY_OLD, EX_FAMILY_NEW)]
# ------------------------------------------------------------------ ex_imports
EDITS["ex_imports.py"] = [
    (
        """import tree_sitter_python as tsp
from dh import get_files, mpf, unique_path
from tree_sitter import Language, Parser

OUTPUT_DIR = Path.home() / "tmp" / "output"
parser = Parser()
parser.language = Language(tsp.language())""",
        """from dh import get_files, mpf, unique_path
from tree_sitter import Language, Parser
try:
    import tspack

    _LANGUAGE = tspack.get_language("python")
except (ImportError, LookupError):
    import tree_sitter_python as tsp

    _LANGUAGE = Language(tsp.language())

OUTPUT_DIR = Path.home() / "tmp" / "output"
parser = Parser()
parser.language = _LANGUAGE""",
    )
]

# -------------------------------------------------------------------- eximports
EDITS["eximports.py"] = [
    (
        """import tree_sitter_python as tsp
from loguru import logger
from tree_sitter import Language, Parser""",
        """from loguru import logger
from tree_sitter import Language, Parser""",
    ),
    (
        """def _make_parser() -> Parser:
    parser: Parser = Parser()
    parser.language = Language(tsp.language())
    return parser""",
        """def _make_parser() -> Parser:
    try:
        import tspack

        return tspack.get_parser("python")
    except (ImportError, LookupError):
        import tree_sitter_python as tsp

        parser: Parser = Parser()
        parser.language = Language(tsp.language())
        return parser""",
    ),
]

# ------------------------------------------------------------------------ armc
EDITS["armc.py"] = [
    (
        """import tree_sitter_python as tspython
from loguru import logger
from tree_sitter import Language, Parser""",
        """from loguru import logger
from tree_sitter import Language, Parser""",
    ),
    (
        "PY_LANGUAGE = Language(tspython.language())",
        """try:
    import tspack

    PY_LANGUAGE = tspack.get_language("python")
except (ImportError, LookupError):
    import tree_sitter_python as tspython

    PY_LANGUAGE = Language(tspython.language())""",
    ),
]

# ----------------------------------------------------------------------- cext
EDITS["cext.py"] = [
    (
        """try:
    import tree_sitter
    import tree_sitter_python as tspython

    HAS_TREE_SITTER: bool = True
except ImportError:
    HAS_TREE_SITTER = False""",
        """try:
    import tree_sitter
    import tree_sitter_python as tspython

    HAS_TREE_SITTER: bool = True
except ImportError:
    try:
        import tree_sitter
        import tspack

        HAS_TREE_SITTER: bool = True
    except ImportError:
        HAS_TREE_SITTER = False""",
    ),
    (
        """    try:
        py_language = tree_sitter.Language(tspython.language())
        parser = tree_sitter.Parser(py_language)""",
        """    try:
        try:
            import tspack

            py_language = tspack.get_language("python")
        except (ImportError, LookupError):
            py_language = tree_sitter.Language(tspython.language())
        parser = tree_sitter.Parser(py_language)""",
    ),
]

# ------------------------------------------------------------------ cleanbash
EDITS["cleanbash.py"] = [
    (
        """import tree_sitter_bash
from tree_sitter import Language, Node, Parser

BASH_LANGUAGE: Language = Language(tree_sitter_bash.language())""",
        """from tree_sitter import Language, Node, Parser

try:
    import tspack

    BASH_LANGUAGE: Language = tspack.get_language("bash")
except (ImportError, LookupError):
    import tree_sitter_bash

    BASH_LANGUAGE: Language = Language(tree_sitter_bash.language())""",
    )
]

# ----------------------------------------------------------------- cleanjsts
EDITS["cleanjsts.py"] = [
    (
        """import tree_sitter
import tree_sitter_javascript
import tree_sitter_typescript
from loguru import logger
from tree_sitter import Language, Parser""",
        """import importlib

import tree_sitter
from loguru import logger
from tree_sitter import Language, Parser""",
    ),
    (
        """_JS_LANGUAGE: Final[Language] = Language(tree_sitter_javascript.language())
_TS_LANGUAGE: Final[Language] = Language(tree_sitter_typescript.language_typescript())
_TSX_LANGUAGE: Final[Language] = Language(tree_sitter_typescript.language_tsx())""",
        """def _tspack_language(name: str) -> Language | None:
    try:
        import tspack

        return tspack.get_language(name)
    except (ImportError, LookupError):
        return None


def _binding_language(module_name: str, factory_name: str = "language") -> Language:
    module = importlib.import_module(module_name)
    return Language(getattr(module, factory_name)())


def _resolve_language(tspack_name: str, module_name: str, factory_name: str = "language") -> Language:
    lang = _tspack_language(tspack_name)
    return lang if lang is not None else _binding_language(module_name, factory_name)


_JS_LANGUAGE: Final[Language] = _resolve_language("javascript", "tree_sitter_javascript")
_TS_LANGUAGE: Final[Language] = _resolve_language("typescript", "tree_sitter_typescript", "language_typescript")
_TSX_LANGUAGE: Final[Language] = _resolve_language("tsx", "tree_sitter_typescript", "language_tsx")""",
    ),
]

# ------------------------------------------------------------------ cleanlua
EDITS["cleanlua.py"] = [
    (
        """import tree_sitter_lua
from loguru import logger
from tree_sitter import Language, Node, Parser

LUA_LANGUAGE: Language = Language(tree_sitter_lua.language())""",
        """from loguru import logger
from tree_sitter import Language, Node, Parser

try:
    import tspack

    LUA_LANGUAGE: Language = tspack.get_language("lua")
except (ImportError, LookupError):
    import tree_sitter_lua

    LUA_LANGUAGE: Language = Language(tree_sitter_lua.language())""",
    )
]

# ------------------------------------------------------------------- cleanrs
EDITS["cleanrs.py"] = [
    (
        """try:
    import tree_sitter_rust
    from tree_sitter import Language, Parser

    TREE_SITTER_AVAILABLE = True
except ImportError:
    TREE_SITTER_AVAILABLE = False
    print("Error: tree-sitter and tree-sitter-rust are required.")
    print("Install with: pip install tree-sitter tree-sitter-rust")
    sys.exit(1)""",
        """try:
    from tree_sitter import Language, Parser

    try:
        import tspack
    except ImportError:
        import tree_sitter_rust
    TREE_SITTER_AVAILABLE = True
except ImportError:
    TREE_SITTER_AVAILABLE = False
    print("Error: tree-sitter and (tspack or tree-sitter-rust) are required.")
    print("Install with: pip install tree-sitter tspack")
    sys.exit(1)""",
    ),
    (
        """class RustCommentStripper:
    def __init__(self):
        self.language = Language(tree_sitter_rust.language())""",
        """class RustCommentStripper:
    def __init__(self):
        try:
            self.language = tspack.get_language("rust")
        except (ImportError, LookupError, NameError):
            self.language = Language(tree_sitter_rust.language())""",
    ),
]

# ----------------------------------------------------------------- cleantoml
EDITS["cleantoml.py"] = [
    (
        """def _get_parser() -> Any:
    global _parser
    if _parser is None:
        import tree_sitter_toml as tstoml  # type: ignore[import-untyped]
        from tree_sitter import Language  # type: ignore[import-untyped]
        from tree_sitter import Parser

        _parser = Parser(Language(tstoml.language()))
    return _parser""",
        """def _get_parser() -> Any:
    global _parser
    if _parser is None:
        from tree_sitter import Language  # type: ignore[import-untyped]
        from tree_sitter import Parser

        try:
            import tspack

            _parser = Parser(tspack.get_language("toml"))
        except (ImportError, LookupError):
            import tree_sitter_toml as tstoml  # type: ignore[import-untyped]

            _parser = Parser(Language(tstoml.language()))
    return _parser""",
    )
]

# ----------------------------------------------------------------- cleants2
EDITS["cleants2.py"] = [
    (
        """    def _load_language(self, module_name: str) -> Language | None:
        if module_name in self._language_cache:
            return self._language_cache[module_name]
        try:
            module = importlib.import_module(module_name)""",
        """    def _load_language(self, module_name: str) -> Language | None:
        if module_name in self._language_cache:
            return self._language_cache[module_name]
        try:
            import tspack

            language = tspack.get_language(module_name.removeprefix("tree_sitter_"))
            self._language_cache[module_name] = language
            return language
        except (ImportError, LookupError):
            pass
        try:
            module = importlib.import_module(module_name)""",
    )
]

# ------------------------------------------------------------------ cleanvim
EDITS["cleanvim.py"] = [
    (
        """import tree_sitter_vim
from tree_sitter import Language, Node, Parser""",
        """from tree_sitter import Language, Node, Parser""",
    ),
    (
        """class VimCommentRemover:
    def __init__(self):
        self.parser = Parser()
        language = Language(tree_sitter_vim.language())
        self.parser.language = language""",
        """class VimCommentRemover:
    def __init__(self):
        self.parser = Parser()
        try:
            import tspack

            language = tspack.get_language("vim")
        except (ImportError, LookupError):
            import tree_sitter_vim

            language = Language(tree_sitter_vim.language())
        self.parser.language = language""",
    ),
]

# ------------------------------------------------------------------- deduper
EDITS["deduper.py"] = [
    (
        """try:
    import tree_sitter_python
    from tree_sitter import Language, Parser

    TREE_SITTER_AVAILABLE = True
except Exception:
    TREE_SITTER_AVAILABLE = False""",
        """try:
    import tree_sitter_python
    from tree_sitter import Language, Parser

    TREE_SITTER_AVAILABLE = True
except Exception:
    try:
        import tspack

        TREE_SITTER_AVAILABLE = True
    except Exception:
        TREE_SITTER_AVAILABLE = False""",
    ),
    (
        """def extract_with_tree_sitter(code: str):
    if not TREE_SITTER_AVAILABLE:
        return extract_with_ast(code)
    try:
        parser = Parser()
        lang = tree_sitter_python.language()
        try:
            parser.language = Language(lang)
        except AttributeError:
            parser.language = lang
        parser.parse(code.encode("utf-8"))""",
        """def extract_with_tree_sitter(code: str):
    if not TREE_SITTER_AVAILABLE:
        return extract_with_ast(code)
    try:
        try:
            import tspack

            parser = tspack.get_parser("python")
        except (ImportError, LookupError):
            parser = Parser()
            lang = tree_sitter_python.language()
            try:
                parser.language = Language(lang)
            except AttributeError:
                parser.language = lang
        parser.parse(code.encode("utf-8"))""",
    ),
]

# --------------------------------------------------------- deduplicate_python
EDITS["deduplicate_python.py"] = [
    (
        """try:
    import tree_sitter_python
    from tree_sitter import Parser

    TREE_SITTER_AVAILABLE = True
except Exception:
    TREE_SITTER_AVAILABLE = False""",
        """try:
    import tree_sitter_python
    from tree_sitter import Parser

    TREE_SITTER_AVAILABLE = True
except Exception:
    try:
        import tspack

        TREE_SITTER_AVAILABLE = True
    except Exception:
        TREE_SITTER_AVAILABLE = False""",
    ),
    (
        """def extract_with_tree_sitter(code: str):
    objects = []
    try:
        parser = Parser()
        parser.language = Language(tree_sitter_python.language())
        tree = parser.parse(code.encode("utf-8"))""",
        """def extract_with_tree_sitter(code: str):
    objects = []
    try:
        try:
            import tspack

            parser = tspack.get_parser("python")
        except (ImportError, LookupError):
            from tree_sitter import Language

            parser = Parser()
            parser.language = Language(tree_sitter_python.language())
        tree = parser.parse(code.encode("utf-8"))""",
    ),
]

# ----------------------------------------------------------------- deduptools
EDITS["deduptools.py"] = [
    (
        "`ts` additionally requires: tree_sitter, tree_sitter_python",
        "`ts` additionally requires: tree_sitter, tspack (or tree_sitter_python)",
    ),
    (
        """def _ts_make_parser():
    import tree_sitter_python as tsp  # type: ignore
    from tree_sitter import Language, Parser  # type: ignore

    parser = Parser()
    parser.language = Language(tsp.language())
    return parser""",
        """def _ts_make_parser():
    try:
        import tspack

        return tspack.get_parser("python")
    except (ImportError, LookupError):
        import tree_sitter_python as tsp  # type: ignore
        from tree_sitter import Language, Parser  # type: ignore

        parser = Parser()
        parser.language = Language(tsp.language())
        return parser""",
    ),
    (
        'print(f"`ts` subcommand requires tree_sitter + tree_sitter_python: {e}", file=sys.stderr)',
        'print(f"`ts` subcommand requires tree_sitter + (tspack or tree_sitter_python): {e}", file=sys.stderr)',
    ),
]

# ----------------------------------------------------------------------- drmc
EDITS["drmc.py"] = [
    (
        """def backend_tree_sitter(source: str, opts: Options) -> Stripped:
    import tree_sitter_python as tspy
    from tree_sitter import Language, Parser

    lang = Language(tspy.language())
    try:
        parser = Parser(lang)
    except TypeError:
        parser = Parser()
        parser.set_language(lang)""",
        """def backend_tree_sitter(source: str, opts: Options) -> Stripped:
    from tree_sitter import Language, Parser

    try:
        import tspack

        parser = tspack.get_parser("python")
    except (ImportError, LookupError):
        import tree_sitter_python as tspy

        lang = Language(tspy.language())
        try:
            parser = Parser(lang)
        except TypeError:
            parser = Parser()
            parser.set_language(lang)""",
    ),
    (
        """    elif name == "tree-sitter":
        try:
            import tree_sitter
            import tree_sitter_python
        except ImportError as exc:
            msg = "tree-sitter not installed: pip install tree-sitter tree-sitter-python"
            raise SystemExit(msg) from exc""",
        """    elif name == "tree-sitter":
        try:
            import tree_sitter

            try:
                import tspack  # noqa: F401
            except ImportError:
                import tree_sitter_python  # noqa: F401
        except ImportError as exc:
            msg = "tree-sitter not installed: pip install tree-sitter (tspack or tree-sitter-python)"
            raise SystemExit(msg) from exc""",
    ),
]

# ------------------------------------------------------------------- fmt_toml
EDITS["fmt_toml.py"] = [
    (
        """def init_tree_sitter() -> None:
    from tree_sitter import Language

    global TOML_LANGUAGE
    try:
        TOML_LANGUAGE = Language("build/my-languages.so", "toml")
    except:
        try:
            import tree_sitter_toml

            TOML_LANGUAGE = tree_sitter_toml.language()
        except ImportError:
            msg = "tree-sitter-toml not found. Install with: pip install tree-sitter-toml"
            raise ImportError(msg)""",
        """def init_tree_sitter() -> None:
    from tree_sitter import Language

    global TOML_LANGUAGE
    try:
        import tspack

        TOML_LANGUAGE = tspack.get_language("toml")
        return
    except (ImportError, LookupError):
        pass
    try:
        TOML_LANGUAGE = Language("build/my-languages.so", "toml")
    except:
        try:
            import tree_sitter_toml

            TOML_LANGUAGE = tree_sitter_toml.language()
        except ImportError:
            msg = "tree-sitter-toml not found. Install with: pip install tree-sitter-toml (or tspack)"
            raise ImportError(msg)""",
    )
]

# ----------------------------------------------------------------- format_svg
EDITS["format_svg.py"] = [
    (
        """def build_parser() -> Parser:
    import tree_sitter_xml
    from tree_sitter import Language, Parser

    lang = Language(tree_sitter_xml.language_xml())
    parser = Parser(lang)
    return parser""",
        """def build_parser() -> Parser:
    from tree_sitter import Language, Parser

    try:
        import tspack

        lang = tspack.get_language("xml")
    except (ImportError, LookupError):
        import tree_sitter_xml

        lang = Language(tree_sitter_xml.language_xml())
    parser = Parser(lang)
    return parser""",
    )
]

# ----------------------------------------------------------------------- grmc
EDITS["grmc.py"] = [
    (
        """try:
    import tree_sitter_python as tspython
    from tree_sitter import Language, Parser

    HAS_TREESITTER = True
except ImportError:
    Parser: Any = None
    Language: Any = None
    tspython: Any = None""",
        """try:
    from tree_sitter import Language, Parser

    try:
        import tspack
    except ImportError:
        import tree_sitter_python as tspython
    HAS_TREESITTER = True
except ImportError:
    Parser: Any = None
    Language: Any = None
    tspython: Any = None
    tspack: Any = None""",
    ),
    (
        "    parser = Parser(Language(tspython.language()))",
        """    try:
        lang = tspack.get_language("python")
    except (ImportError, LookupError, NameError):
        lang = Language(tspython.language())
    parser = Parser(lang)""",
    ),
]

# ----------------------------------------------------------------- htmlformat
EDITS["htmlformat.py"] = [
    (
        """try:
    import tree_sitter_html as ts_html
    from tree_sitter import Language, Node, Parser
except ImportError:
    print("Error: Required packages not installed.", file=sys.stderr)
    print("Install with: pip install tree-sitter tree-sitter-html", file=sys.stderr)
    sys.exit(1)""",
        """try:
    import tspack
    from tree_sitter import Language, Node, Parser
except ImportError:
    try:
        import tree_sitter_html as ts_html
        from tree_sitter import Language, Node, Parser
    except ImportError:
        print("Error: Required packages not installed.", file=sys.stderr)
        print("Install with: pip install tree-sitter tspack (or tree-sitter-html)", file=sys.stderr)
        sys.exit(1)""",
    ),
    (
        """    def __init__(self):
        try:
            self.HTML_LANGUAGE = Language(ts_html.language())
            self.parser = Parser(self.HTML_LANGUAGE)""",
        """    def __init__(self):
        try:
            try:
                self.HTML_LANGUAGE = tspack.get_language("html")
            except (ImportError, LookupError, NameError):
                self.HTML_LANGUAGE = Language(ts_html.language())
            self.parser = Parser(self.HTML_LANGUAGE)""",
    ),
]

# ---------------------------------------------------------------- importtools
EDITS["importtools.py"] = [
    (
        "tree_sitter tree_sitter_python rapidfuzz # for find-py2",
        "tspack (or tree_sitter + tree_sitter_python) rapidfuzz # for find-py2",
    ),
    (
        """def cmd_find_py2(ns: argparse.Namespace) -> int:
    try:
        import tree_sitter_python as tsp
        from rapidfuzz import fuzz
        from tree_sitter import Language, Parser
    except ImportError as exc:
        LOG.error(f"find-py2 needs tree_sitter, tree_sitter_python, rapidfuzz: {exc}")
        return 2

    root: Path = ns.directory.resolve()
    parser = Parser()
    parser.language = Language(tsp.language())""",
        """def cmd_find_py2(ns: argparse.Namespace) -> int:
    try:
        from rapidfuzz import fuzz
        from tree_sitter import Language, Parser

        try:
            import tspack

            parser = tspack.get_parser("python")
        except (ImportError, LookupError):
            import tree_sitter_python as tsp

            parser = Parser()
            parser.language = Language(tsp.language())
    except ImportError as exc:
        LOG.error(f"find-py2 needs tspack (or tree_sitter + tree_sitter_python) and rapidfuzz: {exc}")
        return 2

    root: Path = ns.directory.resolve()""",
    ),
]

# -------------------------------------------------------------------- luaeval
EDITS["luaeval.py"] = [
    (
        """import tree_sitter_lua
from tree_sitter import Language, Parser


def make_parser() -> Parser:
    language = Language(tree_sitter_lua.language())
    return Parser(language)""",
        """from tree_sitter import Language, Parser


def make_parser() -> Parser:
    try:
        import tspack

        return tspack.get_parser("lua")
    except (ImportError, LookupError):
        import tree_sitter_lua

        language = Language(tree_sitter_lua.language())
        return Parser(language)""",
    )
]

# ------------------------------------------------------------------ pyextract
EDITS["pyextract.py"] = [
    (
        """try:
    import tree_sitter
    import tree_sitter_python

    HAS_TS = True
except Exception:  # pragma: no cover
    HAS_TS = False""",
        """try:
    import tree_sitter
    import tree_sitter_python

    HAS_TS = True
except Exception:  # pragma: no cover
    try:
        import tspack

        HAS_TS = True
    except Exception:  # pragma: no cover
        HAS_TS = False""",
    ),
    (
        """def _get_ts_parser():
    global _TS_PARSER
    if _TS_PARSER is not None:
        return _TS_PARSER
    lang = tree_sitter.Language(tree_sitter_python.language())""",
        """def _get_ts_parser():
    global _TS_PARSER
    if _TS_PARSER is not None:
        return _TS_PARSER
    try:
        import tspack

        _TS_PARSER = tspack.get_parser("python")
        return _TS_PARSER
    except (ImportError, LookupError):
        pass
    lang = tree_sitter.Language(tree_sitter_python.language())""",
    ),
]

# ---------------------------------------------------------------------- pyfmt
EDITS["pyfmt.py"] = [
    (
        """    def __init__(self) -> None:
        try:
            import tree_sitter_html as ts_html
            from tree_sitter import Language, Parser
        except ImportError as exc:
            raise RuntimeError(
                "Required packages not installed. Install with: pip install tree-sitter tree-sitter-html"
            ) from exc
        try:
            self._language = Language(ts_html.language())
            self._parser = Parser(self._language)""",
        """    def __init__(self) -> None:
        try:
            from tree_sitter import Language, Parser

            try:
                import tspack

                self._language = tspack.get_language("html")
            except (ImportError, LookupError):
                import tree_sitter_html as ts_html

                self._language = Language(ts_html.language())
            self._parser = Parser(self._language)""",
    )
]

# ------------------------------------------------------- rename_html_by_title
EDITS["rename_html_by_title.py"] = [
    (
        """try:
    TREE_SITTER_AVAILABLE = True
except ImportError:
    TREE_SITTER_AVAILABLE = False""",
        """try:
    import tree_sitter  # noqa: F401

    TREE_SITTER_AVAILABLE = True
except ImportError:
    TREE_SITTER_AVAILABLE = False""",
    ),
    (
        """    def _init_parser(self) -> None:
        try:
            pass
        except Exception as e:
            logger.debug(f"Could not initialize tree-sitter parser: {e}")
            self.available = False""",
        """    def _init_parser(self) -> None:
        try:
            try:
                import tspack

                language = tspack.get_language("html")
            except (ImportError, LookupError):
                import tree_sitter_html
                from tree_sitter import Language

                language = Language(tree_sitter_html.language())
            from tree_sitter import Parser

            self.parser = Parser(language)
        except Exception as e:
            logger.debug(f"Could not initialize tree-sitter parser: {e}")
            self.available = False""",
    ),
]

# --------------------------------------------------------------------- rmc-ts
EDITS["rmc-ts.py"] = [
    (
        """@functools.cache
def ts_parser() -> Parser:
    import tree_sitter_python as tspy
    from tree_sitter import Language, Parser

    return Parser(Language(tspy.language()))""",
        """@functools.cache
def ts_parser() -> Parser:
    try:
        import tspack

        return tspack.get_parser("python")
    except (ImportError, LookupError):
        import tree_sitter_python as tspy
        from tree_sitter import Language, Parser

        return Parser(Language(tspy.language()))""",
    )
]

# ----------------------------------------------------------------------- rmc3
EDITS["rmc3.py"] = [
    (
        '    "tree-sitter": "tree-sitter not installed: pip install tree-sitter tree-sitter-python",',
        '    "tree-sitter": "tree-sitter not installed: pip install tree-sitter tspack (or tree-sitter-python)",',
    ),
    (
        """@cache
def tree_sitter_parser() -> Parser:
    import tree_sitter_python
    from tree_sitter import Language, Parser

    return Parser(Language(tree_sitter_python.language()))""",
        """@cache
def tree_sitter_parser() -> Parser:
    try:
        import tspack

        return tspack.get_parser("python")
    except (ImportError, LookupError):
        import tree_sitter_python
        from tree_sitter import Language, Parser

        return Parser(Language(tree_sitter_python.language()))""",
    ),
    (
        """    if name == "tree-sitter":
        return all(importlib.util.find_spec(module) is not None for module in ("tree_sitter", "tree_sitter_python"))""",
        """    if name == "tree-sitter":
        return any(
            all(importlib.util.find_spec(module) is not None for module in combo)
            for combo in (("tree_sitter", "tspack"), ("tree_sitter", "tree_sitter_python"))
        )""",
    ),
]

# ------------------------------------------------------------------- rmcomdocs
EDITS["rmcomdocs.py"] = [
    (
        """try:
    import tree_sitter_python as _tspython
    from tree_sitter import Language, Node, Parser, Query, QueryCursor
except ImportError as _exc:  # pragma: no cover
    print(
        f"error: missing dependency ({_exc}); install with: pip install tree-sitter tree-sitter-python", file=sys.stderr
    )
    raise SystemExit(2)

_LANGUAGE = Language(_tspython.language())""",
        """try:
    import tspack
    from tree_sitter import Language, Node, Parser, Query, QueryCursor
except ImportError as _exc:  # pragma: no cover
    try:
        import tree_sitter_python as _tspython
        from tree_sitter import Language, Node, Parser, Query, QueryCursor
    except ImportError as _exc:  # pragma: no cover
        print(
            f"error: missing dependency ({_exc}); install with: pip install tree-sitter tspack (or tree-sitter-python)",
            file=sys.stderr,
        )
        raise SystemExit(2)

try:
    _LANGUAGE = tspack.get_language("python")
except (ImportError, LookupError, NameError):
    _LANGUAGE = Language(_tspython.language())""",
    )
]

# ---------------------------------------------------------------------- rmcts
EDITS["rmcts.py"] = [
    (
        """import tree_sitter_python as tsp
from dh import gsz, rrs
from loguru import logger
from tree_sitter import Language, Node, Parser""",
        """from dh import gsz, rrs
from loguru import logger
from tree_sitter import Language, Node, Parser""",
    ),
    (
        """def get_parser() -> Parser:
    global _PARSER
    if _PARSER is None:
        language: Language = Language(tsp.language())
        _PARSER = Parser(language)
    return _PARSER""",
        """def get_parser() -> Parser:
    global _PARSER
    if _PARSER is None:
        try:
            import tspack

            _PARSER = tspack.get_parser("python")
        except (ImportError, LookupError):
            import tree_sitter_python as tsp

            language: Language = Language(tsp.language())
            _PARSER = Parser(language)
    return _PARSER""",
    ),
]

# --------------------------------------------------------- syntax_triage_tool
EDITS["syntax_triage_tool.py"] = [
    (
        """    try:
        import tree_sitter_lua
        from tree_sitter import Language, Parser
    except ImportError:
        return path, False, "missing deps: pip install tree-sitter tree-sitter-lua"
    parser = Parser(Language(tree_sitter_lua.language()))""",
        """    try:
        import tspack

        parser = tspack.get_parser("lua")
    except (ImportError, LookupError):
        try:
            import tree_sitter_lua
            from tree_sitter import Language, Parser
        except ImportError:
            return path, False, "missing deps: pip install tree-sitter tspack (or tree-sitter-lua)"
        parser = Parser(Language(tree_sitter_lua.language()))""",
    )
]

# ------------------------------------------------------------------- unnotate
EDITS["unnotate.py"] = [
    (
        """try:
    from tree_sitter import Parser

    try:
        from tree_sitter_languages import get_language

        PY_LANGUAGE = get_language("python")
    except Exception as exc:
        raise RuntimeError(
            "Failed to load prebuilt Python grammar from tree_sitter_languages. "
            "Install 'tree_sitter_languages' (pip install tree_sitter_languages)."
        ) from exc
except Exception as exc:
    raise RuntimeError("tree-sitter is required. Install with: pip install tree_sitter tree_sitter_languages") from exc""",
        """try:
    from tree_sitter import Parser

    try:
        import tspack

        PY_LANGUAGE = tspack.get_language("python")
    except (ImportError, LookupError):
        try:
            from tree_sitter_languages import get_language

            PY_LANGUAGE = get_language("python")
        except Exception as exc:
            raise RuntimeError(
                "Failed to load prebuilt Python grammar from tspack or tree_sitter_languages. "
                "Install 'tspack' (pip install tspack) or 'tree_sitter_languages' (pip install tree_sitter_languages)."
            ) from exc
except Exception as exc:
    raise RuntimeError("tree-sitter is required. Install with: pip install tree_sitter tspack") from exc""",
    )
]

# -------------------------------------------------------------------- annotate
EDITS["annotate.py"] = [
    (
        """    try:
        from tree_sitter import Parser  # noqa: WPS433 (runtime import)
    except Exception as exc:  # pragma: no cover
        raise RuntimeError(
            "tree-sitter is required for --remove mode. Install with: pip install tree_sitter tree_sitter_languages"
        ) from exc

    try:
        from tree_sitter_languages import get_language  # noqa: WPS433

        _PY_LANGUAGE = get_language("python")
    except Exception as exc:  # pragma: no cover
        raise RuntimeError(
            "Failed to load prebuilt Python grammar from tree_sitter_languages. "
            "Install with: pip install tree_sitter_languages"
        ) from exc""",
        """    try:
        from tree_sitter import Parser  # noqa: WPS433 (runtime import)
    except Exception as exc:  # pragma: no cover
        raise RuntimeError(
            "tree-sitter is required for --remove mode. Install with: pip install tree_sitter tspack"
        ) from exc

    try:
        import tspack  # noqa: WPS433

        _PY_LANGUAGE = tspack.get_language("python")
    except (ImportError, LookupError):
        try:
            from tree_sitter_languages import get_language  # noqa: WPS433

            _PY_LANGUAGE = get_language("python")
        except Exception as exc:  # pragma: no cover
            raise RuntimeError(
                "Failed to load prebuilt Python grammar from tspack or tree_sitter_languages. "
                "Install with: pip install tspack (or pip install tree_sitter_languages)"
            ) from exc""",
    )
]

# ------------------------------------------------------------------- webclean
EDITS["webclean.py"] = [
    (
        """    from tree_sitter import Language, Parser

    if lang == "html":
        import tree_sitter_html as m

        lang_obj = Language(m.language())
    elif lang == "css":
        import tree_sitter_css as m

        lang_obj = Language(m.language())
    elif lang == "js":
        import tree_sitter_javascript as m

        lang_obj = Language(m.language())
    elif lang == "ts":
        import tree_sitter_typescript as m

        fn = m.language_tsx if tsx else m.language_typescript
        lang_obj = Language(fn())
    else:
        raise ValueError(f"unknown language: {lang}")""",
        """    from tree_sitter import Language, Parser

    _tspack_names = {"html": "html", "css": "css", "js": "javascript", "ts": "tsx" if tsx else "typescript"}
    _tspack_name = _tspack_names.get(lang)
    lang_obj = None
    if _tspack_name is not None:
        try:
            import tspack

            lang_obj = tspack.get_language(_tspack_name)
        except (ImportError, LookupError):
            lang_obj = None
    if lang_obj is None:
        if lang == "html":
            import tree_sitter_html as m

            lang_obj = Language(m.language())
        elif lang == "css":
            import tree_sitter_css as m

            lang_obj = Language(m.language())
        elif lang == "js":
            import tree_sitter_javascript as m

            lang_obj = Language(m.language())
        elif lang == "ts":
            import tree_sitter_typescript as m

            fn = m.language_tsx if tsx else m.language_typescript
            lang_obj = Language(fn())
        else:
            raise ValueError(f"unknown language: {lang}")""",
    )
]

# -------------------------------------------------------------------- zshfmt
EDITS["zshfmt.py"] = [
    (
        """try:
    import tree_sitter_zsh
    from tree_sitter import Language, Parser
except ImportError as e:  # pragma: no cover
    sys.exit(f"Missing dependency: {e}\\nInstall with: pip install tree-sitter tree-sitter-zsh")""",
        """try:
    import tspack
    from tree_sitter import Language, Parser
except ImportError as e:  # pragma: no cover
    try:
        import tree_sitter_zsh
        from tree_sitter import Language, Parser
    except ImportError as e:  # pragma: no cover
        sys.exit(f"Missing dependency: {e}\\nInstall with: pip install tree-sitter tspack (or tree-sitter-zsh)")""",
    ),
    (
        "ZSH_LANGUAGE = Language(tree_sitter_zsh.language())",
        """try:
    ZSH_LANGUAGE = tspack.get_language("zsh")
except (ImportError, LookupError, NameError):
    ZSH_LANGUAGE = Language(tree_sitter_zsh.language())""",
    ),
]


def main() -> int:
    failed = []
    changed = []
    for relpath, pairs in EDITS.items():
        path = ROOT / relpath
        text = path.read_text()
        for i, (old, new) in enumerate(pairs):
            count = text.count(old)
            if count != 1:
                failed.append(f"{relpath} edit#{i}: old text found {count} times")
                continue
            text = text.replace(old, new)
        if text != path.read_text():
            path.write_text(text)
            changed.append(relpath)
    print(f"changed: {len(changed)} files")
    for relpath in changed:
        print(f"  ok  {relpath}")
    if failed:
        print("FAILED:")
        for line in failed:
            print(f"  !!  {line}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
