#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI image scraper that searches Google Images with query filters, collects result image URLs with headless Selenium Chrome, and downloads them in parallel through a selectable HTTP backend into a local directory.

## Goal
Given a search query plus optional filters (exact, optional, and excluded words, custom or categorized size, aspect ratio, dominant colour or colour type, image type, file type, site restriction, SafeSearch, usage rights), the tool builds a Google Images search URL, drives headless Chrome to scroll and open thumbnails until the requested number of full-size image URLs is collected, then downloads the images concurrently into an output directory, naming them image_NNN with an extension derived from the served content type. It runs on Android/Termux where a chromedriver binary may be supplied explicitly.

## Interface
Functions:
- validDir(userDir: str) -> str: argparse type for the output directory; returns the argument unchanged in every case, including nonexistent paths (no validation is enforced).
- validSize(size: str): argparse type for custom size; accepts WIDTH*HEIGHT as digits separated by a literal asterisk and returns the list of the two numeric strings; anything else raises argparse.ArgumentTypeError with the message "Custom size must be in 'WIDTH*HEIGHT' format (e.g. 1920*1080)."
- getParams(sysArgs: Any) -> dict: build the parser (description "Get arguments for searching and downloading Google images") and return vars(namespace) with the query word list joined into one stripped string. Flags: -q/--query (str, required, one or more words); -l/--limit int default 3; -o/--outputDir type validDir; -c/--chromedriver str (full path to the chromedriver binary); -b/--backend choices requests, pycurl, httpx, default requests; -t/--threads int default 4; -epq/--exactQuery, -oq/--optionalQuery, -eq/--exceptQuery each str default empty; -cs/--customSize type validSize and -sz/--size choices s, m, l, i, >2MP, >4MP, >6MP, >8MP, >10MP, >12MP, >15MP, >20MP, >40MP, >70MP, >400*300, >640*480, >800*600, >1024*768 inside one mutually exclusive optional group; -ar/--aspectRatio choices s, t, w, p; -co/--colour choices red, orange, yellow, green, teal, blue, purple, pink, white, gray, black, brown and -ct/--colourType choices full-colour, black-and-white, transparent inside another mutually exclusive optional group; -it/--imageType choices face, photo, clipart, lineart, animated; -ft/--fileType choices jpg, gif, png, bmp, svg, webp, ico, raw; -s/--site str default empty; -ss/--SafeSearch store_true default False; -ur/--usageRights choices CC, Commercial, Other.
- compileParams(params: dict) -> dict: map every parameter through getParamValue with the query available for defaults.
- getParamValue(k: str, v: Sequence[Any], imgQuery: str): with a truthy value, translate size categories to Google tokens (s, m, l, i, 2mp through 70mp, qsvga, vga, svga, xvga); customSize becomes a space-prefixed imagesize:WIDTHxHEIGHT token; aspectRatio becomes iar:s, iar:t, iar:w, or iar:p; colourType becomes color, gray, or trans; SafeSearch becomes active when true, else images; usageRights becomes sur%3Acl for CC and sur%3Aol for Commercial and Other; every other key passes its value through. With a falsy value, limit defaults to 3, outputDir becomes the current directory joined with the query transformed by replacing every character outside word characters, whitespace, and dashes with an underscore and stripping; SafeSearch becomes images; everything else becomes an empty string.
- getSearchUrl(params: dict) -> str: https://www.google.com/search with as_st=y and tbm=isch, as_q set to the URL-quoted query followed by any raw customSize token, then URL-quoted as_epq, as_oq, as_eq, and the raw imgsz, imgc, imgcolor, imgtype, as_sitesearch, safe, as_filetype values, with tbs set to the aspect-ratio token, a space, and the usage-rights token.
- getImageUrls(params: dict, url: str) -> list[str]: headless Chrome collection loop (see Behavior); returns the collected URLs.
- download_with_requests(url: str, timeout: int = 10, headers: Any = None) -> tuple[bytes, str]: ImportError with a pip-install hint when requests is missing; GET, raise_for_status, return content and the content-type header (empty string when absent).
- download_with_httpx(url, timeout=10, headers=None) -> tuple[bytes, str]: same contract via an httpx.Client with follow_redirects True; ImportError hint when missing.
- download_with_pycurl(url, timeout=10, headers=None) -> tuple[bytes, str]: ImportError hint when missing; a Curl handle with FOLLOWLOCATION and the given timeout, a User-Agent taken from the headers (default Mozilla/5.0), body and headers captured in memory; a non-200 response raises Exception "HTTP Status Code N"; the content type is parsed from the raw headers decoded as iso-8859-1 ignoring errors.
- get_extension_from_content_type(content_type: str, default: str = ".jpg") -> str: substring mapping image/png to .png, image/gif to .gif, image/webp to .webp, image/bmp to .bmp, image/svg+xml to .svg, x-icon or vnd.microsoft.icon to .ico, image/jpeg to .jpg, else the default.
- single_download_worker(index: int, url: str, backend: Any, output_dir: Path, headers: Any) -> bool: lowercase the backend, dispatch to the matching downloader (unknown backend raises ValueError), pick the extension, write bytes to output_dir / "image_{index:03d}{ext}", print a success line naming the backend and file, and return True; any failure prints a failure line with a truncated URL and returns False without raising.
- downloadImages(params: dict, imageUrls: Sequence[str]) -> None: create the output directory, print a banner naming the count, backend, and directory, download with a ThreadPoolExecutor of params threads (default 4) submitting workers with one-based indexes, and print the final success tally.
- main(args: list[Any]) -> None: parse, compile, build the URL, collect URLs, and download them; with no URLs collected print "No image URLs found to download." Entry: main guard passing sys.argv[1:].

## Behavior and Invariants
- Browser phase: Chrome runs headless with no sandbox, GPU disabled, log level 3, and a desktop Windows Chrome 120 user-agent; window 1024x768. When a chromedriver path is supplied it is used via a Service, otherwise Selenium's default resolution applies; driver initialization failure prints "Could not initialize Chrome driver: ..." and exits 3.
- Collection scrolls to the bottom, inspects thumbnail images matching Google's Q4LuWd class, clicks each new thumbnail in order, and harvests http-prefixed source URLs from the full-size image elements (classes n3VNCb, iR330, r48fl), skipping duplicates, logging each collection as count versus limit with a 60-character URL preview, and stopping at the limit. When all visible thumbnails are processed, it clicks the show-more button (mye4qd class) when displayed; if that button is absent or hidden it prints "No more images found on Google." and stops. The driver always quits via finally, and the total is printed.
- Download phase: per-image failures are contained (printed, counted as failures) so one bad URL never stops the batch; file writes go to the configured directory which is created if missing; a summary line reports successes over total.
- Missing requests, httpx, or pycurl is tolerated at import time (module-level None) and reported only when that backend is actually selected.

## Constraints
Stdlib: argparse, concurrent.futures, io, os, pathlib, re, sys, typing, urllib.parse. Third-party: selenium is required (webdriver.ChromeOptions, webdriver.Chrome, webdriver.chrome.service.Service, webdriver.common.by.By); requests, httpx, and pycurl are optional and selected per run via -b, each wrapped in ImportError guards with actionable messages. Keep the thread-pool download model with per-image isolation and the extension-from-content-type naming.  and from __future__ import annotations required.

## Known Issues
The original validDir validator never rejects nonexistent directories despite its name; the contract keeps this permissive behavior intentionally, so the implementer must not add existence enforcement.

## Spec Gaps
The scraper depends on Google's internal CSS class names for thumbnails, full-size images, and the show-more button; these may change without notice. Implementers should treat the listed selectors as the current expected markup and keep them centralized and easy to update.
"""

from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import io
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Any, Iterable, Sequence
import urllib.parse

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By


try:
    import requests
except ImportError:
    requests: Any = None
try:
    import httpx
except ImportError:
    httpx: Any = None
try:
    import pycurl
except ImportError:
    pycurl: Any = None


def validDir(userDir: str) -> str:

    if userDir and Path(userDir).exists():
        return userDir
    elif not userDir:
        return userDir
    return userDir


def validSize(size: str):

    valid = re.search(r"^[0-9]+\*[0-9]+$", size)
    if valid:
        dimensions = re.findall(r"[0-9]+", size)
        return dimensions
    msg = "Custom size must be in 'WIDTH*HEIGHT' format (e.g. 1920*1080)."
    raise argparse.ArgumentTypeError(msg)


def getParams(sysArgs: Any):

    parser = argparse.ArgumentParser(description="Get arguments for searching and downloading Google images")
    parser.add_argument("-q", "--query", help="Query to search for", type=str, required=True, nargs="+")
    parser.add_argument("-l", "--limit", help="Max images to download (default: 3)", type=int, default=3)
    parser.add_argument("-o", "--outputDir", help="Full directory to store images in", type=validDir, required=False)
    parser.add_argument("-c", "--chromedriver", help="Full path to the chromedriver binary", type=str, required=False)
    parser.add_argument(
        "-b",
        "--backend",
        help="HTTP backend library to use for downloading images (requests [default], pycurl, httpx)",
        type=str,
        choices=["requests", "pycurl", "httpx"],
        default="requests",
    )
    parser.add_argument("-t", "--threads", help="Number of parallel download threads (default: 4)", type=int, default=4)
    parser.add_argument("-epq", "--exactQuery", help="Words that must be included", type=str, default="")
    parser.add_argument("-oq", "--optionalQuery", help="Words that are optional", type=str, default="")
    parser.add_argument("-eq", "--exceptQuery", help="Words that must not be included", type=str, default="")
    sizeGroup = parser.add_mutually_exclusive_group(required=False)
    sizeGroup.add_argument("-cs", "--customSize", help="Find image of specific size (e.g., 1920*1080)", type=validSize)
    sizeGroup.add_argument(
        "-sz",
        "--size",
        help="Find images of pre-defined size category",
        type=str,
        choices=[
            "s",
            "m",
            "l",
            "i",
            ">2MP",
            ">4MP",
            ">6MP",
            ">8MP",
            ">10MP",
            ">12MP",
            ">15MP",
            ">20MP",
            ">40MP",
            ">70MP",
            ">400*300",
            ">640*480",
            ">800*600",
            ">1024*768",
        ],
    )
    parser.add_argument(
        "-ar", "--aspectRatio", help="Find images of specific aspect ratio", type=str, choices=["s", "t", "w", "p"]
    )
    colourGroup = parser.add_mutually_exclusive_group(required=False)
    colourGroup.add_argument(
        "-co",
        "--colour",
        help="Find images containing specific colour",
        type=str,
        choices=[
            "red",
            "orange",
            "yellow",
            "green",
            "teal",
            "blue",
            "purple",
            "pink",
            "white",
            "gray",
            "black",
            "brown",
        ],
    )
    colourGroup.add_argument(
        "-ct",
        "--colourType",
        help="Find images of specific color type",
        type=str,
        choices=["full-colour", "black-and-white", "transparent"],
    )
    parser.add_argument(
        "-it",
        "--imageType",
        help="Type of image",
        type=str,
        choices=["face", "photo", "clipart", "lineart", "animated"],
    )
    parser.add_argument(
        "-ft",
        "--fileType",
        help="Type of file extension",
        type=str,
        choices=["jpg", "gif", "png", "bmp", "svg", "webp", "ico", "raw"],
    )
    parser.add_argument("-s", "--site", help="Specific site or domain to search", type=str, default="")
    parser.add_argument("-ss", "--SafeSearch", help="Enable SafeSearch filter", action="store_true", default=False)
    parser.add_argument(
        "-ur", "--usageRights", help="Filter by usage rights", type=str, choices=["CC", "Commercial", "Other"]
    )
    args = parser.parse_args(sysArgs)
    params = vars(args)
    params["query"] = " ".join(params["query"]).strip()
    return params


def compileParams(params: dict[str, Any]):
    imgQuery = params["query"]
    compiled = {}
    for key, value in params.items():
        compiled[key] = getParamValue(key, value, imgQuery)
    return compiled


def getParamValue(k: str, v: Sequence[Any], imgQuery: str):

    if v:
        if k == "size":
            sizeSwitcher = {
                "s": "s",
                "m": "m",
                "l": "l",
                "i": "i",
                ">2MP": "2mp",
                ">4MP": "4mp",
                ">6MP": "6mp",
                ">8MP": "8mp",
                ">10MP": "10mp",
                ">12MP": "12mp",
                ">15MP": "15mp",
                ">20MP": "20mp",
                ">40MP": "40mp",
                ">70MP": "70mp",
                ">400*300": "qsvga",
                ">640*480": "vga",
                ">800*600": "svga",
                ">1024*768": "xvga",
            }
            return sizeSwitcher.get(v, "")
        elif k == "customSize":
            return f" imagesize:{v[0]}x{v[1]}"
        elif k == "aspectRatio":
            ratioSwitcher = {"s": "iar:s", "t": "iar:t", "w": "iar:w", "p": "iar:p"}
            return ratioSwitcher.get(v, "")
        elif k == "colourType":
            colourSwitcher = {"full-colour": "color", "black-and-white": "gray", "transparent": "trans"}
            return colourSwitcher.get(v, "")
        elif k == "SafeSearch":
            return "active" if v else "images"
        elif k == "usageRights":
            typeSwitcher = {"CC": "sur%3Acl", "Commercial": "sur%3Aol", "Other": "sur%3Aol"}
            return typeSwitcher.get(v, "")
        else:
            return v
    elif k == "limit":
        return 3
    elif k == "outputDir":
        safe_folder = re.sub(r"[^\w\s-]", "_", imgQuery).strip()
        return Path(os.getcwd()).joinpath(safe_folder)
    elif k == "SafeSearch":
        return "images"
    else:
        return ""


def getSearchUrl(params: dict[str, Any]) -> str:

    searchUrl = (
        f"https://www.google.com/search?as_st=y&tbm=isch"
        f"&as_q={urllib.parse.quote(params['query'] or '')}{params.get('customSize', '')}"
        f"&as_epq={urllib.parse.quote(params.get('exactQuery', ''))}"
        f"&as_oq={urllib.parse.quote(params.get('optionalQuery', ''))}"
        f"&as_eq={urllib.parse.quote(params.get('exceptQuery', ''))}"
        f"&imgsz={params.get('size', '')}"
        f"&imgc={params.get('colourType', '')}"
        f"&imgcolor={params.get('colour', '')}"
        f"&imgtype={params.get('imageType', '')}"
        f"&as_sitesearch={params.get('site', '')}"
        f"&safe={params.get('SafeSearch', 'images')}"
        f"&as_filetype={params.get('fileType', '')}"
        f"&tbs={params.get('aspectRatio', '')} {params.get('usageRights', '')}"
    )
    return searchUrl


def getImageUrls(params: dict[str, Any], url: str):

    resultsIndex = 0
    imageUrls = []
    maxImages = params["limit"]
    chromeOptions = webdriver.ChromeOptions()
    chromeOptions.add_argument("-n", "--no-sandbox")
    chromeOptions.add_argument("-h", "--headless=new")
    chromeOptions.add_argument("-d", "--disable-gpu")
    chromeOptions.add_argument("log-level=3")
    chromeOptions.add_argument(
        "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
    try:
        if params.get("chromedriver"):
            service = Service(executable_path=params["chromedriver"])
            driver = webdriver.Chrome(service=service, options=chromeOptions)
        else:
            driver = webdriver.Chrome(options=chromeOptions)
    except Exception as e:
        print(f"Could not initialize Chrome driver: {e}")
        sys.exit(3)
    driver.set_window_size(1024, 768)
    driver.get(url)

    def scroll(drv: Any) -> None:
        drv.execute_script("window.scrollTo(0, document.body.scrollHeight);")

    try:
        while len(imageUrls) < maxImages:
            scroll(driver)
            thumbnails = driver.find_elements(By.CSS_SELECTOR, "img.Q4LuWd")
            resultsNo = len(thumbnails)
            if resultsIndex >= resultsNo:
                try:
                    loadButton = driver.find_element(By.CSS_SELECTOR, ".mye4qd")
                    if loadButton.is_displayed():
                        driver.execute_script("arguments[0].click();", loadButton)
                except Exception:
                    print("No more images found on Google.")
                    break
            for thumbnail in thumbnails[resultsIndex:resultsNo]:
                try:
                    thumbnail.click()
                    images = driver.find_elements(By.CSS_SELECTOR, "img.n3VNCb, img.iR330, img.r48fl")
                    for image in images:
                        imgSource = image.get_attribute("src")
                        if imgSource and imgSource.startswith("http") and imgSource not in imageUrls:
                            imageUrls.append(imgSource)
                            print(f"Collected URL ({len(imageUrls)}/{maxImages}): {imgSource[:60]}...")
                            if len(imageUrls) >= maxImages:
                                break
                    if len(imageUrls) >= maxImages:
                        break
                except Exception:
                    continue
            resultsIndex = resultsNo
    finally:
        driver.quit()
    print(f"Done getting URLs. Total retrieved: {len(imageUrls)}")
    return imageUrls


def download_with_requests(url: str, timeout: int = 10, headers: Any = None) -> tuple[bytes, str]:
    if requests is None:
        msg = "The 'requests' library is not installed (`pip install requests`)."
        raise ImportError(msg)
    resp = requests.get(url, headers=headers, timeout=timeout)
    resp.raise_for_status()
    content_type = resp.headers.get("content-type", "")
    return resp.content, content_type


def download_with_httpx(url: str, timeout: int = 10, headers: Any = None) -> tuple[bytes, str]:
    if httpx is None:
        msg = "The 'httpx' library is not installed (`pip install httpx`)."
        raise ImportError(msg)
    with httpx.Client(follow_redirects=True, timeout=timeout) as client:
        resp = client.get(url, headers=headers)
        resp.raise_for_status()
        content_type = resp.headers.get("content-type", "")
        return resp.content, content_type


def download_with_pycurl(url: str, timeout: int = 10, headers: dict[str, Any] | None = None) -> tuple[bytes, str]:

    if pycurl is None:
        msg = "The 'pycurl' library is not installed (`pip install pycurl`)."
        raise ImportError(msg)
    buffer = io.BytesIO()
    header_buffer = io.BytesIO()
    c = pycurl.Curl()
    c.setopt(c.URL, url)
    c.setopt(c.WRITEDATA, buffer)
    c.setopt(c.HEADERFUNCTION, header_buffer.write)
    c.setopt(c.FOLLOWLOCATION, True)
    c.setopt(c.TIMEOUT, timeout)
    user_agent = headers.get("User-Agent", "Mozilla/5.0") if headers else "Mozilla/5.0"
    c.setopt(c.USERAGENT, user_agent)
    c.perform()
    status_code = c.getinfo(c.RESPONSE_CODE)
    c.close()
    if status_code != 200:
        msg = f"HTTP Status Code {status_code}"
        raise Exception(msg)
    header_text = header_buffer.getvalue().decode("iso-8859-1", errors="ignore")
    content_type = ""
    for line in header_text.splitlines():
        if line.lower().startswith("content-type:"):
            content_type = line.split(":", 1)[1].strip()
    return buffer.getvalue(), content_type


def get_extension_from_content_type(content_type: str, default: str = ".jpg") -> str:
    if "image/png" in content_type:
        return ".png"
    elif "image/gif" in content_type:
        return ".gif"
    elif "image/webp" in content_type:
        return ".webp"
    elif "image/bmp" in content_type:
        return ".bmp"
    elif "image/svg+xml" in content_type:
        return ".svg"
    elif "image/x-icon" in content_type or "image/vnd.microsoft.icon" in content_type:
        return ".ico"
    elif "image/jpeg" in content_type:
        return ".jpg"
    return default


def single_download_worker(index: int, url: str, backend: Any, output_dir: Path, headers: Any) -> bool:

    backend = backend.lower()
    try:
        if backend == "requests":
            file_content, content_type = download_with_requests(url, headers=headers)
        elif backend == "httpx":
            file_content, content_type = download_with_httpx(url, headers=headers)
        elif backend == "pycurl":
            file_content, content_type = download_with_pycurl(url, headers=headers)
        else:
            msg = f"Unknown backend requested: {backend}"
            raise ValueError(msg)
        ext = get_extension_from_content_type(content_type)
        filename = f"image_{index:03d}{ext}"
        filepath = Path(output_dir).joinpath(filename)
        with open(filepath, "wb") as f:
            f.write(file_content)
        print(f"[+] [{backend.upper()}] Downloaded: {filename}")
        return True
    except Exception as err:
        print(f"[-] [{backend.upper()}] Failed image {index} ({url[:40]}...): {err}")
        return False


def downloadImages(params: dict[str, Any], imageUrls: Sequence[str]) -> None:

    backend = params.get("backend", "requests")
    picDir = params["outputDir"]
    thread_count = params.get("threads", 4)
    os.makedirs(picDir, exist_ok=True)
    print(f"\nDownloading {len(imageUrls)} images using backend '{backend}' into '{picDir}'...")
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
    }
    success_count = 0
    with ThreadPoolExecutor(max_workers=thread_count) as executor:
        futures = [
            executor.submit(single_download_worker, idx + 1, url, backend, picDir, headers)
            for idx, url in enumerate(imageUrls)
        ]
        for future in as_completed(futures):
            if future.result():
                success_count += 1
    print(f"\nFinished: {success_count}/{len(imageUrls)} images successfully saved.")


def main(args: list[Any]) -> None:
    params = getParams(args)
    params = compileParams(params)
    url = getSearchUrl(params)
    imageUrls = getImageUrls(params, url)
    if imageUrls:
        downloadImages(params, imageUrls)
    else:
        print("No image URLs found to download.")


if __name__ == "__main__":
    main(sys.argv[1:])
