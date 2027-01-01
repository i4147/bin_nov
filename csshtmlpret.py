#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement csshtmlpret, a Termux CLI that prettifies CSS/SCSS and HTML/HTM files in place, reordering CSS declarations inside every rule block into a canonical property order, with recursive folder collection, a 4-process pool, an optional watch mode, and optional before/after shell commands.

## Goal
Runs on Termux/Android as a local development utility. Input is one positional fullpath: either a single file (.css/.scss use the CSS pipeline, .htm/.html use the HTML pipeline) or a folder, in which case all .css, .scss, .html, .htm files under it (recursively, excluding dotfiles and names ending in ".min.css") are processed by worker processes. Output: each processed file is rewritten with prettified text at a path derived from the input (same directory, stem possibly prefixed, extension lowercased). Exit 0 on success; exit 1 with the message "File or folder not found,or cant be read,or I/O Error." when fullpath is neither a directory nor a file with a recognized extension.

## Interface
Module-level API (string in, string out unless noted):
- CSS_PROPS_TEXT: str constant; a whitespace/newline separated table of canonical CSS property names (the ordering source of truth).
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive fnmatch glob built on os.scandir. Never follows symlinks (neither files nor dirs). Skips directories whose names are in skip_dirs; default is _RGLIB_SKIP_DIRS: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle. Unreadable directories are silently ignored (OSError swallowed). Patterns containing a slash delegate to pathlib rglob.
- sort_properties(css: str) -> str; remove_empty_rules(css: str) -> str; condense_zero_units(css: str) -> str; condense_semicolons(css: str) -> str; wrap_css_lines(css: str, line_length: int = 80) -> str; add_encoding(css: str) -> str; normalize_whitespace(css: str) -> str; justify_right(css: str) -> str; split_long_selectors(css: str) -> str; simple_replace(css: str) -> str; css_prettify(css: str, justify: bool = False, extraline: bool = False) -> str; html_prettify(html: str, extraline: bool = False) -> str.
- walk2list(folder: str, target: tuple, omit: tuple = (), showhidden: bool = False, topdown: bool = True, onerror: object = None, followlinks: bool = False) -> list: returns resolved Paths under folder that are files, whose name ends with any target suffix, does not end with any omit suffix, and does not start with "." unless showhidden. (topdown, onerror, followlinks are accepted for signature compatibility only.)
- prefixer_extensioner(path: str) -> str; process_single_css_file(css_path: str) -> str; process_single_html_file(html_path: str) -> str; process_multiple_files(path) -> None; make_arguments_parser() -> argparse.Namespace (also binds the parsed Namespace to the module global args); main() -> None.
Private helpers: _compile_props(props_text: str, grouped: bool = False) -> tuple; _prioritify(line: str, pgs: tuple) -> tuple; _props_grouper(props, pgs).
Module state: start_time = datetime.now() at import; the args global set by make_arguments_parser.

CLI (ArgumentParser, prog defaults to the script name, description is the module docstring, epilog describes usage):
- positional fullpath (str, metavar fullpath): "Full path to local file or folder."
- --version: action version, prints "1.4.7", exits.
- --prefix STR (type str): prefix string prepended to output filenames.
- --timestamp (store_true): add a timestamp comment to CSS/SCSS output.
- --quiet (store_true): silence all logging.
- --after STR, --before STR: shell commands to run after/before the run.
- --watch (store_true): reprocess when a file changes.
- --group (store_true): group CSS properties alphabetically.
- --justify (store_true): right-justify CSS properties.
- --extraline (store_true): double every line (blank line after each).
Entry: if __name__ == "__main__": raise SystemExit(main()).

## Behavior & Invariants
CSS pipeline. css_prettify applies transforms in exactly this order: sort_properties, condense_zero_units, wrap_css_lines(80), split_long_selectors, condense_semicolons, normalize_whitespace, justify_right (only when justify), add_encoding, simple_replace, then (when extraline) rejoin lines with a blank line between each and a trailing newline.
- sort_properties scans the stylesheet with a DOTALL+MULTILINE pattern: per match it keeps the header (everything through the opening brace plus its newline) and the closing part (the brace plus following text) verbatim, and reorders only declaration lines of the body. Declaration lines come from splitting the body on line-ending semicolons or the final chunk; whitespace-only lines are dropped. Each line is keyed case-insensitively by the text before its first colon (stripped) against the expanded property table; unknown properties get priority 9999 and follow known ones in stable original order. The table is built from CSS_PROPS_TEXT by prefixing every property with -webkit-, -khtml-, -epub-, -moz-, -ms-, -o- and the empty prefix, so vendor-prefixed variants sort adjacent to the bare property. With grouping enabled, properties are bucketed by group id and a blank line is emitted between groups; the stock table has no blank separator lines, so it yields one group and identical ordering.
- condense_zero_units rewrites a "0" followed by any of px em % in q ch cm mm pc pt ex rem s ms deg grad rad turn vw vh vmin vmax fr to bare "0" when preceded by whitespace or a colon.
- wrap_css_lines prints "Wrapping lines to ~80 max line lenght." (typo intentional), then walks the flattened text and breaks a new line after every closing brace once the current line has reached line_length characters; text without braces may stay longer.
- split_long_selectors: lines longer than 80 characters that contain a comma, end with an opening brace, and start with *, ., or # are exploded so each selector gets its own line and the brace is followed by a newline. All other lines pass through.
- condense_semicolons collapses runs of consecutive semicolons to one.
- normalize_whitespace: rstrip every line and rejoin with newlines; remove a single leading space before a line-ending semicolon; ensure exactly one space before an opening brace at end of line (collapsing wider gaps); expand tabs to 4 spaces; replace runs of 6 or more consecutive newlines with 3 newlines, a comment line of 72 dashes, and 3 newlines; finally rstrip and append exactly one newline.
- justify_right: a line qualifies when it has exactly one colon, ends with a semicolon, contains no braces, and is not an @import line. First pass finds the widest property-name length; second pass pads each qualifying line's property name with spaces so all colons align one column past the widest name, preserving values. Returns the input unchanged when no line qualifies.
- add_encoding prepends "@charset utf-8;" followed by three newlines unless "@charset" already occurs in the text.
- simple_replace inserts a blank line between a closing-brace line and an immediately following rule line that starts with #, ., or *.
- remove_empty_rules deletes rules whose body is empty (selector followed by empty braces); it is a public utility, not part of the pipeline order.

HTML pipeline. At import, try to import BeautifulSoup from bs4. On success: monkey-patch BeautifulSoup.prettify to a wrapper with signature prettify(self, encoding=None, formatter="minimal", indent_width=4) that multiplies each line's leading indentation by indent_width (default 4) and prints "Monkey Patching BeautifulSoup on-the-fly to process HTML..." on first use; html_prettify runs BeautifulSoup(html).prettify(). On ImportError: print "BeautifulSoup4 Not Found, use: pip install BeautifulSoup4" and html_prettify falls back to stdlib minidom.parseString(html).toprettyxml(indent="    ") with the generated XML declaration stripped from the front. extraline applies the same blank-line expansion as the CSS path.

File handling. process_single_css_file and process_single_html_file read with encoding utf-8-sig (BOM tolerated), apply the pipeline with CLI options, and write with encoding utf-8. For CSS, --timestamp prepends "/* YYYY-MM-DD HH:MM:SS */ " (datetime.now with microseconds removed, isoformat using a space separator) before the comment-adding transform result is written. prefixer_extensioner returns parent / (prefix + stem if --prefix else stem) + original suffix lowercased; extensionless inputs keep no extension; without --prefix the output path equals the input path (in-place rewrite).

Orchestration. main prints "Target is a CSS / SCSS File." or "Target is a HTML File." for single files (extension match is case-sensitive on the raw path string) and processes it directly; for a directory it prints two banner lines ("Target is a Folder with CSS / SCSS, HTML, JS." and "Processing a whole Folder may take some time..."), collects walk2list(folder, (".css", ".scss", ".html", ".htm"), omit (".min.css",)), and processes the list with multiprocessing get_context("spawn").Pool(4).map(process_multiple_files, files), then closes and joins the pool. process_multiple_files prints "Process {pid} is processing {path}."; with --watch it additionally prints "Process {pid} is Watching {path}." and loops forever: compare int(st_mtime), sleep 60 seconds, and on change print "Modification detected on {path}." then reprocess by suffix (css/scss else html). --before runs subprocess.getoutput(args.before) and prints the output before work; --after does the same after. Finally main prints a separator line of dashes, "Files Processed: {list}." and "Number of Files Processed:" with the count.

## Constraints

- Stdlib used: argparse (ArgumentParser, Namespace), datetime, fnmatch.fnmatchcase, itertools, os, pathlib.Path, re, subprocess.getoutput, sys, time.sleep, multiprocessing.get_context, xml.dom.minidom (fallback path).
- Third-party: bs4 (BeautifulSoup4) behind a guarded import as described; nothing else.
- Keep the os.scandir-based walker (pathlib rglob only for slashed patterns), the runtime monkey-patch of BeautifulSoup.prettify, and the spawn-context pool of 4 workers.
- sort_properties reads the module-global args Namespace for the group flag; a Namespace must exist whenever that transform runs.

## Known Issues
- The bs4-missing fallback calls minidom.parseString without importing it. Correct behavior: import minidom (from xml.dom) so the fallback works as described.
- --quiet is parsed but never consulted anywhere; intended behavior per its help text is to suppress all informational prints.
- Spawned pool workers re-import the module without running make_arguments_parser, so any args access inside process_multiple_files raises NameError in children. Correct behavior: workers must see the parsed options (re-parse in the child or pass options through the task payload).
- The final count expression tests isinstance(list_of_files, tuple) but the folder path yields a list, so the reported number of files is always 1. Intended: report the actual number of files processed.
- walk2list accepts topdown, onerror, followlinks with no effect (signature compatibility only).
- The main guard must be an equality comparison on __name__ (source used a substring check that happens to work but is wrong practice).
"""

from __future__ import annotations
from argparse import ArgumentParser, Namespace
from datetime import datetime
from fnmatch import fnmatchcase
import itertools
import os
from pathlib import Path
import re
from subprocess import getoutput
import sys
from time import sleep
from xml.dom import minidom


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None
    print("BeautifulSoup4 Not Found, use: pip install BeautifulSoup4")
start_time = datetime.now()
CSS_PROPS_TEXT = "\nalignment-adjust alignment-baseline animation animation-delay\nanimation-direction animation-duration animation-iteration-count\nanimation-name animation-play-state animation-timing-function appearance\nazimuth\nbackface-visibility background background-blend-mode background-attachment\nbackground-clip background-color background-image background-origin\nbackground-position background-position-block background-position-inline\nbackground-position-x background-position-y background-repeat background-size\nbaseline-shift bikeshedding bookmark-label bookmark-level bookmark-state\nbookmark-target border border-bottom border-bottom-color\nborder-bottom-left-radius border-bottom-parts border-bottom-right-radius\nborder-bottom-style border-bottom-width border-clip border-clip-top\nborder-clip-right border-clip-bottom border-clip-left border-collapse\nborder-color border-corner-shape border-image border-image-outset\nborder-image-repeat border-image-slice border-image-source border-image-width\nborder-left border-left-color border-left-style border-left-parts\nborder-left-width border-limit border-parts border-radius border-right\nborder-right-color border-right-style border-right-width border-right-parts\nborder-spacing border-style border-top border-top-color border-top-left-radius\nborder-top-parts border-top-right-radius border-top-style border-top-width\nborder-width bottom box-decoration-break box-shadow box-sizing\ncaption-side clear clip color column-count column-fill column-gap column-rule\ncolumn-rule-color column-rule-style column-rule-width column-span column-width\ncolumns content counter-increment counter-reset corners corner-shape\ncue cue-after cue-before cursor\ndirection display drop-initial-after-adjust drop-initial-after-align\ndrop-initial-before-adjust drop-initial-before-align drop-initial-size\ndrop-initial-value\nelevation empty-cells\nflex flex-basis flex-direction flex-flow flex-grow flex-shrink flex-wrap fit\nfit-position float font font-family font-size font-size-adjust font-stretch\nfont-style font-variant font-weight\ngrid-columns grid-rows\njustify-content\nhanging-punctuation height hyphenate-character hyphenate-resource hyphens\nicon image-orientation image-resolution inline-box-align\nleft letter-spacing line-height line-stacking line-stacking-ruby\nline-stacking-shift line-stacking-strategy linear-gradient list-style\nlist-style-image list-style-position list-style-type\nmargin margin-bottom margin-left margin-right margin-top marquee-direction\nmarquee-loop marquee-speed marquee-style max-height max-width min-height\nmin-width\nnav-index\nopacity orphans outline outline-color outline-offset outline-style\noutline-width overflow overflow-style overflow-x overflow-y\npadding padding-bottom padding-left padding-right padding-top page\npage-break-after page-break-before page-break-inside pause pause-after\npause-before perspective perspective-origin pitch pitch-range play-during\nposition presentation-level\nquotes\nresize rest rest-after rest-before richness right rotation rotation-point\nruby-align ruby-overhang ruby-position ruby-span\nsize speak speak-header speak-numeral speak-punctuation speech-rate src\nstress string-set\ntable-layout target target-name target-new target-position text-align\ntext-align-last text-decoration text-emphasis text-indent text-justify\ntext-outline text-shadow text-transform text-wrap top transform\ntransform-origin transition transition-delay transition-duration\ntransition-property transition-timing-function\nunicode-bidi unicode-range\nvertical-align visibility voice-balance voice-duration voice-family\nvoice-pitch voice-range voice-rate voice-stress voice-volume volume\nwhite-space widows width word-break word-spacing word-wrap\nz-index\n"


def _compile_props(props_text: str, grouped: bool = False) -> tuple:
    props, prefixes = ([], ["-webkit-", "-khtml-", "-epub-", "-moz-", "-ms-", "-o-", ""])
    for propline in props_text.strip().lower().splitlines():
        props += [pre + pro for pro in propline.split(" ") for pre in prefixes]
    props = filter(lambda line: not line.startswith("#"), props)
    if not grouped:
        props = list(filter(None, props))
        return (props, [0] * len(props))
    final_props, groups, g_id = ([], [], 0)
    for prop in props:
        if prop.strip():
            final_props.append(prop)
            groups.append(g_id)
        else:
            g_id += 1
    return (final_props, groups)


def _prioritify(line_of_css: str, css_props_text_as_list: tuple) -> tuple:
    sorted_css_properties, groups_by_alphabetic_order = css_props_text_as_list
    priority_integer, group_integer = (9999, 0)
    for css_property in sorted_css_properties:
        if css_property.lower() == line_of_css.split(":", maxsplit=1)[0].lower().strip():
            priority_integer = sorted_css_properties.index(css_property)
            group_integer = groups_by_alphabetic_order[priority_integer]
            break
    return (priority_integer, group_integer)


def _props_grouper(props, pgs):
    if not props:
        return props
    props_pg = zip((_prioritify(prop, pgs) for prop in props), props, strict=False)
    props_pg = sorted(props_pg, key=lambda item: item[0][1])
    props_by_groups = (list(item[1]) for item in itertools.groupby(props_pg, key=lambda item: item[0][1]))
    props_by_groups = (sorted(item, key=lambda item: item[0][0]) for item in props_by_groups)
    props = []
    for group in props_by_groups:
        group = (item[1] for item in group)
        props += group
        props += ["\n"]
    props.pop()
    return props


def sort_properties(css_unsorted_string: str) -> str:
    css_pgs = _compile_props(CSS_PROPS_TEXT, grouped=bool(args.group))
    pattern = re.compile(r"(.*?{\r?\n?)(.*?)(}.*?)|(.*)", re.DOTALL + re.MULTILINE)
    matched_patterns = pattern.findall(css_unsorted_string)
    sorted_patterns, sorted_buffer = ([], css_unsorted_string)
    RE_prop = re.compile(r"((?:.*?)(?:;)(?:.*?\n)|(?:.*))", re.DOTALL + re.MULTILINE)
    if len(matched_patterns) != 0:
        for matched_groups in matched_patterns:
            sorted_patterns += matched_groups[0].splitlines(True)
            props = (line.lstrip("\n") for line in RE_prop.findall(matched_groups[1]))
            props = list(filter(lambda line: line.strip("\n "), props))
            props = _props_grouper(props, css_pgs)
            sorted_patterns += props
            sorted_patterns += matched_groups[2].splitlines(True)
            sorted_patterns += matched_groups[3].splitlines(True)
        sorted_buffer = "".join(sorted_patterns)
    return sorted_buffer


def remove_empty_rules(css: str) -> str:
    return re.sub(r"[^\}\{]+\{\}", "", css)


def condense_zero_units(css: str) -> str:
    return re.sub(
        r"([\s:])(0)(px|em|%|in|q|ch|cm|mm|pc|pt|ex|rem|s|ms|deg|grad|rad|turn|vw|vh|vmin|vmax|fr)", r"\1\2", css
    )


def condense_semicolons(css: str) -> str:
    return re.sub(";;+", ";", css)


def wrap_css_lines(css: str, line_length: int = 80) -> str:
    print(f"Wrapping lines to ~{line_length} max line lenght.")
    lines, line_start = ([], 0)
    for i, char in enumerate(css):
        if char == "}" and i - line_start >= line_length:
            lines.append(css[line_start : i + 1])
            line_start = i + 1
    if line_start < len(css):
        lines.append(css[line_start:])
    return "\n".join(lines)


def add_encoding(css: str) -> str:
    return "@charset utf-8;\n\n\n" + css if "@charset" not in css else css


def normalize_whitespace(css: str) -> str:
    css_no_trailing_whitespace = ""
    for line_of_css in css.splitlines():
        css_no_trailing_whitespace += line_of_css.rstrip() + "\n"
    css = css_no_trailing_whitespace
    css = re.sub(r"\n{3}", "\n\n\n", css)
    css = re.sub(r"\n{5}", "\n\n\n\n\n", css)
    css = re.sub(r"\n{6,}", f"\n\n\n/*{'-' * 72}*/\n\n\n", css)
    css = css.replace(" ;\n", ";\n").replace("{\n", " {\n")
    css = re.sub(r"\s{2,}{\n", " {\n", css)
    return css.replace("\t", "    ").rstrip() + "\n"


def justify_right(css: str) -> str:
    max_indent, right_justified_css = (1, "")
    for css_line in css.splitlines():
        c_1 = len(css_line.split(":")) == 2 and css_line.strip().endswith(";")
        c_2 = "{" not in css_line and "}" not in css_line and len(css_line)
        c_4 = not css_line.lstrip().lower().startswith("@import ")
        if c_1 and c_2 and c_4:
            lenght = len(css_line.split(":")[0].rstrip()) + 1
            max_indent = max(max_indent, lenght)
    for line_of_css in css.splitlines():
        c_1 = "{" not in line_of_css and "}" not in line_of_css
        c_2 = max_indent > 1 and len(line_of_css.split(":")) == 2
        c_3 = line_of_css.strip().endswith(";") and len(line_of_css)
        c_4 = "@import " not in line_of_css
        if c_1 and c_2 and c_3 and c_4:
            propert_len = len(line_of_css.split(":")[0].rstrip()) + 1
            xtra_spaces = " " * (max_indent + 1 - propert_len)
            xtra_spaces = ":" + xtra_spaces
            justified_line_of_css = ""
            justified_line_of_css = line_of_css.split(":")[0].rstrip()
            justified_line_of_css += xtra_spaces
            justified_line_of_css += line_of_css.split(":")[1].lstrip()
            right_justified_css += justified_line_of_css + "\n"
        else:
            right_justified_css += line_of_css + "\n"
    return right_justified_css if max_indent > 1 else css


def split_long_selectors(css: str) -> str:
    result = ""
    for line in css.splitlines():
        cond_1 = len(line) > 80 and "," in line and line.strip().endswith("{")
        cond_2 = line.startswith(("*", ".", "#"))
        if cond_1 and cond_2:
            result += line.replace(", ", ",").replace(",", ",\n").replace("{", "{\n")
        else:
            result += line + "\n"
    return result


def simple_replace(css: str) -> str:
    return css.replace("}\n#", "}\n\n#").replace("}\n.", "}\n\n.").replace("}\n*", "}\n\n*")


def css_prettify(css: str, justify: bool = False, extraline: bool = False) -> str:
    css = sort_properties(css)
    css = condense_zero_units(css)
    css = wrap_css_lines(css, 80)
    css = split_long_selectors(css)
    css = condense_semicolons(css)
    css = normalize_whitespace(css)
    css = justify_right(css) if justify else css
    css = add_encoding(css)
    css = simple_replace(css)
    if extraline:
        css = "\n\n".join(css.replace("\t", "    ").splitlines()) + "\n"
    return css


if BeautifulSoup:
    orig_prettify = BeautifulSoup.prettify
    regez = re.compile(r"^(\s*)", re.MULTILINE)

    def prettify(self, encoding=None, formatter: str = "minimal", indent_width: int = 4) -> str:
        print("Monkey Patching BeautifulSoup on-the-fly to process HTML...")
        return regez.sub("\\1" * indent_width, orig_prettify(self, encoding, formatter))

    BeautifulSoup.prettify = prettify

    def html_prettify(html: str, extraline: bool = False) -> str:
        html = BeautifulSoup(html).prettify()
        if extraline:
            html = "\n\n".join(html.replace("\t", "    ").splitlines()) + "\n"
        return html

else:

    def html_prettify(html: str, extraline: bool = False) -> str:
        html = minidom.parseString(html).toprettyxml(indent="    ")[22:]
        if extraline:
            html = "\n\n".join(html.replace("\t", "    ").splitlines()) + "\n"
        return html


def walk2list(
    folder: str,
    target: tuple,
    omit: tuple = (),
    showhidden: bool = False,
    topdown: bool = True,
    onerror: object = None,
    followlinks: bool = False,
) -> list:
    return [
        p.resolve()
        for p in rglob(Path(folder), "*")
        if p.is_file()
        and (not p.name.startswith(() if showhidden else "."))
        and (not p.name.endswith(omit))
        and p.name.endswith(target)
    ]


def process_multiple_files(path) -> None:
    path = Path(path)
    print(f"Process {os.getpid()} is processing {path}.")
    if args.watch:
        previous = int(path.stat().st_mtime)
        print(f"Process {os.getpid()} is Watching {path}.")
        while True:
            actual = int(path.stat().st_mtime)
            if previous == actual:
                sleep(60)
            else:
                previous = actual
                print(f"Modification detected on {path}.")
                if path.suffix.lower() in (".css", ".scss"):
                    process_single_css_file(str(path))
                else:
                    process_single_html_file(str(path))
    elif path.suffix.lower() in (".css", ".scss"):
        process_single_css_file(str(path))
    else:
        process_single_html_file(str(path))


def prefixer_extensioner(path: str) -> str:
    path_obj = Path(path)
    extension = path_obj.suffix.lower()
    filename = path_obj.stem
    filename = args.prefix + filename if args.prefix else filename
    return str(path_obj.parent / (filename + extension))


def process_single_css_file(css_path: str) -> str:
    global args
    original_css = Path(css_path).read_text(encoding="utf-8-sig")
    pretty_css = css_prettify(original_css, args.justify, args.extraline)
    if args.timestamp:
        taim = f"/* {datetime.now().replace(microsecond=0).isoformat(' ')} */ "
        pretty_css = taim + pretty_css
    min_css_path = prefixer_extensioner(css_path)
    Path(min_css_path).write_text(pretty_css, encoding="utf-8")
    return pretty_css


def process_single_html_file(html_path: str) -> str:
    with Path(html_path).open(encoding="utf-8-sig") as html_file:
        pretty_html = html_prettify(html_file.read(), args.extraline)
    html_path = prefixer_extensioner(html_path)
    Path(html_path).write_text(pretty_html, encoding="utf-8")
    return pretty_html


def make_arguments_parser() -> Namespace:
    parser = ArgumentParser(
        description=__doc__,
        epilog="CSS-HTML-Prettify:\n    Takes file or folder full path string and process all CSS/SCSS/HTML found.\n    If argument is not file/folder will fail. Check Updates works on Python3.\n    StdIn to StdOut is deprecated since may fail with unicode characters.\n    CSS Properties are AlphaSorted,to help spot cloned ones,Selectors not.\n    Watch works for whole folders, with minimum of ~60 Secs between runs.",
    )
    parser.add_argument("--version", action="version", version="1.4.7")
    parser.add_argument("fullpath", metavar="fullpath", type=str, help="Full path to local file or folder.")
    parser.add_argument("--prefix", type=str, help="Prefix string to prepend on output filenames.")
    parser.add_argument("--timestamp", action="store_true", help="Add a Time Stamp on all CSS/SCSS output files.")
    parser.add_argument("--quiet", action="store_true", help="Quiet, Silent, force disable all Logging.")
    parser.add_argument("--after", type=str, help="Command to execute after run (Experimental).")
    parser.add_argument("--before", type=str, help="Command to execute before run (Experimental).")
    parser.add_argument("--watch", action="store_true", help="Re-Compress if file changes (Experimental).")
    parser.add_argument("--group", action="store_true", help="Group Alphabetically CSS Poperties by name.")
    parser.add_argument("--justify", action="store_true", help="Right Justify CSS Properties (Experimental).")
    parser.add_argument("--extraline", action="store_true", help="Add 1 New Line for each New Line (Experimental)")
    global args
    args = parser.parse_args()
    return args


def main() -> None:
    from multiprocessing import get_context

    make_arguments_parser()
    global log
    if args.before and getoutput:
        print(getoutput(str(args.before)))
    if Path(args.fullpath).is_file() and args.fullpath.endswith((".css", ".scss")):
        print("Target is a CSS / SCSS File.")
        list_of_files = str(args.fullpath)
        process_single_css_file(args.fullpath)
    elif Path(args.fullpath).is_file() and args.fullpath.endswith((".htm", ".html")):
        print("Target is a HTML File.")
        list_of_files = str(args.fullpath)
        process_single_html_file(args.fullpath)
    elif Path(args.fullpath).is_dir():
        print("Target is a Folder with CSS / SCSS, HTML, JS.")
        print("Processing a whole Folder may take some time...")
        list_of_files = walk2list(args.fullpath, (".css", ".scss", ".html", ".htm"), ".min.css")
        pool = get_context("spawn").Pool(4)
        pool.map(process_multiple_files, list_of_files)
        pool.close()
        pool.join()
    else:
        print("File or folder not found,or cant be read,or I/O Error.")
        sys.exit(1)
    if args.after and getoutput:
        print(getoutput(str(args.after)))
    print(f"\n {'-' * 40} \n Files Processed: {list_of_files}.")
    print(f"Number of Files Processed:\n          {(len(list_of_files) if isinstance(list_of_files, tuple) else 1)}")


if __name__ in "__main__":
    raise SystemExit(main())
