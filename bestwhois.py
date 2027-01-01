#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a command-line WHOIS client for the WhoisXML API service that queries one domain, prints the record as colorized JSON or plain text, supports history queries with date filters, and reads its API key from rc files or the command line.

## Goal
Behave like the classic whois command but against the WhoisXML API: given a domain name (Unicode or IDN allowed), fetch the WHOIS record over HTTPS and display it as pretty JSON (colorized via pygments unless disabled) or as an indented textual dump, optionally trimming raw-text fields or dropping empty fields. Runs as a top-level Termux script; the whole flow executes at module level (no main function, no main guard), ending with sys.exit.

## Interface
Module constants: IDN (True when the optional idna package imports, else False); VERSION = "0.1.0"; MYNAME = sys.argv[0] with a leading "./" stripped; RC_FILE_LOCS = [".bestwhoisrc", the expanded home path "~/.bestwhoisrc", and the path string "data/data/com.termux/files/usr/etc/bestwhois/bestwhoisrc"]; ARGS_PARSER (the ArgumentParser built at import time); ARGS (its parse result); apiKey, URL, recordno (module-level working state).

- valid_date(s) -> str: validate s as a "%Y-%m-%d" date with datetime.strptime and return s unchanged; on ValueError raise an argparse ArgumentTypeError with message "Not a valid date: '<s>'."
- dictstr(structure, ntabs: int) -> None: render a nested dict into the module-level global string buffer raw_str, one field per line with ntabs tab characters of indentation; list values are printed on the key's line joined with ", "; dict values recurse with ntabs plus one; anything else prints "key: value".
- is_empty_field(field) -> bool: True when the value is None, "", {}, or [].
- purge_empty_fields(structure) -> dict: recursively delete empty fields (iterating over a copy of the keys) and return the structure.

CLI (ArgumentParser, prog MYNAME, description "Command-line utility to query domains in the WhoisXML API WHOIS service similarly to the whois command."):
- positional domainName (str): the domain to query; Unicode or IDN domains allowed.
- --version: action version printing MYNAME, " ver. ", VERSION, and "(c) WhoisXML API Inc." on the next line.
- --rcfile (str): use this rc file, overriding all default ini locations.
- --apikey (str): API key directly, overriding any ini file.
- --nocolor (store_true): no colorized output.
- --text (store_true): textual output instead of JSON style, similar to whois.
- --fullrawtext (store_true): print all raw text field contents (default suppresses raw texts fully).
- --strippedrawtext (store_true): print truncated raw text fields (first 64 characters plus an ellipsis).
- --keep-empty (store_true): keep and display fields with empty and null values.
- --history (store_true): query the history API; any date option implies it.
- --since-date, --created-date-from, --created-date-to, --updated-date-from, --updated-date-to, --expired-date-from, --expired-date-to: each with metavar "YYYY-MM-DD" and type valid_date.

## Behavior and Invariants
- API key resolution: --rcfile, when given, is prepended to RC_FILE_LOCS. With --apikey the key comes straight from the flag; otherwise the first rc file in RC_FILE_LOCS that opens successfully provides the key (whole contents, stripped). When no key is found anywhere raise ValueError("No API key found. Check rc files or specify directly.").
- Domain encoding: when IDN is available encode the domain with idna.encode and decode the punycode result as UTF-8; when idna is missing and the domain contains non-ASCII characters, write a stderr message telling the user to install the idna package and exit with code 3; otherwise use the domain as given.
- Endpoints: history mode (--history or any date option set, which also forces the history flag on) uses the whois-history-api host with outputformat JSON and mode purchase; otherwise the main whoisserver endpoint with outputformat JSON and ip 1. The URL always carries apiKey and outputformat, then domainName, then the date parameters in this order: sinceDate, createdDateFrom, createdDateTo, updatedDateFrom, updatedDateTo, expiredDateFrom, expiredDateTo (only the ones provided).
- Request: plain requests.get(URL).json(). On any exception write two stderr lines ("Error invoking API. The API key or the domain name is probably invalid." and "Error text: <exception>") and exit with code 1.
- No records: history mode reads recordsCount (missing counts as 0) and exits with code 2 after printing "No records found. The output of the API was:" plus the JSON dump (indent 1) when the count is 0; normal mode requires a WhoisRecord key and likewise exits 2 with the dump when it is missing, otherwise stores it as a single-element records list.
- Per record (records numbered from 1): unless --keep-empty, purge empty fields recursively. Raw-text fields are rawText, strippedText, cleanText, header, footer: with --strippedrawtext truncate each (top level and inside top-level sub-dicts) to the first 64 characters plus "..." with failures silently suppressed; with --fullrawtext keep everything; by default pop those fields at both levels, suppressing any lookup failures.
- Output per record: history mode first prints a header "Historic record no. N of M for <domain>:" followed by a dash rule and a blank line; --text mode renders via dictstr into a fresh raw_str and prints it; --nocolor (or a Windows platform) prints plain JSON (indent 1); otherwise print the JSON colorized with pygments highlight using JsonLexer and TerminalFormatter.
- Exit code 0 after all records are printed.

## Constraints
- ; from __future__ import annotations; script executes top-to-bottom at import with no main guard.
- Stdlib: argparse (ArgumentParser), contextlib, datetime, json, pathlib, sys. Third-party pinned: pygments (highlight, JsonLexer, TerminalFormatter), requests, idna (optional; its absence only disables IDN support).
- Keep the design: module-level procedural flow with module constants for state, single HTTP request per run, records loop, dictstr-driven text renderer using a global buffer.

## Known Issues
- valid_date raised argparse.ArgumentTypeError while the module only imported ArgumentParser, so an invalid date crashed with a NameError; the fixed behavior imports the argparse module and raises the proper ArgumentTypeError.
- The --strippedrawtext help text claimed 128 characters while the code truncated to 64; the implemented contract is 64 characters plus an ellipsis.
- The third default rc location is stored as a relative path (no leading slash), so it resolves against the current directory rather than the Termux prefix root.
"""

from __future__ import annotations
import argparse
from argparse import ArgumentParser
import contextlib
import datetime
import json
from pathlib import Path
import sys

from pygments import highlight
from pygments.formatters import TerminalFormatter
from pygments.lexers import JsonLexer
import requests


IDN = True
try:
    import idna
except:
    IDN = False
VERSION = "0.1.0"
MYNAME = sys.argv[0].replace("./", "")
RC_FILE_LOCS = [
    ".bestwhoisrc",
    Path("~/.bestwhoisrc").expanduser(),
    "data/data/com.termux/files/usr/etc/bestwhois/bestwhoisrc",
]


def valid_date(s):
    try:
        _ = datetime.datetime.strptime(s, "%Y-%m-%d")
        return s
    except ValueError:
        msg = f"Not a valid date: '{s}'."
        raise argparse.ArgumentTypeError(msg)


def dictstr(structure, ntabs: int) -> None:
    global raw_str
    for field in structure:
        tabs = ""
        for _ in range(ntabs):
            tabs += "\t"
        if isinstance(structure[field], list):
            raw_str += f"{tabs}{field}: "
            comma = ""
            for item in structure[field]:
                raw_str += f"{comma}{item}"
                comma = ", "
            raw_str += "\n"
        elif isinstance(structure[field], dict):
            raw_str += f"{tabs}{field}: \n"
            dictstr(structure[field], ntabs + 1)
        else:
            raw_str += f"{tabs}{field}: {structure[field]}\n"


def is_empty_field(field):
    return field is None or field == "" or field == {} or field == []


def purge_empty_fields(structure):
    for field in structure.copy():
        if isinstance(structure[field], dict):
            structure[field] = purge_empty_fields(structure[field])
        if is_empty_field(structure[field]):
            structure.pop(field)
    return structure


ARGS_PARSER = ArgumentParser(
    description="Command-line utility to query domains in the WhoisXML API WHOIS service similarly to the whois command.",
    prog=MYNAME,
)
ARGS_PARSER.add_argument(
    "domainName", type=str, help="The domain to be queried. Domains with national characters can be Unicode or IDN."
)
ARGS_PARSER.add_argument(
    "--version",
    help="Print version information and exit.",
    action="version",
    version=MYNAME
    + " ver. "
    + VERSION
    + """
(c) WhoisXML API Inc.""",
)
ARGS_PARSER.add_argument("--rcfile", type=str, help="Use this rc file. Will override all default ini locations.")
ARGS_PARSER.add_argument("--apikey", type=str, help="Directly specify the API key. Overrides any ini file.")
ARGS_PARSER.add_argument(
    "--nocolor",
    action="store_true",
    help="Do not colorize output. Useful in scripts. Colors are not supported on Windows, so there it is default.",
)
ARGS_PARSER.add_argument(
    "--text",
    action="store_true",
    help="Print a textual output instead of a JSON-style format.  Results in a behavior similar to the whois command.",
)
ARGS_PARSER.add_argument(
    "--fullrawtext",
    action="store_true",
    help="Print all raw text field contents. The default is to suppress raw texts fully.",
)
ARGS_PARSER.add_argument(
    "--strippedrawtext",
    action="store_true",
    help="Print the first 128 characters of raw text fields. The default is to suppress raw texts fully.",
)
ARGS_PARSER.add_argument("--keep-empty", action="store_true", help="Keep and display fields with empty and null values")
ARGS_PARSER.add_argument(
    "--history",
    action="store_true",
    help="Get historic records from the history API. The following option imply this automatically.",
)
ARGS_PARSER.add_argument(
    "--since-date",
    help="(history) If present, search through activities discovered since the given date. Sometimes there is a latency between the actual added/renewal/expired date and the date when our system detected this change. We recommend using this field in your monitoring tools for filtering daily changes.",
    metavar="YYYY-MM-DD",
    type=valid_date,
)
ARGS_PARSER.add_argument(
    "--created-date-from",
    help="(history) If present, search through domains created after the given date.",
    metavar="YYYY-MM-DD",
    type=valid_date,
)
ARGS_PARSER.add_argument(
    "--created-date-to",
    help="(history) If present, search through domains created before the given date.",
    metavar="YYYY-MM-DD",
    type=valid_date,
)
ARGS_PARSER.add_argument(
    "--updated-date-from",
    help="(history) If present, search through domains updated after the given date.",
    metavar="YYYY-MM-DD",
    type=valid_date,
)
ARGS_PARSER.add_argument(
    "--updated-date-to",
    help="(history) If present, search through domains updated before the given date.",
    metavar="YYYY-MM-DD",
    type=valid_date,
)
ARGS_PARSER.add_argument(
    "--expired-date-from",
    help="(history) If present, search through domains expired after the given date. ",
    metavar="YYYY-MM-DD",
    type=valid_date,
)
ARGS_PARSER.add_argument(
    "--expired-date-to",
    help="(history) If present, search through domains expired before the given date.",
    metavar="YYYY-MM-DD",
    type=valid_date,
)
ARGS = ARGS_PARSER.parse_args()
if ARGS.rcfile is not None:
    RC_FILE_LOCS = [ARGS.rcfile] + RC_FILE_LOCS
apiKey = None
if ARGS.apikey is None:
    for rc_file_name in RC_FILE_LOCS:
        try:
            rc_file = open(rc_file_name)
            apiKey = rc_file.read().strip()
            rc_file.close()
            break
        except:
            pass
else:
    apiKey = ARGS.apikey
if apiKey is None:
    raise ValueError("No API key found. Check rc files or specify directly.")
if IDN:
    domain_name = idna.encode(ARGS.domainName).decode("utf-8")
elif not all(ord(char) < 128 for char in ARGS.domainName):
    sys.stderr.write("""Please install the "idna" Python package to query non-ASCII unicode domain names.
Exiting.
""")
    sys.exit(3)
else:
    domain_name = ARGS.domainName
if ARGS.history or (
    ARGS.since_date is not None
    or ARGS.created_date_from is not None
    or ARGS.created_date_to is not None
    or ARGS.updated_date_from is not None
    or ARGS.updated_date_to is not None
    or ARGS.expired_date_from is not None
    or ARGS.expired_date_to is not None
):
    API = "https://whois-history-api.whoisxmlapi.com/api/v1?" + "apiKey=" + apiKey + "&outputformat=JSON&mode=purchase"
    ARGS.history = True
else:
    API = "https://www.whoisxmlapi.com/whoisserver/WhoisService?" + "apiKey=" + apiKey + "&outputformat=JSON&ip=1"
URL = API + "&domainName=" + domain_name
if ARGS.history:
    if ARGS.since_date is not None:
        URL += f"&sinceDate={ARGS.since_date}"
    if ARGS.created_date_from is not None:
        URL += f"&createdDateFrom={ARGS.created_date_from}"
    if ARGS.created_date_to is not None:
        URL += f"&createdDateTo={ARGS.created_date_to}"
    if ARGS.updated_date_from is not None:
        URL += f"&updatedDateFrom={ARGS.updated_date_from}"
    if ARGS.updated_date_to is not None:
        URL += f"&updatedDateTo={ARGS.updated_date_to}"
    if ARGS.expired_date_from is not None:
        URL += f"&expiredDateFrom={ARGS.expired_date_from}"
    if ARGS.expired_date_to is not None:
        URL += f"&expiredDateTo={ARGS.expired_date_to}"
try:
    result = requests.get(URL).json()
except Exception as e:
    sys.stderr.write("Error invoking API. The API key or the domain name is probably invalid.\n")
    sys.stderr.write(f"Error text: {e!s}\n")
    sys.exit(1)
if ARGS.history:
    try:
        recordCount = result["recordsCount"]
    except:
        recordCount = 0
    if recordCount == 0:
        print("No records found. The output of the API was:")
        print(json.dumps(result, indent=1, sort_keys=False))
        sys.exit(2)
else:
    try:
        theRecord = result["WhoisRecord"]
    except:
        print("No records found. The output of the API was:")
        print(json.dumps(result, indent=1, sort_keys=False))
        sys.exit(2)
    result["records"] = [theRecord.copy()]
recordno = 0
for whoisRecord in result["records"]:
    recordno += 1
    if not ARGS.keep_empty:
        whoisRecord = purge_empty_fields(whoisRecord)
    if ARGS.strippedrawtext:
        for textfield in ["rawText", "strippedText", "cleanText", "header", "footer"]:
            with contextlib.suppress(BaseException):
                whoisRecord[textfield] = whoisRecord[textfield][0:64] + "..."
        for subfield in whoisRecord:
            for textfield in ["rawText", "strippedText", "cleanText", "header", "footer"]:
                with contextlib.suppress(BaseException):
                    whoisRecord[subfield][textfield] = whoisRecord[subfield][textfield][0:64] + "..."
    elif not ARGS.fullrawtext:
        for textfield in ["rawText", "strippedText", "cleanText", "header", "footer"]:
            with contextlib.suppress(BaseException):
                whoisRecord.pop(textfield)
        for subfield in whoisRecord:
            for textfield in ["rawText", "strippedText", "cleanText", "header", "footer"]:
                with contextlib.suppress(BaseException):
                    whoisRecord[subfield].pop(textfield)
    json_str = json.dumps(whoisRecord, indent=1, sort_keys=False)
    if ARGS.history:
        print("Historic record no. %d of %d for %s:\n------------\n" % (recordno, recordCount, ARGS.domainName))
    if ARGS.text:
        raw_str = ""
        dictstr(whoisRecord, 0)
        print(raw_str)
    elif ARGS.nocolor or sys.platform in {"win32", "win64"}:
        print(json_str)
    else:
        print(highlight(json_str, JsonLexer(), TerminalFormatter()))
sys.exit(0)
