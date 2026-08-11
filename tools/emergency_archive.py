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
Drive folder.  A manifest row is committed only after both files have been
written and verified.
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

import requests


LOGGER = logging.getLogger("browser_shield.emergency_archive")
USER_AGENT = "BrowserShieldEmergencyArchive/1.0 (+local archive)"
DEFAULT_TIMEOUT = (10.0, 45.0)
DEFAULT_RETRIES = 3
DEFAULT_MIN_HOST_DELAY = 2.0
DEFAULT_JITTER = 0.35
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

    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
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

    def close(self) -> None:
        self.conn.close()

    def start_run(self, site: str) -> str:
        run_id = f"{site.replace('/', '-')}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{os.getpid()}"
        self.conn.execute("INSERT INTO runs(run_id,site,started_at,status) VALUES(?,?,?,?)", (run_id, site, utc_now(), "running"))
        self.conn.commit()
        return run_id

    def finish_run(self, run_id: str, report: Mapping[str, Any], status: str = "complete") -> None:
        self.conn.execute("UPDATE runs SET ended_at=?, status=?, report_json=? WHERE run_id=?", (utc_now(), status, json.dumps(report, sort_keys=True), run_id))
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
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO manifest(site,url,title,captured_at,md_path,docx_path) VALUES(?,?,?,?,?,?)",
                (site, url, title, captured_at, str(md_path), str(docx_path)),
            )
            self.conn.execute(
                "UPDATE items SET status='done', title=?, md_path=?, docx_path=?, error=NULL, updated_at=? WHERE site=? AND url=?",
                (title, str(md_path), str(docx_path), now, site, url),
            )

    def record_failure(self, site: str, url: str, error: str, *, terminal: bool) -> None:
        status = "failed" if terminal else "pending"
        self.conn.execute("UPDATE items SET status=?, error=?, updated_at=? WHERE site=? AND url=?", (status, error[:2000], utc_now(), site, url))
        self.conn.commit()

    def record_skipped(self, site: str, url: str, reason: str) -> None:
        self.conn.execute("UPDATE items SET status='skipped', error=?, updated_at=? WHERE site=? AND url=?", (reason[:2000], utc_now(), site, url))
        self.conn.commit()

    def reset_missing_done(self, site: str) -> int:
        rows = list(self.conn.execute("SELECT site,url,md_path,docx_path FROM items WHERE site=? AND status='done'", (site,)))
        reset = 0
        for row in rows:
            if not row[2] or not row[3] or not Path(row[2]).is_file() or not Path(row[3]).is_file():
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
    title = page.title_hint.strip()
    content_html = ""
    content_text = ""
    try:
        import trafilatura

        metadata = trafilatura.extract_metadata(html_text)
        if not title and metadata is not None:
            title = str(getattr(metadata, "title", "") or "").strip()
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
        title = title or fallback_title
        content_html = content_html or fallback_html
        content_text = content_text or fallback_text
    if not title:
        fallback_title, _, _ = _fallback_content(html_text)
        title = fallback_title
    parsed = urllib.parse.urlsplit(page.url)
    if not title:
        title = parsed.path.rstrip("/").rsplit("/", 1)[-1] or parsed.netloc
    title = re.sub(r"\s+", " ", html.unescape(title)).strip() or parsed.netloc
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
    cleaned = re.sub(r"[\\/*?:\"<>|]", "", title)
    cleaned = re.sub(r"\s+", "_", cleaned).strip(". _") or "article"
    cleaned = cleaned[:120]
    return f"{cleaned}-{hashlib.sha1(url.encode('utf-8')).hexdigest()[:10]}"


def _write_docx(article: Article, temporary: Path) -> None:
    scripts_dir = Path(__file__).resolve().parents[1] / "apps" / "macos-container" / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    try:
        import build_master_volume

        build_master_volume.compile_articles(
            [
                {
                    "title": article.title,
                    "url": article.url,
                    "domain": article.domain,
                    "capturedAt": article.captured_at,
                    "content_html": article.content_html,
                }
            ],
            str(temporary),
            title=article.title,
        )
        return
    except ImportError:
        from docx import Document

        document = Document()
        document.add_heading(article.title, level=1)
        document.add_paragraph(article.url)
        for paragraph in article.content_text.split("\n"):
            if paragraph.strip():
                document.add_paragraph(paragraph.strip())
        document.save(temporary)


def write_article_outputs(article: Article, site_slug: str, *, paths_module: Any) -> tuple[Path, Path]:
    """Write both artifacts via paths.py; verify before returning."""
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
    md_path = paths_module.write_text(site_slug, f"{stem}.md", markdown)
    try:
        docx_path = paths_module.write_via_temp(site_slug, f"{stem}.docx", lambda temp: _write_docx(article, temp))
    except Exception:
        # A pair is the unit of capture.  Do not leave a Markdown-only
        # artifact when DOCX generation or its trusted move fails.
        try:
            Path(md_path).unlink(missing_ok=True)
        except OSError as cleanup_error:
            LOGGER.warning("could not roll back Markdown output %s: %s", md_path, cleanup_error)
        raise
    if not Path(md_path).is_file() or Path(md_path).stat().st_size <= 0 or not Path(docx_path).is_file() or Path(docx_path).stat().st_size <= 0:
        raise RuntimeError("output writer returned a missing or empty artifact")
    return Path(md_path), Path(docx_path)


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
    ):
        self.store = store
        self.client = client or HttpClient(retries=max(0, max_attempts - 1))
        self.robots = robots or RobotsChecker(self.client)
        self.paths_module = paths_module
        self.max_attempts = max(1, int(max_attempts))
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
            self.store.reset_missing_done(key)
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
            output_rows = [
                {"url": row["url"], "md_path": row["md_path"], "docx_path": row["docx_path"]}
                for row in self.store.manifest_for_site(key)
            ]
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
                "outputs": output_rows,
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
                "outputs": [
                    {"url": row["url"], "md_path": row["md_path"], "docx_path": row["docx_path"]}
                    for row in self.store.manifest_for_site(key)
                ],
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
    parser.add_argument("--db", type=Path, default=default_database_path(), help="SQLite checkpoint path")
    parser.add_argument("--limit", type=int, default=None, help="Process at most this many pending pages per site; repeat with the same DB to resume")
    parser.add_argument("--max-attempts", type=int, default=DEFAULT_RETRIES + 1, help="Attempts per page including the first request")
    parser.add_argument("--min-host-delay", type=float, default=DEFAULT_MIN_HOST_DELAY, help="Minimum seconds between request starts per host")
    parser.add_argument("--jitter", type=float, default=DEFAULT_JITTER, help="Additional random host delay in seconds")
    parser.add_argument("--report-dir", type=Path, default=None, help="Directory for JSON per-site reports")
    parser.add_argument("--verbose", action="store_true", help="Enable request-level logging")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.discover and args.archive:
        parser.error("choose at most one of --discover or --archive")
    if args.all == bool(args.sites):
        parser.error("choose exactly one of --all or one or more --site values")
    try:
        site_keys = list(SITE_CONFIGS) if args.all else [resolve_site_key(value) for value in args.sites]
    except ValueError as exc:
        parser.error(str(exc))
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # Import the trusted writer only after argument validation.  This keeps
    # ``--help`` and deterministic tests independent of daemon startup.
    daemon_dir = Path(__file__).resolve().parents[1] / "apps" / "helper-daemon"
    sys.path.insert(0, str(daemon_dir))
    import paths as paths_module

    limiter = HostRateLimiter(args.min_host_delay, args.jitter)
    client = HttpClient(limiter=limiter, retries=max(0, args.max_attempts - 1))
    robots = RobotsChecker(client)
    store = ArchiveStore(args.db)
    report_dir = (args.report_dir or (args.db.parent / "reports")).expanduser()
    report_dir.mkdir(parents=True, exist_ok=True)

    def write_report(site_key: str, report: Mapping[str, Any]) -> Path:
        """Atomically replace the per-site report and return its path."""
        destination = report_dir / f"{SITE_CONFIGS[site_key].slug}.json"
        temporary = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
        temporary.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temporary, destination)
        return destination

    overall_failed = False
    try:
        runner = ArchiveRunner(store, client=client, robots=robots, paths_module=paths_module, max_attempts=args.max_attempts)
        for key in site_keys:
            try:
                report = runner.run_site(key, limit=args.limit, discover_only=args.discover)
            except Exception as exc:
                overall_failed = True
                LOGGER.error("%s archive run failed: %s", key, exc)
                report = runner.last_report or {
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
                    "outputs": [],
                    "database": str(store.path),
                    "discover_only": args.discover,
                }
            if report.get("status") == "failed":
                overall_failed = True
            try:
                report_path = write_report(key, report)
            except OSError as exc:
                # The SQLite run row remains the durable report if a mounted
                # report directory disappears while a long job is running.
                LOGGER.error("could not write report for %s: %s", key, exc)
                report_path = None
            output_report = {**report, "report_path": str(report_path) if report_path else None}
            print(json.dumps(output_report, ensure_ascii=False), flush=True)
    finally:
        store.close()
    return 1 if overall_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
