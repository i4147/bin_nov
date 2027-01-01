#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an email-harvesting website crawler that starts at a command-line URL, follows same-hostname links two levels deep, caches pages and addresses in a SQLite database, saves page HTML under data/html/, and exports emails and domains to sorted CSV files.

## Goal
Crawl one site on Termux: fetch the start URL, harvest email addresses, and when the landing page has none, follow same-hostname links one more level, storing per-link emails. All state lives relative to the working directory: SQLite database data/crawler.sqlite (via SQLAlchemy), HTML snapshots under data/html/, exports data/emails.csv and data/domains.csv, and loguru logs under logs/ (created at import). The module is importable (importing it opens the DB connection) and runnable as a script.

## Interface
Module constants: DEBUG (bool, True); DATABASE_NAME = "data/crawler.sqlite"; HTML_DIR = Path("data/html"); EMAILS_FILENAME = Path("data/emails.csv"); DOMAINS_FILENAME = Path("data/domains.csv"); LOG_DIR = Path("logs"); MAX_SEARCH_RESULTS = 150. Compiled case-insensitive regexes: google_adurl_regex (captures an adurl= parameter value up to a double quote), google_url_regex (captures the destination of Google result links of the form url?q=<value> terminated by the HTML-escaped ampersand sequence), email_regex (local part of letters, digits, dot, underscore, percent, plus, hyphen, at sign, domain labels of letters, digits, dot, hyphen, and a 2 to 24 letter TLD), url_regex (opening anchor tag: whitespace after the tag name, any non-greater-than attributes, href quoted with single or double quotes, value captured). A module-level logger writing logs/pycrawler.log with midnight rotation, retention 1, level DEBUG when DEBUG else INFO; a module-level db = CrawlerDb() connected at import time.
- class CrawlerDb: __init__(self) -> None (all attributes None/False); connect(self) -> bool; enqueue(self, url: str, emails: list[str] | None = None) -> bool; dequeue(self) -> Any; crawled(self, website: Any, new_emails: str | None = None) -> None; get_all_emails(self) -> set[str] | None; get_all_domains(self) -> set[str] | None; save_html(self, filename: str, html: str) -> None; close(self) -> None.
- retrieve_html(url: str) -> str | None; find_emails_in_html(html: str | None) -> set[str]; find_links_in_html_with_same_hostname(url: str, html: str | None) -> set[str]; find_emails_2_level_deep(url: str) -> set[str]; crawl(keywords: str) -> None; main() -> None.
CLI: no argparse. Without arguments print a three-line usage block (python email_crawler.py <keywords>, python email_crawler.py --emails | -e, python email_crawler.py --domains | -d) and exit 1. With --emails/-e export emails; --domains/-d export domains; any other argument is a crawl start URL (matched case-insensitively but passed through with its original case).

## Behavior & Invariants
- Database: one table website (integer primary key id, non-null url, has_crawled boolean default false, nullable emails string holding comma-joined addresses). connect creates the data directory, engine, connection, and tables, and returns whether the connection succeeded. enqueue is idempotent per URL (False when present or disconnected); with emails given the row is inserted already crawled. dequeue returns the first row with has_crawled false (row exposing url and id) or False when empty or disconnected. crawled marks the row crawled and stores the new email string or None. get_all_emails collects every nonempty, whitespace-stripped comma piece of every emails field into a set; get_all_domains parses each URL, skips rows without a hostname, and keeps the last three hostname labels when there are at least three and the second-level label is shorter than four characters (co.uk style), otherwise the last two labels, or the whole hostname when it has fewer than two labels. close closes the connection, disposes the engine, and clears the connected flag. save_html creates HTML_DIR and writes the page via dh.atomic_write (UTF-8, errors replaced).
- retrieve_html sends a request with User-Agent "Just-Crawling/0.2", a 15-second timeout, decodes the body using the response's content charset (defaulting to UTF-8) with errors replaced, and logs "Crawling <url>" per fetch; every exception logs "Exception at url: <url>" and yields None.
- find_emails_in_html returns the lowercased set of all regex matches (empty set for empty/missing HTML). find_links_in_html_with_same_hostname urljoins each href against the page URL, skips empty hrefs, fragments, and javascript: links (case-insensitive), and keeps an absolute link only when its parsed hostname (lowercased) equals the page's (lowercased) - a strict same-host filter; per-link exceptions are skipped.
- Two-level crawl: emails on the landing page short-circuit and are returned; otherwise log that the crawl proceeds to level 2, fetch each same-host link, and enqueue links that yield emails (enqueue(link, list(emails))); the function returns an empty set - level-2 emails live only in the database.
- crawl(keywords): logs separator lines and the keyword; for start offsets 0, 10, ... below MAX_SEARCH_RESULTS builds https Google search URLs with the URL-encoded query and start parameter, skipping failed fetches, and enqueues the percent-decoded targets from both Google regexes. Then the drain loop: dequeue until exhausted; run the two-level crawl per URL; mark the row crawled with the comma-joined emails or None.
- Export modes log a banner, fetch the set (empty when the database returns None), log its size, create the file's parent directory, and atomically write newline-joined sorted entries, then log the save path. KeyboardInterrupt logs "Stopping (KeyboardInterrupt)" and exits 1; any other exception logs "EXCEPTION: <exc>" with a full traceback; the database is always closed in a finally block.

## Constraints
- ; `from __future__ import annotations` required.
- Stdlib as used: pathlib.Path, re, sys, traceback, typing, urllib.error, urllib.parse, urllib.request. Third-party as used: dh.atomic_write(path, text, encoding="utf-8", errors="replace") atomic text writer; loguru (logger.add with rotation/retention/level, brace-style message formatting); SQLAlchemy modern select(table) style - create_engine, MetaData/Table/Column (Integer, Unicode, Boolean), select(self.website_table).where(...), insert().values(...), update().where(...).values(...), explicit commit - imported lazily inside the CrawlerDb methods. No other third-party dependencies.
- Keep the module-level db singleton connected at import, the regex-driven extraction with lowercased emails, the strict same-hostname link filter, and the enqueue/drain queue design.

## Spec Gaps
- Page HTML saving (save_html) is part of the class contract but the crawl loop as specified does not invoke it; whether snapshots are written during crawling is left to the implementer as long as the method exists and behaves as described.
"""

from __future__ import annotations
from pathlib import Path
import re
import sys
import traceback
from typing import TYPE_CHECKING, Any
import urllib.error
import urllib.parse
import urllib.request

from dh import atomic_write
from loguru import logger


DEBUG: bool = True
DATABASE_NAME: str = "data/crawler.sqlite"
HTML_DIR: Path = Path("data/html")
EMAILS_FILENAME: Path = Path("data/emails.csv")
DOMAINS_FILENAME: Path = Path("data/domains.csv")
LOG_DIR: Path = Path("logs")
MAX_SEARCH_RESULTS: int = 150

LOG_DIR.mkdir(parents=True, exist_ok=True)
logger.add(LOG_DIR / "pycrawler.log", rotation="midnight", retention=1, level="DEBUG" if DEBUG else "INFO")


class CrawlerDb:
    def __init__(self) -> None:
        self.connected = False
        self.engine: Any = None
        self.connection: Any = None
        self.metadata: Any = None
        self.website_table: Any = None

    def connect(self) -> bool:

        from sqlalchemy import Boolean, Column, Integer, MetaData, Table, Unicode, create_engine

        Path(DATABASE_NAME).parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(f"sqlite:///{DATABASE_NAME}")
        self.connection = self.engine.connect()
        self.connected = bool(self.connection)
        self.metadata = MetaData()
        self.website_table = Table(
            "website",
            self.metadata,
            Column("id", Integer, primary_key=True),
            Column("url", Unicode, nullable=False),
            Column("has_crawled", Boolean, default=False),
            Column("emails", Unicode, nullable=True),
        )
        self.metadata.create_all(self.engine)
        return self.connected

    def enqueue(self, url: str, emails: list[str] | None = None) -> bool:

        from sqlalchemy import select

        if not self.connected:
            return False
        s = select(self.website_table).where(self.website_table.c.url == url)
        result = self.connection.execute(s).fetchall()
        if result:
            return False
        values = {"url": str(url)}
        if emails is not None:
            values["has_crawled"] = True
            values["emails"] = ",".join(emails)
        self.connection.execute(self.website_table.insert().values(**values))
        self.connection.commit()
        return True

    def dequeue(self) -> Any:

        from sqlalchemy import select

        if not self.connected:
            return False
        s = select(self.website_table).where(self.website_table.c.has_crawled.is_(False)).limit(1)
        result = self.connection.execute(s).fetchall()
        return result[0] if result else False

    def crawled(self, website: Any, new_emails: str | None = None) -> None:
        if not self.connected:
            return
        stmt = (
            self.website_table
            .update()
            .where(self.website_table.c.id == website.id)
            .values(has_crawled=True, emails=new_emails)
        )
        self.connection.execute(stmt)
        self.connection.commit()

    def get_all_emails(self) -> set[str] | None:

        from sqlalchemy import select

        if not self.connected:
            return None
        results = self.connection.execute(select(self.website_table)).fetchall()
        email_set: set[str] = set()
        for row in results:
            if row.emails:
                email_set.update(e.strip() for e in row.emails.split(",") if e.strip())
        return email_set

    def get_all_domains(self) -> set[str] | None:

        from sqlalchemy import select

        if not self.connected:
            return None
        results = self.connection.execute(select(self.website_table)).fetchall()
        domain_set: set[str] = set()
        for row in results:
            if not row.url:
                continue
            parsed = urllib.parse.urlparse(row.url)
            if not parsed.hostname:
                continue
            parts = parsed.hostname.split(".")
            if len(parts) >= 3 and len(parts[-2]) < 4:
                domain = ".".join(parts[-3:])
            else:
                domain = ".".join(parts[-2:]) if len(parts) >= 2 else parsed.hostname
            domain_set.add(domain)
        return domain_set

    def save_html(self, filename: str, html: str) -> None:

        HTML_DIR.mkdir(parents=True, exist_ok=True)
        path = HTML_DIR / filename
        atomic_write(path, html, encoding="utf-8", errors="replace")

    def close(self) -> None:
        if self.connection:
            self.connection.close()
        if self.engine:
            self.engine.dispose()
        self.connected = False


google_adurl_regex = re.compile(r'adurl=(.*?)"', re.IGNORECASE)
google_url_regex = re.compile(r"url\?q=(.*?)&amp;sa=", re.IGNORECASE)
email_regex = re.compile(r"([A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,24})", re.IGNORECASE)
url_regex = re.compile(r"""<a\s[^>]*?href=['"](.*?)['"]""", re.IGNORECASE)
db = CrawlerDb()
db.connect()


def retrieve_html(url: str) -> str | None:

    req = urllib.request.Request(url, headers={"User-Agent": "Just-Crawling/0.2"})
    try:
        logger.info("Crawling {}", url)
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read()
            charset = resp.headers.get_content_charset() or "utf-8"
            return raw.decode(charset, errors="replace")
    except Exception as exc:
        logger.error("Exception at url: {}\n{}", url, exc)
        return None


def find_emails_in_html(html: str | None) -> set[str]:
    if not html:
        return set()
    return {m.group(1).lower() for m in email_regex.finditer(html)}


def find_links_in_html_with_same_hostname(url: str, html: str | None) -> set[str]:

    if not html:
        return set()
    parsed = urllib.parse.urlparse(url)
    base_netloc = parsed.netloc.lower()
    links: set[str] = set()
    for href in url_regex.findall(html):
        if not href or href.startswith("#") or href.lower().startswith("javascript:"):
            continue
        try:
            absolute = urllib.parse.urljoin(url, href)
            link_parsed = urllib.parse.urlparse(absolute)
            if link_parsed.netloc.lower() == base_netloc:
                links.add(absolute)
        except Exception:
            continue
    return links


def find_emails_2_level_deep(url: str) -> set[str]:
    html = retrieve_html(url)
    emails = find_emails_in_html(html)
    if emails:
        return emails
    logger.info("No email at level 1 – proceeding to level 2")
    for link in find_links_in_html_with_same_hostname(url, html):
        page = retrieve_html(link)
        if page is None:
            continue
        found = find_emails_in_html(page)
        if found:
            db.enqueue(link, list(found))
    return set()


def crawl(keywords: str) -> None:

    logger.info("-" * 40)
    logger.info("Keywords to Google for: {}", keywords)
    logger.info("-" * 40)
    for start in range(0, MAX_SEARCH_RESULTS, 10):
        query = urllib.parse.urlencode({"q": keywords})
        search_url = f"https://www.google.com/search?{query}&start={start}"
        data = retrieve_html(search_url)
        if not data:
            continue
        for u in google_url_regex.findall(data):
            db.enqueue(urllib.parse.unquote(u))
        for u in google_adurl_regex.findall(data):
            db.enqueue(urllib.parse.unquote(u))
    while True:
        uncrawled = db.dequeue()
        if uncrawled is False:
            break
        email_set = find_emails_2_level_deep(uncrawled.url)
        db.crawled(uncrawled, ",".join(email_set) if email_set else None)


def main() -> None:

    if len(sys.argv) < 2:
        print("Usage:")
        print("  python email_crawler.py <keywords>")
        print("  python email_crawler.py --emails | -e")
        print("  python email_crawler.py --domains | -d")
        sys.exit(1)
    arg = sys.argv[1].lower()
    try:
        if arg in ("--emails", "-e"):
            logger.info("=" * 40)
            emails = db.get_all_emails() or set()
            logger.info("There are {} emails", len(emails))
            EMAILS_FILENAME.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(EMAILS_FILENAME, "\n".join(sorted(emails)), encoding="utf-8")
            logger.info("All emails saved to {}", EMAILS_FILENAME)
            logger.info("=" * 40)
        elif arg in ("--domains", "-d"):
            logger.info("=" * 40)
            domains = db.get_all_domains() or set()
            logger.info("There are {} domains", len(domains))
            DOMAINS_FILENAME.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(DOMAINS_FILENAME, "\n".join(sorted(domains)), encoding="utf-8")
            logger.info("All domains saved to {}", DOMAINS_FILENAME)
            logger.info("=" * 40)
        else:
            crawl(sys.argv[1])
    except KeyboardInterrupt:
        logger.error("Stopping (KeyboardInterrupt)")
        sys.exit(1)
    except Exception as exc:
        logger.error("EXCEPTION: {}", exc)
        traceback.print_exc()
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
