#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an in-place HTML minifier as a small lxml-based library plus a no-argument CLI that minifies every .html file under the current directory.

## Goal
Termux CLI and importable library. Input: an HTML document string or file; output: the minified HTML string, with files rewritten in place in UTF-8. With no command-line arguments it minifies all .html files under the current directory; otherwise each argv entry after the script name is a file path to process.

## Interface
- Class HTMLMinifier(remove_comments: bool = True, collapse_whitespace: bool = True, remove_empty_attributes: bool = True, remove_optional_tags: bool = False, minify_css: bool = False, minify_js: bool = False); all flags stored on the instance; preserved tags: pre, textarea, code, script, style.
  - minify(html_str: str) -> str — parse, transform the tree, serialize, post-process.
  - _process_node(node) -> None, _collapse_whitespace(text: str) -> str, _post_process(html_str: str) -> str, _minify_style_tags(html_str: str) -> str, _minify_script_tags(html_str: str) -> str — private helpers with the semantics below.
- Module functions:
  - minify(html_str: str, remove_comments: bool = True, collapse_whitespace: bool = True, **options) -> str — builds an HTMLMinifier from the flags plus extra keyword options and returns the minified text.
  - process_file(path: str | Path, **options) -> str — read UTF-8, minify, write back UTF-8, return the minified text.
  - main() -> None — no argparse; sys.argv[1:] entries are file paths; when empty, use dh.get_files(Path.cwd(), ext=[".html"]); run process_file over the list with dh.mpf.
- Exit code 0 on success (main returns None, launched via raise SystemExit(main())); missing files or decode errors propagate as normal exceptions.

## Behavior & Invariants
- Parsing: lxml.html.fromstring; on ParserError fall back to lxml.html.fragment_fromstring(html_str, create_parent=True) so bare fragments get a generated parent element. Serialization: tostring with encoding "unicode" and method "html".
- Tree pass, depth-first: an element whose tag is in the preserved set is skipped wholesale (its text, attributes and descendants untouched). Otherwise: if collapse_whitespace, the node's text and every child's tail have whitespace runs collapsed to a single space and are stripped; if remove_empty_attributes, attributes whose value is empty or whitespace-only are deleted.
- String pass, in order: if remove_comments, delete every comment including multiline ones; if minify_css, rewrite each style element body (strip CSS comments, remove spaces around braces, semicolons, colons and commas, drop a trailing semicolon before a closing brace) and re-emit as a bare style tag without attributes; if minify_js, rewrite each script element body (strip line comments and block comments, collapse whitespace) and re-emit as a bare script tag without attributes. Finally remove whitespace between adjacent tags, collapse every remaining whitespace run to a single space, and strip the ends. The final collapse applies to the entire serialized document, including content inside pre, code, script and style: tree-level preservation does not survive it.

## Known Issues
remove_optional_tags is accepted and stored but never used in the original (dead option). Keep the parameter for API compatibility; it must perform no transformation. Do not invent tag-elision behavior for it.

## Constraints
- Third-party: lxml.html (fromstring, fragment_fromstring, tostring, HtmlElement for typing). dh helpers as used: get_files(root, ext=[...]) returns the files under root whose extension is in the list; mpf(func, files) runs func across the file list (multiprocessing map). stdlib: pathlib, re, sys. ; from __future__ import annotations; entry guard raising SystemExit(main()).
"""

from __future__ import annotations
from pathlib import Path
import re
import sys

from dh import get_files, mpf
from lxml.html import HtmlElement


class HTMLMinifier:
    def __init__(
        self,
        remove_comments: bool = True,
        collapse_whitespace: bool = True,
        remove_empty_attributes: bool = True,
        remove_optional_tags: bool = False,
        minify_css: bool = False,
        minify_js: bool = False,
    ):
        self.remove_comments = remove_comments
        self.collapse_whitespace = collapse_whitespace
        self.remove_empty_attributes = remove_empty_attributes
        self.remove_optional_tags = remove_optional_tags
        self.minify_css = minify_css
        self.minify_js = minify_js
        self._preserve_tags = {"pre", "textarea", "code", "script", "style"}

    def minify(self, html_str: str) -> str:
        from lxml import html as lxml_html

        try:
            doc = lxml_html.fromstring(html_str)
        except lxml_html.ParserError:
            doc = lxml_html.fragment_fromstring(html_str, create_parent=True)
        self._process_node(doc)
        result = lxml_html.tostring(doc, encoding="unicode", method="html")
        return self._post_process(result)

    def _process_node(self, node: HtmlElement) -> None:
        if node.tag in self._preserve_tags:
            return
        if node.text and self.collapse_whitespace:
            node.text = self._collapse_whitespace(node.text)
        if self.remove_empty_attributes and node.attrib:
            attrs_to_remove = [k for k, v in node.attrib.items() if not v or v.isspace()]
            for attr in attrs_to_remove:
                del node.attrib[attr]
        for child in list(node):
            self._process_node(child)
            if child.tail and self.collapse_whitespace:
                child.tail = self._collapse_whitespace(child.tail)

    def _collapse_whitespace(self, text: str) -> str:
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    def _post_process(self, html_str: str) -> str:
        if self.remove_comments:
            html_str = re.sub(r"<!--.*?-->", "", html_str, flags=re.DOTALL)
        if self.minify_css:
            html_str = self._minify_style_tags(html_str)
        if self.minify_js:
            html_str = self._minify_script_tags(html_str)
        html_str = re.sub(r">\s+<", "><", html_str)
        html_str = re.sub(r"\s+", " ", html_str).strip()
        return html_str

    def _minify_style_tags(self, html_str: str) -> str:
        def minify_css(match):
            css = match.group(1)
            css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)
            css = re.sub(r"\s*([{};:,])\s*", r"\1", css)
            css = re.sub(r";\s*}", "}", css)
            return f"<style>{css.strip()}</style>"

        return re.sub(r"<style[^>]*>(.*?)</style>", minify_css, html_str, flags=re.DOTALL)

    def _minify_script_tags(self, html_str: str) -> str:
        def minify_js(match):
            js = match.group(1)
            js = re.sub(r"//.*?$", "", js, flags=re.MULTILINE)
            js = re.sub(r"/\*.*?\*/", "", js, flags=re.DOTALL)
            js = re.sub(r"\s+", " ", js)
            return f"<script>{js.strip()}</script>"

        return re.sub(r"<script[^>]*>(.*?)</script>", minify_js, html_str, flags=re.DOTALL)


def minify(html_str: str, remove_comments: bool = True, collapse_whitespace: bool = True, **options) -> str:
    minifier = HTMLMinifier(remove_comments=remove_comments, collapse_whitespace=collapse_whitespace, **options)
    return minifier.minify(html_str)


def process_file(path: str | Path, **options) -> str:
    path = Path(path)
    html_str = path.read_text(encoding="utf-8")
    minified = minify(html_str, **options)
    path.write_text(minified, encoding="utf-8")
    return minified


def main():
    cwd = Path.cwd()
    args = sys.argv[1:]
    files = [Path(p) for p in args] if args else get_files(cwd, ext=[".html"])
    mpf(process_file, files)


if __name__ == "__main__":
    raise SystemExit(main())
