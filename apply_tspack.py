#!/data/data/com.termux/files/usr/bin/env python
"""
Apply tspack-first fallback refactors to i4147/bin_nov scripts.

Each edit is an exact old->new replacement; the script asserts the old
text occurs exactly once, so a mismatch is reported and skipped
instead of corrupting a file.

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
