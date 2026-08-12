#!/usr/bin/env python3
"""Offline tests for WATV polished-manuscript formatting."""

from __future__ import annotations

import sys
import tempfile
from types import SimpleNamespace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import watvmedia_manuscript as manuscript


def test_scripture_lead_in_becomes_bold_blockquote() -> None:
    source = manuscript.TranscriptSource(
        "Test Sermon",
        "https://watvmedia.org/en/media/test",
        "https://www.youtube.com/watch?v=ABCDEF12345",
        "en",
        "YouTube captions",
        "unknown",
        "YouTube Captions",
        "Let's take a look at **Ecclesiastes chapter 12**.\n\n"
        "> When a man dies, his body is buried in the dust.\n\n"
        "Let's see **verse 13**.\n\n"
        "> Fear God and keep his commandments.",
        Path("/tmp/test-sermon.md"),
    )
    output = manuscript.build_manuscript(source, use_model=False, model=None)
    assert '> **Ecclesiastes 12** "When a man dies' in output
    assert '> **Ecclesiastes 12:13** "Fear God' in output
    assert "is also cited" not in output
    assert "Let's take a look" not in output


def test_discover_sources_includes_caption_and_whisper_families(tmp_path: Path) -> None:
    caption = tmp_path / "Caption_-_YouTube_Captions_-_Clean_Reading.md"
    whisper = tmp_path / "Whisper_-_Whisper_Local_-_Clean_Reading.md"
    caption.write_text("# Caption\n", encoding="utf-8")
    whisper.write_text("# Whisper\n", encoding="utf-8")
    found = manuscript.discover_sources(tmp_path)
    assert found == [caption, whisper]


def test_actual_asr_reference_patterns_are_preserved_and_cleaned() -> None:
    source = manuscript.TranscriptSource(
        "Faith and God's Will",
        "https://watvmedia.org/en/media/faith-and-gods-will",
        "https://www.youtube.com/watch?v=NcMqrcPuwn0",
        "en",
        "YouTube captions",
        "unknown",
        "YouTube Captions",
        "Let's turn to Isaiah 46:10. When does he say he makes known the end? "
        "He says he makes it known from the beginning.\n\n"
        "Let's take a look at 1st Samuel chapter 17. Let's take a look at 1st Samuel 17:4. "
        "1st Samuel 17:4, a champion named Goliath came out. Proverbsap 17:3.",
        Path("/tmp/faith-and-gods-will.md"),
    )
    output = manuscript.build_manuscript(source, use_model=False, model=None)
    assert "TITLE:" not in output
    assert "**." not in output
    assert "Isaiah 46:10" in output
    assert "1 Samuel 17:4" in output
    assert "Proverbs 17:3" in output
    assert "Let's turn to" not in output


def test_model_fails_closed_on_invented_replacement() -> None:
    source = manuscript.TranscriptSource(
        "Alignment Test",
        "https://watvmedia.org/en/media/alignment-test",
        "https://www.youtube.com/watch?v=ALIGN12345",
        "en",
        "YouTube captions",
        "unknown",
        "YouTube Captions",
        " ".join(f"teaching{i}" for i in range(100)),
        Path("/tmp/alignment-test.md"),
    )
    original_run = manuscript.subprocess.run
    manuscript.subprocess.run = lambda *args, **kwargs: SimpleNamespace(
        returncode=0,
        stdout="teaching0 "
        + " ".join(f"teaching{i}" for i in range(1, 79))
        + " "
        + " ".join("inventedword" for _ in range(20))
        + " teaching99",
        stderr="",
    )
    try:
        try:
            manuscript.rewrite_with_local_model(source, "test-model")
        except RuntimeError:
            pass
        else:
            raise AssertionError("invented model output was accepted")
    finally:
        manuscript.subprocess.run = original_run


def test_model_rejects_completed_partial_scripture() -> None:
    source = manuscript.TranscriptSource(
        "Partial Verse Test",
        "https://watvmedia.org/en/media/partial-verse-test",
        "https://www.youtube.com/watch?v=PARTIAL1234",
        "en",
        "YouTube captions",
        "unknown",
        "YouTube Captions",
        "He will be called Wonderful Counselor, Mighty God, Everlasting Father.",
        Path("/tmp/partial-verse-test.md"),
    )
    original_run = manuscript.subprocess.run
    manuscript.subprocess.run = lambda *args, **kwargs: SimpleNamespace(
        returncode=0,
        stdout="He shall be called Wonderful Counselor, Mighty God, Everlasting Father, Prince of Peace.",
        stderr="",
    )
    try:
        try:
            manuscript.rewrite_with_local_model(source, "test-model")
        except RuntimeError:
            pass
        else:
            raise AssertionError("completed partial Scripture was accepted")
    finally:
        manuscript.subprocess.run = original_run


def test_model_rejects_material_source_omission() -> None:
    source = manuscript.TranscriptSource(
        "Omission Test",
        "https://watvmedia.org/en/media/omission-test",
        "https://www.youtube.com/watch?v=OMISSION123",
        "en",
        "YouTube captions",
        "unknown",
        "YouTube Captions",
        " ".join(f"teaching{i}" for i in range(100)),
        Path("/tmp/omission-test.md"),
    )
    original_run = manuscript.subprocess.run
    manuscript.subprocess.run = lambda *args, **kwargs: SimpleNamespace(
        returncode=0,
        stdout=" ".join(f"teaching{i}" for i in range(80)),
        stderr="",
    )
    try:
        try:
            manuscript.rewrite_with_local_model(source, "test-model")
        except RuntimeError:
            pass
        else:
            raise AssertionError("material source omission was accepted")
    finally:
        manuscript.subprocess.run = original_run


def test_model_rejects_duplicated_source_material() -> None:
    source = manuscript.TranscriptSource(
        "Duplication Test",
        "https://watvmedia.org/en/media/duplication-test",
        "https://www.youtube.com/watch?v=DUPLICATE123",
        "en",
        "YouTube captions",
        "unknown",
        "YouTube Captions",
        " ".join(f"teaching{i}" for i in range(100)),
        Path("/tmp/duplication-test.md"),
    )
    original_run = manuscript.subprocess.run
    manuscript.subprocess.run = lambda *args, **kwargs: SimpleNamespace(
        returncode=0,
        stdout="teaching0 " + " ".join("teaching0" for _ in range(100)) + " " + " ".join(f"teaching{i}" for i in range(1, 100)),
        stderr="",
    )
    try:
        try:
            manuscript.rewrite_with_local_model(source, "test-model")
        except RuntimeError:
            pass
        else:
            raise AssertionError("duplicated model output was accepted")
    finally:
        manuscript.subprocess.run = original_run


def test_model_rejects_meaning_changing_reorder() -> None:
    source = manuscript.TranscriptSource(
        "Order Test",
        "https://watvmedia.org/en/media/order-test",
        "https://www.youtube.com/watch?v=ORDER12345",
        "en",
        "YouTube captions",
        "unknown",
        "YouTube Captions",
        "God is not evil. " + " ".join(f"teaching{i}" for i in range(96)),
        Path("/tmp/order-test.md"),
    )
    original_run = manuscript.subprocess.run
    manuscript.subprocess.run = lambda *args, **kwargs: SimpleNamespace(
        returncode=0,
        stdout="Evil is not God. " + " ".join(f"teaching{i}" for i in range(96)),
        stderr="",
    )
    try:
        try:
            manuscript.rewrite_with_local_model(source, "test-model")
        except RuntimeError:
            pass
        else:
            raise AssertionError("meaning-changing reordered model output was accepted")
    finally:
        manuscript.subprocess.run = original_run


def test_retention_allows_scripture_lead_in_cleanup() -> None:
    source = "Let's turn to John 3:16.\n\n> For God so loved the world."
    result = manuscript.format_scripture_blocks(source)
    assert manuscript.token_retention(source, result) == 1.0


def test_retention_rejects_any_non_scaffolding_omission() -> None:
    source = "Let's turn to John 3:16.\n\n> For God so loved the world."
    result = "> **John 3:16** \"For God so loved the.\""
    assert manuscript.token_retention(source, result) < manuscript.MIN_OUTPUT_TOKEN_RETENTION


def test_archive_output_match_rejects_material_omission(tmp_path: Path) -> None:
    from docx import Document

    source = manuscript.TranscriptSource(
        "Archive Omission Test",
        "https://watvmedia.org/en/media/archive-omission-test",
        "https://www.youtube.com/watch?v=ARCHIVE123",
        "en",
        "YouTube captions",
        "unknown",
        "YouTube Captions",
        " ".join(f"teaching{i}" for i in range(100)),
        tmp_path / "source.md",
    )
    markdown_path = tmp_path / "output.md"
    docx_path = tmp_path / "output.docx"
    markdown_path.write_text(
        "# Archive Omission Test\n\n## Polished Manuscript\n\n"
        "- **WATV Media page:** https://watvmedia.org/en/media/archive-omission-test\n"
        "- **YouTube video:** https://www.youtube.com/watch?v=ARCHIVE123\n\n"
        "---\n\n## Opening and Main Theme\n\n"
        + " ".join(f"teaching{i}" for i in range(80))
        + "\n",
        encoding="utf-8",
    )
    document = Document()
    document.add_paragraph("https://watvmedia.org/en/media/archive-omission-test")
    document.add_paragraph("https://www.youtube.com/watch?v=ARCHIVE123")
    document.add_paragraph(" ".join(f"teaching{i}" for i in range(80)))
    document.save(docx_path)
    original_paths = manuscript._manuscript_paths
    manuscript._manuscript_paths = lambda _names: (markdown_path, docx_path)
    try:
        assert not manuscript.manuscript_output_matches(source, ("output.md", "output.docx"))
    finally:
        manuscript._manuscript_paths = original_paths


if __name__ == "__main__":
    test_scripture_lead_in_becomes_bold_blockquote()
    with tempfile.TemporaryDirectory(prefix="watv-manuscript-test-") as directory:
        test_discover_sources_includes_caption_and_whisper_families(Path(directory))
    test_actual_asr_reference_patterns_are_preserved_and_cleaned()
    test_model_fails_closed_on_invented_replacement()
    test_model_rejects_completed_partial_scripture()
    test_model_rejects_material_source_omission()
    test_model_rejects_duplicated_source_material()
    test_model_rejects_meaning_changing_reorder()
    test_retention_allows_scripture_lead_in_cleanup()
    test_retention_rejects_any_non_scaffolding_omission()
    with tempfile.TemporaryDirectory(prefix="watv-manuscript-archive-test-") as directory:
        test_archive_output_match_rejects_material_omission(Path(directory))
    print("11 tests passed")
