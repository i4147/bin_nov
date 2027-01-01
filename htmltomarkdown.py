#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a stdlib-only HTML to Markdown converter that parses a document into a small typed tag tree via html.parser and renders supported tags (headings, lists, links, images, emphasis, tables, blockquotes and code blocks with language detection) as Markdown, usable as an importable convert() function and as a stdin to stdout filter.

## Goal
Turn arbitrary HTML ( Termux pipe-friendly: cat page.html | python htmltomarkdown.py ) into Markdown text. The converter never touches files: the public convert(html: str) -> str accepts a full HTML string and returns the rendered Markdown; the CLI reads stdin fully and writes the result to stdout. Supported vocabulary: a, b, br, blockquote, body, caption, code, del, em, h1 through h6, hr, html, img, ul, ol, li, p, span, strong, table, thead, tbody, tr, th, td, pre.

## Interface
Constants: SELF_CLOSING_TAGS, a list of the sixteen void elements (area, base, br, col, embed, hr, img, input, keygen, link, meta, param, source, track, wbr); HIGHLIGHT_LANGUAGES, a list of about one hundred eighty highlight.js language names used for code fence annotation; Attr is a dict from attribute name to Optional[str]; Element is the union of Content and Tag; TAG_CLS maps each supported tag name to its class (headings are constructed specially).

Classes. Content holds a text string and renders verbatim. Tag is the abstract base (metaclass ABCMeta) storing name, attrs, an unused data string and a children list, with attr(name) returning the attribute value or an empty string when absent, append_child, inner() joining children renderings, and a default to_str returning inner. Subclasses override to_str: A renders markdown link syntax from the href attribute; B and Strong render double-asterisk bold; Del renders double-tilde strikethrough; Em renders single-asterisk emphasis; Br renders a newline; Hr renders a three-hyphen rule with newline; H (constructed with an attrs dict and a heading number 1 to 6) renders that many hash marks, a space, the inner text and a newline; Img renders image syntax from alt and src attributes (empty strings when missing); P renders inner text plus newline; Body joins children with newlines; Span, Caption, Th, Td and Pre render pass-through inner content. Code detects a language from its class attribute (a language- or lang- prefix pattern first, then any whole class token present in HIGHLIGHT_LANGUAGES, else empty) and renders single-line content as inline backtick code and multi-line content as a fenced block whose opening fence carries the detected language and whose close is followed by a newline. Blockquote prefixes every line of every child with the greater-than marker, stripping trailing newlines from the final child, and ends with one newline. Ul and Ol validate children: raw Content and any tag other than li, ul or ol raise ValueError (propagating to the caller as a crash with nonzero exit); nested lists are allowed, every direct li child receives the list mark (hyphen for ul, the literal 1. for ol regardless of position), and rendering prefixes two spaces to each line of each child. Li renders its mark, a space and its inner text. Table collects children strictly: Content or unrecognized tags raise ValueError, tr children fill a synthesized thead for the first row and a temporary list for the rest, while explicit thead, tbody and caption children are stored (colgroup is accepted but ignored); rendering builds a tbody from leftover rows when needed, returns empty for a table with neither head nor body, prepends the caption inner text as a line when present, and joins head and body with newlines. Tr renders pipe-delimited cells wrapped in pipes. Thead counts the cells of its last tr and appends a separator line of that many triple-hyphen cells; Tbody joins rows with newlines.

ParserState is a slots dataclass holding the tag stack, a list of currently open unhandled tag names and an in-pre flag, with helpers for the current tag and its name. Parser extends html.parser HTMLParser: feed resets state and results each call; start tags instantiate the mapped class (headings via the h1 to h6 pattern), attach to the current open tag, and push onto the stack unless void; void tags at top level go straight to results; pre opens raw-text mode; unknown tags are tracked (void ones ignored) and their inner text suppressed. End tags close void tags silently, pop matching unhandled trackers, clear pre mode, and otherwise pop the stack; a completed top-level element (stack length exactly one with the matching end tag) moves into the results, while mismatched or stray end tags are ignored. Text data is entity-unescaped; inside pre it is kept verbatim, outside pre a trailing whitespace run following a newline is removed, leading and trailing newlines are stripped, and empty results are dropped; text attaches to the open tag or, with no open tag, becomes a top-level Content element.

convert(html: str) -> str feeds the parser once and joins all top-level element renderings with newlines. main() reads sys.stdin fully and writes the converted string to sys.stdout. Exit codes: 0 normally; an uncaught ValueError (invalid list or table child) produces a traceback and nonzero exit.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python" with from __future__ import annotations. Stdlib only: abc, collections.abc, dataclasses, html (unescape), html.parser (HTMLParser), re, sys, typing; no third-party dependencies. Keep the tree-then-render design (parser builds a tree of Content and Tag nodes, each tag owns its Markdown rendering), the strict child validation for lists and tables, the per-thread-free single-pass parsing, and the language detection table for fenced code.

## Known Issues
The module docstring advertises INPUT.html and OUTPUT.md file arguments, but no argument handling exists: the tool is strictly a stdin to stdout filter. The fixed behavior keeps the stdin/stdout contract (or implements the documented file arguments) instead of promising file support.
"""

from __future__ import annotations
from abc import ABCMeta
from collections.abc import Callable
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser
import re
import sys
from typing import TYPE_CHECKING, Final, Optional, cast


SELF_CLOSING_TAGS: Final[list[str]] = [
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "keygen",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
]
HIGHLIGHT_LANGUAGES: Final[list[str]] = [
    "1c",
    "abnf",
    "accesslog",
    "actionscript",
    "ada",
    "angelscript",
    "apache",
    "applescript",
    "arcade",
    "arduino",
    "armasm",
    "xml",
    "asciidoc",
    "aspectj",
    "autohotkey",
    "autoit",
    "avrasm",
    "awk",
    "axapta",
    "bash",
    "basic",
    "bnf",
    "brainfuck",
    "cal",
    "capnproto",
    "ceylon",
    "clean",
    "clojure",
    "clojure-repl",
    "cmake",
    "coffeescript",
    "coq",
    "cos",
    "cpp",
    "crmsh",
    "crystal",
    "csharp",
    "csp",
    "css",
    "d",
    "markdown",
    "dart",
    "delphi",
    "diff",
    "django",
    "dns",
    "dockerfile",
    "dos",
    "dsconfig",
    "dts",
    "dust",
    "ebnf",
    "elixir",
    "elm",
    "ruby",
    "erb",
    "erlang-repl",
    "erlang",
    "excel",
    "fix",
    "flix",
    "fortran",
    "fsharp",
    "gams",
    "gauss",
    "gcode",
    "gherkin",
    "glsl",
    "gml",
    "go",
    "golo",
    "gradle",
    "groovy",
    "haml",
    "handlebars",
    "haskell",
    "haxe",
    "hsp",
    "http",
    "hy",
    "inform7",
    "ini",
    "irpf90",
    "isbl",
    "java",
    "javascript",
    "jboss-cli",
    "json",
    "julia",
    "julia-repl",
    "kotlin",
    "lasso",
    "latex",
    "ldif",
    "leaf",
    "less",
    "lisp",
    "livecodeserver",
    "livescript",
    "llvm",
    "lsl",
    "lua",
    "makefile",
    "mathematica",
    "matlab",
    "maxima",
    "mel",
    "mercury",
    "mipsasm",
    "mizar",
    "perl",
    "mojolicious",
    "monkey",
    "moonscript",
    "n1ql",
    "nginx",
    "nim",
    "nix",
    "node-repl",
    "nsis",
    "objectivec",
    "ocaml",
    "openscad",
    "oxygene",
    "parser3",
    "pf",
    "pgsql",
    "php",
    "php-template",
    "pony",
    "powershell",
    "processing",
    "profile",
    "prolog",
    "properties",
    "protobuf",
    "puppet",
    "purebasic",
    "python",
    "python-repl",
    "q",
    "qml",
    "r",
    "reasonml",
    "rib",
    "roboconf",
    "routeros",
    "rsl",
    "ruleslanguage",
    "rust",
    "sas",
    "scala",
    "scheme",
    "scilab",
    "scss",
    "shell",
    "smali",
    "smalltalk",
    "sml",
    "sqf",
    "sql_more",
    "sql",
    "stan",
    "stata",
    "step21",
    "stylus",
    "subunit",
    "swift",
    "taggerscript",
    "yaml",
    "tap",
    "tcl",
    "thrift",
    "tp",
    "twig",
    "typescript",
    "vala",
    "vbnet",
    "vbscript",
    "vbscript-html",
    "verilog",
    "vhdl",
    "vim",
    "x86asm",
    "xl",
    "xquery",
    "zephir",
]
Attr = dict[str, Optional[str]]


class Content:
    def __init__(self, data: str) -> None:
        self.data = data

    def to_str(self) -> str:
        return self.data


class Tag(metaclass=ABCMeta):
    def __init__(self, name: str, attrs: Attr) -> None:
        self.name = name
        self.attrs = attrs
        self.data = ""
        self.children: list[Element] = []

    def attr(self, attr_name: str) -> str:

        attr_value = self.attrs.get(attr_name, "")
        return cast("str", attr_value)

    def append_child(self, child: Element) -> None:
        self.children.append(child)

    def inner(self) -> str:
        return "".join(child.to_str() for child in self.children)

    def to_str(self) -> str:
        return self.inner()


Element = Content | Tag


class HTML(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("html", attrs)


class A(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("a", attrs)

    def to_str(self) -> str:
        ref = self.attr("href")
        return f"[{self.inner()}]({ref})"


class B(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("b", attrs)

    def to_str(self) -> str:
        return f"**{self.inner()}**"


class Br(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("br", attrs)

    def to_str(self) -> str:
        return "\n"


class Blockquote(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("blockquote", attrs)

    def to_str(self) -> str:
        lines = []
        for idx, child in enumerate(self.children):
            child_inner = child.to_str()
            if idx == len(self.children) - 1:
                child_inner = child_inner.rstrip("\n")
            child_lines = child_inner.split("\n")
            lines.extend([f"> {line}" for line in child_lines])
        result = "\n".join(lines)
        return result + "\n"


class Body(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("body", attrs)

    def to_str(self) -> str:
        return "\n".join(child.to_str() for child in self.children)


class Caption(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("caption", attrs)


class Code(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("code", attrs)

    def detect_language(self) -> str:

        attr_cls = self.attr("class")
        if m := re.search("(language|lang)-([a-z0-9]+)", attr_cls):
            return m.group(2)
        for c in attr_cls.split(" "):
            if c in HIGHLIGHT_LANGUAGES:
                return c
        return ""

    def to_str(self) -> str:
        inner_lines = self.inner().split("\n")
        lang = self.detect_language()
        if len(inner_lines) == 1:
            return f"`{self.inner()}`"
        return f"```{lang}\n{self.inner()}```\n"


class Del(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("del", attrs)

    def to_str(self) -> str:
        return f"~~{self.inner()}~~"


class Em(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("em", attrs)

    def to_str(self) -> str:
        return f"*{self.inner()}*"


class H(Tag):
    def __init__(self, attrs: Attr, h_num: int) -> None:
        super().__init__(f"h{h_num}", attrs)
        self.h_num = h_num

    def to_str(self) -> str:
        return f"{'#' * self.h_num} {self.inner()}\n"


class Hr(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("hr", attrs)

    def to_str(self) -> str:
        return "---\n"


class Img(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("img", attrs)

    def to_str(self) -> str:
        alt = self.attr("alt")
        src = self.attr("src")
        return f"![{alt}]({src})"


class Ul(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("ul", attrs)

    def append_child(self, child: Element) -> None:
        if isinstance(child, Content):
            msg = ""
            raise ValueError(msg)
        if child.name not in ["li", "ul", "ol"]:
            msg = ""
            raise ValueError(msg)
        if isinstance(child, Li):
            child.mark = "-"
        self.children.append(child)

    def to_str(self) -> str:
        lines = []
        for child in self.children:
            lines.extend([f"  {s}\n" for s in child.to_str().rstrip().split("\n")])
        return "".join(lines)


class Ol(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("ol", attrs)

    def append_child(self, child: Element) -> None:
        if isinstance(child, Content):
            msg = ""
            raise ValueError(msg)
        if child.name not in ["li", "ul", "ol"]:
            msg = ""
            raise ValueError(msg)
        if isinstance(child, Li):
            child.mark = "1."
        self.children.append(child)

    def to_str(self) -> str:
        lines = []
        for child in self.children:
            lines.extend([f"  {s}\n" for s in child.to_str().rstrip().split("\n")])
        return "".join(lines)


class Li(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("li", attrs)
        self.mark = ""

    def to_str(self) -> str:
        return f"{self.mark} {self.inner()}"


class P(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("p", attrs)

    def to_str(self) -> str:
        return f"{self.inner()}\n"


class Span(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("span", attrs)


class Strong(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("strong", attrs)

    def to_str(self) -> str:
        return f"**{self.inner()}**"


class Table(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("table", attrs)
        self.head: Optional[Thead] = None
        self.body: Optional[Tbody] = None
        self.tmp_tr: list[Tr] = []
        self.caption: Optional[Caption] = None

    def append_child(self, child: Element) -> None:
        if isinstance(child, Content):
            raise ValueError
        if child.name not in ["tr", "thead", "tbody", "caption", "colgroup"]:
            raise ValueError
        if isinstance(child, Tr):
            if self.head is None:
                head = Thead(child.attrs)
                head.append_child(child)
                self.head = head
            else:
                self.tmp_tr.append(child)
        if isinstance(child, Thead):
            self.head = child
        elif isinstance(child, Caption):
            self.caption = child
        elif isinstance(child, Tbody):
            self.body = child

    def create_body_from_tr(self) -> None:
        self.body = Tbody({})
        for tr in self.tmp_tr:
            self.body.append_child(tr)

    def to_str(self) -> str:

        if not self.body and self.tmp_tr:
            self.create_body_from_tr()
        if not self.head and not self.body:
            return ""
        head = cast("Thead", self.head)
        body = cast("Tbody", self.body)
        caption = f"{self.caption.inner()}\n" if self.caption else ""
        table = "\n".join(elem.to_str() for elem in [head, body])
        return caption + table + "\n"


class Tr(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("tr", attrs)

    def to_str(self) -> str:
        return "|" + "|".join(child.to_str() for child in self.children) + "|"


class Th(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("th", attrs)


class Td(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("td", attrs)


class Thead(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("thead", attrs)
        self.col_num = 0

    def append_child(self, child: Element) -> None:
        if isinstance(child, Content):
            raise ValueError
        if not isinstance(child, Tr):
            raise ValueError
        self.children.append(child)

    def to_str(self) -> str:
        col_num = 0
        if self.children and isinstance(self.children[-1], Tr):
            col_num = len(self.children[-1].children)
        if col_num:
            head_line = f"|{'|'.join(['---'] * col_num)}|"
            return self.inner() + "\n" + head_line
        return self.inner()


class Tbody(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("tbody", attrs)

    def to_str(self) -> str:
        return "\n".join(child.to_str() for child in self.children)


class Pre(Tag):
    def __init__(self, attrs: Attr) -> None:
        super().__init__("pre", attrs)


TAG_CLS: dict[str, Callable[[Attr], Tag]] = {
    "a": A,
    "b": B,
    "br": Br,
    "blockquote": Blockquote,
    "body": Body,
    "caption": Caption,
    "code": Code,
    "del": Del,
    "em": Em,
    "hr": Hr,
    "html": HTML,
    "img": Img,
    "ul": Ul,
    "ol": Ol,
    "li": Li,
    "p": P,
    "span": Span,
    "strong": Strong,
    "table": Table,
    "thead": Thead,
    "tbody": Tbody,
    "tr": Tr,
    "th": Th,
    "td": Td,
    "pre": Pre,
}


@dataclass(slots=True)
class ParserState:
    tag_stack: list[Tag] = field(default_factory=list)
    unhandeld_tags: list[str] = field(default_factory=list)
    in_pre: bool = False

    def current_tag_name(self) -> str:
        if self.tag_stack:
            return self.tag_stack[-1].name
        return ""

    def current_tag(self) -> Optional[Tag]:
        if self.tag_stack:
            return self.tag_stack[-1]
        return None


class Parser(HTMLParser):
    def feed(self, data: str) -> None:
        self.state = ParserState()
        self.parse_result: list[Element] = []
        super().feed(data)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:

        dict_attrs = dict(attrs)
        if tag == "pre":
            self.state.in_pre = True
        if tag in TAG_CLS:
            tag_class = TAG_CLS[tag]
            new_tag = tag_class(dict_attrs)
        elif m := re.match("h([1-6])", tag):
            h_num = int(m.group(1))
            new_tag = H(dict_attrs, h_num)
        else:
            if tag not in SELF_CLOSING_TAGS:
                self.state.unhandeld_tags.append(tag)
            return
        curr_tag = self.state.current_tag()
        if curr_tag:
            curr_tag.append_child(new_tag)
        if tag not in SELF_CLOSING_TAGS:
            self.state.tag_stack.append(new_tag)
            return
        if not self.state.tag_stack:
            self.parse_result.append(new_tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in SELF_CLOSING_TAGS:
            return
        if self.state.unhandeld_tags and tag == self.state.unhandeld_tags[-1]:
            self.state.unhandeld_tags.pop()
            return
        if tag == "pre":
            self.state.in_pre = False
        if len(self.state.tag_stack) != 1:
            self.state.tag_stack.pop()
            return
        if tag == self.state.current_tag_name():
            self.parse_result.append(self.state.tag_stack.pop())

    def handle_data(self, data: str) -> None:

        if self.state.unhandeld_tags:
            return
        data = unescape(data)
        if not self.state.in_pre:
            data = re.sub(r"\n\s+$", "", data)
            data = data.strip("\n")
            if not data:
                return
        if not self.state.tag_stack:
            self.parse_result.append(Content(data))
            return
        curr_tag = self.state.tag_stack[-1]
        curr_tag.append_child(Content(data))


def convert(html: str) -> str:
    parser = Parser()
    parser.feed(html)
    result = []
    for elem in parser.parse_result:
        result.append(elem.to_str())
    return "\n".join(result)


def main() -> None:

    html = sys.stdin.read()
    sys.stdout.write(convert(html))


if __name__ == "__main__":
    raise SystemExit(main())
