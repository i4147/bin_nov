#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement merged_net_tools, a unified Termux network toolkit CLI with six subcommands (proxy-test, net-info, ping, set-dns, show-ip, signal) covering proxy checking, IP/DNS inspection, speed tests, ping parsing, DNS provider switching, and an Android signal-strength monitor.

## Goal

One script that replaces six older Termux tools. It runs on Android/Termux (Android system commands such as dumpsys and settings are available in PATH) and talks to the network over HTTP/ICMP. Subcommand mapping to preserve in help text: proxy-test, net-info, ping, set-dns, show-ip, signal. Each subcommand prints human-readable output and returns an int exit code; main(argv: Optional[Sequence[str]] = None) -> int parses argv and dispatches to the subcommand handler stored on the namespace.

## Interface

build_parser() -> argparse.ArgumentParser with prog "merged_net_tools.py", RawDescriptionHelpFormatter, an epilog listing the original-script mapping, and required subparsers (dest "command") each bound to its handler via set_defaults(func=...):

- proxy-test: -f/--file default "proxies.txt"; -w/--workers int default 5; -t/--timeout float default 5.0; --delay float default 0.5; -o/--output (default None, skips the interactive save prompt). Handler cmd_proxy_test -> int.
- net-info: --no-speedtest store_true; --download-url default "http://speedtest.tele2.net/5MB.zip"; --upload-url default "http://httpbin.org/post"; --dns-path default "/data/data/com.termux/files/usr/etc/resolv.conf". Handler cmd_net_info -> int.
- ping: positional host; -c/--count int default 4; -t/--timeout int default 4; -s/--size int default 56; -q/--quiet store_true. Handler cmd_ping -> int.
- set-dns: -n/--name (provider name); --list store_true; --target default "~/.resolv.conf". Handler cmd_set_dns -> int.
- show-ip: --engine choices urllib | pycurl, default urllib. Handler cmd_show_ip -> int.
- signal: --interval float default 1.5; --once store_true. Handler cmd_signal -> int.

Public helpers (signatures are the contract):
- get_public_ip() -> Optional[str]
- get_local_ip() -> str
- read_dns_servers(path: Path) -> list[str]
- parse_ping_output(text: str) -> PingStats
- run_ping(host: str, count: int = 4, timeout: int = 4, size: int = 56, live: bool = True) -> Optional[PingStats]
- PingStats: plain class with fields host: str, ip: str, packets_sent: int, packets_received: int, packets_lost: int, min_time/avg_time/max_time/stddev_time: Optional[float], packet_loss_percent: float = 0.0, responses: list of dicts with "seq" (int) and "time" (float); __str__ renders a statistics block that starts with a newline, then "--- <host> ping statistics ---" followed by a newline, a transmitted/received/loss line, and, when anything was received, a round-trip min/avg/max(/stddev) line in ms with three decimals.
- SignalMeter: fields wifi_strength, cellular_strength, wifi_ssid, cellular_status (all Optional), is_airplane_mode: bool = False; methods read_wifi() -> Optional[int], read_cellular() -> Optional[int], read_airplane() -> bool, update() -> None (calls all three readers), static strength_to_bars(strength, top=-30, bottom=-120) -> (bar string of 5 solid/empty blocks, percentage int).
- Internal helpers to keep: _probe_one, _speed_download, _speed_upload, _public_ip_urllib, _public_ip_pycurl.

Module constants: DNS_PROVIDERS mapping provider name to two nameservers, exactly: DNS.Watch 84.200.69.80/84.200.70.40; Comodo Secure DNS 8.26.56.26/8.20.247.20; Level3 DNS 209.244.0.3/209.244.0.4; Yandex DNS 77.88.8.8/77.88.8.1; Cloudflare DNS 1.1.1.1/1.0.0.1; Open DNS 208.67.222.222/208.67.220.220; Google DNS 8.8.8.8/8.8.4.4. Plus four ping-parsing compiled regexes covering: the "PING <host> (<ip>)" header; per-response "bytes from ... icmp_seq=<n> ... time=<x> ms"; the "<sent> packets transmitted, <received> ... <loss>% packet loss" summary; and the "min/avg/max(/stddev) = a/b/c(/d)" RTT line.

Exit codes: proxy-test — 2 when requests is unavailable (with an install hint), 1 when the proxies file is missing, else 0; ping — 1 when the ping failed or 100 percent loss, else 0; set-dns — 1 on unknown provider or write failure, else 0; net-info, show-ip, signal — 0.

## Behavior & Invariants

Availability guards: colorama and requests are imported together in one guarded block; on ImportError the module must still work with colorless Fore/Style stubs (empty color strings) and requests set to None. rich and pycurl are imported lazily inside their commands.

get_public_ip: try in order https://api.ipify.org?format=json (key ip), https://ipinfo.io/json (key ip), https://httpbin.org/ip (key origin), http://ip-api.com/json (key query), each with a 5 second timeout; return the first truthy value; return None if all fail (all exceptions swallowed).

get_local_ip: create an AF_INET DGRAM socket, 2 second timeout, connect to 8.8.8.8:80 and read getsockname; on any failure fall back to gethostbyname(gethostname()).

read_dns_servers: read the file as UTF-8, take the second token of every line starting with "nameserver", deduplicate preserving first-seen order; on any error return the single-element list "Error retrieving DNS: {e}" (net-info renders it among the server lines).

proxy-test: refuse without requests (exit 2 with a pip-install hint). Read the proxies file, strip lines, drop empties; empty list prints "No proxies to test." and exits 0. Probe each proxy in a ThreadPoolExecutor with max_workers = --workers: requests GET http://httpbin.org/ip through a proxy dict mapping http to http://<proxy> and https to https://<proxy>, success is HTTP 200, then sleep --delay inside the worker. Each probe prints a colored line "[i/total] check-or-cross proxy" (green plus check mark on success, red plus cross mark on failure) in submission order, and successful proxies accumulate. If none succeeded print "No valid proxies found." With -o, write all valid proxies (one per line, trailing newline, UTF-8) to that path; otherwise interactively prompt y/n to save and ask for a filename (default valid_proxies.txt); declining exits 0 without writing.

net-info: print banner lines, public IP (or "Could not determine public IP."), local IP, then DNS servers: only the first two are printed plus a "(plus N more)" line when there are extras; "No DNS servers found." when the list is empty. Unless --no-speedtest: download speed via streaming urllib GET of --download-url with 20 s timeout, upload via a generated multipart/form-data POST of --upload-url containing a random ASCII payload of 1 MiB (letters plus digits) with a fixed boundary string; speeds are bytes*8/elapsed/1e6 Mbps, printed with two decimals or "failed" on any error.

ping: spawn the system `ping` with args [-c count, -W timeout*400, -s size, host]; in live mode (not --quiet) stream each stdout line to the terminal as it arrives while accumulating it; otherwise capture all output. Parse with parse_ping_output: header regex on the first line fills host and ip; each response line appends {"seq", "time"}; summary regex fills sent/received/loss percent and packets_lost = sent - received; RTT regex fills min/avg/max and stddev when present. A missing ping binary prints an error noting a Unix-like system is required and yields None -> exit 1; other spawn errors print "Error: {e}" -> exit 1. Statistics block is printed after completion in both modes.

set-dns: --list prints every provider with comma-joined servers and exits 0. With -n, an unknown name prints an error suggesting --list and exits 1; without -n a provider is chosen uniformly at random. The target (expanduser applied) is overwritten (not merged) with a resolv.conf body: a "# Generated by merged_net_tools (set-dns)" line, a "# Selected: <name>" line, then "nameserver <ip>" per server. Success prints the provider, nameservers, and written path.

show-ip: prints "Local IP: ..." always; public IP via pycurl (Curl to https://ipify.org, response into a bytes buffer, 15 s timeout, follow redirects, result stripped) when --engine pycurl, returning "Curl error: {e}" on pycurl errors; otherwise via get_public_ip with fallback text "Unable to determine public IP".

signal: rich Console with a cyan-bordered centered panel titled with an emoji header; airplane mode (settings get global airplane_mode_on == "1") prints a red warning. WiFi section reads dumpsys wifi (mRssi for dBm; ssid regex, empty SSID rendered "Hidden"): bars/percent via strength_to_bars, or "No WiFi data available". Cellular section reads dumpsys telephony.registry: mSignalStrength value v in 0..31 maps to dBm as 2*v-113 and renders with top -25 bottom -120; mDataConnectionState maps 0/1/2/3 to Disconnected/Connecting/Connected/Suspended and anything else to Unknown. Each frame clears the terminal, prints both sections and an "Updated: HH:MM:SS" footer; loops sleeping --interval seconds until Ctrl+C (which prints "Exiting..." and clears) or one frame under --once. All dumpsys/settings subprocess calls are timeout-bounded (2 s, 1 s for settings) and never raise on failure (strength becomes None, airplane False).

## Constraints

Required stdlib: argparse, datetime, io, json, os, pathlib, random, re, socket, string, subprocess, sys, time, typing, urllib.request, concurrent.futures (imported inside the commands that need it). Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations` at top.

Third-party as used: colorama (Fore, Style, init(autoreset=True), optional with colorless fallbacks), requests (only in proxy-test; requests.exceptions.RequestException caught), pycurl (only --engine pycurl; Curl, URL/WRITEDATA/TIMEOUT/FOLLOWLOCATION options, pycurl.error caught), rich (only signal; Console, Panel, Align, markup strings). urllib.request handles all other HTTP.

Design decisions to keep: subprocess-based ping with line streaming; regex parsing of ping output rather than machine formats; ThreadPoolExecutor with pool.map preserving input order for proxy probing; system `clear` between signal frames; interactive save prompt only when -o absent. Script entry: `if __name__ == "__main__": raise SystemExit(main())`.

## Known Issues

strength_to_bars computed its percentage as fraction-of-range times 40, capping the display at 40 percent and the bar meter at 2 of 5 blocks; the correct behavior is percentage = (clamped - bottom) / (top - bottom) * 100 so the meter spans 0-100 percent and 0-5 bars (keep the None -> ("N/A", 0) case). The signal command wrapped a no-op try/pass around its rich imports, so a missing rich crashed with a traceback instead of printing the "rich is required" message and exiting 2; implement that guard around the imports. The pycurl path has the same dead try/pass around its import; the correct behavior is to catch ImportError and return the message suggesting --engine urllib.
"""

from __future__ import annotations
import argparse
from datetime import datetime
import io
import json
import os
from pathlib import Path
import random
import re
import socket
import string
import subprocess
import sys
import time
from typing import Iterable, List, Optional, Sequence, Tuple


try:
    # type: ignore
    from colorama import (
        Fore,
        Style,
        init as colorama_init,
    )
    import requests  # type: ignore

    colorama_init(autoreset=True)
    _HAS_COLORAMA = True
except ImportError:
    requests = None  # type: ignore
    _HAS_COLORAMA = False

    class _DummyColors:
        GREEN = RED = ""

    class _DummyStyle:
        RESET_ALL = ""

    Fore = _DummyColors()  # type: ignore
    Style = _DummyStyle()  # type: ignore


def get_public_ip() -> Optional[str]:
    from urllib import request as urlrequest

    endpoints = [
        ("https://api.ipify.org?format=json", "ip"),
        ("https://ipinfo.io/json", "ip"),
        ("https://httpbin.org/ip", "origin"),
        ("http://ip-api.com/json", "query"),
    ]
    for url, key in endpoints:
        try:
            with urlrequest.urlopen(url, timeout=5) as resp:
                data = json.loads(resp.read().decode())
                ip = data.get(key)
                if ip:
                    return ip
        except Exception:
            continue
    return None


def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(2)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return socket.gethostbyname(socket.gethostname())


def read_dns_servers(path: Path) -> list[str]:
    servers: list[str] = []
    try:
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.startswith("nameserver"):
                    parts = line.split()
                    if len(parts) >= 2:
                        servers.append(parts[1])
    except Exception as e:
        return [f"Error retrieving DNS: {e}"]

    seen, uniq = set(), []
    for s in servers:
        if s not in seen:
            seen.add(s)
            uniq.append(s)
    return uniq


def _probe_one(idx: int, total: int, proxy: str, timeout: float, delay: float) -> tuple[str, Optional[str]]:
    proxy = proxy.strip()
    proxies = {"http": f"http://{proxy}", "https": f"https://{proxy}"}
    ok = False
    if requests is not None:
        try:
            r = requests.get("http://httpbin.org/ip", proxies=proxies, timeout=timeout)
            ok = r.status_code == 200
        except requests.exceptions.RequestException:
            ok = False
    time.sleep(delay)
    color = Fore.GREEN if ok else Fore.RED
    mark = "✅" if ok else "❌"
    line = f"{color}[{idx}/{total}] {mark} {proxy}{Style.RESET_ALL}"
    return line, (proxy if ok else None)


def cmd_proxy_test(args: argparse.Namespace) -> int:
    from concurrent.futures import ThreadPoolExecutor

    if requests is None:
        print("Error: 'requests' package is required for proxy-test. `pip install requests`")
        return 2

    src = Path(args.file)
    if not src.exists():
        print(f"Error: proxies file '{src}' not found.")
        return 1

    proxies = [ln.strip() for ln in src.read_text().splitlines() if ln.strip()]
    if not proxies:
        print("No proxies to test.")
        return 0

    total = len(proxies)
    jobs = [(i, total, p) for i, p in enumerate(proxies, start=1)]
    valid: list[str] = []

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for line, good in pool.map(lambda t: _probe_one(*t, timeout=args.timeout, delay=args.delay), jobs):
            print(line)
            if good:
                valid.append(good)

    if not valid:
        print("No valid proxies found.")
        return 0

    out_path: Optional[str] = args.output
    if out_path is None:
        answer = input("Do you want to save the valid proxies to a file? (y/n): ").strip().lower()
        if answer != "y":
            return 0
        out_path = (
            input("Enter the filename to save valid proxies (default:valid_proxies.txt): ").strip()
            or "valid_proxies.txt"
        )

    Path(out_path).write_text("\n".join(valid) + "\n", encoding="utf-8")
    print(f"Valid proxies saved to {out_path}")
    return 0


def _speed_download(url: str, timeout: float) -> Optional[float]:
    from urllib import request as urlrequest

    t0 = time.time()
    try:
        with urlrequest.urlopen(url, timeout=timeout) as resp:
            data = resp.read()
        elapsed = time.time() - t0
        return len(data) * 8 / elapsed / 1_000_000.0
    except Exception:
        return None


def _speed_upload(url: str, size: int = 1024 * 1024, timeout: float = 20.0) -> Optional[float]:
    from urllib import request as urlrequest

    payload = "".join(random.choices(string.ascii_letters + string.digits, k=size)).encode()
    boundary = "----------ThIs_Is_tHe_bouNdaRY_$"
    body = (
        (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="test.bin"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode()
        + payload
        + f"\r\n--{boundary}--\r\n".encode()
    )

    req = urlrequest.Request(url, data=body)
    req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    t0 = time.time()
    try:
        with urlrequest.urlopen(req, timeout=timeout) as resp:
            resp.read()
        elapsed = time.time() - t0
        return size * 8 / elapsed / 1_000_000.0
    except Exception:
        return None


def cmd_net_info(args: argparse.Namespace) -> int:
    print("-" * 40)
    print(" NETWORK STATES ")
    print("-" * 40)

    print("\n[*] Public IP:")
    pub = get_public_ip()
    print(f"    {pub}" if pub else "    Could not determine public IP.")

    print("\n[*] Local IP (primary interface):")
    print(f"    {get_local_ip()}")

    print("\n[*] DNS Servers:")
    dns = read_dns_servers(Path(args.dns_path))
    if dns:
        for i, s in enumerate(dns, start=1):
            if i <= 2:
                print(f"    DNS {i}: {s}")
        if len(dns) > 2:
            print(f"    (plus {len(dns) - 2} more)")
    else:
        print("    No DNS servers found.")

    if not args.no_speedtest:
        print("\n[*] Speed test")
        print("    Testing download speed...")
        dl = _speed_download(args.download_url, timeout=20.0)
        print(f"    Download: {dl:.2f} Mbps" if dl is not None else "    Download: failed")

        print("    Testing upload speed...")
        ul = _speed_upload(args.upload_url)
        print(f"    Upload:   {ul:.2f} Mbps" if ul is not None else "    Upload: failed")

    return 0


_PING_HOST_RE = re.compile(r"PING\s+(\S+)\s+\(([^)]+)\)")
_PING_RESP_RE = re.compile(r"bytes from.*icmp_seq=(\d+).*time=([0-9.]+)\s*ms")
_PING_SUM_RE = re.compile(r"(\d+)\s+packets transmitted,\s+(\d+)(?:\s+packets)?\s+received,\s+([0-9.]+)%\s+packet loss")
_PING_RTT_RE = re.compile(r"min/avg/max(?:/stddev)?\s*=\s*([0-9.]+)/([0-9.]+)/([0-9.]+)(?:/([0-9.]+))?")


class PingStats:
    def __init__(self) -> None:
        self.host: str = ""
        self.ip: str = ""
        self.packets_sent: int = 0
        self.packets_received: int = 0
        self.packets_lost: int = 0
        self.min_time: Optional[float] = None
        self.avg_time: Optional[float] = None
        self.max_time: Optional[float] = None
        self.stddev_time: Optional[float] = None
        self.packet_loss_percent: float = 0.0
        self.responses: list[dict] = []

    def __str__(self) -> str:
        out = f"\n--- {self.host} ping statistics ---\n"
        out += (
            f"{self.packets_sent} packets transmitted,"
            f"{self.packets_received} packets received,"
            f"{self.packet_loss_percent:.1f}% packet loss\n"
        )
        if self.packets_received > 0:
            out += f"round-trip min/avg/max/stddev={self.min_time:.3f}/{self.avg_time:.3f}/{self.max_time:.3f}"
            if self.stddev_time is not None:
                out += f"/{self.stddev_time:.3f}"
            out += " ms\n"
        return out


def parse_ping_output(text: str) -> PingStats:
    st = PingStats()
    lines = text.splitlines()
    if lines:
        m = _PING_HOST_RE.match(lines[0])
        if m:
            st.host, st.ip = m.group(1), m.group(2)

    for ln in lines:
        m = _PING_RESP_RE.search(ln)
        if m:
            st.responses.append({"seq": int(m.group(1)), "time": float(m.group(2))})

    m = _PING_SUM_RE.search(text)
    if m:
        st.packets_sent = int(m.group(1))
        st.packets_received = int(m.group(2))
        st.packets_lost = st.packets_sent - st.packets_received
        st.packet_loss_percent = float(m.group(3))

    m = _PING_RTT_RE.search(text)
    if m:
        st.min_time = float(m.group(1))
        st.avg_time = float(m.group(2))
        st.max_time = float(m.group(3))
        if m.group(4):
            st.stddev_time = float(m.group(4))
    return st


def run_ping(host: str, count: int = 4, timeout: int = 4, size: int = 56, live: bool = True) -> Optional[PingStats]:
    try:
        cmd = ["ping", "-c", str(count), "-W", str(timeout * 400), "-s", str(size), host]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
        collected = ""
        if live:
            for line in proc.stdout:  # type: ignore[union-attr]
                print(line.rstrip())
                collected += line
        else:
            collected, _ = proc.communicate()  # type: ignore[misc]
        proc.wait()
        return parse_ping_output(collected)
    except FileNotFoundError:
        print("Error: 'ping' command not found. This tool needs a Unix-like system.")
        return None
    except Exception as e:
        print(f"Error: {e}")
        return None


def cmd_ping(args: argparse.Namespace) -> int:
    stats = run_ping(args.host, count=args.count, timeout=args.timeout, size=args.size, live=not args.quiet)
    if not stats:
        return 1
    print(stats)
    return 0 if stats.packet_loss_percent < 100 else 1


DNS_PROVIDERS: dict[str, list[str]] = {
    "DNS.Watch": ["84.200.69.80", "84.200.70.40"],
    "Comodo Secure DNS": ["8.26.56.26", "8.20.247.20"],
    "Level3 DNS": ["209.244.0.3", "209.244.0.4"],
    "Yandex DNS": ["77.88.8.8", "77.88.8.1"],
    "Cloudflare DNS": ["1.1.1.1", "1.0.0.1"],
    "Open DNS": ["208.67.222.222", "208.67.220.220"],
    "Google DNS": ["8.8.8.8", "8.8.4.4"],
}


def cmd_set_dns(args: argparse.Namespace) -> int:
    if args.list:
        print("Available DNS providers:")
        for name, servers in DNS_PROVIDERS.items():
            print(f"  - {name}: {', '.join(servers)}")
        return 0

    if args.name:
        if args.name not in DNS_PROVIDERS:
            print(f"Error: unknown DNS provider '{args.name}'. Use --list to see options.")
            return 1
        name, servers = args.name, DNS_PROVIDERS[args.name]
    else:
        name, servers = random.choice(list(DNS_PROVIDERS.items()))

    target = Path(args.target).expanduser()
    body = f"# Generated by merged_net_tools (set-dns)\n# Selected: {name}\n" + "".join(
        f"nameserver {s}\n" for s in servers
    )

    try:
        target.write_text(body, encoding="utf-8")
        print(f"Successfully switched DNS to: {name}")
        print(f"Nameservers: {', '.join(servers)}")
        print(f"Written to: {target}")
        return 0
    except Exception as e:
        print(f"Error updating DNS: {e}")
        return 1


def _public_ip_urllib() -> str:
    ip = get_public_ip()
    return ip if ip else "Unable to determine public IP"


def _public_ip_pycurl() -> str:
    import pycurl

    try:
        pass
    except ImportError:
        return "Error: 'pycurl' not installed. Try --engine urllib."

    buf = io.BytesIO()
    c = pycurl.Curl()
    try:
        c.setopt(c.URL, "https://ipify.org")
        c.setopt(c.WRITEDATA, buf)
        c.setopt(c.TIMEOUT, 15)
        c.setopt(c.FOLLOWLOCATION, True)
        c.perform()
        c.close()
        return buf.getvalue().decode("utf-8").strip()
    except pycurl.error as e:
        return f"Curl error: {e}"


def cmd_show_ip(args: argparse.Namespace) -> int:
    print(f"Local IP: {get_local_ip()}")
    if args.engine == "pycurl":
        print(f"Public IP: {_public_ip_pycurl()}")
    else:
        print(f"Public IP: {_public_ip_urllib()}")
    return 0


class SignalMeter:
    def __init__(self) -> None:
        self.wifi_strength: Optional[int] = None
        self.cellular_strength: Optional[int] = None
        self.wifi_ssid: Optional[str] = None
        self.cellular_status: Optional[str] = None
        self.is_airplane_mode: bool = False

    def read_wifi(self) -> Optional[int]:
        try:
            r = subprocess.run(["dumpsys", "wifi"], capture_output=True, text=True, timeout=2)
            m = re.search(r"mRssi[=:]?\s*(-?\d+)", r.stdout)
            s = re.search(r"ssid[=:]?\s*([\"']?)([^\"']*?)\1", r.stdout)
            if m:
                self.wifi_strength = int(m.group(1))
            if s:
                self.wifi_ssid = s.group(2) or "Hidden"
        except Exception:
            self.wifi_strength = None
        return self.wifi_strength

    def read_cellular(self) -> Optional[int]:
        try:
            r = subprocess.run(["dumpsys", "telephony.registry"], capture_output=True, text=True, timeout=2)
            fs = re.search(r"mSignalStrength[=:]?\s*(\d+)", r.stdout)
            gs = re.search(r"mDataConnectionState[=:]?\s*(\d+)", r.stdout)
            if fs:
                v = int(fs.group(1))
                if 0 <= v <= 31:
                    self.cellular_strength = 2 * v - 113
            if gs:
                state = int(gs.group(1))
                self.cellular_status = {0: "Disconnected", 1: "Connecting", 2: "Connected", 3: "Suspended"}.get(
                    state, "Unknown"
                )
        except Exception:
            self.cellular_strength = None
        return self.cellular_strength

    def read_airplane(self) -> bool:
        try:
            r = subprocess.run(
                ["settings", "get", "global", "airplane_mode_on"], capture_output=True, text=True, timeout=1
            )
            self.is_airplane_mode = r.stdout.strip() == "1"
        except Exception:
            self.is_airplane_mode = False
        return self.is_airplane_mode

    @staticmethod
    def strength_to_bars(strength: Optional[int], top: int = -30, bottom: int = -120) -> tuple[str, int]:
        if strength is None:
            return ("N/A", 0)
        clamped = max(bottom, min(top, strength))
        pct = (clamped - bottom) / (top - bottom) * 40
        bars = int(pct / 100 * 5)
        bars = max(0, min(5, bars))
        return (f"{'█' * bars}{'░' * (5 - bars)}", int(pct))

    def update(self) -> None:
        self.read_wifi()
        self.read_cellular()
        self.read_airplane()


def cmd_signal(args: argparse.Namespace) -> int:
    from rich.align import Align
    from rich.console import Console
    from rich.panel import Panel

    try:
        pass
    except ImportError:
        print("Error: 'rich' is required for the signal command. `pip install rich`")
        return 2

    console = Console()
    meter = SignalMeter()

    def render_once() -> None:
        os.system("clear")
        console.print(Panel(Align.center("[bold cyan]📡 SIGNAL STRENGTH MONITOR[/bold cyan]"), border_style="cyan"))
        if meter.is_airplane_mode:
            console.print("[bold red]✈️  AIRPLANE MODE ENABLED[/bold red]\n")

        console.print("[bold yellow]📶 WiFi Signal[/bold yellow]")
        if meter.wifi_strength is not None:
            bars, pct = meter.strength_to_bars(meter.wifi_strength)
            console.print(f"  SSID: {meter.wifi_ssid or 'Not Connected'}")
            console.print(f"  Signal: {bars} {pct}%")
            console.print(f"  Strength: {meter.wifi_strength} dBm\n")
        else:
            console.print("  [dim]No WiFi data available[/dim]\n")

        console.print("[bold green]📱 Cellular Signal[/bold green]")
        if meter.cellular_strength is not None:
            bars, pct = meter.strength_to_bars(meter.cellular_strength, top=-25, bottom=-120)
            console.print(f"  Status: {meter.cellular_status}")
            console.print(f"  Signal: {bars} {pct}%")
            console.print(f"  Strength: {meter.cellular_strength} dBm\n")
        else:
            console.print("  [dim]No cellular data available[/dim]\n")

        console.print(f"[dim]Updated: {datetime.now().strftime('%H:%M:%S')}[/dim]")
        console.print("[dim]Press Ctrl+C to exit[/dim]")

    try:
        while True:
            meter.update()
            render_once()
            if args.once:
                break
            time.sleep(args.interval)
    except KeyboardInterrupt:
        console.print("\n[bold yellow]Exiting...[/bold yellow]")
        os.system("clear")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="merged_net_tools.py",
        description="Unified network toolkit (proxies, IP, ping, DNS, signal).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Original-script mapping:\n"
            "  proxy_tester.py  ->  proxy-test\n"
            "  pynet.py         ->  net-info\n"
            "  pyng.py          ->  ping\n"
            "  set_dns.py       ->  set-dns\n"
            "  show_ip.py       ->  show-ip\n"
            "  signal_meter.py  ->  signal\n"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_proxy = sub.add_parser("proxy-test", help="Test HTTP proxies concurrently")
    p_proxy.add_argument(
        "-f", "--file", default="proxies.txt", help="Path to proxies file (one per line). Default: proxies.txt"
    )
    p_proxy.add_argument("-w", "--workers", type=int, default=5, help="Number of concurrent workers. Default: 5")
    p_proxy.add_argument("-t", "--timeout", type=float, default=5.0, help="Per-request timeout in seconds. Default: 5")
    p_proxy.add_argument(
        "--delay", type=float, default=0.5, help="Delay between requests in each worker (s). Default: 0.5"
    )
    p_proxy.add_argument("-o", "--output", help="Save valid proxies to this file (skips the interactive prompt)")
    p_proxy.set_defaults(func=cmd_proxy_test)

    p_net = sub.add_parser("net-info", help="Show public IP, local IP, DNS; run speed test")
    p_net.add_argument("--no-speedtest", action="store_true", help="Skip the download/upload speed test")
    p_net.add_argument(
        "--download-url", default="http://speedtest.tele2.net/5MB.zip", help="URL used for the download speed test"
    )
    p_net.add_argument("--upload-url", default="http://httpbin.org/post", help="URL used for the upload speed test")
    p_net.add_argument(
        "--dns-path",
        default="/data/data/com.termux/files/usr/etc/resolv.conf",
        help="Path to the resolv.conf-style file to read DNS servers from",
    )
    p_net.set_defaults(func=cmd_net_info)

    p_ping = sub.add_parser("ping", help="Ping a host and parse the results")
    p_ping.add_argument("host", help="Hostname or IP address to ping")
    p_ping.add_argument("-c", "--count", type=int, default=4, help="Number of ping requests (default: 4)")
    p_ping.add_argument("-t", "--timeout", type=int, default=4, help="Timeout per request in seconds (default: 4)")
    p_ping.add_argument("-s", "--size", type=int, default=56, help="ICMP payload size in bytes (default: 56)")
    p_ping.add_argument("-q", "--quiet", action="store_true", help="Quiet mode — print only final statistics")
    p_ping.set_defaults(func=cmd_ping)

    p_dns = sub.add_parser("set-dns", help="Switch DNS to a public provider")
    p_dns.add_argument("-n", "--name", help="Provider name (see --list). Omit for random choice.")
    p_dns.add_argument("--list", action="store_true", help="List available DNS providers and exit")
    p_dns.add_argument("--target", default="~/.resolv.conf", help="Output resolv.conf path. Default: ~/.resolv.conf")
    p_dns.set_defaults(func=cmd_set_dns)

    p_ip = sub.add_parser("show-ip", help="Show local and public IP")
    p_ip.add_argument(
        "--engine",
        choices=("urllib", "pycurl"),
        default="urllib",
        help="HTTP backend for the public-IP lookup (default: urllib)",
    )
    p_ip.set_defaults(func=cmd_show_ip)

    p_sig = sub.add_parser("signal", help="Monitor Wi-Fi/cellular signal (Android)")
    p_sig.add_argument("--interval", type=float, default=1.5, help="Refresh interval in seconds (default: 1.5)")
    p_sig.add_argument("--once", action="store_true", help="Print a single snapshot and exit")
    p_sig.set_defaults(func=cmd_signal)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
