#!/usr/bin/env python3
"""Resumable, private emergency archive for the six Browser Shield sites.

This is intentionally standalone: it uses the standard library for queue and
checkpointing, ``requests`` for HTTP, ``trafilatura`` for article extraction,
and the daemon's trusted ``paths.py`` writer for Drive-backed output.  It does
not call the unfinished TypeScript crawler or mutate daemon state.

Examples::

    python3 tools/emergency_archive.py --site ahnsahnghong.com
    python3 tools/emergency_archive.py --site ahnsahnghong.com --site jerusalemmother.com
    python3 tools/emergency_archive.py --all

The default SQLite database is local application state.  Markdown and Word
files go through ``apps/helper-daemon/paths.py`` into the configured private
Drive folder (``--writer local``, the Mac default), or through
``tools/drive_writer.py`` straight to the Drive API (``--writer drive-api``,
the GitHub Actions job).  A manifest row is committed only after both files
have been written and verified.  Artifact paths are stored relative to the
writer's output root so one database works with either writer.
"""

from __future__ import annotations

import argparse
import email.utils
import hashlib
import html
import ipaddress
import json
import logging
import os
import random
import re
import shutil
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.robotparser
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

import errno
import fcntl
import requests
import urllib.request


LOGGER = logging.getLogger("browser_shield.emergency_archive")
USER_AGENT = "BrowserShieldEmergencyArchive/1.0 (+local archive)"
DEFAULT_TIMEOUT = (10.0, 45.0)
DEFAULT_RETRIES = 3
DEFAULT_MIN_HOST_DELAY = 2.0
DEFAULT_JITTER = 0.35
DOCX_CORE_TITLE_LIMIT = 240
DEFAULT_LOCK_TIMEOUT = 1800.0
DEFAULT_SQLITE_BUSY_TIMEOUT = 60.0
# Home-relative so the same defaults work on the Mac (/Users/anthony) and on a
# Linux runner.  The cloud job passes explicit paths anyway.
DEFAULT_LEDGER_PATH = Path(
    "~/Library/Application Support/Browser Shield/rebuild-ledger.json"
).expanduser()
DEFAULT_HEARTBEAT_PATH = Path("~/Automation/heartbeats.jsonl").expanduser()
OPS_BEAT_TIMEOUT = 10.0
RETRYABLE_STATUS_CODES = frozenset({408, 425, 429, 500, 502, 503, 504})
NON_HTML_SUFFIXES = frozenset(
    {
        ".7z",
        ".avi",
        ".bmp",
        ".css",
        ".csv",
        ".doc",
        ".docx",
        ".gif",
        ".gz",
        ".ico",
        ".jpeg",
        ".jpg",
        ".js",
        ".m4a",
        ".mp3",
        ".mp4",
        ".pdf",
        ".png",
        ".ppt",
        ".pptx",
        ".rar",
        ".svg",
        ".tar",
        ".webp",
        ".xls",
        ".xlsx",
        ".xml",
        ".zip",
    }
)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def default_ledger_path() -> Path:
    configured = os.environ.get("BROWSER_SHIELD_REBUILD_LEDGER")
    if configured:
        return Path(configured).expanduser()
    if os.environ.get("BROWSER_SHIELD_OUTPUT_ROOT"):
        return Path(os.environ["BROWSER_SHIELD_OUTPUT_ROOT"]) / "rebuild-ledger.json"
    return DEFAULT_LEDGER_PATH


def default_heartbeat_path() -> Path:
    configured = os.environ.get("BROWSER_SHIELD_HEARTBEAT_FILE")
    if configured:
        return Path(configured).expanduser()
    if os.environ.get("BROWSER_SHIELD_OUTPUT_ROOT"):
        return Path(os.environ["BROWSER_SHIELD_OUTPUT_ROOT"]) / "heartbeats.jsonl"
    return DEFAULT_HEARTBEAT_PATH


class LockTimeoutError(RuntimeError):
    """Raised when an exclusive process lock cannot be acquired within the timeout."""


class ProcessLock:
    """Exclusive flock-based process lock beside the database."""

    def __init__(
        self,
        lock_path: Path,
        timeout: float = DEFAULT_LOCK_TIMEOUT,
        poll_interval: float = 0.5,
        sleeper: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.lock_path = Path(lock_path).expanduser()
        self.timeout = max(0.0, float(timeout))
        self.poll_interval = max(0.01, float(poll_interval))
        self.sleeper = sleeper
        self.clock = clock
        self._fd: int | None = None

    def acquire(self) -> bool:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._fd = os.open(str(self.lock_path), os.O_CREAT | os.O_RDWR, 0o644)
        start = self.clock()
        while True:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except (BlockingIOError, OSError):
                pass
            elapsed = self.clock() - start
            if elapsed >= self.timeout:
                return False
            remaining = self.timeout - elapsed
            self.sleeper(min(self.poll_interval, remaining))

    def release(self) -> None:
        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None

    def __enter__(self) -> ProcessLock:
        if not self.acquire():
            raise LockTimeoutError("skipped: another archive run in progress")
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.release()


class RebuildLedger:
    """Crash-resilient, atomic rebuild ledger outside the Drive folder."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path).expanduser() if path is not None else default_ledger_path()
        self.had_corrupt_read: bool = False

    def load(self) -> dict[str, dict[str, Any]]:
        """Read the ledger from disk, returning an empty dict if missing or unparseable."""
        if not self.path.is_file():
            return {}
        try:
            content = self.path.read_text(encoding="utf-8")
            if not content.strip():
                return {}
            data = json.loads(content)
            if isinstance(data, dict):
                if "entries" in data and isinstance(data["entries"], dict):
                    return data["entries"]
                return data
            LOGGER.warning("Rebuild ledger %s is not a dictionary; treating as empty", self.path)
            self.had_corrupt_read = True
            return {}
        except Exception as exc:
            LOGGER.warning("Could not parse rebuild ledger %s: %s; treating as empty", self.path, exc)
            self.had_corrupt_read = True
            return {}

    def is_current(self, rel_path: str, st: os.stat_result, current_entries: dict[str, Any] | None = None) -> bool:
        """Check if a capture matches its ledger entry without reading the file."""
        entries = current_entries if current_entries is not None else self.load()
        entry = entries.get(rel_path)
        if not entry or not isinstance(entry, dict):
            return False
        try:
            size_match = int(entry.get("size", -1)) == st.st_size
            mtime_match = abs(float(entry.get("mtime", 0.0)) - st.st_mtime) < 1e-4
            return size_match and mtime_match
        except (TypeError, ValueError):
            return False

    def record(
        self,
        rel_path: str,
        size: int,
        mtime: float,
        sha256: str,
        rebuilt_at: str | None = None,
    ) -> None:
        """Atomically record a rebuilt capture, re-reading the ledger immediately before writing."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        entries = self.load()
        entries[rel_path] = {
            "path": rel_path,
            "size": int(size),
            "mtime": float(mtime),
            "sha256": str(sha256),
            "rebuilt_at": rebuilt_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        temp_file = self.path.with_name(f".{self.path.name}.{os.getpid()}.{time.time_ns()}.tmp")
        try:
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(entries, f, indent=2, ensure_ascii=False)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_file, self.path)
        finally:
            if temp_file.exists():
                try:
                    temp_file.unlink()
                except OSError:
                    pass


def infer_job_name(args: argparse.Namespace, site_keys: Sequence[str]) -> str:
    if getattr(args, "job_name", None):
        name = str(args.job_name).strip()
        return name if name.startswith("browser-shield-") else f"browser-shield-{name}"
    if getattr(args, "refresh_docx", False):
        if getattr(args, "all", False):
            return "browser-shield-refresh-archive"
        if len(site_keys) == 1 and site_keys[0] == "watv.org/truth":
            return "browser-shield-refresh-watv-truth"
        slug = site_keys[0].replace("/", "-").replace(".", "-") if site_keys else "refresh"
        return f"browser-shield-refresh-{slug}"
    if any("watv.org" in key for key in site_keys):
        return "browser-shield-watv-emergency-archive"
    if getattr(args, "all", False):
        return "browser-shield-emergency-archive-all"
    slug = site_keys[0].replace("/", "-").replace(".", "-") if site_keys else "archive"
    return f"browser-shield-{slug}-emergency-archive"


def write_heartbeat(
    job_name: str,
    ok: bool,
    detail: str,
    *,
    heartbeat_path: Path | None = None,
) -> Path | None:
    target = (heartbeat_path or default_heartbeat_path()).expanduser()
    payload = {
        "job": job_name,
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "ok": bool(ok),
        "detail": str(detail),
    }
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")
            f.flush()
        return target
    except OSError as exc:
        LOGGER.warning("Could not write heartbeat to %s: %s", target, exc)
        return None


def send_ops_beat(
    job_name: str,
    status: str,
    *,
    detail: str = "",
    duration_s: float | None = None,
    env: Mapping[str, str] | None = None,
    opener: Callable[..., Any] | None = None,
) -> bool:
    """POST one heartbeat to the cloud monitor (Supabase Edge Function ``beat``).

    Contract: header ``X-Ops-Token`` and JSON ``{v:1, job, host, status, ts,
    run_id?, duration_s?, detail?}``.  A no-op with one log line when
    ``OPS_BEAT_URL`` or ``OPS_TOKEN_CLOUD`` is unset, and never raises: a
    monitoring outage must not fail an archive run.
    """

    env = os.environ if env is None else env
    url = env.get("OPS_BEAT_URL", "").strip()
    token = env.get("OPS_TOKEN_CLOUD", "").strip()
    if not url or not token:
        LOGGER.info("ops beat skipped (OPS_BEAT_URL or OPS_TOKEN_CLOUD not set): %s %s", job_name, status)
        return False
    payload: dict[str, Any] = {
        "v": 1,
        "job": job_name,
        "host": env.get("OPS_HOST", "mac") or "mac",
        "status": status,
        "ts": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    run_id = env.get("OPS_RUN_ID") or env.get("GITHUB_RUN_ID")
    if run_id:
        payload["run_id"] = str(run_id)
    if duration_s is not None:
        payload["duration_s"] = round(float(duration_s), 1)
    if detail:
        payload["detail"] = str(detail)[:500]
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Ops-Token": token},
        method="POST",
    )
    try:
        with (opener or urllib.request.urlopen)(request, timeout=OPS_BEAT_TIMEOUT) as response:
            code = int(getattr(response, "status", 200) or 200)
        if code >= 300:
            LOGGER.warning("ops beat returned HTTP %s", code)
            return False
        return True
    except Exception as exc:  # monitoring must never break the job
        LOGGER.warning("ops beat failed: %s", type(exc).__name__)
        return False


def canonical_url(value: str) -> str:
    """Remove fragments and harmless trailing slash differences."""
    parsed = urllib.parse.urlsplit(value.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return value.strip()
    path = parsed.path or "/"
    if path != "/" and path.endswith("/"):
        path = path[:-1]
    return urllib.parse.urlunsplit(
        (parsed.scheme.lower(), parsed.netloc.lower(), path, parsed.query, "")
    )


def normalize_title(value: object, fallback: str = "Untitled Article") -> str:
    """Return a human title without HTML or leaked wrapper attributes.

    MediaWiki's ``displaytitle`` occasionally arrives as a real span, while
    older captures contain the tag-like text ``span class=mw-page-title-main``
    after filename sanitization.  Handle both forms without transliterating
    meaningful Unicode characters.
    """

    text = html.unescape(str(value or ""))
    if text.lstrip().startswith("<") and ">" in text:
        try:
            from bs4 import BeautifulSoup

            text = BeautifulSoup(text, "html.parser").get_text(" ", strip=True)
        except ImportError:
            text = re.sub(r"<[^>]*>", " ", text)
    # Match the malformed, angle-bracket-free form seen in the existing wiki
    # filenames/front matter (including underscore-sanitized variants).
    wrapper_candidate = text.replace("_", " ")
    wrapper = re.match(
        r"^\s*span\s+class\s*=\s*[\"']?mw-page-title-main[\"']?>?\s*(?P<body>.*?)(?:</?\s*span\s*>|span)\s*$",
        wrapper_candidate,
        re.IGNORECASE | re.DOTALL,
    )
    if wrapper:
        text = wrapper.group("body")
    text = re.sub(r"<[^>]*>", " ", html.unescape(text))
    text = re.sub(r"\s+", " ", text).strip()
    return text or fallback


def _host_matches(candidate: str, expected: str) -> bool:
    candidate = candidate.lower().split(":", 1)[0].removeprefix("www.")
    expected = expected.lower().split(":", 1)[0].removeprefix("www.")
    return candidate == expected


def is_public_http_url(value: object, *, resolver: Callable[..., Any] | None = None) -> tuple[bool, str]:
    """Validate a URL before every network request.

    ``resolver`` is injectable so deterministic tests never perform DNS.  The
    real default rejects loopback, private, link-local, multicast, reserved,
    unspecified, and otherwise non-global addresses (SSRF protection).
    """

    if not isinstance(value, str) or not value.strip():
        return False, "URL is required"
    try:
        parsed = urllib.parse.urlsplit(value.strip())
        if parsed.scheme.lower() not in {"http", "https"}:
            return False, "URL must use http or https"
        if not parsed.hostname or parsed.username or parsed.password:
            return False, "URL must name a host without credentials"
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            return False, "URL has an invalid port"
        host = parsed.hostname
        if resolver is None:
            resolver = socket.getaddrinfo
        addresses = resolver(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        if not addresses:
            return False, "URL host did not resolve"
        for entry in addresses:
            address = entry[4][0] if isinstance(entry, tuple) and len(entry) > 4 else str(entry)
            ip = ipaddress.ip_address(address)
            if not ip.is_global:
                return False, "URL host resolves to a non-public address"
    except (OSError, ValueError, socket.gaierror):
        return False, "URL host could not be resolved safely"
    return True, ""


class FetchError(RuntimeError):
    """A request failed after its retry policy was exhausted."""

    def __init__(self, message: str, *, url: str = "", status_code: int | None = None):
        super().__init__(message)
        self.url = url
        self.status_code = status_code


class HostRateLimiter:
    """Keep request starts at least ``minimum`` seconds apart per host."""

    def __init__(
        self,
        minimum: float = DEFAULT_MIN_HOST_DELAY,
        jitter: float = DEFAULT_JITTER,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
        random_source: Callable[[], float] | None = None,
    ):
        self.minimum = max(0.0, float(minimum))
        self.jitter = max(0.0, float(jitter))
        self.clock = clock
        self.sleeper = sleeper
        self.random_source = random_source or random.random
        self._last_start: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, host: str) -> None:
        key = host.lower()
        with self._lock:
            now = self.clock()
            previous = self._last_start.get(key)
            if previous is not None:
                required = self.minimum + self.random_source() * self.jitter
                remaining = required - (now - previous)
                if remaining > 0:
                    self.sleeper(remaining)
                    now = self.clock()
            self._last_start[key] = now


def parse_retry_after(value: str | None, *, now: Callable[[], float] = time.time) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value.strip()))
    except (ValueError, TypeError):
        try:
            stamp = email.utils.parsedate_to_datetime(value)
            return max(0.0, stamp.timestamp() - now())
        except (TypeError, ValueError, OverflowError):
            return None


class HttpClient:
    """Requests client with URL checks, redirect validation, retries, and pacing."""

    def __init__(
        self,
        *,
        session: requests.Session | Any | None = None,
        resolver: Callable[..., Any] | None = None,
        limiter: HostRateLimiter | None = None,
        retries: int = DEFAULT_RETRIES,
        timeout: tuple[float, float] = DEFAULT_TIMEOUT,
        sleeper: Callable[[float], None] = time.sleep,
        user_agent: str = USER_AGENT,
    ):
        self.session = session or requests.Session()
        self.resolver = resolver
        self.limiter = limiter or HostRateLimiter(sleeper=sleeper)
        self.retries = max(0, int(retries))
        self.timeout = timeout
        self.sleeper = sleeper
        self.headers = {"User-Agent": user_agent, "Accept": "text/html,application/xhtml+xml,application/xml,application/json;q=0.9,*/*;q=0.5"}

    def _validate(self, url: str) -> None:
        allowed, reason = is_public_http_url(url, resolver=self.resolver)
        if not allowed:
            raise FetchError(f"Unsafe URL {url!r}: {reason}", url=url)

    def get(
        self,
        url: str,
        *,
        max_redirects: int = 5,
        redirect_checker: Callable[[str], bool] | None = None,
    ) -> Any:
        current = url
        redirects = 0
        while True:
            self._validate(current)
            parsed = urllib.parse.urlsplit(current)
            last_error: FetchError | None = None
            for attempt in range(self.retries + 1):
                self.limiter.wait(parsed.netloc)
                try:
                    response = self.session.get(
                        current,
                        headers=self.headers,
                        timeout=self.timeout,
                        allow_redirects=False,
                    )
                except requests.RequestException as exc:
                    last_error = FetchError(f"Request failed for {current}: {exc}", url=current)
                    if attempt >= self.retries:
                        raise last_error from exc
                    self.sleeper(min(60.0, 2.0**attempt))
                    continue

                status = int(getattr(response, "status_code", 0) or 0)
                if 300 <= status < 400:
                    location = getattr(response, "headers", {}).get("Location")
                    if not location:
                        raise FetchError(f"Redirect without Location from {current}", url=current, status_code=status)
                    current = urllib.parse.urljoin(current, location)
                    if redirect_checker is not None and not redirect_checker(current):
                        raise FetchError(
                            f"robots.txt disallows redirect target {current}",
                            url=current,
                            status_code=status,
                        )
                    redirects += 1
                    if redirects > max_redirects:
                        raise FetchError(f"Too many redirects for {url}", url=url, status_code=status)
                    break

                if status in RETRYABLE_STATUS_CODES and attempt < self.retries:
                    retry_after = parse_retry_after(getattr(response, "headers", {}).get("Retry-After"))
                    self.sleeper(retry_after if retry_after is not None else min(60.0, 2.0**attempt))
                    continue
                if status >= 400:
                    raise FetchError(f"HTTP {status} for {current}", url=current, status_code=status)
                return response
            else:
                if last_error:
                    raise last_error
            # A 3xx response broke out of the attempt loop with a new URL.
            if 300 <= int(getattr(response, "status_code", 0) or 0) < 400:
                continue


class RobotsChecker:
    """Cache and enforce robots.txt decisions, failing closed on fetch errors."""

    def __init__(self, client: HttpClient, *, user_agent: str = USER_AGENT):
        self.client = client
        self.user_agent = user_agent
        self._cache: dict[str, urllib.robotparser.RobotFileParser] = {}
        self._lock = threading.Lock()

    def _parser_for(self, url: str) -> urllib.robotparser.RobotFileParser:
        parsed = urllib.parse.urlsplit(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        with self._lock:
            cached = self._cache.get(origin)
        if cached is not None:
            return cached

        robots_url = f"{origin}/robots.txt"
        parser = urllib.robotparser.RobotFileParser(robots_url)
        try:
            response = self.client.get(robots_url)
            status = int(getattr(response, "status_code", 200) or 200)
            if status == 404:
                parser.parse([])
            else:
                parser.parse((getattr(response, "text", "") or "").splitlines())
        except FetchError as exc:
            if exc.status_code == 404:
                parser.parse([])
            else:
                LOGGER.warning("robots.txt unavailable for %s; denying by default: %s", origin, exc)
                parser.parse(["User-agent: *", "Disallow: /"])
        with self._lock:
            self._cache[origin] = parser
        return parser

    def can_fetch(self, url: str) -> bool:
        return self._parser_for(url).can_fetch(self.user_agent, url)


@dataclass(frozen=True)
class DiscoveredItem:
    url: str
    title_hint: str = ""


@dataclass
class DiscoveryResult:
    items: list[DiscoveredItem] = field(default_factory=list)
    skipped: int = 0
    deferred: int = 0
    notes: list[str] = field(default_factory=list)
    entry_points_attempted: int = 0
    entry_points_succeeded: int = 0
    entry_points_failed: int = 0


@dataclass(frozen=True)
class FetchedPage:
    url: str
    html: str
    title_hint: str = ""


@dataclass(frozen=True)
class SiteConfig:
    key: str
    slug: str
    base_url: str
    start_urls: tuple[str, ...] = ()
    sitemap_urls: tuple[str, ...] = ()
    url_prefixes: tuple[str, ...] = ()
    sitemap_matchers: tuple[str, ...] = ()
    english_path: bool = True


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def parse_sitemap_xml(payload: str) -> tuple[list[str], list[str]]:
    """Return (child sitemap URLs, page URLs), tolerating XML namespaces."""
    try:
        root = ET.fromstring(payload)
    except ET.ParseError:
        # Some servers emit an XML declaration plus stray bytes.  A small
        # regex fallback still gives us safe candidate URLs; page fetches are
        # filtered by the adapter before they enter the queue.
        locs = [html.unescape(x) for x in re.findall(r"<loc[^>]*>\s*(.*?)\s*</loc>", payload, re.I | re.S)]
        return [], [x.strip() for x in locs if x.strip()]
    sitemaps: list[str] = []
    pages: list[str] = []
    for elem in root.iter():
        if _local_name(elem.tag) not in {"sitemap", "url"}:
            continue
        loc = next((child.text or "" for child in elem if _local_name(child.tag) == "loc"), "").strip()
        if not loc:
            continue
        if _local_name(elem.tag) == "sitemap":
            sitemaps.append(loc)
        else:
            pages.append(loc)
    return sitemaps, pages


def _same_site(url: str, base_url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname or ""
    expected = urllib.parse.urlsplit(base_url).hostname or ""
    return _host_matches(host, expected)


def _is_html_candidate(url: str) -> bool:
    path = urllib.parse.urlsplit(url).path.lower()
    return not any(path.endswith(suffix) for suffix in NON_HTML_SUFFIXES)


def _matches_prefix(url: str, prefixes: Sequence[str]) -> bool:
    path = urllib.parse.urlsplit(url).path or "/"
    return any(path == prefix.rstrip("/") or path.startswith(prefix.rstrip("/") + "/") for prefix in prefixes)


class SiteAdapter:
    config: SiteConfig

    def __init__(self, config: SiteConfig):
        self.config = config

    def _accept_url(self, url: str) -> bool:
        url = canonical_url(url)
        if not _same_site(url, self.config.base_url) or not _is_html_candidate(url):
            return False
        if self.config.url_prefixes and not _matches_prefix(url, self.config.url_prefixes):
            return False
        if self.config.english_path:
            path = urllib.parse.urlsplit(url).path or "/"
            if not (path == "/en" or path.startswith("/en/")):
                return False
        return True

    def _fetch_sitemap(
        self,
        url: str,
        client: HttpClient,
        robots: RobotsChecker,
    ) -> tuple[list[str], list[str], bool]:
        if not robots.can_fetch(url):
            return [], [], False
        response = client.get(url)
        children, pages = parse_sitemap_xml(getattr(response, "text", "") or "")
        return children, pages, True

    def _walk_sitemaps(
        self,
        client: HttpClient,
        robots: RobotsChecker,
    ) -> tuple[list[str], int, list[str], int, int, int]:
        queue = list(self.config.sitemap_urls)
        seen_sitemaps: set[str] = set()
        pages: list[str] = []
        skipped = 0
        notes: list[str] = []
        attempted = 0
        succeeded = 0
        failed = 0
        while queue and len(seen_sitemaps) < 300:
            sitemap_url = canonical_url(queue.pop(0))
            if sitemap_url in seen_sitemaps or not _same_site(sitemap_url, self.config.base_url):
                continue
            seen_sitemaps.add(sitemap_url)
            attempted += 1
            try:
                children, found_pages, allowed = self._fetch_sitemap(sitemap_url, client, robots)
            except FetchError as exc:
                failed += 1
                if exc.status_code != 404:
                    notes.append(f"sitemap unavailable: {sitemap_url} ({exc})")
                continue
            if not allowed:
                failed += 1
                notes.append(f"robots.txt disallows sitemap: {sitemap_url}")
                continue
            succeeded += 1
            for child in children:
                if self.config.sitemap_matchers and not any(m.lower() in child.lower() for m in self.config.sitemap_matchers):
                    continue
                queue.append(child)
            pages.extend(found_pages)
        if attempted and succeeded == 0:
            notes.append("All configured sitemap entry points failed or were disallowed.")
        return pages, skipped, notes, attempted, succeeded, failed

    def discover(self, client: HttpClient, robots: RobotsChecker) -> DiscoveryResult:
        raw_pages, skipped, notes, attempted, succeeded, failed = self._walk_sitemaps(client, robots)
        result: list[DiscoveredItem] = []
        seen: set[str] = set()
        for page in raw_pages:
            page = canonical_url(urllib.parse.urljoin(self.config.base_url, page))
            if page in seen:
                continue
            seen.add(page)
            if self._accept_url(page):
                if robots.can_fetch(page):
                    result.append(DiscoveredItem(page))
                else:
                    skipped += 1
        return DiscoveryResult(
            result,
            skipped=skipped,
            notes=notes,
            entry_points_attempted=attempted,
            entry_points_succeeded=succeeded,
            entry_points_failed=failed,
        )

    def fetch_item(
        self,
        item: DiscoveredItem,
        client: HttpClient,
        *,
        redirect_checker: Callable[[str], bool] | None = None,
    ) -> FetchedPage:
        response = client.get(item.url, redirect_checker=redirect_checker)
        return FetchedPage(item.url, getattr(response, "text", "") or "", item.title_hint)


class WordPressAdapter(SiteAdapter):
    pass


class WatvMediaAdapter(SiteAdapter):
    """Static page-1 and sitemap-backed English material; JS pages are deferred."""

    def discover(self, client: HttpClient, robots: RobotsChecker) -> DiscoveryResult:
        result: list[DiscoveredItem] = []
        seen: set[str] = set()
        skipped = 0
        notes: list[str] = ["JavaScript-driven pages 2+ are deferred to the tab-driven section."]
        start_attempted = 0
        start_succeeded = 0
        start_failed = 0

        def add(url: str) -> None:
            nonlocal skipped
            url = canonical_url(urllib.parse.urljoin(self.config.base_url, url))
            if url in seen:
                return
            seen.add(url)
            if not self._accept_url(url) or (urllib.parse.urlsplit(url).path.rstrip("/") == "/en/media/list"):
                return
            if robots.can_fetch(url):
                result.append(DiscoveredItem(url))
            else:
                skipped += 1

        for start in self.config.start_urls:
            start_attempted += 1
            try:
                if not robots.can_fetch(start):
                    skipped += 1
                    start_failed += 1
                    continue
                response = client.get(start)
                start_succeeded += 1
                from bs4 import BeautifulSoup

                soup = BeautifulSoup(getattr(response, "text", "") or "", "html.parser")
                for anchor in soup.find_all("a", href=True):
                    href = str(anchor.get("href", "")).strip()
                    if href:
                        add(href)
            except (FetchError, ImportError) as exc:
                start_failed += 1
                notes.append(f"static list unavailable: {start} ({exc})")

        # The published 2019 sitemap is useful as a static backfill.  The
        # adapter deliberately drops {0} placeholders and non-English URLs.
        sitemap_pages, _, sitemap_notes, sitemap_attempted, sitemap_succeeded, sitemap_failed = self._walk_sitemaps(client, robots)
        notes.extend(sitemap_notes)
        for page in sitemap_pages:
            if "{0}" not in page:
                add(page)
        return DiscoveryResult(
            result,
            skipped=skipped,
            deferred=1,
            notes=notes,
            entry_points_attempted=start_attempted + sitemap_attempted,
            entry_points_succeeded=start_succeeded + sitemap_succeeded,
            entry_points_failed=start_failed + sitemap_failed,
        )


class WikiAdapter(SiteAdapter):
    api_url = "https://churchofgod.wiki/en/api.php"

    def discover(self, client: HttpClient, robots: RobotsChecker) -> DiscoveryResult:
        result: list[DiscoveredItem] = []
        attempted = 0
        if not robots.can_fetch(self.api_url):
            return DiscoveryResult(
                skipped=1,
                notes=["robots.txt disallows the wiki API."],
                entry_points_attempted=1,
                entry_points_failed=1,
            )
        continuation: str | None = None
        seen: set[str] = set()
        succeeded = 0
        while True:
            attempted += 1
            params = {
                "action": "query",
                "list": "allpages",
                "apnamespace": "0",
                "apfilterredir": "nonredirects",
                "aplimit": "max",
                "format": "json",
            }
            if continuation:
                params["apcontinue"] = continuation
            url = self.api_url + "?" + urllib.parse.urlencode(params)
            response = client.get(url)
            succeeded += 1
            try:
                payload = json.loads(getattr(response, "text", "") or "{}")
            except json.JSONDecodeError as exc:
                raise FetchError(f"Invalid wiki API JSON: {exc}", url=url) from exc
            if payload.get("error"):
                raise FetchError(f"Wiki API error: {payload['error']}", url=url)
            for page in payload.get("query", {}).get("allpages", []):
                title = str(page.get("title", "")).strip()
                if not title:
                    continue
                page_url = canonical_url(
                    "https://churchofgod.wiki/en/index.php?" + urllib.parse.urlencode({"title": title})
                )
                if page_url not in seen:
                    seen.add(page_url)
                    result.append(DiscoveredItem(page_url, title_hint=title))
            continuation = payload.get("continue", {}).get("apcontinue")
            if not continuation:
                break
        return DiscoveryResult(
            result,
            entry_points_attempted=attempted,
            entry_points_succeeded=succeeded,
            entry_points_failed=attempted - succeeded,
        )

    def fetch_item(
        self,
        item: DiscoveredItem,
        client: HttpClient,
        *,
        redirect_checker: Callable[[str], bool] | None = None,
    ) -> FetchedPage:
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(item.url).query)
        title = (query.get("title") or [item.title_hint])[0]
        params = {
            "action": "parse",
            "page": title,
            "prop": "text|displaytitle",
            "format": "json",
        }
        response = client.get(self.api_url + "?" + urllib.parse.urlencode(params), redirect_checker=redirect_checker)
        try:
            payload = json.loads(getattr(response, "text", "") or "{}")
        except json.JSONDecodeError as exc:
            raise FetchError(f"Invalid wiki parse JSON: {exc}", url=item.url) from exc
        parsed = payload.get("parse") or {}
        html_body = ((parsed.get("text") or {}).get("*") or "").strip()
        display = ((parsed.get("displaytitle") or "").strip() if isinstance(parsed.get("displaytitle"), str) else "")
        if not html_body:
            raise FetchError(f"Wiki page has no parse HTML: {title}", url=item.url)
        return FetchedPage(item.url, html_body, display or item.title_hint or title)


SITE_CONFIGS: dict[str, SiteConfig] = {
    "ahnsahnghong.com": SiteConfig(
        "ahnsahnghong.com",
        "ahnsahnghong.com",
        "https://ahnsahnghong.com",
        sitemap_urls=("https://ahnsahnghong.com/en/sitemap_index.xml", "https://ahnsahnghong.com/sitemap_index.xml", "https://ahnsahnghong.com/en/wp-sitemap.xml"),
    ),
    "jerusalemmother.com": SiteConfig(
        "jerusalemmother.com",
        "jerusalemmother.com",
        "https://jerusalemmother.com",
        sitemap_urls=("https://jerusalemmother.com/en/sitemap_index.xml", "https://jerusalemmother.com/sitemap_index.xml", "https://jerusalemmother.com/en/wp-sitemap.xml"),
    ),
    "churchofgod.wiki": SiteConfig(
        "churchofgod.wiki",
        "churchofgod.wiki",
        "https://churchofgod.wiki",
        english_path=True,
    ),
    "watv.org/truth": SiteConfig(
        "watv.org/truth",
        "watv.org-truth",
        "https://watv.org",
        sitemap_urls=(
            "https://watv.org/sitemap_index.xml",
            "https://watv.org/bible_word-sitemap.xml",
            *(f"https://watv.org/bible_word-sitemap{i}.xml" for i in range(1, 7)),
        ),
        # The public section is labelled Truth in the site UI, but the live
        # WordPress SEO sitemap uses the post-type slug /bible_word/.
        url_prefixes=("/bible_word/",),
        sitemap_matchers=("bible_word", "truth"),
        english_path=False,
    ),
    "watv.org/faith-life": SiteConfig(
        "watv.org/faith-life",
        "watv.org-faith-life",
        "https://watv.org",
        sitemap_urls=(
            "https://watv.org/sitemap_index.xml",
            "https://watv.org/faith_life-sitemap.xml",
            *(f"https://watv.org/faith_life-sitemap{i}.xml" for i in range(1, 12)),
        ),
        # Likewise, the live sitemap uses the post-type slug /faith_life/.
        url_prefixes=("/faith_life/",),
        sitemap_matchers=("faith_life", "faith-life"),
        english_path=False,
    ),
    "watvmedia.org": SiteConfig(
        "watvmedia.org",
        "watvmedia.org",
        "https://watvmedia.org",
        start_urls=("https://watvmedia.org/en/media/list",),
        sitemap_urls=("https://watvmedia.org/2019-sitemap.xml", "https://watvmedia.org/sitemap.xml", "https://watvmedia.org/sitemap_index.xml"),
    ),
}


SITE_ALIASES = {
    "ahnsahnghong": "ahnsahnghong.com",
    "ahn": "ahnsahnghong.com",
    "jerusalemmother": "jerusalemmother.com",
    "jerusalem": "jerusalemmother.com",
    "wiki": "churchofgod.wiki",
    "churchofgod": "churchofgod.wiki",
    "watv-truth": "watv.org/truth",
    "watv.org/truth/": "watv.org/truth",
    "watv-faith-life": "watv.org/faith-life",
    "watv.org/faith-life/": "watv.org/faith-life",
    "watvmedia": "watvmedia.org",
}


def resolve_site_key(value: str) -> str:
    normalized = value.strip().lower()
    key = SITE_ALIASES.get(normalized, normalized)
    if key not in SITE_CONFIGS:
        raise ValueError(f"Unknown site {value!r}; choose from {', '.join(SITE_CONFIGS)}")
    return key


class ArchiveStore:
    """SQLite WAL checkpoint and last-write manifest."""

    def __init__(
        self,
        path: str | Path,
        timeout: float = DEFAULT_SQLITE_BUSY_TIMEOUT,
        *,
        output_root: str | Path | None = None,
    ):
        self.path = Path(path).expanduser()
        self.output_root = Path(output_root).expanduser() if output_root is not None else None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, timeout=timeout)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute(f"PRAGMA busy_timeout={int(timeout * 1000)}")
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS items (
                site TEXT NOT NULL,
                url TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                retries INTEGER NOT NULL DEFAULT 0,
                title TEXT,
                md_path TEXT,
                docx_path TEXT,
                error TEXT,
                discovered_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (site, url)
            );
            CREATE INDEX IF NOT EXISTS items_pending_idx ON items(site, status, url);
            CREATE TABLE IF NOT EXISTS manifest (
                site TEXT NOT NULL,
                url TEXT NOT NULL,
                title TEXT NOT NULL,
                captured_at TEXT NOT NULL,
                md_path TEXT NOT NULL,
                docx_path TEXT NOT NULL,
                PRIMARY KEY (site, url)
            );
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY,
                site TEXT NOT NULL,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                status TEXT NOT NULL,
                report_json TEXT
            );
            """
        )
        self.conn.execute("UPDATE items SET status='pending', updated_at=? WHERE status='running'", (utc_now(),))
        self.conn.commit()
        if self.output_root is not None:
            self.relativize_paths()

    # Stored artifact paths are relative to the writer's output root
    # ("<slug>/<file>") so the same database works on the Mac and in the cloud.
    # Rows written before this change keep their absolute paths until
    # ``relativize_paths`` rewrites the ones under the current root.
    def _root_prefix(self) -> str | None:
        if self.output_root is None:
            return None
        return str(self.output_root.resolve(strict=False)).rstrip("/") + "/"

    def to_db_path(self, path: str | Path) -> str:
        candidate = Path(path)
        if self.output_root is not None and candidate.is_absolute():
            for root in {self.output_root, self.output_root.resolve(strict=False)}:
                try:
                    return candidate.relative_to(root).as_posix()
                except ValueError:
                    pass
            try:
                return candidate.resolve(strict=False).relative_to(self.output_root.resolve(strict=False)).as_posix()
            except ValueError:
                pass
        return str(candidate)

    def resolve_path(self, stored: str | Path) -> Path:
        candidate = Path(stored)
        if candidate.is_absolute() or self.output_root is None:
            return candidate
        return self.output_root / candidate

    def relativize_paths(self) -> int:
        prefixes = {str(self.output_root).rstrip("/") + "/", self._root_prefix()}
        changed = 0
        with self.conn:
            for prefix in sorted(p for p in prefixes if p):
                n = len(prefix)
                for table in ("items", "manifest"):
                    for column in ("md_path", "docx_path"):
                        cursor = self.conn.execute(
                            f"UPDATE {table} SET {column}=substr({column}, ?) WHERE substr({column}, 1, ?)=?",
                            (n + 1, n, prefix),
                        )
                        changed += max(0, cursor.rowcount)
        return changed

    def compact_run_reports(self) -> int:
        """Strip the old per-run ``outputs`` list from stored run reports."""
        changed = 0
        rows = list(self.conn.execute("SELECT run_id, report_json FROM runs WHERE report_json LIKE '%\"outputs\"%'"))
        with self.conn:
            for run_id, payload in rows:
                try:
                    report = json.loads(payload)
                except (TypeError, ValueError):
                    continue
                if isinstance(report, dict) and "outputs" in report:
                    outputs = report.pop("outputs")
                    report.setdefault("outputs_count", len(outputs) if isinstance(outputs, list) else 0)
                    self.conn.execute("UPDATE runs SET report_json=? WHERE run_id=?", (json.dumps(report, sort_keys=True), run_id))
                    changed += 1
        return changed

    def close(self) -> None:
        self.conn.close()

    def start_run(self, site: str) -> str:
        run_id = f"{site.replace('/', '-')}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{os.getpid()}"
        self.conn.execute("INSERT INTO runs(run_id,site,started_at,status) VALUES(?,?,?,?)", (run_id, site, utc_now(), "running"))
        self.conn.commit()
        return run_id

    def finish_run(self, run_id: str, report: Mapping[str, Any], status: str = "complete") -> None:
        # Never persist a per-artifact list here: it grew the database by about
        # 1 MB a day.  Counts are enough to audit a run.
        stored = {key: value for key, value in report.items() if key != "outputs"}
        self.conn.execute("UPDATE runs SET ended_at=?, status=?, report_json=? WHERE run_id=?", (utc_now(), status, json.dumps(stored, sort_keys=True), run_id))
        self.conn.commit()

    def enqueue(self, site: str, items: Iterable[DiscoveredItem]) -> int:
        now = utc_now()
        added = 0
        for item in items:
            url = canonical_url(item.url)
            cursor = self.conn.execute(
                "INSERT OR IGNORE INTO items(site,url,status,discovered_at,updated_at) VALUES(?,?, 'pending', ?, ?)",
                (site, url, now, now),
            )
            added += int(cursor.rowcount > 0)
        self.conn.commit()
        return added

    def pending(self, site: str, limit: int | None = None) -> list[sqlite3.Row]:
        sql = "SELECT * FROM items WHERE site=? AND status='pending' ORDER BY url"
        params: list[Any] = [site]
        if limit is not None:
            sql += " LIMIT ?"
            params.append(max(0, limit))
        return list(self.conn.execute(sql, params))

    def mark_running(self, site: str, url: str) -> int:
        now = utc_now()
        self.conn.execute("UPDATE items SET status='running', retries=retries+1, updated_at=?, error=NULL WHERE site=? AND url=?", (now, site, url))
        self.conn.commit()
        row = self.conn.execute("SELECT retries FROM items WHERE site=? AND url=?", (site, url)).fetchone()
        return int(row[0]) if row else 0

    def record_success(self, site: str, url: str, title: str, captured_at: str, md_path: Path, docx_path: Path) -> None:
        if not md_path.is_file() or md_path.stat().st_size <= 0 or not docx_path.is_file() or docx_path.stat().st_size <= 0:
            raise RuntimeError("refusing to commit a manifest row for missing or empty output")
        now = utc_now()
        md_stored = self.to_db_path(md_path)
        docx_stored = self.to_db_path(docx_path)
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO manifest(site,url,title,captured_at,md_path,docx_path) VALUES(?,?,?,?,?,?)",
                (site, url, title, captured_at, md_stored, docx_stored),
            )
            self.conn.execute(
                "UPDATE items SET status='done', title=?, md_path=?, docx_path=?, error=NULL, updated_at=? WHERE site=? AND url=?",
                (title, md_stored, docx_stored, now, site, url),
            )

    def record_failure(self, site: str, url: str, error: str, *, terminal: bool) -> None:
        status = "failed" if terminal else "pending"
        self.conn.execute("UPDATE items SET status=?, error=?, updated_at=? WHERE site=? AND url=?", (status, error[:2000], utc_now(), site, url))
        self.conn.commit()

    def record_skipped(self, site: str, url: str, reason: str) -> None:
        self.conn.execute("UPDATE items SET status='skipped', error=?, updated_at=? WHERE site=? AND url=?", (reason[:2000], utc_now(), site, url))
        self.conn.commit()

    def reset_missing_done(self, site: str, exists: Callable[[str], bool] | None = None) -> int:
        """Re-queue "done" items whose files are gone.

        ``exists`` answers for one stored path; the default checks the local
        filesystem (the mounted Drive folder on the Mac).  The cloud writer
        passes its Drive index lookup instead.
        """
        check = exists or (lambda stored: self.resolve_path(stored).is_file())
        rows = list(self.conn.execute("SELECT site,url,md_path,docx_path FROM items WHERE site=? AND status='done'", (site,)))
        reset = 0
        for row in rows:
            if not row[2] or not row[3] or not check(row[2]) or not check(row[3]):
                self.conn.execute("UPDATE items SET status='pending', updated_at=? WHERE site=? AND url=?", (utc_now(), site, row[1]))
                reset += 1
        self.conn.commit()
        return reset

    def counts(self, site: str) -> dict[str, int]:
        rows = self.conn.execute("SELECT status,COUNT(*) AS count FROM items WHERE site=? GROUP BY status", (site,))
        values = {str(row[0]): int(row[1]) for row in rows}
        for key in ("pending", "running", "done", "skipped", "failed"):
            values.setdefault(key, 0)
        return values

    def manifest_for_site(self, site: str) -> list[dict[str, Any]]:
        return [dict(row) for row in self.conn.execute("SELECT * FROM manifest WHERE site=? ORDER BY url", (site,))]

    def update_artifact_paths(
        self,
        site: str,
        url: str,
        old_md_path: Path,
        old_docx_path: Path,
        new_md_path: Path,
        new_docx_path: Path,
    ) -> int:
        """Update stored artifact paths after an offline normalized rename."""
        new_md = self.to_db_path(new_md_path)
        new_docx = self.to_db_path(new_docx_path)
        old_forms = sorted({str(old_md_path), self.to_db_path(old_md_path), str(old_docx_path), self.to_db_path(old_docx_path)})
        placeholders = ",".join("?" for _ in old_forms)
        match_sql = f"site=? AND (md_path IN ({placeholders}) OR docx_path IN ({placeholders})"
        match_params: list[Any] = [site, *old_forms, *old_forms]
        if url:
            match_sql += " OR url=?"
            match_params.append(url)
        match_sql += ")"
        with self.conn:
            manifest_cursor = self.conn.execute(
                f"UPDATE manifest SET md_path=?, docx_path=? WHERE {match_sql}",
                [new_md, new_docx, *match_params],
            )
            items_cursor = self.conn.execute(
                f"UPDATE items SET md_path=?, docx_path=?, updated_at=? WHERE {match_sql}",
                [new_md, new_docx, utc_now(), *match_params],
            )
            return manifest_cursor.rowcount + items_cursor.rowcount


@dataclass(frozen=True)
class Article:
    title: str
    url: str
    domain: str
    captured_at: str
    content_html: str
    content_text: str


def _fallback_content(html_text: str) -> tuple[str, str, str]:
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html_text, "html.parser")
        title = soup.title.get_text(" ", strip=True) if soup.title else ""
        for tag in soup(["script", "style", "noscript", "nav", "footer", "aside", "form"]):
            tag.decompose()
        container = soup.find("article") or soup.find("main") or soup.body or soup
        body_html = str(container)
        body_text = container.get_text("\n", strip=True)
        return title, body_html, body_text
    except ImportError:
        plain = re.sub(r"<[^>]+>", " ", html_text)
        return "", html.escape(html_text), re.sub(r"\s+", " ", plain).strip()


def extract_article(page: FetchedPage) -> Article:
    html_text = page.html or ""
    title = normalize_title(page.title_hint, fallback="")
    content_html = ""
    content_text = ""
    try:
        import trafilatura

        metadata = trafilatura.extract_metadata(html_text)
        if not title and metadata is not None:
            title = normalize_title(getattr(metadata, "title", ""), fallback="")
        try:
            extracted = trafilatura.extract(html_text, output_format="html", include_links=True, include_images=True, favor_precision=True)
        except TypeError:
            extracted = trafilatura.extract(html_text, output_format="html", include_links=True, include_images=True)
        if extracted:
            content_html = str(extracted).strip()
            content_text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", content_html)).strip()
    except (ImportError, RuntimeError, ValueError):
        pass
    if not content_html or not content_text:
        fallback_title, fallback_html, fallback_text = _fallback_content(html_text)
        title = title or normalize_title(fallback_title, fallback="")
        content_html = content_html or fallback_html
        content_text = content_text or fallback_text
    if not title:
        fallback_title, _, _ = _fallback_content(html_text)
        title = normalize_title(fallback_title, fallback="")
    parsed = urllib.parse.urlsplit(page.url)
    if not title:
        title = parsed.path.rstrip("/").rsplit("/", 1)[-1] or parsed.netloc
    title = normalize_title(title, fallback=parsed.netloc)
    if not content_text:
        raise ValueError("page had no extractable article text")
    return Article(title, page.url, parsed.netloc, utc_now(), content_html or html.escape(content_text), content_text)


def html_to_markdown(content_html: str, content_text: str) -> str:
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(content_html, "html.parser")
        lines: list[str] = []
        for node in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "blockquote"]):
            text = re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()
            if not text:
                continue
            if node.name.startswith("h"):
                lines.append(f"{'#' * int(node.name[1])} {text}")
            elif node.name == "li":
                lines.append(f"- {text}")
            elif node.name == "blockquote":
                lines.append(f"> {text}")
            else:
                lines.append(text)
        if lines:
            return "\n\n".join(lines)
    except ImportError:
        pass
    return content_text.strip()


def _safe_stem(title: str, url: str) -> str:
    cleaned = re.sub(r"[\\/*?:\"<>|]", "", normalize_title(title))
    cleaned = re.sub(r"\s+", "_", cleaned).strip(". _") or "article"
    cleaned = cleaned[:120]
    return f"{cleaned}-{hashlib.sha1(url.encode('utf-8')).hexdigest()[:10]}"


def _write_docx(article: Article, temporary: Path) -> None:
    """Write one clean article document, never a one-chapter handbook."""
    from docx import Document
    from docx.shared import Pt

    document = Document()
    title = normalize_title(article.title, fallback="Untitled Article")
    # Word's core-properties title field has a 255-character limit. Keep the
    # complete title in the visible Heading 1 below, but bound metadata so
    # long Watv titles cannot make python-docx reject the document.
    document.core_properties.title = title[:DOCX_CORE_TITLE_LIMIT]
    document.add_heading(title, level=1)

    metadata = document.add_paragraph()
    metadata.paragraph_format.space_after = Pt(12)
    metadata_run = metadata.add_run(f"Source: {article.url}\nCaptured: {article.captured_at}")
    metadata_run.italic = True
    metadata_run.font.size = Pt(9)

    added_content = 0

    def add_paragraph(text: str, *, style: str | None = None, italic: bool = False) -> None:
        nonlocal added_content
        clean = re.sub(r"\s+", " ", html.unescape(text or "")).strip()
        if not clean:
            return
        paragraph = document.add_paragraph(style=style)
        run = paragraph.add_run(clean)
        run.italic = italic
        added_content += 1

    def visit(node: Any) -> None:
        nonlocal added_content
        name = getattr(node, "name", None)
        if not name:
            add_paragraph(str(node))
            return
        tag = str(name).lower()
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            heading_text = normalize_title(node.get_text(" ", strip=True), fallback="")
            if heading_text and normalize_title(heading_text, fallback="").casefold() == title.casefold() and tag == "h1":
                return
            if heading_text:
                document.add_heading(heading_text, level=min(int(tag[1]), 3))
                added_content += 1
            return
        if tag == "p":
            add_paragraph(node.get_text(" ", strip=True))
            return
        if tag == "li":
            add_paragraph(node.get_text(" ", strip=True), style="List Bullet")
            return
        if tag == "blockquote":
            add_paragraph(node.get_text(" ", strip=True), style="Quote", italic=True)
            return
        if tag in {"pre", "code"}:
            add_paragraph(node.get_text(" ", strip=True))
            return
        if tag == "table":
            rows = node.find_all("tr")
            if rows:
                columns = max((len(row.find_all(["th", "td"], recursive=False)) for row in rows), default=0)
                if columns:
                    table = document.add_table(rows=len(rows), cols=columns)
                    for row_index, row in enumerate(rows):
                        cells = row.find_all(["th", "td"], recursive=False)
                        for column_index, cell in enumerate(cells[:columns]):
                            table.cell(row_index, column_index).text = re.sub(r"\s+", " ", cell.get_text(" ", strip=True)).strip()
                    added_content += 1
            return
        if tag == "br":
            return
        # Container/inline elements: recurse so nested headings and paragraphs
        # remain structured, while bare inline text still becomes a paragraph.
        children = list(getattr(node, "children", []))
        if children:
            for child in children:
                visit(child)
        else:
            add_paragraph(node.get_text(" ", strip=True))

    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(article.content_html or "", "html.parser")
        for child in soup.children:
            visit(child)
    except ImportError:
        pass

    if not added_content:
        # Extraction can legitimately return plain text rather than an HTML
        # fragment.  Preserve it rather than emitting a title-only document.
        for paragraph in re.split(r"\n\s*\n", article.content_text or ""):
            add_paragraph(paragraph)
    document.save(temporary)


def write_article_outputs(article: Article, site_slug: str, *, paths_module: Any) -> tuple[Path, Path]:
    """Write both artifacts via paths.py; verify before returning."""
    article_title = normalize_title(article.title, fallback="Untitled Article")
    if article_title != article.title:
        article = Article(article_title, article.url, article.domain, article.captured_at, article.content_html, article.content_text)
    stem = _safe_stem(article.title, article.url)
    markdown = "\n".join(
        [
            "---",
            f"title: {json.dumps(article.title, ensure_ascii=False)}",
            f"url: {json.dumps(article.url, ensure_ascii=False)}",
            f"domain: {json.dumps(article.domain, ensure_ascii=False)}",
            f"captured_at: {json.dumps(article.captured_at)}",
            "---",
            "",
            f"# {article.title}",
            "",
            html_to_markdown(article.content_html, article.content_text),
            "",
        ]
    )
    extra = _writer_metadata(paths_module, article.url)
    md_path = paths_module.write_text(site_slug, f"{stem}.md", markdown, **extra)
    try:
        docx_path = paths_module.write_via_temp(site_slug, f"{stem}.docx", lambda temp: _write_docx(article, temp), **extra)
    except Exception:
        # A pair is the unit of capture.  Do not leave a Markdown-only
        # artifact when DOCX generation or its trusted move fails.
        try:
            _remove_artifact(paths_module, Path(md_path))
        except Exception as cleanup_error:
            LOGGER.warning("could not roll back Markdown output %s: %s", md_path, cleanup_error)
        raise
    if not Path(md_path).is_file() or Path(md_path).stat().st_size <= 0 or not Path(docx_path).is_file() or Path(docx_path).stat().st_size <= 0:
        raise RuntimeError("output writer returned a missing or empty artifact")
    return Path(md_path), Path(docx_path)


def _writer_metadata(paths_module: Any, url: str) -> dict[str, Any]:
    """Extra keyword arguments for writers that store source metadata (Drive)."""
    if getattr(paths_module, "SUPPORTS_METADATA", False) and url:
        return {"metadata": {"url": url}}
    return {}


def _remove_artifact(paths_module: Any, path: Path) -> None:
    """Remove one artifact through the writer when it knows how (Drive Trash)."""
    remover = getattr(paths_module, "remove", None)
    if callable(remover):
        remover(path)
    else:
        Path(path).unlink(missing_ok=True)


def _markdown_metadata_and_body(markdown: str) -> tuple[dict[str, str], str]:
    metadata: dict[str, str] = {}
    body = markdown
    if markdown.startswith("---"):
        marker = re.search(r"\A---\s*\n(.*?)\n---\s*\n?", markdown, re.DOTALL)
        if marker:
            for line in marker.group(1).splitlines():
                if ":" not in line:
                    continue
                key, value = line.split(":", 1)
                value = value.strip()
                try:
                    parsed = json.loads(value)
                    value = str(parsed) if parsed is not None else ""
                except json.JSONDecodeError:
                    value = value.strip("\"'")
                metadata[key.strip().lower()] = value
            body = markdown[marker.end():]
    return metadata, body


def _strip_leading_markdown_title(body: str, title: str) -> str:
    lines = body.splitlines()
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        match = re.match(r"^#\s+(.+?)\s*$", line)
        if match and normalize_title(match.group(1), fallback="").casefold() == title.casefold():
            del lines[index]
        break
    return "\n".join(lines).strip()


def markdown_to_text(markdown: str) -> str:
    lines: list[str] = []
    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("```"):
            if lines and lines[-1] != "":
                lines.append("")
            continue
        line = re.sub(r"^#{1,6}\s+", "", line)
        line = re.sub(r"^[-*+]\s+", "", line)
        line = re.sub(r"^>\s?", "", line)
        line = re.sub(r"\[([^]]+)\]\([^)]*\)", r"\1", line)
        lines.append(html.unescape(line))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def markdown_to_html(markdown: str) -> str:
    """Convert the archive's small Markdown subset into readable HTML."""
    blocks: list[str] = []
    paragraph: list[str] = []
    bullets: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            text = html.escape(" ".join(part.strip() for part in paragraph).strip())
            text = re.sub(r"\[([^]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
            if text:
                blocks.append(f"<p>{text}</p>")
            paragraph.clear()

    def flush_bullets() -> None:
        if bullets:
            blocks.append("<ul>" + "".join(f"<li>{html.escape(item)}</li>" for item in bullets) + "</ul>")
            bullets.clear()

    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if line.startswith("```"):
            flush_paragraph()
            flush_bullets()
            continue
        if not line:
            flush_paragraph()
            flush_bullets()
            continue
        heading = re.match(r"^(#{1,6})\s+(.+)$", line)
        if heading:
            flush_paragraph()
            flush_bullets()
            blocks.append(f"<h{len(heading.group(1))}>{html.escape(heading.group(2).strip())}</h{len(heading.group(1))}>")
            continue
        bullet = re.match(r"^[-*+]\s+(.+)$", line)
        if bullet:
            flush_paragraph()
            bullets.append(bullet.group(1).strip())
            continue
        quote = re.match(r"^>\s?(.+)$", line)
        if quote:
            flush_paragraph()
            flush_bullets()
            blocks.append(f"<blockquote>{html.escape(quote.group(1).strip())}</blockquote>")
            continue
        paragraph.append(line)
    flush_paragraph()
    flush_bullets()
    return "\n".join(blocks)


def article_from_markdown(path: Path) -> Article:
    """Load one existing capture without touching the network."""
    metadata, body = _markdown_metadata_and_body(path.read_text(encoding="utf-8"))
    heading = re.search(r"^#\s+(.+?)\s*$", body, re.MULTILINE)
    title = normalize_title(metadata.get("title") or (heading.group(1) if heading else path.stem), fallback=path.stem)
    body = _strip_leading_markdown_title(body, title)
    url = metadata.get("url", "")
    domain = metadata.get("domain") or urllib.parse.urlsplit(url).netloc or "offline-archive"
    captured_at = metadata.get("captured_at") or metadata.get("captured") or "Offline refresh"
    content_text = markdown_to_text(body)
    return Article(title, url, domain, captured_at, markdown_to_html(body), content_text)


def _same_path(left: Path, right: Path) -> bool:
    return left.resolve(strict=False) == right.resolve(strict=False)


def _copy_file_atomically(source: Path, destination: Path) -> None:
    """Copy a local archive artifact without exposing a partial destination."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".tmp",
        dir=str(destination.parent),
    )
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        shutil.copy2(source, temporary)
        if not temporary.is_file() or temporary.stat().st_size <= 0:
            raise RuntimeError(f"could not copy a usable Markdown artifact: {source}")
        os.replace(temporary, destination)
    finally:
        if temporary.exists():
            temporary.unlink()


def refresh_site_docx(
    site_key: str,
    *,
    paths_module: Any,
    store: ArchiveStore | None = None,
    ledger: RebuildLedger | None = None,
    deep_verify: bool = False,
) -> dict[str, Any]:
    """Regenerate only DOCX siblings from local Markdown captures."""
    key = resolve_site_key(site_key)
    config = SITE_CONFIGS[key]
    site_dir = paths_module.output_root() / config.slug
    if ledger is None:
        ledger = RebuildLedger()
    current_ledger_entries = {} if deep_verify else ledger.load()
    report: dict[str, Any] = {
        "site": key,
        "slug": config.slug,
        "status": "complete",
        "offline": True,
        "refreshed": 0,
        "current": 0,
        "renamed": 0,
        "evicted": 0,
        "failed": 0,
        "files": [],
        "errors": [],
        "notes": [],
        "database": str(store.path) if store is not None else None,
    }
    if ledger.had_corrupt_read:
        report["notes"].append(f"Rebuild ledger at {ledger.path} was unparseable or corrupt; treated as empty.")
    markdown_files = sorted(site_dir.glob("*.md")) if site_dir.is_dir() else []
    if not markdown_files:
        report["notes"].append(f"No Markdown captures found under {site_dir}")
    root_dir = paths_module.output_root()
    for markdown_path in markdown_files:
        try:
            rel_path = str(markdown_path.relative_to(root_dir))
        except ValueError:
            rel_path = f"{config.slug}/{markdown_path.name}"

        try:
            st = markdown_path.stat()
        except OSError as exc:
            if getattr(exc, "errno", None) == 11 or "resource deadlock avoided" in str(exc).lower():
                report["evicted"] += 1
                report["notes"].append(f"needs download (dataless Drive placeholder): {markdown_path.name}")
                continue
            report["failed"] += 1
            report["errors"].append(f"{markdown_path}: {exc}")
            continue

        if not deep_verify and ledger.is_current(rel_path, st, current_ledger_entries):
            report["current"] += 1
            continue

        old_docx_path = markdown_path.with_suffix(".docx")
        new_docx_path = old_docx_path
        new_md_created = False
        new_docx_expected = False
        try:
            article = article_from_markdown(markdown_path)
        except OSError as exc:
            if getattr(exc, "errno", None) == 11 or "resource deadlock avoided" in str(exc).lower():
                report["evicted"] += 1
                report["notes"].append(f"needs download (dataless Drive placeholder): {markdown_path.name}")
                continue
            report["failed"] += 1
            report["errors"].append(f"{markdown_path}: {exc}")
            continue
        except Exception as exc:
            report["failed"] += 1
            report["errors"].append(f"{markdown_path}: {exc}")
            continue

        try:
            if not article.url:
                raise ValueError("capture has no source URL; refusing unsafe filename normalization")
            desired_stem = _safe_stem(article.title, article.url)
            desired_md_path = site_dir / f"{desired_stem}.md"
            desired_docx_path = site_dir / f"{desired_stem}.docx"
            markdown_unchanged = _same_path(markdown_path, desired_md_path)
            docx_unchanged = _same_path(old_docx_path, desired_docx_path)

            # Never overwrite an unrelated normalized artifact.  The old pair
            # remains untouched when a title/URL collision is found.
            for candidate, unchanged in (
                (desired_md_path, markdown_unchanged),
                (desired_docx_path, docx_unchanged),
            ):
                if not unchanged and candidate.exists():
                    raise FileExistsError(f"normalized output collision: {candidate}")

            extra = _writer_metadata(paths_module, article.url)
            if not markdown_unchanged:
                copier = getattr(paths_module, "copy_file", None)
                if callable(copier):
                    copier(markdown_path, config.slug, desired_md_path.name, **extra)
                else:
                    _copy_file_atomically(markdown_path, desired_md_path)
                new_md_created = True

            new_docx_expected = not docx_unchanged
            new_docx_path = Path(
                paths_module.write_via_temp(
                    config.slug,
                    desired_docx_path.name,
                    lambda temporary: _write_docx(article, temporary),
                    **extra,
                )
            )
            if not new_docx_path.is_file() or new_docx_path.stat().st_size <= 0:
                raise RuntimeError("DOCX writer returned an empty file")

            if store is not None:
                store.update_artifact_paths(
                    key,
                    article.url,
                    markdown_path,
                    old_docx_path,
                    desired_md_path,
                    new_docx_path,
                )

            # Remove the malformed siblings only after the new pair and the
            # durable SQLite paths have both been verified.
            renamed = not markdown_unchanged or not _same_path(old_docx_path, new_docx_path)
            if not markdown_unchanged and markdown_path.exists():
                try:
                    _remove_artifact(paths_module, markdown_path)
                except Exception as exc:
                    report["notes"].append(f"could not remove old Markdown after rename: {markdown_path} ({exc})")
            if not _same_path(old_docx_path, new_docx_path) and (old_docx_path.exists() or callable(getattr(paths_module, "remove", None))):
                try:
                    _remove_artifact(paths_module, old_docx_path)
                except Exception as exc:
                    report["notes"].append(f"could not remove old DOCX after rename: {old_docx_path} ({exc})")

            final_md = desired_md_path if new_md_created else markdown_path
            try:
                final_rel = str(final_md.relative_to(root_dir))
            except ValueError:
                final_rel = f"{config.slug}/{final_md.name}"
            final_st = final_md.stat()
            final_sha = hashlib.sha256(final_md.read_bytes()).hexdigest()
            ledger.record(final_rel, final_st.st_size, final_st.st_mtime, final_sha)

            report["refreshed"] += 1
            if renamed:
                report["renamed"] += 1
            report["files"].append(
                {
                    "markdown": str(desired_md_path),
                    "docx": str(new_docx_path),
                    "previous_markdown": str(markdown_path) if not markdown_unchanged else None,
                    "previous_docx": str(old_docx_path) if not _same_path(old_docx_path, new_docx_path) else None,
                }
            )
        except Exception as exc:
            # A failure must leave the original capture available for a later
            # retry.  The trusted writer is already atomic for DOCX; remove any
            # newly-created normalized siblings from this attempt.
            if new_md_created:
                desired_md_path = locals().get("desired_md_path")
                if isinstance(desired_md_path, Path) and desired_md_path.exists():
                    _remove_artifact(paths_module, desired_md_path)
            if new_docx_expected:
                for candidate in {old_docx_path, new_docx_path, locals().get("desired_docx_path")}:
                    if isinstance(candidate, Path) and not _same_path(candidate, old_docx_path) and candidate.exists():
                        _remove_artifact(paths_module, candidate)
            if isinstance(exc, ValueError) and str(exc).startswith("capture has no source URL"):
                report["notes"].append(f"skipped unsafe filename normalization: {markdown_path}")
                continue
            report["failed"] += 1
            report["errors"].append(f"{markdown_path}: {exc}")
    if report["failed"]:
        report["status"] = "partial"
    return report


def write_report_file(report_dir: Path, site_key: str, report: Mapping[str, Any]) -> Path:
    """Atomically write a JSON report for either online or offline mode."""
    report_dir.mkdir(parents=True, exist_ok=True)
    destination = report_dir / f"{SITE_CONFIGS[site_key].slug}.json"
    temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, destination)
    return destination


def _row_to_item(row: sqlite3.Row) -> DiscoveredItem:
    return DiscoveredItem(str(row["url"]), str(row["title"] or ""))


class ArchiveRunner:
    def __init__(
        self,
        store: ArchiveStore,
        *,
        client: HttpClient | None = None,
        robots: RobotsChecker | None = None,
        paths_module: Any,
        max_attempts: int = DEFAULT_RETRIES + 1,
        ledger: RebuildLedger | None = None,
    ):
        self.store = store
        self.client = client or HttpClient(retries=max(0, max_attempts - 1))
        self.robots = robots or RobotsChecker(self.client)
        self.paths_module = paths_module
        self.max_attempts = max(1, int(max_attempts))
        self.ledger = ledger
        self.last_report: dict[str, Any] | None = None

    def run_site(self, site_key: str, *, limit: int | None = None, discover_only: bool = False) -> dict[str, Any]:
        key = resolve_site_key(site_key)
        config = SITE_CONFIGS[key]
        adapter: SiteAdapter
        if key == "churchofgod.wiki":
            adapter = WikiAdapter(config)
        elif key == "watvmedia.org":
            adapter = WatvMediaAdapter(config)
        else:
            adapter = WordPressAdapter(config)

        started = utc_now()
        run_id = self.store.start_run(key)
        discovery = DiscoveryResult()
        errors: list[str] = []
        try:
            discovery = adapter.discover(self.client, self.robots)
            queued_new = self.store.enqueue(key, discovery.items)
            reset_missing = self.store.reset_missing_done(key, exists=getattr(self.paths_module, "artifact_exists", None))
            processed = 0
            rows_to_process = [] if discover_only else self.store.pending(key, limit=limit)
            for row in rows_to_process:
                processed += 1
                url = str(row["url"])
                attempts = self.store.mark_running(key, url)
                try:
                    if not self.robots.can_fetch(url):
                        self.store.record_skipped(key, url, "robots.txt disallows this URL")
                        continue
                    page = adapter.fetch_item(
                        _row_to_item(row),
                        self.client,
                        redirect_checker=self.robots.can_fetch,
                    )
                    article = extract_article(page)
                    md_path, docx_path = write_article_outputs(article, config.slug, paths_module=self.paths_module)
                    self.store.record_success(key, url, article.title, article.captured_at, md_path, docx_path)
                    if self.ledger is not None:
                        try:
                            rel_md = str(md_path.relative_to(self.paths_module.output_root()))
                        except ValueError:
                            rel_md = f"{config.slug}/{md_path.name}"
                        try:
                            st_md = md_path.stat()
                            sha_md = hashlib.sha256(md_path.read_bytes()).hexdigest()
                            self.ledger.record(rel_md, st_md.st_size, st_md.st_mtime, sha_md)
                        except Exception as ledger_exc:
                            LOGGER.warning("Could not record newly captured item in ledger: %s", ledger_exc)
                except Exception as exc:  # per-item failure must not abandon a long archive
                    terminal = attempts >= self.max_attempts
                    self.store.record_failure(key, url, str(exc), terminal=terminal)
                    errors.append(f"{url}: {exc}")
                    LOGGER.warning("%s archive failed (%s): %s", key, "terminal" if terminal else "retrying", exc)
            counts = self.store.counts(key)
            if discovery.entry_points_attempted and discovery.entry_points_succeeded == 0:
                run_status = "failed"
                if not discovery.notes:
                    discovery.notes.append("No usable discovery entry point succeeded; archive is not complete.")
            elif discover_only:
                run_status = "discovery_only"
            elif not discovery.items and discovery.entry_points_attempted:
                run_status = "partial"
                discovery.notes.append("Discovery entry points responded, but no URLs passed the site filters; archive is partial.")
            elif counts["pending"] or counts["running"] or counts["failed"]:
                run_status = "partial"
            else:
                run_status = "complete"
            report = {
                "site": key,
                "slug": config.slug,
                "run_id": run_id,
                "status": run_status,
                "started_at": started,
                "ended_at": utc_now(),
                "discovered": len(discovery.items),
                "queued_new": queued_new,
                "processed_this_run": processed,
                "archived": counts["done"],
                "skipped": counts["skipped"] + discovery.skipped,
                "failed": counts["failed"],
                "pending": counts["pending"],
                "deferred": discovery.deferred,
                "entry_points_attempted": discovery.entry_points_attempted,
                "entry_points_succeeded": discovery.entry_points_succeeded,
                "entry_points_failed": discovery.entry_points_failed,
                "notes": discovery.notes,
                "errors": errors[:25],
                "reset_missing": reset_missing,
                "outputs_count": len(self.store.manifest_for_site(key)),
                "database": str(self.store.path),
                "discover_only": discover_only,
            }
            self.last_report = report
            self.store.finish_run(run_id, report, run_status)
            return report
        except Exception as exc:
            report = {
                "site": key,
                "slug": config.slug,
                "run_id": run_id,
                "status": "failed",
                "started_at": started,
                "ended_at": utc_now(),
                "discovered": len(discovery.items),
                "queued_new": 0,
                "archived": self.store.counts(key)["done"],
                "skipped": discovery.skipped,
                "failed": self.store.counts(key)["failed"],
                "pending": self.store.counts(key)["pending"],
                "deferred": discovery.deferred,
                "entry_points_attempted": discovery.entry_points_attempted,
                "entry_points_succeeded": discovery.entry_points_succeeded,
                "entry_points_failed": discovery.entry_points_failed,
                "notes": discovery.notes,
                "errors": [str(exc)],
                "outputs_count": len(self.store.manifest_for_site(key)),
                "database": str(self.store.path),
                "discover_only": discover_only,
            }
            self.last_report = report
            self.store.finish_run(run_id, report, "failed")
            raise


def default_database_path() -> Path:
    configured = os.environ.get("BROWSER_SHIELD_ARCHIVE_DB")
    return Path(configured).expanduser() if configured else Path("~/Library/Application Support/Browser Shield/emergency-archive.sqlite3").expanduser()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Resumable private archive of Browser Shield's six public sites")
    parser.add_argument("--site", action="append", dest="sites", help="Site key (repeatable); aliases are accepted")
    parser.add_argument("--all", action="store_true", help="Archive all six configured sites")
    parser.add_argument("--discover", action="store_true", help="Discover and checkpoint URLs only; do not download articles")
    parser.add_argument("--archive", action="store_true", help="Discover and archive pages (the default; explicit for scripts)")
    parser.add_argument("--refresh-docx", action="store_true", help="Offline: regenerate DOCX siblings from existing Markdown captures")
    parser.add_argument("--deep-verify", action="store_true", help="Ignore rebuild ledger and re-read all captures")
    parser.add_argument("--ledger-path", type=Path, default=None, help="Path to rebuild ledger JSON")
    parser.add_argument("--lock-timeout", type=float, default=DEFAULT_LOCK_TIMEOUT, help="Seconds to wait for exclusive process lock before skipping")
    parser.add_argument("--lock-path", type=Path, default=None, help="Path to exclusive process lock file")
    parser.add_argument("--heartbeat-file", type=Path, default=None, help="Path to heartbeats JSONL file")
    parser.add_argument("--job-name", type=str, default=None, help="Explicit heartbeat job identifier")
    parser.add_argument("--db", type=Path, default=default_database_path(), help="SQLite checkpoint path")
    parser.add_argument("--limit", type=int, default=None, help="Process at most this many pending pages per site; repeat with the same DB to resume")
    parser.add_argument("--max-attempts", type=int, default=DEFAULT_RETRIES + 1, help="Attempts per page including the first request")
    parser.add_argument("--min-host-delay", type=float, default=DEFAULT_MIN_HOST_DELAY, help="Minimum seconds between request starts per host")
    parser.add_argument("--jitter", type=float, default=DEFAULT_JITTER, help="Additional random host delay in seconds")
    parser.add_argument("--report-dir", type=Path, default=None, help="Directory for JSON per-site reports")
    parser.add_argument(
        "--writer",
        choices=("local", "drive-api"),
        default=os.environ.get("BROWSER_SHIELD_WRITER", "local"),
        help="local: paths.py into the mounted Drive folder (Mac). drive-api: upload with tools/drive_writer.py (cloud)",
    )
    parser.add_argument("--drive-mirror", type=Path, default=None, help="drive-api: local working copy of uploaded files (default: a temp dir)")
    parser.add_argument("--drive-index", type=Path, default=None, help="drive-api: Drive index JSON to read and rewrite (state branch)")
    parser.add_argument("--compact-runs", action="store_true", help="Maintenance: strip old per-run output lists from runs.report_json, then exit")
    parser.add_argument("--verbose", action="store_true", help="Enable request-level logging")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.discover and args.archive:
        parser.error("choose at most one of --discover or --archive")
    if args.refresh_docx and (args.discover or args.archive):
        parser.error("--refresh-docx cannot be combined with --discover or --archive")
    if args.all == bool(args.sites):
        parser.error("choose exactly one of --all or one or more --site values")
    try:
        site_keys = list(SITE_CONFIGS) if args.all else [resolve_site_key(value) for value in args.sites]
    except ValueError as exc:
        parser.error(str(exc))
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    job_name = infer_job_name(args, site_keys)
    heartbeat_path = args.heartbeat_file or default_heartbeat_path()

    if args.compact_runs:
        store = ArchiveStore(args.db)
        try:
            changed = store.compact_run_reports()
        finally:
            store.close()
        print(json.dumps({"compacted_runs": changed}), flush=True)
        return 0

    started_monotonic = time.monotonic()
    send_ops_beat(job_name, "start")
    code = _run_main(args, site_keys, job_name, heartbeat_path)
    beat_status = {0: "ok", 1: "fail"}.get(code, "fail")
    if code == 0 and _LAST_RUN_STATE.get("skipped"):
        beat_status = "warn"
    send_ops_beat(
        job_name,
        beat_status,
        detail=str(_LAST_RUN_STATE.get("detail", "")),
        duration_s=time.monotonic() - started_monotonic,
    )
    return code


_LAST_RUN_STATE: dict[str, Any] = {}


def build_writer(args: argparse.Namespace) -> Any:
    """Return the output writer: ``paths.py`` (local) or a DriveWriter."""
    if args.writer == "drive-api":
        tools_dir = Path(__file__).resolve().parent
        if str(tools_dir) not in sys.path:
            sys.path.insert(0, str(tools_dir))
        import drive_writer

        mirror = args.drive_mirror or Path(tempfile.mkdtemp(prefix="bs-drive-mirror-"))
        index = drive_writer.DriveIndex.load(args.drive_index) if args.drive_index else None
        writer = drive_writer.DriveWriter.from_env(mirror, index=index)
        # Drive is the source of truth for what exists; a full listing is a
        # handful of calls, so rebuild it every run.
        writer.refresh_index()
        return writer
    daemon_dir = Path(__file__).resolve().parents[1] / "apps" / "helper-daemon"
    sys.path.insert(0, str(daemon_dir))
    import paths as paths_module

    return paths_module


def _save_drive_index(args: argparse.Namespace, writer: Any) -> None:
    if args.writer == "drive-api" and args.drive_index and getattr(writer, "index", None) is not None:
        writer.index.save(args.drive_index)


def _run_main(args: argparse.Namespace, site_keys: list[str], job_name: str, heartbeat_path: Path) -> int:
    _LAST_RUN_STATE.clear()
    try:
        lock_path = args.lock_path or (args.db.parent / f"{args.db.name}.lock")
        lock = ProcessLock(lock_path, timeout=args.lock_timeout)
        ledger = RebuildLedger(args.ledger_path or default_ledger_path())
        with lock:
            paths_module = build_writer(args)
            output_root = paths_module.output_root()

            report_dir = (args.report_dir or (args.db.parent / "reports")).expanduser()
            overall_failed = False
            all_reports: list[dict[str, Any]] = []

            if args.refresh_docx:
                refresh_store = ArchiveStore(args.db, output_root=output_root)
                try:
                    for key in site_keys:
                        materialize = getattr(paths_module, "materialize_site", None)
                        if callable(materialize):
                            materialize(SITE_CONFIGS[key].slug)
                        report = refresh_site_docx(
                            key,
                            paths_module=paths_module,
                            store=refresh_store,
                            ledger=ledger,
                            deep_verify=args.deep_verify,
                        )
                        all_reports.append(report)
                        if report["failed"]:
                            overall_failed = True
                        try:
                            report_path = write_report_file(report_dir, key, report)
                        except OSError as exc:
                            overall_failed = True
                            LOGGER.error("could not write offline report for %s: %s", key, exc)
                            report_path = None
                        print(json.dumps({**report, "report_path": str(report_path) if report_path else None}, ensure_ascii=False), flush=True)
                finally:
                    refresh_store.close()
                    _save_drive_index(args, paths_module)

                detail_items = []
                if ledger.had_corrupt_read:
                    detail_items.append("rebuild ledger unparseable; treated as empty")
                tot_refreshed = sum(r.get("refreshed", 0) for r in all_reports)
                tot_current = sum(r.get("current", 0) for r in all_reports)
                tot_renamed = sum(r.get("renamed", 0) for r in all_reports)
                tot_evicted = sum(r.get("evicted", 0) for r in all_reports)
                tot_failed = sum(r.get("failed", 0) for r in all_reports)
                detail_items.append(
                    f"refreshed: {tot_refreshed}, current: {tot_current}, renamed: {tot_renamed}, evicted_dataless: {tot_evicted}, failed: {tot_failed}"
                )
                _LAST_RUN_STATE["detail"] = "; ".join(detail_items)
                write_heartbeat(
                    job_name,
                    ok=not overall_failed,
                    detail="; ".join(detail_items),
                    heartbeat_path=heartbeat_path,
                )
                return 1 if overall_failed else 0

            limiter = HostRateLimiter(args.min_host_delay, args.jitter)
            client = HttpClient(limiter=limiter, retries=max(0, args.max_attempts - 1))
            robots = RobotsChecker(client)
            store = ArchiveStore(args.db, output_root=output_root)
            report_dir.mkdir(parents=True, exist_ok=True)
            try:
                runner = ArchiveRunner(
                    store,
                    client=client,
                    robots=robots,
                    paths_module=paths_module,
                    max_attempts=args.max_attempts,
                    ledger=ledger,
                )
                site_failures: list[str] = []
                for key in site_keys:
                    try:
                        report = runner.run_site(key, limit=args.limit, discover_only=args.discover)
                    except Exception as exc:
                        overall_failed = True
                        LOGGER.error("%s archive run failed: %s", key, exc)
                        site_failures.append(f"{key}: {type(exc).__name__}")
                        report = getattr(runner, "last_report", None) or {
                            "site": key,
                            "slug": SITE_CONFIGS[key].slug,
                            "status": "failed",
                            "started_at": utc_now(),
                            "ended_at": utc_now(),
                            "discovered": 0,
                            "queued_new": 0,
                            "processed_this_run": 0,
                            "archived": 0,
                            "skipped": 0,
                            "failed": 1,
                            "pending": 0,
                            "deferred": 0,
                            "entry_points_attempted": 0,
                            "entry_points_succeeded": 0,
                            "entry_points_failed": 0,
                            "notes": [],
                            "errors": [str(exc)],
                            "outputs_count": 0,
                            "database": str(store.path),
                            "discover_only": args.discover,
                        }
                    all_reports.append(report)
                    if report.get("status") == "failed":
                        overall_failed = True
                    try:
                        report_path = write_report_file(report_dir, key, report)
                    except OSError as exc:
                        LOGGER.error("could not write report for %s: %s", key, exc)
                        report_path = None
                    output_report = {**report, "report_path": str(report_path) if report_path else None}
                    print(json.dumps(output_report, ensure_ascii=False), flush=True)
            finally:
                store.close()
                _save_drive_index(args, paths_module)

            tot_discovered = sum(r.get("discovered", 0) for r in all_reports)
            tot_archived = sum(r.get("archived", 0) for r in all_reports)
            tot_failed = sum(r.get("failed", 0) for r in all_reports)
            tot_pending = sum(r.get("pending", 0) for r in all_reports)
            detail = f"discovered: {tot_discovered}, archived: {tot_archived}, failed: {tot_failed}, pending: {tot_pending}"
            if site_failures:
                detail = f"{detail}; site failures: {', '.join(site_failures)}"
            stats = getattr(paths_module, "stats", None)
            if callable(stats):
                drive = stats()
                detail = f"{detail}; drive uploads: {drive['drive_uploads']}, updates: {drive['drive_updates']}"
            _LAST_RUN_STATE["detail"] = detail
            write_heartbeat(
                job_name,
                ok=not overall_failed,
                detail=detail,
                heartbeat_path=heartbeat_path,
            )
            return 1 if overall_failed else 0

    except LockTimeoutError as exc:
        print("skipped: another archive run in progress", flush=True)
        _LAST_RUN_STATE.update(skipped=True, detail="skipped: another archive run in progress")
        write_heartbeat(
            job_name,
            ok=False,
            detail="skipped: another archive run in progress",
            heartbeat_path=heartbeat_path,
        )
        return 0
    except Exception as exc:
        LOGGER.error("Unhandled fatal exception in %s: %s", job_name, exc, exc_info=True)
        crash_detail = f"crash: {type(exc).__name__}"
        _LAST_RUN_STATE["detail"] = crash_detail
        write_heartbeat(
            job_name,
            ok=False,
            detail=crash_detail,
            heartbeat_path=heartbeat_path,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
