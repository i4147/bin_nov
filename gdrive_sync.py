#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI that downloads or syncs Google Drive folders through a single DriveClient class with two subcommands, OAuth caching (browser or manual out-of-band flow), recursive folder walking and mtime-based skip logic.

## Goal
Replace five near-identical Drive scripts with one tool. `download` copies one named folder from Drive root into a destination; `sync` mirrors the whole Drive or one named folder into a backup directory, skipping files that are already up to date. Read-only scope (drive.readonly). Typical on-device destinations are ./google_drive_backup or /sdcard/GoogleDriveBackup.

## Interface
Constants: SCOPES is the single read-only Drive scope; FOLDER_MIME is the Google Apps folder MIME type; DEFAULT_CREDENTIALS_FILE is credentials.json; DEFAULT_TOKEN_FILE is token.pickle; DEFAULT_ENV_FILE is the user's .env in the home directory; DEFAULT_BACKUP_DIR is ./google_drive_backup.

Class DriveClient:
- __init__(self, auth_mode: str = "installed", credentials_file: str = DEFAULT_CREDENTIALS_FILE, token_file: str = DEFAULT_TOKEN_FILE, env_file: Path = DEFAULT_ENV_FILE, client_id: Optional[str] = None, client_secret: Optional[str] = None) -> None. Coerces env_file to Path (falling back to the default when falsy); if that file exists, runs dotenv load_dotenv with its path so env vars are populated; client_id and client_secret fall back to the environment variables GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET; then authenticates and builds the Drive v3 service, stored as self.service.
- _authenticate(self). Reuses a pickled Credentials from token_file when present and valid; refreshes via google.auth Request when expired with a refresh token; otherwise runs the installed or manual flow; persists the resulting credentials back to token_file as pickle; returns googleapiclient build("drive", "v3", credentials=...).
- _installed_oauth_flow(self). Uses InstalledAppFlow.from_client_secrets_file when the credentials file exists, otherwise InstalledAppFlow.from_client_config with an inline installed-app config (client_id, client_secret, Google auth and token URIs, redirect http://localhost); missing id/secret raises ValueError stating that neither the credentials file nor the env vars are available; finishes with run_local_server(port=0).
- _manual_oauth_flow(self). Requires both env credentials (ValueError otherwise); prints a numbered instruction banner with the generated auth URL (redirect urn:ietf:wg:oauth:2.0:oob, access_type offline), reads the code with input, POSTs the authorization-code grant to the Google token endpoint with a 30 second timeout; a non-200 response raises RuntimeError "Token exchange failed: " plus the response body; returns google.oauth2 Credentials built from the response token, refresh token, client id/secret and scopes.
- list_children(self, folder_id: str = "root") -> list[dict]. Paginates files().list with query quoting the folder id and trashed=false, pageSize 1000, fields covering id, name, mimeType, size, modifiedTime; on HttpError prints "An error occurred: " plus the error and returns what was collected so far.
- find_folder(self, name: str, parent: str = "root") -> Optional[dict]. Queries by name, folder MIME and parent, returns the first match or None.
- download_file(self, file_id: str, name: str, dest: str) -> bool. get_media into MediaIoBaseDownload, creating the destination directory first; prints carriage-return percentage progress, then a check-mark downloaded line; returns True. HttpError prints a cross-mark failed line and returns False.
- sync_folder(self, folder_id: str, dest: str, label: str = "root", skip_existing: bool = True, sanitize: bool = False, indent: int = 0) -> None. Recursive: prints an indented "Syncing: label" line, creates dest, iterates children in listing order, recurses into subfolders with indent plus one, and for files skips when skip_existing and the local file's mtime is at or after the remote modifiedTime parsed to a timestamp; after a successful download sets the file's mtime (atime and mtime) to the remote timestamp.

Module functions: _iso_to_timestamp(value) -> Optional[float] (empty string or unparseable value returns None, trailing Z is normalized to plus 00:00); _sanitize(name) -> str replacing each of the characters less-than, greater-than, colon, double quote, forward slash, backslash, pipe, question mark, asterisk with underscore; _make_client(args) -> DriveClient; cmd_download(args) -> int; cmd_sync(args) -> int; _add_auth_arguments(parser) adding a group named authentication with --auth-mode (choices installed, manual, default installed), --credentials-file, --token-file, --env-file, --client-id, --client-secret; build_parser() -> ArgumentParser; main(argv: Optional[list[str]] = None) -> int.

CLI: prog gdrive_sync.py, description "Download or sync Google Drive content (read-only).", RawDescriptionHelpFormatter, epilog with four example invocations. Subparsers dest command, required. download: --folder required; --dest default None meaning current working directory joined with the folder name; --sanitize. sync: --folder optional (omit for full Drive sync); --dest defaulting to DEFAULT_BACKUP_DIR; --force re-downloads despite matching mtime; --sanitize. Both take the auth group. Exit codes: 0 success; download exits 1 on a missing folder (SystemExit carrying the message "Folder ... not found in Google Drive"), sync exits 1 for a missing folder with its own message; sync maps KeyboardInterrupt to 130, ValueError (missing credentials) to 1 after printing configuration guidance for the env file, and any other error to 1 after printing internet, credentials and termux-setup-storage troubleshooting hints. SystemExit raised inside a command propagates unchanged.

## Behavior & Invariants
Authentication mode "installed" prefers the local-browser server flow; "manual" always uses the out-of-band copy-paste flow and never needs the credentials file. The token pickle is the cache: a valid cached credential causes no network auth at all. Skip logic compares only mtimes, never sizes or hashes, and only when a remote modifiedTime exists and parses; --force disables skipping but download mode always re-downloads regardless. Sanitization applies to local file and folder names only, never to Drive queries. All Google client libraries are imported lazily inside methods so the module imports without them installed; python-dotenv is optional with a no-op load_dotenv fallback returning False. Progress output uses carriage-return overwrite for the percentage line. On Android, termux-setup-storage is recommended for /sdcard access.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python" with from __future__ import annotations. Third-party (pinned, list exactly these): google-api-python-client, google-auth-oauthlib, google-auth-httplib2, google-auth, python-dotenv, requests; stdlib argparse, datetime, os, pathlib, pickle, sys, typing, urllib.parse. Keep the recursive sync_folder walk with indent-based printing, mtime comparison skip rule and pickle token cache; keep lazy imports of Google libraries inside methods.
"""

from __future__ import annotations
import argparse
from datetime import datetime
import os
from pathlib import Path
import pickle
import sys
from typing import Any, Optional
from urllib.parse import urlencode


try:
    from dotenv import load_dotenv  # type: ignore
except ImportError:  # pragma: no cover

    def load_dotenv(*_a, **_kw) -> bool:  # type: ignore
        return False


SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
FOLDER_MIME = "application/vnd.google-apps.folder"

DEFAULT_CREDENTIALS_FILE = "credentials.json"
DEFAULT_TOKEN_FILE = "token.pickle"
DEFAULT_ENV_FILE = Path.home() / ".env"
DEFAULT_BACKUP_DIR = "./google_drive_backup"


def _iso_to_timestamp(value: str) -> Optional[float]:
    if not value:
        return None
    try:
        if value.endswith("Z"):
            value = value[:-1] + "+00:00"
        return datetime.fromisoformat(value).timestamp()
    except ValueError:
        return None


def _sanitize(name: str) -> str:
    for ch in '<>:"/\\|?*':
        name = name.replace(ch, "_")
    return name


class DriveClient:
    def __init__(
        self,
        auth_mode: str = "installed",
        credentials_file: str = DEFAULT_CREDENTIALS_FILE,
        token_file: str = DEFAULT_TOKEN_FILE,
        env_file: Path = DEFAULT_ENV_FILE,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
    ) -> None:
        self.auth_mode = auth_mode
        self.credentials_file = credentials_file
        self.token_file = token_file
        self.env_file = Path(env_file) if env_file else DEFAULT_ENV_FILE

        if self.env_file.exists():
            load_dotenv(dotenv_path=str(self.env_file))

        self.client_id = client_id or os.getenv("GOOGLE_CLIENT_ID")
        self.client_secret = client_secret or os.getenv("GOOGLE_CLIENT_SECRET")

        self.service = self._authenticate()

    # ------------------------------------------------------------------ auth #
    def _authenticate(self):
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        creds: Optional[Credentials] = None
        if os.path.exists(self.token_file):
            with open(self.token_file, "rb") as fh:
                creds = pickle.load(fh)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            elif self.auth_mode == "manual":
                creds = self._manual_oauth_flow()
            else:
                creds = self._installed_oauth_flow()

            with open(self.token_file, "wb") as fh:
                pickle.dump(creds, fh)

        return build("drive", "v3", credentials=creds)

    def _installed_oauth_flow(self):
        from google_auth_oauthlib.flow import InstalledAppFlow

        if os.path.exists(self.credentials_file):
            flow = InstalledAppFlow.from_client_secrets_file(self.credentials_file, SCOPES)
        else:
            if not self.client_id or not self.client_secret:
                raise ValueError(
                    f"Neither '{self.credentials_file}' nor "
                    "GOOGLE_CLIENT_ID/GOOGLE_CLIENT_SECRET are available "
                    "for 'installed' auth mode."
                )
            flow = InstalledAppFlow.from_client_config(
                {
                    "installed": {
                        "client_id": self.client_id,
                        "client_secret": self.client_secret,
                        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                        "token_uri": "https://oauth2.googleapis.com/token",
                        "redirect_uris": ["http://localhost"],
                    }
                },
                SCOPES,
            )
        return flow.run_local_server(port=0)

    def _manual_oauth_flow(self):
        from google.oauth2.credentials import Credentials
        import requests

        if not self.client_id or not self.client_secret:
            raise ValueError(
                "Manual auth mode requires GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET (env file or CLI flags)."
            )

        params = {
            "client_id": self.client_id,
            "redirect_uri": "urn:ietf:wg:oauth:2.0:oob",
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "access_type": "offline",
        }
        auth_url = f"https://accounts.google.com/o/oauth2/auth?{urlencode(params)}"

        print("\n" + "=" * 40)
        print("MANUAL AUTHENTICATION REQUIRED")
        print("-" * 40)
        print(f"1. Open this URL in your browser:\n\n{auth_url}\n")
        print("2. Sign in to your Google account")
        print("3. Grant Google Drive (read-only) access")
        print("4. Copy the authorization code")
        print("-" * 40)
        code = input("\nEnter authorization code: ").strip()

        resp = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": "urn:ietf:wg:oauth:2.0:oob",
            },
            timeout=30,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"Token exchange failed: {resp.text}")
        tok: dict[str, Any] = resp.json()

        return Credentials(
            token=tok["access_token"],
            refresh_token=tok.get("refresh_token"),
            token_uri="https://oauth2.googleapis.com/token",
            client_id=self.client_id,
            client_secret=self.client_secret,
            scopes=SCOPES,
        )

    # -------------------------------------------------------------- listing #
    def list_children(self, folder_id: str = "root") -> list[dict]:
        from googleapiclient.errors import HttpError

        results: list[dict] = []
        page_token: Optional[str] = None
        while True:
            try:
                resp = (
                    self.service
                    .files()
                    .list(
                        q=f"'{folder_id}' in parents and trashed=false",
                        pageSize=1000,
                        fields=("nextPageToken, files(id, name, mimeType, size, modifiedTime)"),
                        pageToken=page_token,
                    )
                    .execute()
                )
            except HttpError as err:
                print(f"An error occurred: {err}")
                break
            results.extend(resp.get("files", []))
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return results

    def find_folder(self, name: str, parent: str = "root") -> Optional[dict]:
        query = f"name='{name}' and mimeType='{FOLDER_MIME}' and '{parent}' in parents and trashed=false"
        resp = self.service.files().list(q=query, fields="files(id, name)").execute()
        files = resp.get("files", [])
        return files[0] if files else None

    # ------------------------------------------------------------- download #
    def download_file(self, file_id: str, name: str, dest: str) -> bool:
        from googleapiclient.errors import HttpError
        from googleapiclient.http import MediaIoBaseDownload

        try:
            request = self.service.files().get_media(fileId=file_id)
            os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
            with open(dest, "wb") as fh:
                downloader = MediaIoBaseDownload(fh, request)
                done = False
                while not done:
                    status, done = downloader.next_chunk()
                    print(f"\rDownloading {name}: {int(status.progress() * 100)}%", end="", flush=True)
            print(f"\n✓ Downloaded: {name}")
            return True
        except HttpError as err:
            print(f"\n✗ Failed to download {name}: {err}")
            return False

    # ----------------------------------------------------------------- sync #
    def sync_folder(
        self,
        folder_id: str,
        dest: str,
        label: str = "root",
        skip_existing: bool = True,
        sanitize: bool = False,
        indent: int = 0,
    ) -> None:
        prefix = "  " * indent
        print(f"{prefix}📁 Syncing: {label}")
        os.makedirs(dest, exist_ok=True)

        for item in self.list_children(folder_id):
            raw_name = item["name"]
            name = _sanitize(raw_name) if sanitize else raw_name
            path = os.path.join(dest, name)

            if item["mimeType"] == FOLDER_MIME:
                self.sync_folder(
                    item["id"], path, raw_name, skip_existing=skip_existing, sanitize=sanitize, indent=indent + 1
                )
                continue

            modified = item.get("modifiedTime")
            if skip_existing and os.path.exists(path) and modified:
                remote_ts = _iso_to_timestamp(modified)
                if remote_ts is not None and os.path.getmtime(path) >= remote_ts:
                    print(f"{prefix}  ⏭ Up to date: {raw_name}")
                    continue

            if self.download_file(item["id"], raw_name, path) and modified:
                ts = _iso_to_timestamp(modified)
                if ts is not None:
                    os.utime(path, (ts, ts))


def _make_client(args: argparse.Namespace) -> DriveClient:
    return DriveClient(
        auth_mode=args.auth_mode,
        credentials_file=args.credentials_file,
        token_file=args.token_file,
        env_file=Path(args.env_file),
        client_id=args.client_id,
        client_secret=args.client_secret,
    )


def cmd_download(args: argparse.Namespace) -> int:
    try:
        client = _make_client(args)
        folder = client.find_folder(args.folder)
        if not folder:
            raise SystemExit(f"Folder '{args.folder}' not found in Google Drive")

        print(f"Found folder '{args.folder}' with ID: {folder['id']}")
        dest = args.dest or os.path.join(os.getcwd(), args.folder)
        os.makedirs(dest, exist_ok=True)

        client.sync_folder(folder["id"], dest, label=args.folder, skip_existing=False, sanitize=args.sanitize)
        print(f"\nSuccessfully downloaded '{args.folder}' to {dest}")
        return 0
    except SystemExit:
        raise
    except Exception as err:
        print(f"Error: {err}")
        return 1


def cmd_sync(args: argparse.Namespace) -> int:
    try:
        client = _make_client(args)
        dest = args.dest or DEFAULT_BACKUP_DIR

        if args.folder:
            print(f"Searching for folder: {args.folder}")
            folder = client.find_folder(args.folder)
            if not folder:
                raise SystemExit(f'Folder "{args.folder}" not found in root directory')
            client.sync_folder(
                folder["id"], dest, label=args.folder, skip_existing=not args.force, sanitize=args.sanitize
            )
        else:
            print("Starting full Google Drive sync...")
            client.sync_folder("root", dest, label="My Drive", skip_existing=not args.force, sanitize=args.sanitize)

        print("\n✅ Sync completed!")
        return 0
    except KeyboardInterrupt:
        print("\n\n⚠️ Sync interrupted by user")
        return 130
    except SystemExit:
        raise
    except ValueError as err:
        print(f"Configuration error: {err}")
        print("\nPlease create ~/.env with:")
        print("  GOOGLE_CLIENT_ID=your_id.apps.googleusercontent.com")
        print("  GOOGLE_CLIENT_SECRET=your_secret")
        return 1
    except Exception as err:
        print(f"\n❌ Error: {err}")
        print("\nTroubleshooting:")
        print("  1. Check your internet connection")
        print("  2. Verify credentials in --env-file / --credentials-file")
        print("  3. On Android run: termux-setup-storage")
        return 1


def _add_auth_arguments(parser: argparse.ArgumentParser) -> None:
    grp = parser.add_argument_group("authentication")
    grp.add_argument(
        "--auth-mode",
        choices=("installed", "manual"),
        default="installed",
        help=(
            "installed = local browser server flow (credentials.json or env "
            "vars). manual = out-of-band code entry (needs env vars). "
            "Default: installed."
        ),
    )
    grp.add_argument(
        "--credentials-file",
        default=DEFAULT_CREDENTIALS_FILE,
        help=f"OAuth client secrets for installed mode (default: {DEFAULT_CREDENTIALS_FILE}).",
    )
    grp.add_argument(
        "--token-file",
        default=DEFAULT_TOKEN_FILE,
        help=f"Pickle cache for OAuth tokens (default: {DEFAULT_TOKEN_FILE}).",
    )
    grp.add_argument(
        "--env-file",
        default=str(DEFAULT_ENV_FILE),
        help=f"dotenv file with GOOGLE_CLIENT_ID/SECRET (default: {DEFAULT_ENV_FILE}).",
    )
    grp.add_argument("--client-id", default=None, help="Override GOOGLE_CLIENT_ID.")
    grp.add_argument("--client-secret", default=None, help="Override GOOGLE_CLIENT_SECRET.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gdrive_sync.py",
        description="Download or sync Google Drive content (read-only).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python gdrive_sync.py download --folder notebooks\n"
            "  python gdrive_sync.py sync\n"
            "  python gdrive_sync.py sync --folder photos --dest ./photos\n"
            "  python gdrive_sync.py sync --auth-mode manual --sanitize "
            "--dest /sdcard/GoogleDriveBackup\n"
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_down = subparsers.add_parser(
        "download", help="Download a single named folder from Drive root (gdrive_downloader.py)."
    )
    p_down.add_argument("--folder", required=True, help="Folder name directly under Drive root.")
    p_down.add_argument("--dest", default=None, help="Destination directory (default: ./<folder>).")
    p_down.add_argument("--sanitize", action="store_true", help="Replace filesystem-unsafe characters in names.")
    _add_auth_arguments(p_down)
    p_down.set_defaults(func=cmd_download)

    p_sync = subparsers.add_parser("sync", help="Sync the entire Drive or one named folder (gdrive_syncer*.py).")
    p_sync.add_argument("--folder", default=None, help="Folder name under root to sync; omit for a full Drive sync.")
    p_sync.add_argument(
        "--dest", default=DEFAULT_BACKUP_DIR, help=f"Destination directory (default: {DEFAULT_BACKUP_DIR})."
    )
    p_sync.add_argument("--force", action="store_true", help="Re-download files even if they look up to date.")
    p_sync.add_argument("--sanitize", action="store_true", help="Replace filesystem-unsafe characters in names.")
    _add_auth_arguments(p_sync)
    p_sync.set_defaults(func=cmd_sync)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
