#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux script that renders a URL in a headless browser, saves a screenshot, and extracts the page's visible text to a sibling .txt file.

## Goal
For one URL given on the command line, produce example.png (screenshot) and <url stem>.txt (body text) in the working directory, then print the viewport dimensions.

## Interface
- async def main(): no parameters; the URL comes from sys.argv[1].
- pyppeteer is imported inside main (from pyppeteer import launch).
- The module has no main guard: at import it runs asyncio.get_event_loop().run_until_complete(main()).

## Behavior & Invariants
- Launch the default headless browser, open a new page, and navigate to the URL.
- Save a screenshot to example.png (screenshot options passed as a dict with a path key).
- Extract document.body.textContent via page.evaluate with force_expr=True and write it UTF-8 to Path(url).with_suffix(".txt") — for input foo.html the output is foo.txt.
- Evaluate a JavaScript snippet returning clientWidth, clientHeight, and window.devicePixelRatio, and print the resulting dict.
- Close the browser before exiting; navigation and network errors propagate uncaught.
- With no argument the script fails on sys.argv[1] with IndexError.

## Constraints
Stdlib: asyncio, pathlib, sys. Third-party pyppeteer: launch(), page.newPage(), page.goto(url), page.screenshot(options), page.evaluate(expr, force_expr=True), browser.close().  and from __future__ import annotations required.
"""

from __future__ import annotations
import asyncio
from pathlib import Path
import sys


async def main():
    from pyppeteer import launch

    url = sys.argv[1]
    browser = await launch()
    page = await browser.newPage()
    await page.goto(url)
    await page.screenshot({"path": "example.png"})
    content = await page.evaluate("document.body.textContent", force_expr=True)
    outfile = Path(url).with_suffix(".txt")
    Path(outfile).write_text(content, encoding="utf-8")
    dimensions = await page.evaluate("""() => {
        return {
            width: document.documentElement.clientWidth,
            height: document.documentElement.clientHeight,
            deviceScaleFactor: window.devicePixelRatio,
        }
    }""")
    print(dimensions)
    await browser.close()


asyncio.get_event_loop().run_until_complete(main())
