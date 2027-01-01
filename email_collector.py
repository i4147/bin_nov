#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an email-harvesting crawler that Google-searches a keyword, stores candidate pages and their emails in a SQLite database, follows same-hostname links two levels deep, and can export the collected emails and domains to CSV files.

## Goal
Given a keyword (or an export flag) the tool crawls Google result pages (up to 15 pages of 10 results), enqueues discovered URLs into a local SQLite database (data/crawler.sqlite via SQLAlchemy), then drains the queue: for each URL it fetches the page, saves nothing but records found email addresses, and when the landing page has none, follows same-hostname links one more level storing per-link emails. Exports write data/emails.csv and data/domains.csv (one entry per line). Runs on Termux; state lives under ./data/ and ./logs/ relative to the working directory. The module can also be imported; importing it opens the database connection.

## Interface
Module constants (all part of the contract): DEBUG (bool, True); DATABASE_NAME = "data/crawler.sqlite"; HTML_DIR = "data/html/"; EMAILS_FILENAME = "data/emails.csv"; DOMAINS_FILENAME = "data/domains.csv"; MAX_SEARCH_RESULTS = 150; four compiled regexes: google_adurl_regex (captures the value of an adurl= query parameter up to a double quote), google_url_regex (captures the target of Google result links of the form url?q=<value> terminated by the HTML-escaped ampersand sequence), email_regex (case-insensitive local part of letters, digits, dot, underscore, percent, plus, hyphen, at sign, domain labels of letters, digits, dot, hyphen, and a 2-4 letter TLD), url_regex (captures the href value of anchor tags quoted with single or double quotes).
- class CrawlerDb: __init__(self) -> None (sets connected False); connect(self) -> None; enqueue(self, url: str, emails: Any = None) -> bool; dequeue(self) (first uncrawled row or False); crawled(self, website: Any, new_emails: Any = None) -> bool | None; get_all_emails(self) -> set | None; get_all_domains(self) -> set | None; close(self) -> None; save_html(self, filename: str, html: str) -> None.
- retrieve_html(url: str) -> str | None; find_emails_in_html(html: str | None) (set of addresses); find_links_in_html_with_same_hostname(url: str, html: str | None) (set of links); find_emails_2_level_deep(url: str) (set of emails); crawl(keywords: str) -> None.
- A module-level logger configured to write logs/pycrawler.log with midnight rotation, retention 1, level DEBUG when DEBUG else INFO; a module-level singleton db = CrawlerDb() that is connected at import time.
CLI: none (no argparse). Script mode uses sys.argv[1]: --emails or -e exports emails; --domains or -d exports domains; any other value is treated as a Google search keyword and crawled. Missing argument is caught by the generic handler. KeyboardInterrupt logs "Stopping (KeyboardInterrupt)" and exits; any other exception logs "EXCEPTION: <e>" plus a full traceback and exits nonzero via the normal path.

## Behavior & Invariants
- Database schema: single table website with integer primary key id, non-null url, has_crawled boolean defaulting false, nullable emails string (comma-joined addresses). connect creates the data directory, the engine (sqlite-prefixed path), the connection, and the tables; enqueue is idempotent per URL (existing URL returns False), and when emails are provided the row is inserted already marked crawled with the comma-joined email string. dequeue returns the first row with has_crawled false (a row object exposing url and id) or False when the queue is empty or disconnected. crawled marks the row crawled and stores the new email string (possibly None). get_all_emails splits every stored emails field on commas into a set (None fields skipped); get_all_domains parses each stored URL, splits the hostname on dots, and keeps the last three labels when the second-level label is shorter than four characters (co.uk style) else the last two, collecting them into a set. Both return None when not connected. close closes the connection. save_html creates HTML_DIR and writes the page as UTF-8 with errors replaced.
- retrieve_html sends a urllib request with User-Agent "Just-Crawling 0.1"; URLError logs the failure (and yields None), HTTPError records its status code, any other exception returns None; a zero status is treated as 200; the body is returned as its string form (the extractors operate on that text), and read failures yield None. All logging is via the configured logger with percent-style formatting.
- Email extraction returns the set of every regex match in the page (empty set for missing HTML). Link extraction: for each captured href, root-relative links (leading slash) become http plus the page netloc; fragments (leading hash) are skipped; other relative links are urljoined against the page URL; absolute http/https links are kept only when they point at the same hostname as the start URL (this is the intended same-hostname filter); per-link exceptions are swallowed.
- Two-level crawl: if the landing page already yields emails, return them; otherwise log that crawling proceeds to level 2, fetch every extracted same-hostname link, and for each link that returns content store its emails in the database via enqueue(link, list(emails)) - the level-2 emails are persisted but the function returns an empty set.
- crawl(keywords): logs separator lines and the keyword; iterates start offsets 0, 10, ... up to MAX_SEARCH_RESULTS building http Google search URLs with the encoded query and start parameter; enqueues every url?q match and every adurl match from each results page. Then the drain loop: repeatedly dequeue until exhausted; for each URL run the two-level crawl and mark the row crawled with the found emails comma-joined, or None when none.
- Export mode (--emails/-e, --domains/-d): log banner lines, fetch the set (empty when None), log its size, create the target file's parent directory, and write one entry per line (newline-joined) to the CSV path; log the save location. Exports use only what is already in the database.

## Constraints
- ; `from __future__ import annotations` required.
- Stdlib as used: pathlib.Path, re, sys, traceback, typing, urllib.error, urllib.parse, urllib.request. Third-party as used: loguru (logger.add with rotation/retention/level, percent-style message formatting) and SQLAlchemy in its classic 1.x query style - create_engine, MetaData/Table/Column with Integer, Unicode, Boolean, connection.execute of select([table]) and table.insert()/update() constructs, explicit commit after writes - imported lazily inside the CrawlerDb methods. No other third-party dependencies; no argparse.
- Keep the module-level db singleton connected at import, the regex-driven extraction, and the enqueue/drain queue design.

## Known Issues
- The original same-hostname filter tests whether the netloc occurs anywhere but position zero in an absolute link, which effectively admits cross-host links; the corrected filter must compare parsed hostnames for equality before following an absolute link.
- retrieve_html returns str(raw_bytes) (the Python bytes repr) rather than decoded text; the extractors tolerate this, but a correct implementation should decode the body (UTF-8 with errors replaced) before regex matching - specify the decoded-body behavior while keeping all regexes unchanged.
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

from loguru import logger


DEBUG: bool = True
DATABASE_NAME: str = "data/crawler.sqlite"
HTML_DIR: str = "data/html/"
EMAILS_FILENAME: str = "data/emails.csv"
DOMAINS_FILENAME: str = "data/domains.csv"
MAX_SEARCH_RESULTS: int = 150

logger.add("logs/pycrawler.log", rotation="midnight", retention=1, level="DEBUG" if DEBUG else "INFO")


class CrawlerDb:
    def __init__(self) -> None:
        self.connected = False

    def connect(self) -> None:

        from sqlalchemy import Boolean, Column, Integer, MetaData, Table, Unicode, create_engine

        Path(DATABASE_NAME).parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine("sqlite:///" + DATABASE_NAME)
        self.connection = self.engine.connect()
        self.connected = True if self.connection else False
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

    def enqueue(self, url: str, emails: Any = None) -> bool:

        from sqlalchemy import select

        if not self.connected:
            return False
        s = select([self.website_table]).where(self.website_table.c.url == url)
        res = self.connection.execute(s)
        result = res.fetchall()
        res.close()
        if len(result) > 0:
            return False
        args = [{"url": str(url)}]
        if emails is not None:
            args = [{"url": str(url), "has_crawled": True, "emails": str(",".join(emails))}]
        result = self.connection.execute(self.website_table.insert(), args)
        self.connection.commit()
        return bool(result)

    def dequeue(self):

        from sqlalchemy import select

        if not self.connected:
            return False
        s = select([self.website_table]).limit(1).where(self.website_table.c.has_crawled == False)
        res = self.connection.execute(s)
        result = res.fetchall()
        res.close()
        if len(result) > 0:
            return result[0]
        return False

    def crawled(self, website: Any, new_emails: Any = None) -> bool | None:
        if not self.connected:
            return False
        stmt = (
            self.website_table
            .update()
            .where(self.website_table.c.id == website.id)
            .values(has_crawled=True, emails=new_emails)
        )
        self.connection.execute(stmt)
        self.connection.commit()
        return None

    def get_all_emails(self) -> set[Any] | None:

        from sqlalchemy import select

        if not self.connected:
            return None
        s = select([self.website_table])
        res = self.connection.execute(s)
        results = res.fetchall()
        res.close()
        email_set = set()
        for result in results:
            if result.emails is None:
                continue
            for email in result.emails.split(","):
                email_set.add(email)
        return email_set

    def get_all_domains(self) -> set[Any] | None:

        from sqlalchemy import select

        if not self.connected:
            return None
        s = select([self.website_table])
        res = self.connection.execute(s)
        results = res.fetchall()
        res.close()
        domain_set = set()
        for result in results:
            if result.url is None:
                continue
            url = urllib.parse.urlparse(result.url)
            hostname = url.hostname.split(".")
            hostname = ".".join((len(hostname[-2]) < 4 and hostname[-3:]) or hostname[-2:])
            domain_set.add(hostname)
        return domain_set

    def close(self) -> None:
        self.connection.close()

    def save_html(self, filename: str, html: str) -> None:
        Path(HTML_DIR).mkdir(parents=True, exist_ok=True)
        path = Path(HTML_DIR).joinpath(filename)
        with open(path, "w+", encoding="utf-8", errors="replace") as f:
            f.writelines(html)


google_adurl_regex = re.compile('adurl=(.*?)"')
google_url_regex = re.compile("url\\?q=(.*?)&amp;sa=")
email_regex = re.compile("([A-Z0-9._%+-]+@[A-Z0-9.-]+\\.[A-Z]{2,4})", re.IGNORECASE)
url_regex = re.compile("<a\\s.*?href=['\"](.*?)['\"].*?>")
db = CrawlerDb()
db.connect()


def retrieve_html(url: str) -> str | None:

    req = urllib.request.Request(url)
    req.add_header("User-Agent", "Just-Crawling 0.1")
    request = None
    status = 0
    try:
        logger.info("Crawling %s" % url)
        request = urllib.request.urlopen(req)
    except urllib.error.URLError as e:
        logger.error("Exception at url: %s\n%s" % (url, e))
    except urllib.error.HTTPError as e:
        status = e.code
    except Exception as e:
        return None
    if status == 0:
        status = 200
    if request is None:
        return None
    try:
        data = request.read()
    except Exception as e:
        return None
    return str(data)


def find_emails_in_html(html: str | None):
    if html is None:
        return set()
    email_set = set()
    for email in email_regex.findall(html):
        email_set.add(email)
    return email_set


def find_links_in_html_with_same_hostname(url: str, html: str | None):

    if html is None:
        return set()
    parsed_url = urllib.parse.urlparse(url)
    links = url_regex.findall(html)
    link_set = set()
    for link in links:
        if link is None:
            continue
        try:
            link = str(link)
            if link.startswith("/"):
                link_set.add("http://" + parsed_url.netloc + link)
            elif link.startswith(("http", "https")):
                if link.find(parsed_url.netloc):
                    link_set.add(link)
            elif link.startswith("#"):
                continue
            else:
                link_set.add(urllib.parse.urljoin(parsed_url.geturl(), link))
        except Exception as e:
            pass
    return link_set


def find_emails_2_level_deep(url: str):
    html = retrieve_html(url)
    email_set = find_emails_in_html(html)
    if len(email_set) > 0:
        return email_set
    else:
        logger.info("No email at level 1.. proceeding to crawl level 2")
        link_set = find_links_in_html_with_same_hostname(url, html)
        for link in link_set:
            html = retrieve_html(link)
            if html is None:
                continue
            email_set = find_emails_in_html(html)
            db.enqueue(link, list(email_set))
        return set()


def crawl(keywords: str) -> None:

    logger.info("-" * 40)
    logger.info("Keywords to Google for: %s" % keywords)
    logger.info("-" * 40)
    for page_index in range(0, MAX_SEARCH_RESULTS, 10):
        query = {"q": keywords}
        url = "http://www.google.com/search?" + urllib.parse.urlencode(query) + "&start=" + str(page_index)
        data = retrieve_html(url)
        for u in google_url_regex.findall(data or ""):
            db.enqueue(str(u))
        for u in google_adurl_regex.findall(data or ""):
            db.enqueue(str(u))
    while True:
        uncrawled = db.dequeue()
        if uncrawled is False:
            break
        email_set = find_emails_2_level_deep(uncrawled.url)
        if len(email_set) > 0:
            db.crawled(uncrawled, ",".join(list(email_set)))
        else:
            db.crawled(uncrawled, None)


if __name__ == "__main__":
    try:
        arg = sys.argv[1].lower()
        if arg in {"--emails", "-e"}:
            logger.info("=" * 40)
            logger.info("Processing...")
            emails = db.get_all_emails() or set()
            logger.info("There are %d emails" % len(emails))
            Path(EMAILS_FILENAME).parent.mkdir(parents=True, exist_ok=True)
            with open(EMAILS_FILENAME, "w+") as file:
                file.writelines("\n".join(emails))
            logger.info("All emails saved to ./data/emails.csv")
            logger.info("=" * 40)
        elif arg in {"--domains", "-d"}:
            logger.info("=" * 40)
            logger.info("Processing...")
            domains = db.get_all_domains() or set()
            logger.info("There are %d domains" % len(domains))
            Path(DOMAINS_FILENAME).parent.mkdir(parents=True, exist_ok=True)
            with open(DOMAINS_FILENAME, "w+") as file:
                file.writelines("\n".join(domains))
            logger.info("All domains saved to ./data/domains.csv")
            logger.info("=" * 40)
        else:
            crawl(arg)
    except KeyboardInterrupt:
        logger.error("Stopping (KeyboardInterrupt)")
        sys.exit()
    except Exception as e:
        logger.error("EXCEPTION: %s " % e)
        traceback.print_exc()
