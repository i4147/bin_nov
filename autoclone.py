#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a bulk GitHub cloner that reads repository slugs from repos.txt, skips blacklisted or oversized repos using the GitHub API with a 7-day size cache, and shallow-clones the rest.

## Goal
Termux helper for mass-cloning small repositories: one pass over repos.txt in the current directory; per repo, decide skip or clone from a name blacklist and the GitHub-reported size in MB; persist sizes in repo_sizes.json for a week.

## Interface
Module-level behavior: on import, ~/.env is loaded with dotenv.load_dotenv when it exists, printing a confirmation, or a warning that the file is missing. Constants: SIZE_CACHE_FILE = "repo_sizes.json"; CACHE_EXPIRY_DAYS = 7. No argparse; the guard runs raise SystemExit(main()).

- get_github_token(): returns the GITHUB_TOKEN environment variable when set (printing a found message), else prints a warning about unauthenticated 60-per-hour limits and returns None.
- load_size_cache(): repo_sizes.json parsed as JSON when present; valid only when the _cache_date ISO timestamp is younger than CACHE_EXPIRY_DAYS (otherwise {} with an expiry message); JSON, key or value errors give {} with a warning; a missing file gives {}.
- save_size_cache(cache_data): stamps _cache_date (isoformat now) and _cache_version "1.0", writes indent-2 JSON, prints the saved repository count; write errors print a warning.
- get_repo_size(repo, token=None, cache_data=None): a cached entry with size_mb returns immediately (with a message showing the size and fetch date). Otherwise GET https://api.github.com/repos/<repo> with timeout 10 and an Authorization "token <t>" header when a token exists. Status 200 reads size_kb from the payload, computes size_mb = size_kb / 1024, and when cache_data is given stores an entry with size_mb, size_kb, fetched_at, repo_name, full_name, description and private. Status 403 mentioning a rate limit warns and returns None; other statuses warn with the code and return None; requests.exceptions.RequestException warns and returns None.
- clone_repo(repo): clone URL https://github.com/<repo>.git; when a directory named after the last slug component already exists, print a skip message and return True. Run git clone --depth 1 with captured output and timeout 120: success prints a message and returns True; failure prints the captured stderr and returns False; TimeoutExpired or any other exception prints a message and returns False.
- display_cached_stats(cache_data): skipped when the cache holds at most the metadata entries; otherwise prints the total repos, total, average, largest and smallest size in MB (two decimals) and the cache date.
- main(): returns no value.

## Behavior & Invariants
repos.txt must exist in the current directory (error message and sys.exit(1)); slugs are stripped lines with blanks dropped; an empty list errors and exits 1. Per repo, with numbered progress output: a lowercase slug containing django, flask, torch, tensor, llm or mcp increments the skipped counter. A failed size fetch increments the no-size counter. A size above the hardcoded limit of 1 MB increments the skipped counter. Otherwise the clone is attempted and counted as cloned or failed, and successful sizes accumulate into the total. After the loop the cache is saved and stats displayed when non-empty, then a final summary block prints cloned, failed, skipped and no-size counts, the total cloned size, the repo count, and an authenticated (5000 per hour) versus unauthenticated (60 per hour) hint recommending GITHUB_TOKEN in ~/.env.

## Constraints
; from __future__ import annotations. Stdlib: datetime, json, os, pathlib, subprocess, sys. Third-party: dotenv (load_dotenv(path)); requests (requests.get with headers and timeout; response.status_code, .json(), .text; requests.exceptions.RequestException), imported lazily inside get_repo_size.
"""

from __future__ import annotations
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import subprocess
import sys

from dotenv import load_dotenv


env_path = Path.home() / ".env"
if env_path.exists():
    load_dotenv(env_path)
    print(f"✅ Loaded environment from {env_path}")
else:
    print("⚠️  ~/.env not found, using system environment variables")
SIZE_CACHE_FILE = "repo_sizes.json"
CACHE_EXPIRY_DAYS = 7


def get_github_token():
    token = os.getenv("GITHUB_TOKEN")
    if token:
        print("✅ GitHub token found")
        return token
    else:
        print("⚠️  No GITHUB_TOKEN found in environment")
        print("   (Using unauthenticated requests - rate limit: 60/hr)")
        return None


def load_size_cache():
    cache_file = Path(SIZE_CACHE_FILE)
    if cache_file.exists():
        try:
            with open(cache_file) as f:
                cache_data = json.load(f)
                cache_date = datetime.fromisoformat(cache_data.get("_cache_date", "2000-01-01"))
                if datetime.now() - cache_date < timedelta(days=CACHE_EXPIRY_DAYS):
                    print(f"📂 Loaded cache from {SIZE_CACHE_FILE} ({len(cache_data) - 1} repos)")
                    return cache_data
                else:
                    print(f"⏰ Cache expired (older than {CACHE_EXPIRY_DAYS} days), refreshing...")
                    return {}
        except (json.JSONDecodeError, KeyError, ValueError) as e:
            print(f"⚠️  Error reading cache file: {e}")
            return {}
    return {}


def save_size_cache(cache_data):
    cache_data["_cache_date"] = datetime.now().isoformat()
    cache_data["_cache_version"] = "1.0"
    try:
        with open(SIZE_CACHE_FILE, "w") as f:
            json.dump(cache_data, f, indent=2)
        print(f"💾 Saved {len(cache_data) - 1} repository sizes to {SIZE_CACHE_FILE}")
    except Exception as e:
        print(f"⚠️  Error saving cache: {e}")


def get_repo_size(repo, token=None, cache_data=None):
    import requests

    if cache_data and repo in cache_data:
        cached_size = cache_data[repo].get("size_mb")
        cached_date = cache_data[repo].get("fetched_at", "")
        if cached_size is not None:
            print(f"  📦 Using cached size: {cached_size:.2f} MB (fetched: {cached_date})")
            return cached_size
    api_url = f"https://api.github.com/repos/{repo}"
    headers = {}
    if token:
        headers["Authorization"] = f"token {token}"
    try:
        response = requests.get(api_url, headers=headers, timeout=10)
        if response.status_code == 200:
            data = response.json()
            size_kb = data.get("size", 0)
            size_mb = size_kb / 1024
            if cache_data is not None:
                cache_data[repo] = {
                    "size_mb": size_mb,
                    "size_kb": size_kb,
                    "fetched_at": datetime.now().isoformat(),
                    "repo_name": repo,
                    "full_name": data.get("full_name", repo),
                    "description": data.get("description", ""),
                    "private": data.get("private", False),
                }
            return size_mb
        elif response.status_code == 403 and "rate limit" in response.text.lower():
            print("  ⚠️  Rate limit exceeded! Please check your GITHUB_TOKEN")
            return None
        else:
            print(f"  ⚠️  Error fetching {repo}: HTTP {response.status_code}")
            return None
    except requests.exceptions.RequestException as e:
        print(f"  ⚠️  Error fetching {repo}: {e}")
        return None


def clone_repo(repo):
    clone_url = f"https://github.com/{repo}.git"
    repo_name = repo.split("/")[-1]
    if os.path.exists(repo_name):
        print(f"  ⏭️  {repo_name} already exists, skipping...")
        return True
    try:
        print(f"  🔄 Cloning {repo}...")
        result = subprocess.run(
            ["git", "clone", "--depth", "1", clone_url], capture_output=True, text=True, timeout=120
        )
        if result.returncode == 0:
            print(f"  ✅ Successfully cloned {repo_name}")
            return True
        else:
            print(f"  ❌ Failed to clone {repo}: {result.stderr}")
            return False
    except subprocess.TimeoutExpired:
        print(f"  ❌ Timeout cloning {repo}")
        return False
    except Exception as e:
        print(f"  ❌ Error cloning {repo}: {e}")
        return False


def display_cached_stats(cache_data):
    if not cache_data or len(cache_data) <= 1:
        return
    repos = {k: v for k, v in cache_data.items() if k not in ["_cache_date", "_cache_version"]}
    if not repos:
        return
    sizes = [v["size_mb"] for v in repos.values() if "size_mb" in v]
    total_size = sum(sizes)
    avg_size = total_size / len(sizes) if sizes else 0
    largest = max(sizes) if sizes else 0
    smallest = min(sizes) if sizes else 0
    print("\n📊 Cache Statistics:")
    print(f"  📦 Total repos in cache: {len(repos)}")
    print(f"  📊 Total size: {total_size:.2f} MB")
    print(f"  📊 Average size: {avg_size:.2f} MB")
    print(f"  📈 Largest: {largest:.2f} MB")
    print(f"  📉 Smallest: {smallest:.2f} MB")
    print(f"  📅 Cached on: {cache_data.get('_cache_date', 'Unknown')}")


def main():
    repos_file = Path("repos.txt")
    if not repos_file.exists():
        print("❌ repos.txt not found in current directory")
        sys.exit(1)
    token = get_github_token()
    cache_data = load_size_cache()
    with open(repos_file) as f:
        repos = [line.strip() for line in f if line.strip()]
    if not repos:
        print("❌ No repositories found in repos.txt")
        sys.exit(1)
    print(f"\n📚 Found {len(repos)} repositories")
    print("🔍 Checking and cloning in one pass...")
    print("-" * 40)
    size_limit_mb = 1
    cloned_count = 0
    skipped_count = 0
    failed_count = 0
    total_size = 0
    no_size_count = 0
    for idx, repo in enumerate(repos, 1):
        repo_lower = repo.lower()
        if "django" in repo_lower or "flask" in repo_lower:
            skipped_count += 1
            continue
        if "torch" in repo_lower or "tensor" in repo_lower:
            skipped_count += 1
            continue
        if "llm" in repo_lower or "mcp" in repo_lower:
            skipped_count += 1
            continue
        print(f"\n[{idx}/{len(repos)}] 📦 Processing {repo}")
        print("-" * 40)
        size_mb = get_repo_size(repo, token, cache_data)
        if size_mb is None:
            no_size_count += 1
            continue
        print(f"  📊 {size_mb:.2f} MB")
        if size_mb > size_limit_mb:
            skipped_count += 1
            continue
        print(f"  ✅ Within limit ({size_limit_mb} MB)")
        total_size += size_mb
        if clone_repo(repo):
            cloned_count += 1
        else:
            failed_count += 1
    if cache_data:
        save_size_cache(cache_data)
        display_cached_stats(cache_data)
    print("\n" + "=" * 40)
    print("📊 FINAL SUMMARY")
    print("-" * 40)
    print(f"✅ Successfully cloned: {cloned_count}")
    print(f"❌ Failed to clone: {failed_count}")
    print(f"⏭️  Skipped (too large): {skipped_count}")
    print(f"⚠️  Skipped (no size info): {no_size_count}")
    print(f"📊 Total size of cloned repos: {total_size:.2f} MB")
    print(f"📚 Total repos processed: {len(repos)}")
    if token:
        print("\n💡 Using authenticated requests (rate limit: 5000/hr)")
    else:
        print("\n💡 Using unauthenticated requests (rate limit: 60/hr)")
        print("   Consider adding GITHUB_TOKEN to ~/.env for higher limits")
    print(f"\n💾 Repository size data saved to: {SIZE_CACHE_FILE}")


if __name__ == "__main__":
    raise SystemExit(main())
