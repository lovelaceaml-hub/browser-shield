#!/usr/bin/env python3
"""Capture public YouTube captions for WATV Media sermon pages.

WATV Media embeds a YouTube video on each sermon page.  This tool keeps the
caption-first path deliberately separate from the audio/Whisper path:

1. discover sermon pages from the public Sermon listing;
2. extract the page's YouTube video URL;
3. request the public YouTube caption track (manual English first, then
   auto-generated English); and
4. write timestamped and clean-reading Markdown + Word files to the trusted
   Browser Shield Drive folder.

No video or audio is downloaded when captions are available.  The optional
yt-dlp fallback only downloads the caption file, never the media stream.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import tempfile
import time
import urllib.parse
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterable, Sequence

import requests


PROJECT_ROOT = Path(__file__).resolve().parents[1]
HELPER_DAEMON = PROJECT_ROOT / "apps" / "helper-daemon"
if str(HELPER_DAEMON) not in sys.path:
    sys.path.insert(0, str(HELPER_DAEMON))

import paths  # noqa: E402  (trusted Drive writer)


LIST_URL = "https://watvmedia.org/en/media/list?WATV_MEDIA_GB=1"
LIST_POST_PATH = "/en/media/list"
WATV_HOST = "watvmedia.org"
USER_AGENT = "BrowserShieldWATVTranscript/1.0 (+local archive)"
DEFAULT_TIMEOUT = (10.0, 45.0)
DEFAULT_DETAIL_DELAY = 1.2
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,}$")


class _TimeoutSession(requests.Session):
    """Requests session that prevents a YouTube caption probe hanging forever."""

    def request(self, *args: Any, **kwargs: Any) -> requests.Response:
        kwargs.setdefault("timeout", DEFAULT_TIMEOUT[1])
        return super().request(*args, **kwargs)


@dataclass(frozen=True)
class SermonPage:
    """A WATV Media sermon page and its embedded YouTube video."""

    page_url: str
    title: str
    youtube_url: str
    video_id: str


@dataclass(frozen=True)
class CaptionResult:
    """Caption text and provenance for one YouTube video."""

    segments: list[dict[str, Any]]
    language: str
    source: str
    generated: bool | None


class CaptionProbeBlocked(RuntimeError):
    """YouTube refused the caption probe, so availability is unverified."""


class _PageParser(HTMLParser):
    """Collect titles, links, and useful meta values without a DOM package."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.links: list[tuple[str, str]] = []
        self._h1: list[str] = []
        self._in_h1 = False
        self._link_href: str | None = None
        self._link_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.lower(): value or "" for key, value in attrs}
        tag = tag.lower()
        if tag == "meta":
            key = (values.get("property") or values.get("name") or "").lower()
            content = values.get("content", "").strip()
            if key and content:
                self.meta[key] = content
        elif tag == "h1":
            self._in_h1 = True
            self._h1 = []
        elif tag == "a" and self._link_href is None:
            self._link_href = values.get("href", "")
            self._link_text = []

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "h1" and self._in_h1:
            self._in_h1 = False
        elif tag == "a" and self._link_href is not None:
            self.links.append((self._link_href, " ".join(self._link_text)))
            self._link_href = None
            self._link_text = []

    def handle_data(self, data: str) -> None:
        if self._in_h1:
            self._h1.append(data)
        if self._link_href is not None:
            self._link_text.append(data)

    @property
    def h1(self) -> str:
        return clean_text(" ".join(self._h1))


def clean_text(value: object) -> str:
    """Collapse markup/whitespace while retaining meaningful Unicode."""

    text = html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_page_html(page_html: str) -> _PageParser:
    parser = _PageParser()
    parser.feed(page_html)
    parser.close()
    return parser


def extract_title(page_html: str, fallback: str = "Untitled Sermon") -> str:
    parser = parse_page_html(page_html)
    return clean_text(parser.meta.get("og:title") or parser.h1 or fallback) or fallback


def _youtube_id(value: str) -> str | None:
    """Return the video ID from a YouTube URL or an ID-like value."""

    value = html.unescape(value).replace("\\/", "/").strip()
    parsed = urllib.parse.urlsplit(value)
    host = (parsed.hostname or "").lower()
    if host in {"youtu.be", "www.youtu.be"}:
        candidate = parsed.path.strip("/").split("/", 1)[0]
    elif host.endswith("youtube.com") or host.endswith("youtube-nocookie.com"):
        if parsed.path in {"/watch", "/watch/"}:
            candidate = urllib.parse.parse_qs(parsed.query).get("v", [""])[0]
        else:
            candidate = parsed.path.strip("/").split("/", 1)[-1]
    else:
        candidate = value
    candidate = candidate.split("?", 1)[0].split("&", 1)[0].strip()
    return candidate if VIDEO_ID_RE.fullmatch(candidate) else None


def normalize_youtube_url(value: str) -> str | None:
    video_id = _youtube_id(value)
    return f"https://www.youtube.com/watch?v={video_id}" if video_id else None


def extract_youtube_url(page_html: str) -> str | None:
    """Find the current page's YouTube URL, not a related-video link."""

    candidates: list[str] = []
    # This is the WATV player call for the current page and is the strongest
    # signal.  The page's "Subscribe and Like" link is the next-best signal.
    candidates.extend(
        re.findall(
            r"videoPlayer\.load\(\s*[\"']([^\"']+)[\"']",
            page_html,
            flags=re.IGNORECASE,
        )
    )
    candidates.extend(
        re.findall(
            r"<a\b[^>]*class=[\"'][^\"']*btn-youtube[^\"']*[\"'][^>]*href=[\"']([^\"']+)",
            page_html,
            flags=re.IGNORECASE,
        )
    )
    candidates.extend(
        re.findall(
            r"https?://(?:www\.)?(?:youtube\.com|youtube-nocookie\.com|youtu\.be)[^\"'<>\s\\]*",
            page_html,
            flags=re.IGNORECASE,
        )
    )
    seen: set[str] = set()
    for candidate in candidates:
        normalized = normalize_youtube_url(candidate)
        if normalized and normalized not in seen:
            return normalized
        if normalized:
            seen.add(normalized)
    return None


def _absolute_url(href: str, base_url: str) -> str | None:
    href = html.unescape(href).strip()
    if not href or href.startswith(("#", "javascript:", "mailto:")):
        return None
    absolute = urllib.parse.urljoin(base_url, href)
    parsed = urllib.parse.urlsplit(absolute)
    if parsed.scheme not in {"http", "https"} or parsed.hostname != WATV_HOST:
        return None
    path = parsed.path.rstrip("/")
    if not path.startswith("/en/media/") or path == "/en/media":
        return None
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, ""))


def discover_sermon_pages(
    listing_html: str,
    *,
    listing_url: str = LIST_URL,
    limit: int | None = None,
) -> list[SermonPage]:
    """Extract sermon item URLs from one public listing page in page order."""

    parser = parse_page_html(listing_html)
    pages: list[SermonPage] = []
    seen: set[str] = set()
    for href, link_text in parser.links:
        page_url = _absolute_url(href, listing_url)
        if not page_url or page_url in seen:
            continue
        # Listing cards have a real title; ignore navigation/search links.
        title = clean_text(link_text)
        if not title or title.lower().startswith("재생시간"):
            continue
        seen.add(page_url)
        pages.append(SermonPage(page_url, title, "", ""))
        if limit is not None and len(pages) >= limit:
            break
    return pages


def _listing_page_response(
    session: requests.Session,
    *,
    listing_url: str,
    page_number: int,
) -> requests.Response:
    """Fetch one listing page using WATV's GET + form-POST pagination flow."""

    if page_number == 1:
        response = session.get(listing_url, timeout=DEFAULT_TIMEOUT)
    else:
        parsed = urllib.parse.urlsplit(listing_url)
        query = urllib.parse.parse_qs(parsed.query)
        post_url = urllib.parse.urlunsplit(
            (parsed.scheme or "https", parsed.netloc or WATV_HOST, LIST_POST_PATH, "", "")
        )
        response = session.post(
            post_url,
            data={
                "WATV_MEDIA_GB": query.get("WATV_MEDIA_GB", ["1"])[0],
                "CATEGORY1_CD": "",
                "CATEGORY_CD": "",
                "SEARCH_TERM": "",
                "PAGE": str(page_number),
                "AUDIO_YN": "",
            },
            timeout=DEFAULT_TIMEOUT,
        )
    response.raise_for_status()
    return response


def discover_all_sermon_pages(
    session: requests.Session,
    *,
    listing_url: str = LIST_URL,
    max_pages: int | None = None,
    page_delay: float = 0.5,
) -> list[SermonPage]:
    """Walk every public WATV Sermon listing page and deduplicate item URLs.

    The site renders page 1 with GET, then submits pages 2+ as a form POST from
    its JavaScript ``paging()`` helper.  Stop only after a page is empty or adds
    no new sermon URLs, so the final short page is retained and an unexpected
    pagination change cannot loop forever.
    """

    pages: list[SermonPage] = []
    seen: set[str] = set()
    page_number = 1
    while True:
        response = _listing_page_response(
            session,
            listing_url=listing_url,
            page_number=page_number,
        )
        current = discover_sermon_pages(response.text, listing_url=listing_url)
        new_pages = [page for page in current if page.page_url not in seen]
        if not new_pages:
            break
        pages.extend(new_pages)
        seen.update(page.page_url for page in new_pages)
        if max_pages is not None and page_number >= max_pages:
            break
        page_number += 1
        if page_delay > 0:
            time.sleep(page_delay)
    return pages


def resolve_sermon_page(
    page: SermonPage,
    page_html: str,
) -> SermonPage:
    title = extract_title(page_html, page.title)
    youtube_url = extract_youtube_url(page_html) or ""
    video_id = _youtube_id(youtube_url) or ""
    return SermonPage(page.page_url, title, youtube_url, video_id)


def _segment_value(segment: object, key: str, default: object = "") -> object:
    if isinstance(segment, dict):
        return segment.get(key, default)
    return getattr(segment, key, default)


def normalize_segments(raw_segments: Iterable[object]) -> list[dict[str, Any]]:
    """Normalize API/VTT rows and remove only exact rolling duplicates."""

    result: list[dict[str, Any]] = []
    for raw in raw_segments:
        text = clean_text(_segment_value(raw, "text", ""))
        if not text:
            continue
        start = float(_segment_value(raw, "start", 0.0) or 0.0)
        duration = float(_segment_value(raw, "duration", 0.0) or 0.0)
        end_value = _segment_value(raw, "end", None)
        end = float(end_value) if end_value not in (None, "") else start + duration
        # Auto-generated YouTube captions sometimes repeat the same rolling
        # phrase at the next cue boundary.  Keep the first occurrence even
        # when the cue starts several seconds later.
        if result and result[-1]["text"] == text:
            continue
        result.append({"start": max(0.0, start), "end": max(start, end), "text": text})
    return result


def _vtt_time(value: str) -> float:
    value = value.strip().replace(",", ".")
    parts = value.split(":")
    try:
        if len(parts) == 3:
            hours, minutes, seconds = parts
            return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
        if len(parts) == 2:
            minutes, seconds = parts
            return int(minutes) * 60 + float(seconds)
    except ValueError:
        return 0.0
    return 0.0


def parse_vtt_text(vtt_text: str) -> list[dict[str, Any]]:
    """Parse YouTube WebVTT into the same segment shape as the API."""

    rows: list[dict[str, Any]] = []
    start: float | None = None
    end = 0.0
    text_lines: list[str] = []

    def flush() -> None:
        nonlocal start, end, text_lines
        if start is not None and text_lines:
            text = clean_text(" ".join(text_lines))
            text = re.sub(r"<[^>]+>", "", text)
            if text:
                rows.append({"start": start, "end": end, "text": text})
        start = None
        end = 0.0
        text_lines = []

    for raw in vtt_text.splitlines():
        line = raw.strip()
        if "-->" in line:
            flush()
            left, right = line.split("-->", 1)
            start = _vtt_time(left.split()[0])
            end = _vtt_time(right.strip().split()[0])
        elif not line:
            flush()
        elif start is not None and not line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")):
            text_lines.append(line)
    flush()
    return normalize_segments(rows)


def _caption_priority(track: object, preferred: Sequence[str] = ("en", "ko")) -> tuple[int, int, str]:
    code = str(getattr(track, "language_code", "") or "").lower()
    base = code.split("-", 1)[0]
    try:
        language_rank = next(
            index for index, language in enumerate(preferred) if base == language.lower()
        )
    except StopIteration:
        language_rank = len(preferred) + 1
    generated_rank = 1 if bool(getattr(track, "is_generated", False)) else 0
    return language_rank, generated_rank, code


def fetch_youtube_captions(
    video_id: str,
    *,
    languages: Sequence[str] = ("en", "ko"),
    allow_ytdlp_fallback: bool = False,
) -> CaptionResult:
    """Fetch a public caption track, preferring manual English."""

    if not VIDEO_ID_RE.fullmatch(video_id):
        raise ValueError(f"Invalid YouTube video ID: {video_id!r}")

    try:
        from youtube_transcript_api import YouTubeTranscriptApi

        caption_http = _TimeoutSession()
        caption_http.headers.update({"Connection": "close"})
        api = YouTubeTranscriptApi(http_client=caption_http)
        tracks = list(api.list(video_id))
        allowed = {language.lower() for language in languages}
        candidates = [
            track
            for track in tracks
            if str(getattr(track, "language_code", "")).lower().split("-", 1)[0] in allowed
        ]
        for track in sorted(candidates, key=lambda item: _caption_priority(item, languages)):
            try:
                fetched = track.fetch()
                segments = normalize_segments(fetched)
                if segments:
                    return CaptionResult(
                        segments=segments,
                        language=str(getattr(track, "language_code", "en")),
                        source="YouTube captions",
                        generated=bool(getattr(track, "is_generated", False)),
                    )
            except Exception:
                continue
    except Exception as api_error:
        api_error_text = str(api_error)
    else:
        api_error_text = "No usable YouTube caption track"

    # Compatibility with older youtube-transcript-api releases.  This is
    # deliberately after the current API so manual-track ordering stays clear.
    try:
        from youtube_transcript_api import YouTubeTranscriptApi

        legacy = YouTubeTranscriptApi.get_transcript(video_id, languages=list(languages))
        segments = normalize_segments(legacy)
        if segments:
            return CaptionResult(
                segments,
                "unknown",
                "YouTube captions (legacy API; track type unknown)",
                None,
            )
    except Exception:
        pass

    # Optional caption-only fallback: yt-dlp asks YouTube for the VTT track and
    # skips the media download entirely.  It is opt-in because a video with no
    # public captions can make yt-dlp spend several minutes retrying a 429.
    blocked_markers = (
        "youtube is blocking requests",
        "http error 429",
        "too many requests",
        "requestblocked",
        "ipblocked",
    )
    # A network failure is not evidence that captions are missing either.
    network_markers = (
        "connectionerror",
        "connection aborted",
        "connection reset",
        "max retries exceeded",
        "timed out",
        "read timeout",
        "temporary failure in name resolution",
        "name or service not known",
    )
    if not allow_ytdlp_fallback:
        lowered = api_error_text.lower()
        if any(marker in lowered for marker in blocked_markers + network_markers):
            raise CaptionProbeBlocked(
                f"YouTube caption probe blocked for {video_id} ({api_error_text})"
            )
        raise RuntimeError(f"No public captions for {video_id} ({api_error_text})")

    try:
        import yt_dlp

        video_url = f"https://www.youtube.com/watch?v={video_id}"
        with tempfile.TemporaryDirectory(prefix="watv-captions-") as temp_dir:
            opts = {
                "skip_download": True,
                "writesubtitles": True,
                "writeautomaticsub": True,
                "subtitleslangs": ["en", "en.*", "ko", "ko.*"],
                "subtitlesformat": "vtt",
                "outtmpl": str(Path(temp_dir) / "video.%(ext)s"),
                "quiet": True,
                "no_warnings": True,
                "noplaylist": True,
                "socket_timeout": 30,
            }
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.extract_info(video_url, download=True)
            vtt_files = sorted(Path(temp_dir).glob("*.vtt"))
            for vtt_file in vtt_files:
                code = vtt_file.stem.rsplit(".", 1)[-1]
                if code.split("-", 1)[0].lower() not in {lang.lower() for lang in languages}:
                    continue
                segments = parse_vtt_text(vtt_file.read_text(encoding="utf-8", errors="replace"))
                if segments:
                    return CaptionResult(
                        segments,
                        code,
                        "YouTube captions via yt-dlp (track type unknown)",
                        None,
                    )
    except Exception as ytdlp_error:
        raise RuntimeError(
            f"No public captions for {video_id} ({api_error_text}; {ytdlp_error})"
        ) from ytdlp_error
    raise RuntimeError(f"No public captions for {video_id} ({api_error_text})")


def format_timestamp(seconds: float) -> str:
    total = max(0, int(seconds))
    return f"{total // 3600:02d}:{(total % 3600) // 60:02d}:{total % 60:02d}"


def clean_reading_paragraphs(
    segments: Sequence[dict[str, Any]],
    *,
    block_seconds: int = 90,
) -> list[str]:
    """Join caption snippets into readable paragraphs without rewriting them."""

    paragraphs: list[str] = []
    current: list[str] = []
    block_start: float | None = None
    block_end = 0.0
    for segment in segments:
        text = clean_text(segment.get("text", ""))
        if not text or re.fullmatch(r"\[(?:music|applause|laughter)\]", text, re.IGNORECASE):
            continue
        if block_start is None:
            block_start = float(segment.get("start", 0.0))
        block_end = float(segment.get("end", block_start))
        current.append(text)
        if block_end - block_start >= block_seconds:
            paragraphs.append(" ".join(current).strip())
            current = []
            block_start = None
    if current:
        paragraphs.append(" ".join(current).strip())
    return paragraphs


def _metadata_lines(page: SermonPage, result: CaptionResult, saved_at: str) -> list[str]:
    if result.generated is True:
        generated_label = "auto-generated"
    elif result.generated is False:
        generated_label = "manually created"
    else:
        generated_label = "track type unknown"
    return [
        f"- **WATV Media page:** {page.page_url}",
        f"- **YouTube video:** {page.youtube_url}",
        f"- **Saved:** {saved_at}",
        f"- **Language:** {result.language}",
        f"- **Caption track:** {generated_label} ({result.source})",
        f"- **Segments:** {len(result.segments)}",
    ]


def render_timestamped_markdown(page: SermonPage, result: CaptionResult, saved_at: str) -> str:
    lines = [f"# {page.title}", "", "## YouTube Caption Transcript", ""]
    lines.extend(_metadata_lines(page, result, saved_at))
    lines.extend(["", "---", ""])
    for segment in result.segments:
        lines.append(f"**[{format_timestamp(float(segment['start']))}]** {segment['text']}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_clean_markdown(page: SermonPage, result: CaptionResult, saved_at: str) -> str:
    lines = [f"# {page.title}", "", "## YouTube Caption Transcript — Clean Reading", ""]
    lines.extend(_metadata_lines(page, result, saved_at))
    lines.extend(["", "---", ""])
    lines.extend(paragraph for paragraph in clean_reading_paragraphs(result.segments))
    lines.append("")
    return "\n\n".join(lines).rstrip() + "\n"


def _set_run_font(run: Any, *, size: int, bold: bool = False, italic: bool = False) -> None:
    from docx.shared import Pt

    run.font.name = "Calibri"
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic


def render_timestamped_docx(page: SermonPage, result: CaptionResult, saved_at: str, output: Path) -> None:
    from docx import Document
    from docx.shared import Pt, RGBColor

    document = Document()
    title = document.add_paragraph()
    run = title.add_run(page.title)
    _set_run_font(run, size=22, bold=True)
    subtitle = document.add_paragraph()
    run = subtitle.add_run("YouTube Caption Transcript — Timestamped")
    _set_run_font(run, size=12, italic=True)
    run.font.color.rgb = RGBColor(0x1E, 0x40, 0xAF)
    for line in _metadata_lines(page, result, saved_at):
        paragraph = document.add_paragraph(style="List Bullet")
        run = paragraph.add_run(re.sub(r"^[- ]+", "", line).replace("**", ""))
        _set_run_font(run, size=9)
    document.add_heading("Transcript Timeline", level=2)
    for segment in result.segments:
        paragraph = document.add_paragraph()
        stamp = paragraph.add_run(f"[{format_timestamp(float(segment['start']))}]  ")
        _set_run_font(stamp, size=10, bold=True)
        stamp.font.color.rgb = RGBColor(0x1E, 0x40, 0xAF)
        text = paragraph.add_run(str(segment["text"]))
        _set_run_font(text, size=11)
    document.save(output)


def render_clean_docx(page: SermonPage, result: CaptionResult, saved_at: str, output: Path) -> None:
    from docx import Document
    from docx.shared import RGBColor

    document = Document()
    title = document.add_paragraph()
    run = title.add_run(page.title)
    _set_run_font(run, size=22, bold=True)
    subtitle = document.add_paragraph()
    run = subtitle.add_run("YouTube Caption Transcript — Clean Reading")
    _set_run_font(run, size=12, italic=True)
    run.font.color.rgb = RGBColor(0x05, 0x96, 0x69)
    source = document.add_paragraph()
    run = source.add_run(f"Source: {page.youtube_url} • Saved: {saved_at}")
    _set_run_font(run, size=9)
    page_source = document.add_paragraph()
    run = page_source.add_run(f"WATV Media page: {page.page_url}")
    _set_run_font(run, size=9)
    for paragraph_text in clean_reading_paragraphs(result.segments):
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.space_after = 8
        run = paragraph.add_run(paragraph_text)
        _set_run_font(run, size=11)
    document.save(output)


def _transcript_filenames(page: SermonPage, stem_suffix: str = "") -> dict[str, str]:
    """Return the four clean filenames for one page/video identity."""

    stem = f"{page.title} - YouTube Captions{stem_suffix}"
    return {
        "timestamped_markdown": f"{stem} - Timestamped.md",
        "clean_markdown": f"{stem} - Clean Reading.md",
        "timestamped_docx": f"{stem} - Timestamped.docx",
        "clean_docx": f"{stem} - Clean Reading.docx",
    }


def _transcript_paths(page: SermonPage, stem_suffix: str = "") -> dict[str, Path]:
    names = _transcript_filenames(page, stem_suffix)
    directory = paths.site_directory("watvmedia.org")
    return {key: directory / paths.sanitize_filename(name) for key, name in names.items()}


def _docx_text(path: Path) -> str:
    try:
        from docx import Document

        return "\n".join(paragraph.text for paragraph in Document(path).paragraphs)
    except Exception:
        return ""


def existing_transcript_set_matches(page: SermonPage, stem_suffix: str = "") -> bool:
    """Verify all four outputs belong to this exact page and YouTube video."""

    files = _transcript_paths(page, stem_suffix)
    if not all(path.is_file() and path.stat().st_size > 0 for path in files.values()):
        return False
    identity = (page.page_url, page.youtube_url)
    for key in ("timestamped_markdown", "clean_markdown"):
        markdown_text = files[key].read_text(encoding="utf-8", errors="replace")
        if not all(value in markdown_text for value in identity):
            return False
    timestamped_docx = _docx_text(files["timestamped_docx"])
    clean_docx = _docx_text(files["clean_docx"])
    return (
        page.page_url in timestamped_docx
        and page.youtube_url in timestamped_docx
        and page.youtube_url in clean_docx
    )


def existing_whisper_set_matches(page: SermonPage) -> bool:
    """Return whether the local-Whisper quartet already covers this video."""

    directory = paths.site_directory("watvmedia.org")
    for suffix in ("", f" - {page.video_id}"):
        stem = f"{page.title}{suffix} - Whisper Local"
        names = (
            f"{stem} - Timestamped.md",
            f"{stem} - Clean Reading.md",
            f"{stem} - Timestamped.docx",
            f"{stem} - Clean Reading.docx",
        )
        files = [directory / paths.sanitize_filename(name) for name in names]
        if not all(path.is_file() and path.stat().st_size > 0 for path in files):
            continue
        timestamped = files[0].read_text(encoding="utf-8", errors="replace")
        clean = files[1].read_text(encoding="utf-8", errors="replace")
        if page.page_url in timestamped and page.youtube_url in timestamped and page.youtube_url in clean:
            return True
    return False


def find_existing_transcript_suffix(page: SermonPage) -> str | None:
    """Return the matching base or duplicate-title suffix, if archived."""

    suffixes = [""]
    if page.video_id:
        suffixes.append(f" - {page.video_id}")
    return next(
        (suffix for suffix in suffixes if existing_transcript_set_matches(page, suffix)),
        None,
    )


def _output_stem_suffix(page: SermonPage) -> str:
    """Avoid overwriting another sermon that happens to share the same title."""

    base_paths = _transcript_paths(page)
    if not any(path.exists() for path in base_paths.values()):
        return ""
    if existing_transcript_set_matches(page):
        return ""
    return f" - {page.video_id}"


def write_transcript_files(
    page: SermonPage,
    result: CaptionResult,
    *,
    site_slug: str = "watvmedia.org",
    saved_at: str | None = None,
) -> dict[str, str]:
    saved_at = saved_at or datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    stem_suffix = _output_stem_suffix(page)
    filenames = _transcript_filenames(page, stem_suffix)
    timestamped_md = paths.write_text(
        site_slug,
        filenames["timestamped_markdown"],
        render_timestamped_markdown(page, result, saved_at),
    )
    clean_md = paths.write_text(
        site_slug,
        filenames["clean_markdown"],
        render_clean_markdown(page, result, saved_at),
    )
    timestamped_docx = paths.write_via_temp(
        site_slug,
        filenames["timestamped_docx"],
        lambda output: render_timestamped_docx(page, result, saved_at, output),
    )
    clean_docx = paths.write_via_temp(
        site_slug,
        filenames["clean_docx"],
        lambda output: render_clean_docx(page, result, saved_at, output),
    )
    return {
        "timestamped_markdown": str(timestamped_md),
        "clean_markdown": str(clean_md),
        "timestamped_docx": str(timestamped_docx),
        "clean_docx": str(clean_docx),
    }


def capture_sermon(
    page: SermonPage,
    *,
    session: requests.Session | None = None,
    allow_ytdlp_fallback: bool = False,
    resolved_page: SermonPage | None = None,
) -> dict[str, Any]:
    session = session or requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    if resolved_page is None:
        response = session.get(page.page_url, timeout=DEFAULT_TIMEOUT)
        response.raise_for_status()
        resolved = resolve_sermon_page(page, response.text)
    else:
        resolved = resolved_page
    if not resolved.video_id:
        raise RuntimeError(f"No YouTube video found on {resolved.page_url}")
    result = fetch_youtube_captions(
        resolved.video_id,
        allow_ytdlp_fallback=allow_ytdlp_fallback,
    )
    files = write_transcript_files(resolved, result)
    return {
        "page_url": resolved.page_url,
        "title": resolved.title,
        "youtube_url": resolved.youtube_url,
        "video_id": resolved.video_id,
        "language": result.language,
        "caption_source": result.source,
        "generated": result.generated,
        "segments": len(result.segments),
        "files": files,
    }


def _fetch_listing(session: requests.Session, url: str) -> str:
    return _get_with_retries(session, url).text


def _watv_session() -> requests.Session:
    """Create a short-lived WATV detail session.

    The public detail endpoint intermittently returns HTTP 400 after many
    requests on one keep-alive session.  A fresh session per detail page keeps
    the archive resumable without carrying pagination cookies or a stale
    connection across hundreds of pages.
    """

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Connection": "close"})
    return session


def _get_with_retries(
    session: requests.Session,
    url: str,
    *,
    attempts: int = 3,
    retry_delay: float = 1.5,
) -> requests.Response:
    """Fetch a WATV page with bounded recovery from transient 400/429 errors."""

    last_response: requests.Response | None = None
    for attempt in range(attempts):
        response = session.get(url, timeout=DEFAULT_TIMEOUT)
        last_response = response
        if response.status_code not in {400, 429, 500, 502, 503, 504}:
            response.raise_for_status()
            return response
        if attempt + 1 >= attempts:
            break
        retry_after = response.headers.get("Retry-After", "")
        try:
            wait = max(0.0, float(retry_after))
        except ValueError:
            wait = retry_delay * (attempt + 1)
        time.sleep(wait)
    assert last_response is not None
    last_response.raise_for_status()
    return last_response


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--page", help="Capture one explicit WATV Media sermon page")
    parser.add_argument("--limit", type=int, default=0, help="Number of listing items to process (default: 1 unless --all-pages is used)")
    parser.add_argument(
        "--yt-dlp-fallback",
        action="store_true",
        help="Allow caption-only yt-dlp fallback after the YouTube API (slower; opt-in)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Skip sermons whose four transcript files already exist",
    )
    parser.add_argument(
        "--all-pages",
        action="store_true",
        help="Walk every paginated Sermon listing page (default processes only the first page)",
    )
    parser.add_argument(
        "--page-delay",
        type=float,
        default=0.5,
        help="Seconds between paginated listing requests (default: 0.5)",
    )
    parser.add_argument(
        "--detail-delay",
        type=float,
        default=DEFAULT_DETAIL_DELAY,
        help=f"Seconds between sermon detail requests (default: {DEFAULT_DETAIL_DELAY})",
    )
    parser.add_argument("--list-url", default=LIST_URL, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    if args.page:
        page_url = args.page.rstrip("/")
        page = SermonPage(page_url, page_url.rsplit("/", 1)[-1].replace("-", " ").title(), "", "")
        pages = [page]
    else:
        if args.all_pages:
            pages = discover_all_sermon_pages(
                session,
                listing_url=args.list_url,
                page_delay=args.page_delay,
            )
            if args.limit:
                pages = pages[: args.limit]
        else:
            listing_html = _fetch_listing(session, args.list_url)
            pages = discover_sermon_pages(listing_html, listing_url=args.list_url, limit=max(1, args.limit))
        # WATV sets pagination/session cookies while serving the listing.  The
        # older detail endpoints intermittently return 400 when those cookies
        # are replayed, although the same public URLs work without them.
        session.cookies.clear()
    if not pages:
        print(json.dumps({"ok": False, "error": "No sermon pages found"}))
        return 1

    results: list[dict[str, Any]] = []
    for page in pages:
        detail_session = _watv_session()
        try:
            response = _get_with_retries(detail_session, page.page_url)
            resolved = resolve_sermon_page(page, response.text)
            if not resolved.video_id:
                raise RuntimeError(f"No YouTube video found on {resolved.page_url}")
            matching_suffix = None
            if args.resume:
                matching_suffix = find_existing_transcript_suffix(resolved)
            if args.resume and matching_suffix is not None:
                result = {
                    "ok": True,
                    "skipped": True,
                    "page_url": resolved.page_url,
                    "title": resolved.title,
                    "youtube_url": resolved.youtube_url,
                    "video_id": resolved.video_id,
                    "filename_suffix": matching_suffix,
                }
                results.append(result)
                print(json.dumps({"status": "skipped", **result}, ensure_ascii=False), flush=True)
                continue
            if existing_whisper_set_matches(resolved):
                result = {
                    "ok": True,
                    "skipped": True,
                    "reason": "whisper_archive_exists",
                    "page_url": resolved.page_url,
                    "title": resolved.title,
                    "youtube_url": resolved.youtube_url,
                    "video_id": resolved.video_id,
                }
                results.append(result)
                print(json.dumps({"status": "skipped_whisper", **result}, ensure_ascii=False), flush=True)
                continue
            result = {
                "ok": True,
                **capture_sermon(
                    page,
                    session=detail_session,
                    allow_ytdlp_fallback=args.yt_dlp_fallback,
                    resolved_page=resolved,
                ),
            }
            results.append(result)
            print(json.dumps({"status": "captured", **result}, ensure_ascii=False), flush=True)
        except Exception as error:
            result = {"ok": False, "page_url": page.page_url, "title": page.title, "error": str(error)}
            results.append(result)
            print(json.dumps({"status": "failed", **result}, ensure_ascii=False), flush=True)
        if args.detail_delay > 0 and page is not pages[-1]:
            time.sleep(args.detail_delay)
    report = {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "listing_url": args.list_url,
        "requested_items": len(pages),
        "captured_items": sum(1 for item in results if item.get("ok") and not item.get("skipped")),
        "skipped_existing_items": sum(1 for item in results if item.get("skipped")),
        "available_items_including_existing": sum(1 for item in results if item.get("ok")),
        "unavailable_items": sum(1 for item in results if not item.get("ok")),
        "verified_no_public_caption_items": sum(
            1
            for item in results
            if not item.get("ok") and "No public captions for" in str(item.get("error", ""))
        ),
        "youtube_probe_blocked_items": sum(
            1
            for item in results
            if not item.get("ok") and "YouTube caption probe blocked for" in str(item.get("error", ""))
        ),
        "caption_policy": "YouTube public English first, Korean second; no media download",
        "results": results,
    }
    report_path = paths.write_text(
        "watvmedia.org",
        "WATV Media Sermon YouTube Caption Batch Report.json",
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
    )
    report["report_file"] = str(report_path)
    print(json.dumps({"ok": report["unavailable_items"] == 0, **report}, ensure_ascii=False, indent=2))
    return 0 if all(item.get("ok") for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
