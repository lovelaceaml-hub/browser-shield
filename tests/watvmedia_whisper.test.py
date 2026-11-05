#!/usr/bin/env python3
"""Offline tests for the local Whisper WATV fallback."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import watvmedia_whisper as whisper
from watvmedia_transcripts import CaptionResult, SermonPage


def test_whisper_markdown_identifies_local_provenance() -> None:
    page = SermonPage(
        "https://watvmedia.org/en/media/test",
        "Test Sermon",
        "https://www.youtube.com/watch?v=ABCDEF12345",
        "ABCDEF12345",
    )
    result = CaptionResult(
        [{"start": 0.0, "end": 2.0, "text": "Welcome to the sermon."}],
        "en",
        "local OpenAI Whisper fallback",
        None,
    )
    timestamped = whisper.render_timestamped_markdown(page, result, "2026-08-12T00:00:00+00:00")
    clean = whisper.render_clean_markdown(page, result, "2026-08-12T00:00:00+00:00")
    assert "Whisper Transcript — Timestamped" in timestamped
    assert "local OpenAI Whisper fallback" in timestamped
    assert "Welcome to the sermon." in clean


def test_whisper_paths_are_distinct_from_caption_paths() -> None:
    page = SermonPage(
        "https://watvmedia.org/en/media/test",
        "Test Sermon",
        "https://www.youtube.com/watch?v=ABCDEF12345",
        "ABCDEF12345",
    )
    names = whisper.whisper_filenames(page)
    assert all("Whisper Local" in name for name in names.values())
    assert all("YouTube Captions" not in name for name in names.values())
    duplicate_names = whisper.whisper_filenames(page, " - ABCDEF12345")
    assert all("ABCDEF12345 - Whisper Local" in name for name in duplicate_names.values())


def test_public_caption_probe_is_caption_first() -> None:
    page = SermonPage(
        "https://watvmedia.org/en/media/test",
        "Test Sermon",
        "https://www.youtube.com/watch?v=ABCDEF12345",
        "ABCDEF12345",
    )
    calls = []

    def fake_fetch(video_id, *, languages, allow_ytdlp_fallback):
        calls.append((video_id, tuple(languages), allow_ytdlp_fallback))
        return CaptionResult([], "en", "YouTube captions", False)

    original = whisper.fetch_youtube_captions
    whisper.fetch_youtube_captions = fake_fetch
    try:
        assert whisper.public_captions_available(page)
        assert calls == [("ABCDEF12345", ("en", "ko"), False)]
    finally:
        whisper.fetch_youtube_captions = original


def test_public_caption_probe_network_error_is_unverified() -> None:
    page = SermonPage(
        "https://watvmedia.org/en/media/test",
        "Test Sermon",
        "https://www.youtube.com/watch?v=ABCDEF12345",
        "ABCDEF12345",
    )

    def flaky_fetch(video_id, *, languages, allow_ytdlp_fallback):
        raise OSError("Connection reset by peer")

    def missing_fetch(video_id, *, languages, allow_ytdlp_fallback):
        raise RuntimeError(f"No public captions for {video_id} (none)")

    original = whisper.fetch_youtube_captions
    try:
        whisper.fetch_youtube_captions = flaky_fetch
        assert whisper.public_captions_available(page) is None
        whisper.fetch_youtube_captions = missing_fetch
        assert whisper.public_captions_available(page) is False
    finally:
        whisper.fetch_youtube_captions = original


def test_public_caption_probe_rate_limit_does_not_trigger_whisper() -> None:
    page = SermonPage(
        "https://watvmedia.org/en/media/test",
        "Test Sermon",
        "https://www.youtube.com/watch?v=ABCDEF12345",
        "ABCDEF12345",
    )

    def blocked_fetch(video_id, *, languages, allow_ytdlp_fallback):
        raise whisper.CaptionProbeBlocked("YouTube caption probe blocked")

    original = whisper.fetch_youtube_captions
    whisper.fetch_youtube_captions = blocked_fetch
    try:
        assert whisper.public_captions_available(page) is None
    finally:
        whisper.fetch_youtube_captions = original


if __name__ == "__main__":
    test_whisper_markdown_identifies_local_provenance()
    test_whisper_paths_are_distinct_from_caption_paths()
    test_public_caption_probe_is_caption_first()
    test_public_caption_probe_network_error_is_unverified()
    test_public_caption_probe_rate_limit_does_not_trigger_whisper()
    print("5 tests passed")
