#!/usr/bin/env python3
"""Transcribe WATV Media sermons whose YouTube captions are unavailable.

This is an explicit fallback to the caption-first archive.  It downloads each
source audio stream only to a temporary directory, runs the locally cached
OpenAI Whisper model, writes timestamped and clean-reading files to the
private Browser Shield Drive folder, and removes the temporary media before
moving to the next sermon.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import requests


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TOOLS_ROOT = PROJECT_ROOT / "tools"
if str(TOOLS_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOLS_ROOT))

from watvmedia_transcripts import (  # noqa: E402
    DEFAULT_TIMEOUT,
    LIST_URL,
    USER_AGENT,
    CaptionResult,
    CaptionProbeBlocked,
    SermonPage,
    _docx_text,
    _metadata_lines,
    clean_reading_paragraphs,
    discover_sermon_pages,
    discover_all_sermon_pages,
    existing_transcript_set_matches,
    fetch_youtube_captions,
    format_timestamp,
    normalize_segments,
    resolve_sermon_page,
    _get_with_retries,
    _watv_session,
)

HELPER_DAEMON = PROJECT_ROOT / "apps" / "helper-daemon"
if str(HELPER_DAEMON) not in sys.path:
    sys.path.insert(0, str(HELPER_DAEMON))
import paths  # noqa: E402


SITE_SLUG = "watvmedia.org"
DEFAULT_WHISPER_MODEL = "small"
REPORT_NAME = "WATV Media Sermon Whisper Local Batch Report.json"


def whisper_filenames(page: SermonPage, suffix: str = "") -> dict[str, str]:
    stem = f"{page.title}{suffix} - Whisper Local"
    return {
        "timestamped_markdown": f"{stem} - Timestamped.md",
        "clean_markdown": f"{stem} - Clean Reading.md",
        "timestamped_docx": f"{stem} - Timestamped.docx",
        "clean_docx": f"{stem} - Clean Reading.docx",
    }


def _whisper_paths_for_names(names: dict[str, str]) -> dict[str, Path]:
    directory = paths.site_directory(SITE_SLUG)
    return {
        key: directory / paths.sanitize_filename(name)
        for key, name in names.items()
    }


def whisper_paths(page: SermonPage) -> dict[str, Path]:
    return _whisper_paths_for_names(whisper_output_names(page))


def whisper_output_identity_matches(page: SermonPage, names: dict[str, str]) -> bool:
    files = _whisper_paths_for_names(names)
    if not all(path.is_file() and path.stat().st_size > 0 for path in files.values()):
        return False
    identity = (page.page_url, page.youtube_url)
    for key in ("timestamped_markdown", "clean_markdown"):
        text = files[key].read_text(encoding="utf-8", errors="replace")
        if not all(value in text for value in identity):
            return False
    return all(
        page.youtube_url in _docx_text(files[key])
        for key in ("timestamped_docx", "clean_docx")
    )


def whisper_output_matches(page: SermonPage, names: dict[str, str]) -> bool:
    return whisper_output_identity_matches(page, names)


def whisper_output_names(page: SermonPage) -> dict[str, str]:
    """Choose a title-only name unless it belongs to another video."""

    base = whisper_filenames(page)
    if whisper_output_matches(page, base):
        return base
    base_paths = _whisper_paths_for_names(base)
    if not any(path.exists() for path in base_paths.values()):
        return base
    suffix = f" - {page.video_id}" if page.video_id else " - duplicate"
    return whisper_filenames(page, suffix)


def whisper_set_exists(page: SermonPage) -> bool:
    return whisper_output_matches(page, whisper_output_names(page))


def render_timestamped_markdown(page: SermonPage, result: CaptionResult, saved_at: str) -> str:
    lines = [f"# {page.title}", "", "## Whisper Transcript — Timestamped", ""]
    lines.extend(_metadata_lines(page, result, saved_at))
    lines.extend(["", "---", ""])
    for segment in result.segments:
        lines.append(f"**[{format_timestamp(float(segment['start']))}]** {segment['text']}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_clean_markdown(page: SermonPage, result: CaptionResult, saved_at: str) -> str:
    lines = [f"# {page.title}", "", "## Whisper Transcript — Clean Reading", ""]
    lines.extend(_metadata_lines(page, result, saved_at))
    lines.extend(["", "---", ""])
    lines.extend(clean_reading_paragraphs(result.segments))
    lines.append("")
    return "\n\n".join(lines).rstrip() + "\n"


def _set_font(run: Any, *, size: int, bold: bool = False, italic: bool = False) -> None:
    from docx.shared import Pt

    run.font.name = "Calibri"
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic


def render_timestamped_docx(page: SermonPage, result: CaptionResult, saved_at: str, output: Path) -> None:
    from docx import Document
    from docx.shared import RGBColor

    document = Document()
    title = document.add_paragraph()
    _set_font(title.add_run(page.title), size=22, bold=True)
    subtitle = document.add_paragraph()
    subtitle_run = subtitle.add_run("Whisper Transcript — Timestamped")
    _set_font(subtitle_run, size=12, italic=True)
    subtitle_run.font.color.rgb = RGBColor(0x1E, 0x40, 0xAF)
    for line in _metadata_lines(page, result, saved_at):
        paragraph = document.add_paragraph(style="List Bullet")
        _set_font(paragraph.add_run(re.sub(r"^[- ]+", "", line).replace("**", "")), size=9)
    document.add_heading("Transcript Timeline", level=2)
    for segment in result.segments:
        paragraph = document.add_paragraph()
        stamp = paragraph.add_run(f"[{format_timestamp(float(segment['start']))}]  ")
        _set_font(stamp, size=10, bold=True)
        stamp.font.color.rgb = RGBColor(0x1E, 0x40, 0xAF)
        _set_font(paragraph.add_run(str(segment["text"])), size=11)
    document.core_properties.title = page.title[:240]
    document.core_properties.subject = "WATV Media sermon — local Whisper transcript"
    document.save(output)


def render_clean_docx(page: SermonPage, result: CaptionResult, saved_at: str, output: Path) -> None:
    from docx import Document
    from docx.shared import RGBColor

    document = Document()
    title = document.add_paragraph()
    _set_font(title.add_run(page.title), size=22, bold=True)
    subtitle = document.add_paragraph()
    subtitle_run = subtitle.add_run("Whisper Transcript — Clean Reading")
    _set_font(subtitle_run, size=12, italic=True)
    subtitle_run.font.color.rgb = RGBColor(0x05, 0x96, 0x69)
    source = document.add_paragraph()
    _set_font(source.add_run(f"Source: {page.youtube_url} • Saved: {saved_at}"), size=9)
    page_source = document.add_paragraph()
    _set_font(page_source.add_run(f"WATV Media page: {page.page_url}"), size=9)
    for text in clean_reading_paragraphs(result.segments):
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.space_after = 8
        _set_font(paragraph.add_run(text), size=11)
    document.core_properties.title = page.title[:240]
    document.core_properties.subject = "WATV Media sermon — local Whisper transcript"
    document.save(output)


def write_whisper_files(page: SermonPage, result: CaptionResult, saved_at: str) -> dict[str, str]:
    names = whisper_output_names(page)
    files = {
        "timestamped_markdown": paths.write_text(
            SITE_SLUG, names["timestamped_markdown"], render_timestamped_markdown(page, result, saved_at)
        ),
        "clean_markdown": paths.write_text(
            SITE_SLUG, names["clean_markdown"], render_clean_markdown(page, result, saved_at)
        ),
        "timestamped_docx": paths.write_via_temp(
            SITE_SLUG,
            names["timestamped_docx"],
            lambda output: render_timestamped_docx(page, result, saved_at, output),
        ),
        "clean_docx": paths.write_via_temp(
            SITE_SLUG,
            names["clean_docx"],
            lambda output: render_clean_docx(page, result, saved_at, output),
        ),
    }
    return {key: str(value) for key, value in files.items()}


def download_audio(video_url: str, temporary_dir: Path) -> Path:
    import yt_dlp

    base_options = {
        # The Android client currently exposes the stable muxed 18 stream for
        # these captionless videos; preferring it avoids SABR-only 403s while
        # retaining the broader fallback for videos with richer audio formats.
        "format": "18/bestaudio/best",
        "outtmpl": str(temporary_dir / "audio.%(ext)s"),
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 30,
        "retries": 3,
        "fragment_retries": 3,
    }
    attempts = [
        {**base_options, "extractor_args": {"youtube": {"player_client": ["android"]}}},
        base_options,
        {**base_options, "extractor_args": {"youtube": {"player_client": ["ios"]}}},
    ]
    last_error: Exception | None = None
    for options in attempts:
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                ydl.extract_info(video_url, download=True)
            break
        except Exception as error:  # noqa: PERF203 - each client is an explicit fallback
            last_error = error
    candidates = [path for path in temporary_dir.glob("audio.*") if path.suffix not in {".part", ".ytdl"}]
    if not candidates:
        if last_error is not None:
            raise last_error
        raise RuntimeError("yt-dlp completed without producing a temporary audio file")
    return max(candidates, key=lambda path: path.stat().st_mtime)


def transcribe_audio(model: Any, audio_path: Path) -> CaptionResult:
    result = model.transcribe(
        str(audio_path),
        language="en",
        task="transcribe",
        fp16=False,
        condition_on_previous_text=False,
        temperature=0,
        compression_ratio_threshold=2.4,
        logprob_threshold=-1.0,
        no_speech_threshold=0.6,
        verbose=False,
    )
    segments = normalize_segments(result.get("segments", []))
    if not segments:
        raise RuntimeError("Whisper returned no speech segments")
    return CaptionResult(
        segments=segments,
        language=str(result.get("language") or "en"),
        source="local OpenAI Whisper fallback",
        generated=None,
    )


def page_is_existing_caption_archive(page: SermonPage) -> bool:
    for suffix in ("", f" - {page.video_id}"):
        try:
            if existing_transcript_set_matches(page, suffix):
                return True
        except Exception:
            continue
    return False


def public_captions_available(page: SermonPage) -> bool | None:
    """Check captions without media download; ``None`` means unverified."""

    try:
        fetch_youtube_captions(
            page.video_id,
            languages=("en", "ko"),
            allow_ytdlp_fallback=False,
        )
        return True
    except CaptionProbeBlocked:
        # Never treat an IP/rate-limit response as proof that captions do not
        # exist: doing so would incorrectly trigger the Whisper fallback.
        return None
    except RuntimeError as error:
        # Only the fetcher's "No public captions" answer means captionless.
        # Other errors leave the entry unverified so it is paused. Network
        # failures are reported by the fetcher as blocked (paused) as well.
        if str(error).startswith("No public captions"):
            return False
        return None
    except Exception:
        return None


def write_report(results: list[dict[str, Any]], *, requested: int, model: str, listing_url: str) -> Path:
    report = {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "listing_url": listing_url,
        "requested_items": requested,
        "completed_items": sum(1 for item in results if item.get("ok") and not item.get("skipped")),
        "skipped_items": sum(1 for item in results if item.get("skipped")),
        "failed_items": sum(1 for item in results if not item.get("ok")),
        "caption_probe_blocked_items": sum(
            1 for item in results if item.get("reason") == "caption_probe_blocked"
        ),
        "model": model,
        "policy": "Caption-first archive remains authoritative; local Whisper is used only when no public English/Korean YouTube captions are available.",
        "results": results,
    }
    return paths.write_text(SITE_SLUG, REPORT_NAME, json.dumps(report, ensure_ascii=False, indent=2) + "\n")


def resolve_pages(
    session: requests.Session,
    *,
    listing_url: str,
    page_url: str | None,
    limit: int,
    all_pages: bool = False,
    page_delay: float = 0.5,
    detail_delay: float = 1.2,
    start_index: int = 0,
) -> list[SermonPage]:
    if page_url:
        url = page_url.rstrip("/")
        response = _get_with_retries(_watv_session(), url)
        fallback = url.rsplit("/", 1)[-1].replace("-", " ").title()
        page = SermonPage(url, fallback, "", "")
        return [resolve_sermon_page(page, response.text)]
    if all_pages:
        pages = discover_all_sermon_pages(
            session,
            listing_url=listing_url,
            page_delay=page_delay,
        )
    else:
        response = _get_with_retries(session, listing_url)
        pages = discover_sermon_pages(response.text, listing_url=listing_url, limit=None)
    # Listing pagination sets cookies that intermittently make detail endpoints
    # return HTTP 400.  The detail pages are public and work reliably without
    # those pagination cookies.
    session.cookies.clear()
    if start_index:
        pages = pages[max(0, start_index):]
    resolved: list[SermonPage] = []
    for page in pages:
        detail_session = _watv_session()
        page_response = _get_with_retries(detail_session, page.page_url)
        resolved_page = resolve_sermon_page(page, page_response.text)
        if resolved_page.video_id:
            resolved.append(resolved_page)
        if limit and len(resolved) >= limit:
            break
        if detail_delay > 0 and page is not pages[-1]:
            time.sleep(detail_delay)
    return resolved


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--page", help="Transcribe one explicit WATV Media sermon page")
    parser.add_argument("--limit", type=int, default=0, help="Maximum number of resolved pages")
    parser.add_argument(
        "--start-index",
        type=int,
        default=0,
        help="Zero-based listing offset before resolving pages (use with --all-pages)",
    )
    parser.add_argument("--listing-url", default=LIST_URL)
    parser.add_argument("--model", default=DEFAULT_WHISPER_MODEL, help="Whisper model name (default: small)")
    parser.add_argument("--resume", action="store_true", help="Skip completed local-Whisper file sets")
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
        default=1.2,
        help="Seconds between sermon detail requests (default: 1.2)",
    )
    args = parser.parse_args(argv)

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    pages = resolve_pages(
        session,
        listing_url=args.listing_url,
        page_url=args.page,
        limit=args.limit,
        all_pages=args.all_pages,
        page_delay=args.page_delay,
        detail_delay=args.detail_delay,
        start_index=args.start_index,
    )
    if not pages:
        print(json.dumps({"ok": False, "error": "No WATV sermon pages with YouTube videos found"}))
        return 1

    model = None
    results: list[dict[str, Any]] = []
    for index, page in enumerate(pages, start=1):
        started = time.time()
        prefix = {"index": index, "total": len(pages), "title": page.title, "video_id": page.video_id}
        if args.resume and whisper_set_exists(page):
            results.append({"ok": True, "skipped": True, **prefix})
            print(json.dumps({"status": "skipped", **prefix}), flush=True)
            continue
        if page_is_existing_caption_archive(page):
            results.append({"ok": True, "skipped": True, "reason": "caption_archive_exists", **prefix})
            print(json.dumps({"status": "skipped_caption_archive", **prefix}), flush=True)
            continue
        caption_status = public_captions_available(page)
        if caption_status is None:
            result = {
                "ok": True,
                "skipped": True,
                "reason": "caption_probe_blocked",
                "note": "Caption availability is unverified; Whisper was not started.",
                **prefix,
            }
            results.append(result)
            print(json.dumps({"status": "paused_caption_probe", **result}), flush=True)
            write_report(results, requested=len(pages), model=args.model, listing_url=args.listing_url)
            continue
        if caption_status:
            results.append({"ok": True, "skipped": True, "reason": "public_caption_available", **prefix})
            print(json.dumps({"status": "skipped_public_captions", **prefix}), flush=True)
            continue
        try:
            if model is None:
                import whisper

                print(json.dumps({"status": "loading_model", "model": args.model}), flush=True)
                model = whisper.load_model(args.model)
            with tempfile.TemporaryDirectory(prefix="watv-whisper-") as temp:
                audio_path = download_audio(page.youtube_url, Path(temp))
                transcript = transcribe_audio(model, audio_path)
            saved_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            files = write_whisper_files(page, transcript, saved_at)
            result = {
                "ok": True,
                **prefix,
                "language": transcript.language,
                "segments": len(transcript.segments),
                "seconds": round(time.time() - started, 1),
                "files": files,
            }
            results.append(result)
            print(json.dumps({"status": "completed", **result}, ensure_ascii=False), flush=True)
        except Exception as error:
            result = {"ok": False, **prefix, "seconds": round(time.time() - started, 1), "error": str(error)}
            results.append(result)
            print(json.dumps({"status": "failed", **result}, ensure_ascii=False), flush=True)
        write_report(results, requested=len(pages), model=args.model, listing_url=args.listing_url)

    report_path = write_report(results, requested=len(pages), model=args.model, listing_url=args.listing_url)
    report = {
        "ok": all(item.get("ok") for item in results),
        "completed": sum(1 for item in results if item.get("ok") and not item.get("skipped")),
        "skipped": sum(1 for item in results if item.get("skipped")),
        "failed": sum(1 for item in results if not item.get("ok")),
        "report_file": str(report_path),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
