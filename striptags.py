#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an HTML text extractor with a click CLI and a reusable strip_tags function that removes selected tags by name or bundle, drops hidden elements, optionally minifies, and keeps only whitelisted attributes.

## Goal
Parse HTML with BeautifulSoup (html5lib parser, multi_valued_attributes=False), delete tags matching CSS selectors, remove hidden-style elements (head, script, style, [hidden] and similar), replace images with their alt text unless images are kept, render the chosen selector subtrees as text or minimal HTML with normalized whitespace, and print the result. Bundles: hs maps to h1 through h6; metadata to title, meta; structure to header, nav, main, article, section, aside, footer; tables to table, tr, td, th, thead, tbody, tfoot, caption, colgroup, col; lists to ul, ol, li, dl, dd, dt.

## Interface
Constants: NEWLINE_ELEMENTS (block-level tag names including li, hr, pre, p, div, the headings and similar; a newline is appended after matching rendered elements); DISPLAY_NONE_SELECTORS ([hidden], area, base, basefont, command, datalist, head, input[type=hidden], link, menu[type=context], meta, noembed, noframes, param, rp, script, source, style, track, title); SELF_CLOSING_TAGS (area, base, br, col, command, embed, hr, img, input, keygen, link, meta, param, source, track, wbr); BUNDLES; ATTRS_TO_KEEP = {"a": {"href"}, "img": {"alt"}, "meta": {"name", "value", "property", "content"}}; _whitespace_re = compiled pattern matching one or more whitespace characters.
Functions:
- repl(m: re.Match[str]) -> str — a match containing two or more newlines becomes two newlines; exactly one newline becomes one newline; otherwise a single space.
- tag_with_attributes(node, content: str, all_attrs: bool = False) -> str — renders the opening tag keeping id and class plus the ATTRS_TO_KEEP entry for the tag name (all attributes when all_attrs), each as key="value", then the content, then the closing tag unless the name is self-closing.
- process_node(node, minify, keep_tags, all_attrs: bool = False) — Comment gives ""; NavigableString gives whitespace-collapsed text when minifying (a lone newline becomes a space) else the string unchanged; a pre element gives its raw text, wrapped with attributes only when pre is kept; other elements give the concatenation of processed children, wrapped with attributes when the element name is in keep_tags.
- strip_tags(input: str, selectors: Optional[Iterable[str]] = None, *, removes=None, minify: bool = False, remove_blank_lines: bool = False, first: bool = False, keep_tags=None, all_attrs: bool = False) -> str
- cli(...) — click command.
CLI: variadic argument selectors; -r/--remove (multiple, selector strings); -i/--input of click type File("rb") default "-"; -m/--minify flag; -t/--keep-tag (multiple); -a/--all-attrs flag; -f/--first flag; a click version option is enabled. Reads bytes, decodes UTF-8, calls strip_tags with remove_blank_lines=minify, echoes the result.

## Behavior & Invariants
- strip_tags: selectors default to ["html"]; keep_tags are expanded through BUNDLES; every DISPLAY_NONE_SELECTORS match is decomposed unless the element itself is kept or contains a kept tag; img[alt] elements are replaced by their alt text when img is not kept; each selector's matches are rendered in order, appending a newline after NEWLINE_ELEMENTS members and the element tail text; with first, stop after the first match of the first selector that produced one; the joined output is stripped, and blank lines are removed when remove_blank_lines is set.

## Constraints
Shebang; from __future__ import annotations; stdlib collections.abc, re, typing; third-party click (command, version_option, argument, option, echo, File type) and bs4 (BeautifulSoup inside strip_tags; Comment and NavigableString imported inside process_node).
"""

from __future__ import annotations
from collections.abc import Collection
import re
from typing import TYPE_CHECKING, Any, Iterable, Optional, TextIO

import click


NEWLINE_ELEMENTS: tuple[str, ...] = (
    "address",
    "article",
    "aside",
    "blockquote",
    "body",
    "center",
    "dd",
    "dir",
    "div",
    "dl",
    "dt",
    "figure",
    "figcaption",
    "footer",
    "form",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "hgroup",
    "hr",
    "html",
    "legend",
    "listing",
    "menu",
    "nav",
    "ol",
    "p",
    "plaintext",
    "pre",
    "section",
    "summary",
    "ul",
    "xmp",
    "li",
)
DISPLAY_NONE_SELECTORS: list[str] = [
    "[hidden]",
    "area",
    "base",
    "basefont",
    "command",
    "datalist",
    "head",
    "input[type=hidden]",
    "link",
    "menu[type=context]",
    "meta",
    "noembed",
    "noframes",
    "param",
    "rp",
    "script",
    "source",
    "style",
    "track",
    "title",
]
SELF_CLOSING_TAGS: set[str] = {
    "area",
    "base",
    "br",
    "col",
    "command",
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
}
BUNDLES: dict[str, tuple[Any, ...]] = {
    "hs": ("h1", "h2", "h3", "h4", "h5", "h6"),
    "metadata": ("title", "meta"),
    "structure": ("header", "nav", "main", "article", "section", "aside", "footer"),
    "tables": ("table", "tr", "td", "th", "thead", "tbody", "tfoot", "caption", "colgroup", "col"),
    "lists": ("ul", "ol", "li", "dl", "dd", "dt"),
}
ATTRS_TO_KEEP: dict[str, set[str]] = {"a": {"href"}, "img": {"alt"}, "meta": {"name", "value", "property", "content"}}
_whitespace_re = re.compile(r"\s+")


def repl(m: re.Match[str]) -> str:
    newline_count = m.group(0).count("\n")
    if newline_count >= 2:
        return "\n\n"
    elif newline_count == 1:
        return "\n"
    else:
        return " "


def tag_with_attributes(node: Any, content: str, all_attrs: bool = False) -> str:
    to_keep = {"id", "class"}
    to_keep.update(ATTRS_TO_KEEP.get(node.name) or [])
    bits = [f"<{node.name}"]
    for key, value in list(dict(node.attrs).items()):
        if all_attrs or (key in to_keep):
            bits.append(f'{key}="{value}"')
    output = " ".join(bits) + ">" + content
    if node.name not in SELF_CLOSING_TAGS:
        output += f"</{node.name}>"
    return output


def process_node(node: Any, minify: Any, keep_tags: Collection[str] | str, all_attrs: bool = False):

    from bs4 import Comment, NavigableString

    if isinstance(node, Comment):
        return ""
    if isinstance(node, NavigableString):
        if minify:
            minified = _whitespace_re.sub(repl, node)
            if minified == "\n":
                minified = " "
            return minified
        else:
            return node
    elif node.name == "pre":
        s = str(node.text)
        if "pre" in keep_tags:
            return tag_with_attributes(node, s, all_attrs)
        else:
            return s
    else:
        bits = [process_node(child, minify, keep_tags, all_attrs) for child in node.contents]
        s = "".join(bits)
        if node.name in keep_tags:
            s = tag_with_attributes(node, s, all_attrs)
        return s


def strip_tags(
    input: str,
    selectors: Optional[Iterable[str]] = None,
    *,
    removes: Optional[Iterable[str]] = None,
    minify: bool = False,
    remove_blank_lines: bool = False,
    first: bool = False,
    keep_tags: Optional[Iterable[str]] = None,
    all_attrs: bool = False,
) -> str:

    from bs4 import BeautifulSoup

    soup = BeautifulSoup(input, "html5lib", multi_valued_attributes=False)
    if not selectors:
        selectors = ["html"]
    output_bits = []
    if removes:
        for remove in removes:
            for tag in soup.select(remove):
                tag.decompose()
    keep_tags = list(keep_tags) if keep_tags else []
    if keep_tags:
        expanded_keep_tags: list[str] = []
        for tag in keep_tags:
            if tag in BUNDLES:
                expanded_keep_tags.extend(BUNDLES[tag])
            else:
                expanded_keep_tags.append(tag)
        keep_tags = expanded_keep_tags

    def should_keep(element: Any) -> bool:
        if element.name in keep_tags:
            return True
        return any(element.find(tag_name) for tag_name in keep_tags)

    for none_selector in DISPLAY_NONE_SELECTORS:
        for tag in soup.select(none_selector):
            if should_keep(tag):
                continue
            tag.decompose()
    if "img" not in keep_tags:
        for img in soup.select("img[alt]"):
            img.replace_with(img["alt"])
    break_out = False
    for selector in selectors:
        for element in soup.select(selector):
            output_bits.append(process_node(element, minify, keep_tags, all_attrs))
            if element.name in NEWLINE_ELEMENTS:
                output_bits.append("\n")
            if element.tail:
                output_bits.append(element.tail)
            if first:
                break_out = True
                break
        if break_out:
            break
    output = "".join(output_bits).strip()
    if remove_blank_lines:
        output = "\n".join(line for line in output.splitlines() if line.strip())
    return output


@click.command()
@click.version_option()
@click.argument("selectors", nargs=-1)
@click.option("removes", "-r", "--remove", multiple=True, help="Remove content in these selectors")
@click.option("-i", "--input", type=click.File("rb"), default="-", help="Input file")
@click.option("-m", "--minify", is_flag=True, help="Minify whitespace")
@click.option("keep_tags", "-t", "--keep-tag", multiple=True, help="Keep these <tags>")
@click.option("-a", "--all-attrs", is_flag=True, help="Include all attributes on kept tags")
@click.option("-f", "--first", is_flag=True, help="First element matching the selectors")
def cli(selectors: Any, removes: Any, input: TextIO, minify: Any, keep_tags: Any, all_attrs: bool, first: Any) -> None:
    input_text = input.read()
    if isinstance(input_text, bytes):
        input_text = input_text.decode("utf-8")
    final = strip_tags(
        input_text,
        selectors,
        removes=removes,
        minify=minify,
        remove_blank_lines=minify,
        first=first,
        keep_tags=keep_tags,
        all_attrs=all_attrs,
    )
    click.echo(final)


if __name__ == "__main__":
    cli()
