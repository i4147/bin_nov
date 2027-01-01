#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Create a starter HTML5 template file in the current directory.

## Goal
Writes a small fixed HTML5 boilerplate document to a file (default index.html) and prints a confirmation line. Useful as a quick page scaffold on the device.

## Interface
- create_html_template(filename: str = "index.html") -> None: writes the template to filename and prints a success or error message.
Entry: the main guard calls create_html_template() with the default name (no CLI arguments are read).

## Behavior
- Template content, UTF-8, overwriting any existing file: the lines listed here joined by newline characters with a final trailing newline — the HTML5 DOCTYPE declaration; the html tag with lang attribute en; the head opening tag; a four-space indented meta declaring charset UTF-8; a four-space indented viewport meta with content width=device-width, initial-scale=1.0; a title element containing the text Document; the head closing tag; the body opening tag; a four-space indented h1 containing Hello, World!; a four-space indented HTML comment placeholder reading Your content here; the body closing tag; the html closing tag.
- On success print "Successfully created {filename} in {Path.cwd()}".
- Any exception during the write is caught by a broad except and printed as "Error: {e}"; in that case the script still exits with status 0.

## Constraints
- stdlib only: pathlib.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path


def create_html_template(filename: str = "index.html") -> None:
    html_template = '<!DOCTYPE html>\n<html lang="en">\n<head>\n    <meta charset="UTF-8">\n    <meta name="viewport" content="width=device-width, initial-scale=1.0">\n    <title>Document</title>\n</head>\n<body>\n    <h1>Hello, World!</h1>\n    <!-- Your content here -->\n</body>\n</html>\n'
    try:
        Path(filename).write_text(html_template, encoding="utf-8")
        print(f"Successfully created {filename} in {Path.cwd()}")
    except Exception as e:
        print(f"Error: {e}")


if __name__ == "__main__":
    create_html_template()
