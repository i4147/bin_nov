#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a script that recursively finds HTML files under the current directory and generates a merged template.html containing a table of contents plus every page's body wrapped in labeled sections.

## Goal
All *.html files (excluding any named template.html) plus *.htm files are collected from the current directory tree, sorted. The script builds a single self-contained HTML template: head with charset and viewport metas, the given title, the union of meta and link tags found in source heads (deduplicated), an embedded CSS style block, and deduplicated head script tags (only scripts that carry a src); the body carries the union of body class names from the sources, an h1 title, a table of contents linking each source by its file stem, and one section per source holding its body inner HTML (or the whole document when it has no body). Sections carry class "merged-content" and data-source="{filename}" plus a comment line naming the source path relative to the current directory; inline JavaScript gives each section an id derived from its data-source with the extension stripped and makes TOC clicks smooth-scroll to the target. Success prints "Template created successfully: {out}" then "Merged {n} HTML files"; main then prints "Output file: template.html". No input files -> print "No HTML files found" and stop.

## Interface
- _RGLIB_SKIP_DIRS standard skip set; rglob(root, pattern="*", skip_dirs=None): scandir-based recursive matcher, never follows symlinks, prunes skip_dirs names, swallows OSError, delegates to Path.rglob for slashed patterns.
- find_html_files(cwd: str = ".") -> list[Path]: resolved root, "*.html" minus template.html plus "*.htm", sorted.
- extract_common_structure(html_files: list[Path]) -> dict with keys meta_tags, link_tags, script_tags (string lists, deduplicated via set) and body_class (space-joined set of body class names, empty string when none). Per-file parse errors print "Error processing {path}: {e}" and skip that file.
- merge_html_content(html_files: list[Path]) -> str: section wrappers joined; per-file errors print "Error merging {path}: {e}".
- create_template_html(html_files: list[Path], output_file: str = "template.html", title: str = "Merged HTML Template") -> bool: returns False for an empty list or on write errors ("Error writing template: {e}"); writes UTF-8.
- main() -> None (no CLI options).

## Behavior & Invariants
- bs4.BeautifulSoup with the "html.parser" builder is imported lazily inside the two functions that need it; it is the only third-party dependency.
- TOC entries look like list items anchoring to "#{stem}" with the displayed text being the path relative to the current directory.
- Failed reads and parses never abort the run; partial input still produces a template.

## Spec Gaps
- The exact CSS rules inside the style block are cosmetic; reproduce a comparable embedded stylesheet targeting body, .container, .merged-content (including a ::before rule that displays the data-source attribute), h1-h3, and .toc elements.

## Constraints
Stdlib fnmatch, os, pathlib only. Third-party bs4.  and from __future__ import annotations required. Entrypoint raises SystemExit(main()).
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path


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


def find_html_files(cwd: str = ".") -> list[Path]:
    root_path = Path(cwd).resolve()
    html_files = [path for path in rglob(root_path, "*.html") if path.name != "template.html"]
    for path in rglob(root_path, "*.htm"):
        html_files.append(path)
    return sorted(html_files)


def extract_common_structure(html_files: list[Path]) -> dict:
    from bs4 import BeautifulSoup

    body_classes = []
    meta_tags = []
    link_tags = []
    script_tags = []
    for path in html_files:
        try:
            with Path(path).open(encoding="utf-8") as f:
                soup = BeautifulSoup(f.read(), "html.parser")
                if soup.head:
                    meta_tags.extend(str(meta) for meta in soup.head.find_all("meta"))
                    link_tags.extend(str(link) for link in soup.head.find_all("link"))
                    script_tags.extend(str(script) for script in soup.head.find_all("script") if script.get("src"))
                if soup.body and soup.body.get("class"):
                    body_classes.extend(soup.body.get("class"))
        except Exception as e:
            print(f"Error processing {path}: {e}")
    common_meta = list(set(meta_tags))
    common_links = list(set(link_tags))
    common_scripts = list(set(script_tags))
    common_body_class = " ".join(set(body_classes)) if body_classes else ""
    return {
        "meta_tags": common_meta,
        "link_tags": common_links,
        "script_tags": common_scripts,
        "body_class": common_body_class,
    }


def merge_html_content(html_files: list[Path]) -> str:
    from bs4 import BeautifulSoup

    merged_sections = []
    for path in html_files:
        try:
            with Path(path).open(encoding="utf-8") as f:
                soup = BeautifulSoup(f.read(), "html.parser")
                content = soup.body.decode_contents() if soup.body else str(soup)
                section_html = f"""
    <!-- Content from: {path.relative_to(Path.cwd())} -->
    <section class="merged-content" data-source="{path.name}">
        {content}
    </section>
"""
                merged_sections.append(section_html)
        except Exception as e:
            print(f"Error merging {path}: {e}")
    return "".join(merged_sections)


def create_template_html(
    html_files: list[Path], output_file: str = "template.html", title: str = "Merged HTML Template"
) -> bool:
    if not html_files:
        print("No HTML files found")
        return False
    print(f"Processing {len(html_files)} HTML files...")
    structure = extract_common_structure(html_files)
    merged_content = merge_html_content(html_files)
    template = f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    {chr(10).join("    " + tag for tag in structure["meta_tags"])}
    {chr(10).join("    " + tag for tag in structure["link_tags"])}
    <style>
            body {{
                font-family: Arial, sans-serif;
                line-height: 1.6;
                margin: 0;
                padding: 20px;
                background-color:
            }}
            .container {{
                max-width: 1200px;
                margin: 0 auto;
                background: white;
                padding: 20px;
                box-shadow: 0 0 10px rgba(0,0,0,0.1);
            }}
            .merged-content {{
                margin-bottom: 40px;
                padding: 20px;
                border-left: 4px solid
                background:
            }}
            .merged-content::before {{
                content: attr(data-source);
            display: block;
            font-weight: bold;
            color:
            margin-bottom: 10px;
            font-size: 0.9em;
        }}
        h1, h2, h3 {{
            color:
        }}
        .toc {{
            background:
            padding: 20px;
            margin-bottom: 30px;
            border-radius: 5px;
        }}
        .toc h2 {{
            margin-top: 0;
        }}
        .toc ul {{
            list-style: none;
            padding-left: 0;
        }}
        .toc li {{
            margin: 5px 0;
        }}
        .toc a {{
            color:
            text-decoration: none;
        }}
        .toc a:hover {{
            text-decoration: underline;
            }}
    </style>
    {chr(10).join("    " + tag for tag in structure["script_tags"])}
</head>
<body{' class="' + structure["body_class"] + '"' if structure["body_class"] else ""}>
    <div class="container">
        <h1>{title}</h1>
        <div class="toc">
            <h2>Table of Contents</h2>
            <ul>
        {
        chr(10).join(
            f'                <li><a href="#{Path(f).stem}">{Path(f).relative_to(Path.cwd())}</a></li>'
            for f in html_files
        )
    }
            </ul>
        </div>
{merged_content}
    </div>
    <script>
        document.querySelectorAll('.toc a').forEach(anchor => {{
            anchor.addEventListener('click', function (e) {{
                e.preventDefault();
                const target = document.querySelector(this.getAttribute('href'));
                if (target) {{
                    target.scrollIntoView({{ behavior: 'smooth' }});
                }}
            }});
        }});
        document.querySelectorAll('.merged-content').forEach((section, index) => {{
            const source = section.getAttribute('data-source');
            const id = source.replace(/\\.html?$/, '');
            section.id = id;
        }});
    </script>
</body>
</html>
"""
    try:
        Path(output_file).write_text(template, encoding="utf-8")
        print(f"Template created successfully: {output_file}")
        print(f"Merged {len(html_files)} HTML files")
        return True
    except Exception as e:
        print(f"Error writing template: {e}")
        return False


def main() -> None:
    html_files = find_html_files()
    success = create_template_html(html_files, output_file="template.html", title="Merged HTML Template")
    if success:
        print("Output file: template.html")


if __name__ == "__main__":
    raise SystemExit(main())
