#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement urldownloader.py, an import-only download helper library built on requests, for fetching URLs and saving them with resume support.

## Goal
get_resource fetches a URL (or anything requests can read) and returns its text; save_file stores a URL's payload under a name derived from the URL; SaveToDisk streams the body to a temp file with HTTP range resume and moves it into place. Importing the module has no side effects.

## Interface
__all__ = ["SaveToDisk", "get_resource", "save_file"]; __version__ = "1.0.5".
- get_resource(url: str, timeout: int = 4, wait: int = 2, tries: int = 10, get_function: Callable[..., Response] = get) -> Optional[str]: response text, or None when every attempt failed.
- save_file(url: str, file_path: str, file_name: str = "", timeout: int = 4, wait: int = 2, tries: int = 10, save_class: Callable[..., SaveToDisk] = SaveToDisk) -> bool: True when the file exists or was downloaded; an empty file_name is derived from the URL (prefer a trailing word-dot-word token before a query or fragment; else the last path segment after stripping trailing slashes).
- SaveToDisk(file_path: Path, url: str) with get(self, url: str, headers: dict[str, str], timeout: int) -> bool.
- Internal retry helper shared by both: loops attempts sleeping i seconds on try i (i from wait to tries-1), calls get_function(url, headers={"User-agent": "Chrome"}, timeout=timeout), returns the first truthy result; ConnectionError is logged (a "Read timed out" message logs info, anything else logs error plus exception) and the loop continues; exhaustion returns None.

## Behavior & Invariants
- SaveToDisk temp path: system temp dir plus the sha224 hex digest of the URL plus the target suffix.
- get() resumes from the temp file size via a Range header, accepts only status 200 or 206, appends 256-byte chunks, then moves the temp file to the destination (skipping the move with an info log when the destination already exists); non-2xx/206 logs the status and returns False.
- All logging uses loguru, imported inside the methods.

## Constraints
Termux shebang; from __future__ import annotations; third-party exactly: requests (Response, get) and loguru; stdlib hashlib.sha224, pathlib, re, shutil.move, tempfile.gettempdir, time.sleep, typing. Main guard just raises SystemExit(0).
"""

from __future__ import annotations
from hashlib import sha224
from pathlib import Path
from re import findall
from shutil import move
from tempfile import gettempdir
from time import sleep
from typing import TYPE_CHECKING, Any, Callable, Optional

from requests import Response, get


__all__: list[str] = ["SaveToDisk", "get_resource", "save_file"]
__version__: str = "1.0.5"


class SaveToDisk:
    def __init__(self, file_path: Path, url: str) -> None:

        self._temp_path: Path = Path(gettempdir(), sha224(bytes(url, encoding="UTF-8")).hexdigest() + file_path.suffix)
        self._file_path: Path = file_path

    def _move_temporary(self, url: str) -> bool:

        from loguru import logger

        if self._file_path.exists():
            logger.info("File already exists")
            return True
        move(self._temp_path, self._file_path)
        logger.info("DOWNLOADED: %s TO %s" % (url, self._file_path))
        return True

    def get(self, url: str, headers: dict[str, str], timeout: int) -> bool:

        from loguru import logger

        resume_byte_pos: int = self._temp_path.stat().st_size if self._temp_path.exists() else 0
        headers["Range"] = "bytes=%d-" % resume_byte_pos
        response: Response = get(url, headers=headers, stream=True, timeout=timeout)
        if response.status_code not in (200, 206):
            logger.info("Wrong http response %s %s" % (response.status_code, response.text))
            return False
        for chunk in response.iter_content(chunk_size=256):
            if chunk:
                with open(self._temp_path, "ab") as f:
                    f.write(chunk)
        return self._move_temporary(url)


def _get_url_data(url: str, get_function: Callable[..., Any], tries: int, timeout: int, wait: int) -> Optional[Any]:

    from loguru import logger

    for i in range(wait, tries):
        try:
            sleep(i)
            result = get_function(url, headers={"User-agent": "Chrome"}, timeout=timeout)
            if result:
                return result
        except ConnectionError as e:
            if "Read timed out" in str(e):
                logger.info("Read timeout (try %s)" % i)
            else:
                logger.error("Error on try %s" % i)
                logger.exception(e)
    return None


def _get_file_name(url: str) -> str:

    url = url.strip("/")
    result = findall(r"/(\w+\.\w+)[?|$]", url)
    if result:
        return result[-1]
    return url.split("/")[-1]


def save_file(
    url: str,
    file_path: str,
    file_name: str = "",
    timeout: int = 4,
    wait: int = 2,
    tries: int = 10,
    save_class: Callable[..., SaveToDisk] = SaveToDisk,
) -> bool:

    from loguru import logger

    if not file_name:
        file_name = _get_file_name(url=url)
    path = Path(file_path, file_name)
    if path.exists():
        logger.info("File exists %s" % file_name)
        return True
    return bool(_get_url_data(url, save_class(file_path=path, url=url).get, tries=tries, timeout=timeout, wait=wait))


def get_resource(
    url: str, timeout: int = 4, wait: int = 2, tries: int = 10, get_function: Callable[..., Response] = get
) -> Optional[str]:
    data = _get_url_data(url, get_function, tries=tries, timeout=timeout, wait=wait)
    if data:
        return data.text
    return data


if __name__ == "__main__":
    raise SystemExit(0)
