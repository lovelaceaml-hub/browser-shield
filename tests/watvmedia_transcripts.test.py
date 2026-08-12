#!/usr/bin/env python3
"""Focused offline tests for the WATV Media caption archiver."""

from __future__ import annotations

import sys
import tempfile
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import watvmedia_transcripts as transcripts


def test_extracts_current_youtube_url_and_clean_title() -> None:
    html = """
    <html><head><meta property="og:title" content="Faith &amp; God’s Will"></head>
    <body><h1>Wrong wrapper title</h1>
    <div class="youtube-wrap"><a class="btn-youtube" href="https://www.youtube.com/watch?v=NcMqrcPuwn0">Like</a></div>
    <script>videoPlayer.load("https://www.youtube.com/embed/NcMqrcPuwn0?rel=0")</script></body></html>
    """
    assert transcripts.extract_title(html) == "Faith & God’s Will"
    assert transcripts.extract_youtube_url(html) == "https://www.youtube.com/watch?v=NcMqrcPuwn0"


def test_discovers_listing_items_in_order() -> None:
    html = """
    <a href="/en/media/first">재생시간 30:00</a>
    <a href="/en/media/first">First Sermon</a>
    <a href="/en/media/second"><span>Second Sermon</span></a>
    <a href="https://example.com/not-watv">Ignore</a>
    """
    pages = transcripts.discover_sermon_pages(html, limit=10)
    assert [page.page_url for page in pages] == [
        "https://watvmedia.org/en/media/first",
        "https://watvmedia.org/en/media/second",
    ]
    assert pages[0].title == "First Sermon"


def test_discover_all_sermon_pages_walks_until_empty_page() -> None:
    class FakeResponse:
        def __init__(self, text: str) -> None:
            self.text = text

        def raise_for_status(self) -> None:
            return None

    class FakeSession:
        def __init__(self) -> None:
            self.calls: list[tuple[str, object]] = []

        def get(self, url: str, **kwargs: object) -> FakeResponse:
            self.calls.append(("GET", url))
            return FakeResponse('<a href="/en/media/one">One</a>')

        def post(self, url: str, data: object, **kwargs: object) -> FakeResponse:
            self.calls.append(("POST", data))
            page = data["PAGE"]  # type: ignore[index]
            if page == "2":
                return FakeResponse('<a href="/en/media/two">Two</a>')
            return FakeResponse("")

    session = FakeSession()
    pages = transcripts.discover_all_sermon_pages(session, page_delay=0)
    assert [page.title for page in pages] == ["One", "Two"]
    assert session.calls == [
        ("GET", transcripts.LIST_URL),
        ("POST", {
            "WATV_MEDIA_GB": "1",
            "CATEGORY1_CD": "",
            "CATEGORY_CD": "",
            "SEARCH_TERM": "",
            "PAGE": "2",
            "AUDIO_YN": "",
        }),
        ("POST", {
            "WATV_MEDIA_GB": "1",
            "CATEGORY1_CD": "",
            "CATEGORY_CD": "",
            "SEARCH_TERM": "",
            "PAGE": "3",
            "AUDIO_YN": "",
        }),
    ]


def test_parse_vtt_normalizes_timestamps_and_duplicates() -> None:
    vtt = """WEBVTT

    00:00:01.000 --> 00:00:03.500
    <c>Welcome</c>

    00:00:03.500 --> 00:00:05.000
    Welcome

    00:01.000 --> 00:02.250
    to the sermon
    """
    rows = transcripts.parse_vtt_text(vtt)
    assert rows == [
        {"start": 1.0, "end": 3.5, "text": "Welcome"},
        {"start": 1.0, "end": 2.25, "text": "to the sermon"},
    ]


def test_markdown_has_provenance_and_clean_paragraphs() -> None:
    page = transcripts.SermonPage(
        "https://watvmedia.org/en/media/faith-and-gods-will",
        "Faith and God’s Will",
        "https://www.youtube.com/watch?v=NcMqrcPuwn0",
        "NcMqrcPuwn0",
    )
    result = transcripts.CaptionResult(
        [
            {"start": 0.0, "end": 2.0, "text": "Welcome"},
            {"start": 2.0, "end": 4.0, "text": "to the sermon."},
        ],
        "en",
        "YouTube captions",
        True,
    )
    markdown = transcripts.render_timestamped_markdown(page, result, "2026-08-11T00:00:00+00:00")
    clean = transcripts.render_clean_markdown(page, result, "2026-08-11T00:00:00+00:00")
    assert "Faith and God’s Will" in markdown
    assert "https://www.youtube.com/watch?v=NcMqrcPuwn0" in markdown
    assert "**[00:00:00]** Welcome" in markdown
    assert "Welcome to the sermon." in clean


def test_docx_writers_create_nonempty_documents() -> None:
    page = transcripts.SermonPage(
        "https://watvmedia.org/en/media/faith-and-gods-will",
        "Faith and God’s Will",
        "https://www.youtube.com/watch?v=NcMqrcPuwn0",
        "NcMqrcPuwn0",
    )
    result = transcripts.CaptionResult(
        [{"start": 0.0, "end": 2.0, "text": "Welcome to the sermon."}],
        "en",
        "YouTube captions",
        True,
    )
    with tempfile.TemporaryDirectory() as directory:
        timestamped = Path(directory) / "timestamped.docx"
        clean = Path(directory) / "clean.docx"
        transcripts.render_timestamped_docx(page, result, "2026-08-11T00:00:00+00:00", timestamped)
        transcripts.render_clean_docx(page, result, "2026-08-11T00:00:00+00:00", clean)
        assert timestamped.stat().st_size > 0
        assert clean.stat().st_size > 0


def test_resume_requires_page_and_video_identity() -> None:
    page = transcripts.SermonPage(
        "https://watvmedia.org/en/media/faith-and-gods-will",
        "Faith and God’s Will",
        "https://www.youtube.com/watch?v=NcMqrcPuwn0",
        "NcMqrcPuwn0",
    )
    result = transcripts.CaptionResult(
        [{"start": 0.0, "end": 2.0, "text": "Welcome to the sermon."}],
        "en",
        "YouTube captions",
        True,
    )
    with tempfile.TemporaryDirectory() as directory:
        old_root = os.environ.get("BROWSER_SHIELD_OUTPUT_ROOT")
        os.environ["BROWSER_SHIELD_OUTPUT_ROOT"] = directory
        try:
            transcripts.write_transcript_files(page, result, saved_at="2026-08-11T00:00:00+00:00")
            assert transcripts.existing_transcript_set_matches(page)

            # Four same-title files from another source must not satisfy
            # --resume.  The Markdown identity is enough to invalidate the
            # whole quartet; the real output also validates both Word files.
            path = transcripts._transcript_paths(page)["timestamped_markdown"]
            path.write_text("# Faith and God’s Will\n\nUnrelated sermon\n", encoding="utf-8")
            assert not transcripts.existing_transcript_set_matches(page)
            assert transcripts._output_stem_suffix(page) == " - NcMqrcPuwn0"
        finally:
            if old_root is None:
                os.environ.pop("BROWSER_SHIELD_OUTPUT_ROOT", None)
            else:
                os.environ["BROWSER_SHIELD_OUTPUT_ROOT"] = old_root


def test_resume_finds_duplicate_title_video_id_suffix() -> None:
    first = transcripts.SermonPage(
        "https://watvmedia.org/en/media/same-title-one",
        "Same Title",
        "https://www.youtube.com/watch?v=AAAAAA11111",
        "AAAAAA11111",
    )
    second = transcripts.SermonPage(
        "https://watvmedia.org/en/media/same-title-two",
        "Same Title",
        "https://www.youtube.com/watch?v=BBBBBB22222",
        "BBBBBB22222",
    )
    result = transcripts.CaptionResult(
        [{"start": 0.0, "end": 2.0, "text": "A sermon."}],
        "en",
        "YouTube captions",
        True,
    )
    with tempfile.TemporaryDirectory() as directory:
        old_root = os.environ.get("BROWSER_SHIELD_OUTPUT_ROOT")
        os.environ["BROWSER_SHIELD_OUTPUT_ROOT"] = directory
        try:
            transcripts.write_transcript_files(first, result, saved_at="2026-08-11T00:00:00+00:00")
            transcripts.write_transcript_files(second, result, saved_at="2026-08-11T00:00:00+00:00")
            assert transcripts.existing_transcript_set_matches(second, " - BBBBBB22222")
            assert not transcripts.existing_transcript_set_matches(second, "")
            assert transcripts.find_existing_transcript_suffix(second) == " - BBBBBB22222"
        finally:
            if old_root is None:
                os.environ.pop("BROWSER_SHIELD_OUTPUT_ROOT", None)
            else:
                os.environ["BROWSER_SHIELD_OUTPUT_ROOT"] = old_root


def test_existing_whisper_set_matches_exact_identity() -> None:
    page = transcripts.SermonPage(
        "https://watvmedia.org/en/media/whisper-sermon",
        "Whisper Sermon",
        "https://www.youtube.com/watch?v=WHISPER123",
        "WHISPER123",
    )
    with tempfile.TemporaryDirectory() as directory:
        old_root = os.environ.get("BROWSER_SHIELD_OUTPUT_ROOT")
        os.environ["BROWSER_SHIELD_OUTPUT_ROOT"] = directory
        try:
            output = Path(directory) / "watvmedia.org"
            output.mkdir(parents=True, exist_ok=True)
            for suffix in ("Timestamped.md", "Clean Reading.md", "Timestamped.docx", "Clean Reading.docx"):
                path = output / f"Whisper_Sermon_-_Whisper_Local_-_{suffix.replace(' ', '_')}"
                path.write_text(
                    f"{page.page_url}\n{page.youtube_url}\n",
                    encoding="utf-8",
                )
            assert transcripts.existing_whisper_set_matches(page)
            other = transcripts.SermonPage(
                page.page_url,
                page.title,
                "https://www.youtube.com/watch?v=OTHER123",
                "OTHER123",
            )
            assert not transcripts.existing_whisper_set_matches(other)
        finally:
            if old_root is None:
                os.environ.pop("BROWSER_SHIELD_OUTPUT_ROOT", None)
            else:
                os.environ["BROWSER_SHIELD_OUTPUT_ROOT"] = old_root


if __name__ == "__main__":
    tests = [value for name, value in globals().items() if name.startswith("test_") and callable(value)]
    for test in tests:
        test()
    print(f"{len(tests)} tests passed")
