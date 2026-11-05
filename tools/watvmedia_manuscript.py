#!/usr/bin/env python3
"""Turn WATV Media sermon transcripts into polished manuscript editions.

The caption archive is the evidence layer.  This tool creates a separate
manuscript layer so the original timestamped and clean-reading files remain
untouched.  A local Ollama model may perform the prose cleanup; deterministic
post-processing then enforces the requested Scripture, heading, paragraph, and
Word-document structure.

Scripture wording is never invented.  If the speaker cites a reference without
speaking the verse text, the manuscript records that fact rather than silently
inserting an unverified translation.  This keeps the transcript faithful and
leaves a clear point for later NIV verification from a licensed source.
"""

from __future__ import annotations

import argparse
import html
import importlib.util
import json
import re
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence


PROJECT_ROOT = Path(__file__).resolve().parents[1]
HELPER_DAEMON = PROJECT_ROOT / "apps" / "helper-daemon"
if str(HELPER_DAEMON) not in sys.path:
    sys.path.insert(0, str(HELPER_DAEMON))

import paths  # noqa: E402


DEFAULT_DRIVE_SITE = "watvmedia.org"
DEFAULT_MODEL = "gemma4:e4b"
# The manuscript promise is preservation, not summarization. After approved
# lead-in/citation cleanup, accept a model rewrite only when its source-token
# multiset and order are complete; otherwise fall back to the deterministic source pass.
MIN_MODEL_TOKEN_RETENTION = 1.0
MIN_OUTPUT_TOKEN_RETENTION = 1.0
HELPER_PATH = Path("/Users/anthony/Projects/education-recaps/generators/word-helpers.py")

BOOKS = (
    "Genesis|Exodus|Leviticus|Numbers|Deuteronomy|Joshua|Judges|Ruth|1 Samuel|2 Samuel|"
    "1 Kings|2 Kings|1 Chronicles|2 Chronicles|Ezra|Nehemiah|Esther|Job|Psalms?|Proverbs|"
    "Ecclesiastes|Song of Songs|Isaiah|Jeremiah|Lamentations|Ezekiel|Daniel|Hosea|Joel|"
    "Amos|Obadiah|Jonah|Micah|Nahum|Habakkuk|Zephaniah|Haggai|Zechariah|Malachi|"
    "Matthew|Mark|Luke|John|Acts|Romans|1 Corinthians|2 Corinthians|Galatians|Ephesians|"
    "Philippians|Colossians|1 Thessalonians|2 Thessalonians|1 Timothy|2 Timothy|Titus|"
    "Philemon|Hebrews|James|1 Peter|2 Peter|1 John|2 John|3 John|Jude|Revelation"
)
REFERENCE_RE = re.compile(
    rf"\b(?P<book>{BOOKS})\s+(?:(?:chapter\s+)?(?P<chapter>\d{{1,3}})\s*(?:verses?|[:.])\s*(?P<verse>\d{{1,3}}(?:\s*[-–]\s*\d{{1,3}})?)|(?P<direct>\d{{1,3}}\s*:\s*\d{{1,3}}(?:\s*[-–]\s*\d{{1,3}})?))\b",
    re.IGNORECASE,
)
LEAD_IN_RE = re.compile(
    r"^\s*(?:everyone,?\s+)?(?:let us|let's|now let us|now let's|please)\s+"
    r"(?:turn|look|read|see|take a look|move)\b[^.?!:]*[.:]?\s*",
    re.IGNORECASE,
)
ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
FILLER_RE = re.compile(r"\b(?:um|uh|er|ah|hmm|mhm)\b[\s,]*", re.IGNORECASE)
HALLUCINATION_RE = re.compile(
    r"\b(?:thank you for watching|thanks for watching|subtitles by[^.]*|amara\.org|"
    r"like and subscribe|please subscribe|see you in the next video)\b[^.?!]*[.?!]?",
    re.IGNORECASE,
)
MODEL_LABEL_RE = re.compile(
    r"^\s*(?:TITLE|SUBJECT|DOCUMENT TITLE)\s*:.*$",
    re.IGNORECASE | re.MULTILINE,
)
MALFORMED_MARKER_RE = re.compile(r"(?:\d{1,3}\*\*\s*\.|\*\*\s*\.)")
ASR_STAGE_DIRECTION_RE = re.compile(
    r"\[(?:snorts?|clears?\s+throat|laughs?|coughs?|music|applause|laughter|inaudible)\]",
    re.IGNORECASE,
)
KNOWN_ASR_REPAIRS = (
    (re.compile(r"\bMuch\s+not\s+you[,.]?\s*", re.IGNORECASE), ""),
    (re.compile(r"\bex-\s*what\b", re.IGNORECASE), "exactly what"),
    (re.compile(r"\bProverbsap\b", re.IGNORECASE), "Proverbs"),
)


@dataclass(frozen=True)
class TranscriptSource:
    title: str
    source_page: str
    youtube_url: str
    language: str
    caption_source: str
    generated: str
    source_family: str
    body: str
    source_file: Path


def _docx_text(path: Path) -> str:
    try:
        from docx import Document

        return "\n".join(paragraph.text for paragraph in Document(path).paragraphs)
    except Exception:
        return ""


def clean_text(value: str) -> str:
    value = html.unescape(value)
    value = ANSI_RE.sub("", value)
    value = HALLUCINATION_RE.sub("", value)
    value = ASR_STAGE_DIRECTION_RE.sub("", value)
    value = re.sub(
        r"\b(\d+)(?:st|nd|rd|th)\s+(?=(?:Samuel|Kings|Chronicles|Corinthians|Thessalonians|Timothy|Peter|John)\b)",
        r"\1 ",
        value,
        flags=re.IGNORECASE,
    )
    value = re.sub(r">{2,}", " ", value)
    for pattern, replacement in KNOWN_ASR_REPAIRS:
        value = pattern.sub(replacement, value)
    value = re.sub(r"(\d{1,3})\*\*\.\s*\*\*", r"\1. ", value)
    value = re.sub(r"(\d{1,3})\*\*\.", r"\1.", value)
    value = re.sub(r"\*\*\s*\.", ".", value)
    value = FILLER_RE.sub("", value)
    value = re.sub(r"\s+", " ", value)
    value = re.sub(r"\s+([,.!?;:])", r"\1", value)
    return value.strip()


def parse_source(path: Path) -> TranscriptSource:
    raw = path.read_text(encoding="utf-8", errors="replace")
    title_match = re.search(r"^#\s+(.+?)\s*$", raw, re.MULTILINE)
    title = clean_text(title_match.group(1)) if title_match else path.stem
    metadata = dict(
        (clean_text(match.group(1)).lower(), clean_text(match.group(2)))
        for match in re.finditer(r"^-\s+\*\*(.+?):\*\*\s*(.+?)\s*$", raw, re.MULTILINE)
    )
    body = raw.split("---", 1)[1] if "---" in raw else raw
    body = re.sub(r"^#.*?$", "", body, flags=re.MULTILINE)
    body = re.sub(r"^##.*?$", "", body, flags=re.MULTILINE)
    body = re.sub(r"^-\s+\*\*.+?\*\*.*?$", "", body, flags=re.MULTILINE)
    paragraphs = []
    for block in re.split(r"\n\s*\n", body):
        text = clean_text(" ".join(line.strip() for line in block.splitlines() if line.strip()))
        if text and text not in {"---", "-"}:
            paragraphs.append(text)
    return TranscriptSource(
        title=title,
        source_page=metadata.get("watv media page", ""),
        youtube_url=metadata.get("youtube video", ""),
        language=metadata.get("language", "en"),
        caption_source=metadata.get("caption track", "Unknown caption source"),
        generated="unknown" if "unknown" in metadata.get("caption track", "").lower() else metadata.get("caption track", ""),
        source_family=(
            "Whisper Local"
            if any(marker in path.name.lower() for marker in ("whisper local", "whisper_local"))
            else "YouTube Captions"
        ),
        body="\n\n".join(paragraphs),
        source_file=path,
    )


def normalize_reference(match: re.Match[str]) -> str:
    book = re.sub(r"\s+", " ", match.group("book")).strip()
    chapter = match.group("chapter")
    verse = match.group("verse")
    direct = match.group("direct")
    if direct:
        compact = re.sub(r"\s+", "", direct).replace(".", ":")
        return f"{book} {compact}"
    if chapter and verse:
        # An earlier replace() here swapped a dash for the same dash and did nothing.
        compact_verse = re.sub(r"\s+", "", verse)
        return f"{book} {chapter}:{compact_verse}"
    return match.group(0)


def references_in(text: str) -> list[str]:
    return list(dict.fromkeys(normalize_reference(match) for match in REFERENCE_RE.finditer(text)))


CHAPTER_REFERENCE_RE = re.compile(
    rf"\b(?P<book>{BOOKS})\s+chapter\s+(?P<chapter>\d{{1,3}})\b", re.IGNORECASE
)
CHAPTER_MARKER_RE = re.compile(
    rf"\*\*(?P<book>{BOOKS})\s+(?P<chapter>\d{{1,3}})\*\*", re.IGNORECASE
)
VERSE_ONLY_RE = re.compile(r"\bverse\s+(?P<verse>\d{1,3}(?:\s*[-–]\s*\d{1,3})?)\b", re.IGNORECASE)
CHAPTER_ONLY_RE = re.compile(r"\bchapter\s+(?P<chapter>\d{1,3})\b", re.IGNORECASE)
BARE_VERSE_LABEL_RE = re.compile(r"^(?:(?:chapter\s+\d+\s*,?\s*)?verse\s+\d+(?:\s*[-–]\s*\d+)?)$", re.IGNORECASE)
INLINE_LEAD_IN_RE = re.compile(
    r"(?:let\s+us|let's)\s+(?:take\s+a\s+look\s+at|look\s+at|see|read|turn\s+to|move\s+on\s+to)\b"
    r"[^.?!:]*[.:]?\s*",
    re.IGNORECASE,
)
BOLD_REFERENCE_BODY_RE = re.compile(r"(?P<ref>\*\*[^*]+\*\*)\s+(?P<body>.+)$")


def chapter_reference_in(text: str) -> str | None:
    match = CHAPTER_REFERENCE_RE.search(text)
    if not match:
        return None
    book = re.sub(r"\s+", " ", match.group("book")).strip()
    return f"{book} {match.group('chapter')}"


def reference_mentions_in(text: str) -> set[str]:
    """Return full and chapter-only Bible references present in source text."""

    normalized = clean_text(text)
    mentions = set(references_in(normalized))
    for match in CHAPTER_REFERENCE_RE.finditer(normalized):
        book = re.sub(r"\s+", " ", match.group("book")).strip()
        mentions.add(f"{book} {match.group('chapter')}")
    for match in CHAPTER_MARKER_RE.finditer(text):
        book = re.sub(r"\s+", " ", match.group("book")).strip()
        mentions.add(f"{book} {match.group('chapter')}")
    return mentions


def compact_reference_mentions(references: set[str] | list[str]) -> list[str]:
    """Prefer a specific verse over its chapter-only parent in callouts."""

    values = set(references)
    return sorted(
        reference
        for reference in values
        if ":" in reference
        or not any(candidate.startswith(f"{reference}:") for candidate in values)
    )


def references_preserved(source_text: str, result_text: str) -> bool:
    """Allow a full verse citation to satisfy its chapter-only mention."""

    source_refs = reference_mentions_in(source_text)
    result_refs = reference_mentions_in(result_text)
    for reference in source_refs:
        if reference in result_refs:
            continue
        if ":" not in reference and any(
            candidate.startswith(f"{reference}:") for candidate in result_refs
        ):
            continue
        return False
    return True


def missing_reference_mentions(source_text: str, result_text: str) -> list[str]:
    """Return source citations not represented in the edited manuscript."""

    result_refs = reference_mentions_in(result_text)
    missing: list[str] = []
    for reference in sorted(reference_mentions_in(source_text)):
        if reference in result_refs:
            continue
        if ":" not in reference and any(
            candidate.startswith(f"{reference}:") for candidate in result_refs
        ):
            continue
        missing.append(reference)
    return missing


def _prose_tokens(text: str) -> list[str]:
    """Tokenize prose while excluding formatter-added headings and notices."""

    if "---" in text:
        text = text.split("---", 1)[1]
    text = text.split("## Scripture References Preserved", 1)[0]
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith(">") and re.match(r">\s*\*\*[^*]+\*\*\s*\[", stripped):
            continue
        lines.append(stripped)
    text = "\n".join(lines)
    text = re.sub(r"\[[^\]]*Reference cited;[^\]]*\]", "", text, flags=re.IGNORECASE)
    return [word.lower() for word in re.findall(r"[\w’'-]+", text)]


def source_token_alignment(source_text: str, result_text: str) -> tuple[set[str], set[str]]:
    source_words = set(_prose_tokens(source_text))
    result_words = set(_prose_tokens(result_text))
    return source_words, result_words


def token_retention(source_text: str, result_text: str) -> float:
    """Return source-token retention after approved deterministic cleanup.

    Scripture lead-ins and citation scaffolding are intentionally removed by
    ``format_scripture_blocks``. Compare against that deterministic baseline so
    the preservation guard measures teaching content, not editorial scaffolding.
    """

    baseline = compact_scripture_callouts(format_scripture_blocks(source_text))
    source_counts = Counter(_prose_tokens(baseline))
    result_counts = Counter(_prose_tokens(result_text))
    if not source_counts:
        return 1.0
    retained = sum(min(count, result_counts[token]) for token, count in source_counts.items())
    return retained / sum(source_counts.values())


def token_multiplicity_excess(source_text: str, result_text: str) -> dict[str, int]:
    """Return result-token copies beyond the deterministic source baseline."""

    baseline = compact_scripture_callouts(format_scripture_blocks(source_text))
    source_counts = Counter(_prose_tokens(baseline))
    result_counts = Counter(_prose_tokens(result_text))
    return {
        token: result_counts[token] - source_counts[token]
        for token in result_counts
        if result_counts[token] > source_counts[token]
    }


def ordered_token_alignment(source_text: str, result_text: str) -> bool:
    """Return whether result prose keeps the deterministic source order.

    The retention and multiplicity guards prove that the model kept the same
    words, but those checks alone still allow a meaning-changing permutation.
    Compare the result with the approved Scripture-callout baseline as an
    ordered subsequence; together with complete retention and no excess
    copies, this permits only approved deletions and formatting changes.
    """

    baseline = compact_scripture_callouts(format_scripture_blocks(source_text))
    source_tokens = _prose_tokens(baseline)
    result_tokens = _prose_tokens(result_text)
    cursor = 0
    for token in result_tokens:
        while cursor < len(source_tokens) and source_tokens[cursor] != token:
            cursor += 1
        if cursor == len(source_tokens):
            return False
        cursor += 1
    return True


def reference_context(text: str, current_book: str | None) -> tuple[str | None, str | None]:
    refs = references_in(text)
    if refs:
        reference = refs[0]
        chapter_part = reference.rsplit(" ", 1)[-1].split(":", 1)[0]
        return reference, f"{reference.rsplit(' ', 1)[0]} {chapter_part}"
    chapter = chapter_reference_in(text)
    if chapter:
        return chapter, chapter
    verse = VERSE_ONLY_RE.search(text)
    if verse and current_book:
        if re.search(r"\s\d+$", current_book):
            reference = f"{current_book}:{verse.group('verse')}"
        else:
            reference = f"{current_book} {verse.group('verse')}"
        return reference, current_book
    chapter_only = CHAPTER_ONLY_RE.search(text)
    if chapter_only and current_book:
        reference = f"{current_book.rsplit(' ', 1)[0]} {chapter_only.group('chapter')}" if re.search(r"\s\d+$", current_book) else f"{current_book} {chapter_only.group('chapter')}"
        return reference, reference
    return None, current_book


def strip_model_wrappers(text: str) -> str:
    text = ANSI_RE.sub("", text).strip()
    text = re.sub(r"^```(?:markdown|md)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    text = re.sub(r"^Here(?:'s| is) the polished manuscript:?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^Thinking.*?\n(?:.*\n){0,20}?\n", "", text, flags=re.IGNORECASE | re.DOTALL)
    text = MODEL_LABEL_RE.sub("", text)
    return text.strip()


def model_prompt(source: TranscriptSource) -> str:
    return f"""You are an expert theological editor and scribe.

Return ONLY the polished Markdown manuscript. Do not include analysis, a preface, or a code fence.

Preserve 100% of the supplied teaching: every argument, story, example, question, quotation,
illustration, and conclusion. Do not summarize, shorten, omit, or add doctrine. Perform surgical
cleanup only: correct grammar, obvious ASR typos, stutters, false starts, and filler words.

The main speaker is unlabeled. Use short readable paragraphs. Use H2 headings only for genuine
major topic shifts and H3 for explicit subtopics. Use bullets only when the speaker clearly
enumerates items. Do not invent a numbered outline. This is a single-speaker sermon, so do not
invent participant labels.

When the speaker cites a Bible reference or says “let us read,” “let us turn to,” or similar,
remove the conversational lead-in and format the reference as a bold blockquote. Preserve only
Scripture wording actually present in the supplied transcript; do not invent, fetch, or silently
substitute a translation. If a reference is named but no wording is spoken, write exactly:
> **Reference** [Reference cited; wording not spoken in this transcript.]

Keep the manuscript faithful to the supplied transcript. Do not add a summary, recap, or moral
that the speaker did not give.

TITLE: {source.title}

SUPPLIED TRANSCRIPT:
{source.body}
"""


def rewrite_with_local_model(source: TranscriptSource, model: str = DEFAULT_MODEL) -> str:
    proc = subprocess.run(
        ["ollama", "run", model, "--hidethinking", "--think=false", "--nowordwrap", "--keepalive", "10m"],
        input=model_prompt(source),
        text=True,
        capture_output=True,
        timeout=1200,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(proc.stderr[-500:] or "local manuscript model returned no output")
    result = strip_model_wrappers(proc.stdout)
    source_words = re.findall(r"\b[\w’'-]+\b", source.body)
    result_words = re.findall(r"\b[\w’'-]+\b", result)
    if len(result_words) < max(40, int(len(source_words) * 0.78)):
        raise RuntimeError(
            f"model output appears summarized ({len(result_words)} words from {len(source_words)} source words)"
        )
    if source_words and result_words:
        if source_words[0].lower() not in result.lower() and source_words[-1].lower() not in result.lower():
            raise RuntimeError("model output lost both source boundary words")
    source_tokens, result_tokens = source_token_alignment(source.body, result)
    invented_tokens = result_tokens - source_tokens
    if invented_tokens:
        sample = ", ".join(sorted(invented_tokens)[:12])
        raise RuntimeError(f"model output introduced non-source tokens: {sample}")
    retention = token_retention(source.body, result)
    if retention < MIN_MODEL_TOKEN_RETENTION:
        raise RuntimeError(
            f"model output omitted source prose ({retention:.1%} retained; "
            f"minimum {MIN_MODEL_TOKEN_RETENTION:.0%})"
        )
    excess = token_multiplicity_excess(source.body, result)
    if excess:
        sample = ", ".join(f"{token} (+{count})" for token, count in sorted(excess.items())[:12])
        raise RuntimeError(f"model output duplicated source prose: {sample}")
    if not ordered_token_alignment(source.body, result):
        raise RuntimeError("model output reordered source prose")
    source_counts = Counter(word.lower() for word in source_words)
    result_lower = [word.lower() for word in result_words]
    source_set = set(source_counts)
    common_words = sum((source_counts & Counter(result_lower)).values())
    novel_ratio = sum(1 for word in result_lower if word not in source_set) / max(1, len(result_lower))
    if common_words < int(len(source_words) * 0.78) or novel_ratio > 0.12:
        raise RuntimeError(
            f"model output has weak source alignment (common={common_words}/{len(source_words)}, novel={novel_ratio:.1%})"
        )
    if not references_preserved(source.body, result):
        missing = sorted(
            reference
            for reference in reference_mentions_in(source.body)
            if reference not in reference_mentions_in(result)
            and not (
                ":" not in reference
                and any(candidate.startswith(f"{reference}:") for candidate in reference_mentions_in(result))
            )
        )
        raise RuntimeError(f"model output dropped source Bible references: {', '.join(missing)}")
    return result


def split_sentences(text: str) -> list[str]:
    # Keep abbreviations and verse references together as far as practical.
    chunks = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"“])", text)
    return [chunk.strip() for chunk in chunks if chunk.strip()]


def insert_structural_headings(title: str, paragraphs: list[str]) -> list[str]:
    if any(paragraph.startswith("## ") for paragraph in paragraphs):
        if not any(paragraph.strip().lower() == "## opening and main theme" for paragraph in paragraphs):
            return ["## Opening and Main Theme", *paragraphs]
        return paragraphs
    if len(paragraphs) < 6:
        return ["## Opening and Main Theme", *paragraphs]
    first_cut = max(1, len(paragraphs) // 5)
    last_cut = max(first_cut + 1, len(paragraphs) - max(1, len(paragraphs) // 6))
    result: list[str] = ["## Opening and Main Theme"]
    for index, paragraph in enumerate(paragraphs):
        if index == first_cut:
            result.append("## The Main Teaching")
        if index == last_cut:
            result.append("## Final Exhortation")
        result.append(paragraph)
    return result


def format_scripture_blocks(markdown: str) -> str:
    blocks = [block.strip() for block in re.split(r"\n\s*\n", markdown) if block.strip()]
    output: list[str] = []
    current_book: str | None = None
    pending_reference: str | None = None
    pending_tail: str = ""
    skip_remaining = 0

    for index, block in enumerate(blocks):
        if skip_remaining:
            skip_remaining -= 1
            continue
        if block.startswith(">"):
            quote_lines = [line.strip().lstrip("> ").strip() for line in block.splitlines()]
            quote_text = clean_text(" ".join(quote_lines))
            explicit = re.match(r"\*\*(.+?)\*\*\s*(.*)$", quote_text)
            if explicit:
                reference, spoken = explicit.groups()
                normalized_refs = references_in(reference)
                reference = normalized_refs[0] if normalized_refs else reference.strip()
                spoken_empty = not spoken.strip().strip(chr(34))
                if spoken.strip().startswith("[Reference cited;") and output and output[-1].startswith(f"> **{reference}** \""):
                    continue
                lookahead = index + 1
                interstitial_headings: list[str] = []
                while lookahead < len(blocks) and blocks[lookahead].startswith("#"):
                    interstitial_headings.append(blocks[lookahead])
                    lookahead += 1
                if spoken_empty and lookahead < len(blocks) and blocks[lookahead].startswith(">"):
                    following = clean_text(" ".join(line.strip().lstrip("> ").strip() for line in blocks[lookahead].splitlines()))
                    output.append(f'> **{reference}** "{following.strip(chr(34))}"')
                    output.extend(interstitial_headings)
                    skip_remaining = lookahead - index
                elif spoken_empty and index + 1 < len(blocks):
                    following = clean_text(" ".join(line.strip() for line in blocks[index + 1].splitlines()))
                    if following and not following.startswith("#"):
                        output.append(f'> **{reference}** "{following.strip(chr(34))}"')
                        skip_remaining = 1
                elif spoken.strip().startswith("[Reference cited; wording follows") and index + 1 < len(blocks):
                    following = clean_text(" ".join(line.strip() for line in blocks[index + 1].splitlines()))
                    if following.startswith('"'):
                        output.append(f'> **{reference}** "{following.strip(chr(34))}"')
                        skip_remaining = 1
                else:
                    output.append(f'> **{reference}** "{spoken.strip().strip(chr(34))}"')
            elif pending_reference:
                if pending_tail:
                    output.append(pending_tail)
                output.append(f'> **{pending_reference}** "{quote_text.strip(chr(34))}"')
            else:
                output.append(f'> **Scripture continuation** "{quote_text.strip(chr(34))}"')
            pending_reference = None
            pending_tail = ""
            continue

        text = clean_text(" ".join(line.strip() for line in block.splitlines() if line.strip()))
        if not text:
            continue
        if BARE_VERSE_LABEL_RE.fullmatch(text):
            continue
        inline = BOLD_REFERENCE_BODY_RE.search(text)
        if inline:
            reference_text = inline.group("ref").strip("*")
            full_refs = references_in(reference_text)
            body = inline.group("body").strip()
            if full_refs and (text.startswith(inline.group("ref")) or body.startswith('"')):
                prefix = clean_text(text[: inline.start()])
                if prefix:
                    output.append(prefix)
                output.append(f'> **{full_refs[0]}** "{body.strip().strip(chr(34))}"')
                current_book = full_refs[0].rsplit(" ", 1)[0] + " " + full_refs[0].rsplit(" ", 1)[-1].split(":", 1)[0]
                continue
        reference, book = reference_context(text, current_book)
        current_book = book
        has_lead_in = bool(LEAD_IN_RE.match(re.sub(r"\*", "", text)))
        next_block_is_quote = index + 1 < len(blocks) and blocks[index + 1].startswith(">")
        if reference and has_lead_in and next_block_is_quote:
            match = CHAPTER_REFERENCE_RE.search(text) or REFERENCE_RE.search(text) or VERSE_ONLY_RE.search(text)
            pending_reference = reference
            pending_tail = clean_text(text[match.end():]).strip(" *.:;,-") if match else ""
            continue
        original_refs = references_in(text)
        original_mentions = compact_reference_mentions(reference_mentions_in(text))
        if INLINE_LEAD_IN_RE.search(text):
            stripped_inline = clean_text(INLINE_LEAD_IN_RE.sub("", text))
            # A colon inside ``Isaiah 46:10`` can leave the verse number
            # behind after the conversational lead-in is removed.
            stripped_inline = re.sub(r"^\d{1,3}[.:]\s*", "", stripped_inline)
            for inline_reference in original_mentions or original_refs or ([reference] if reference else []):
                if ":" not in inline_reference:
                    continue
                verse = inline_reference.rsplit(":", 1)[-1].split("-", 1)[0].strip()
                stripped_inline = re.sub(
                    rf"(?<!\d){re.escape(verse)}[.:]\s*(?=[A-Z0-9\"“])",
                    "",
                    stripped_inline,
                    count=1,
                )
            inline_references = original_mentions or original_refs or ([reference] if reference else [])
            if inline_references:
                output.append(
                    f'> **{"; ".join(inline_references)}** [Reference cited; wording follows in the transcript.]'
                )
                if stripped_inline:
                    output.append(stripped_inline)
                continue
            text = stripped_inline
            if not text:
                continue
        refs = references_in(text)
        mentions = compact_reference_mentions(reference_mentions_in(text))
        if reference and has_lead_in:
            stripped = LEAD_IN_RE.sub("", text)
            output.append(f"> **{reference}** [Reference cited; wording follows in the transcript.]")
            if stripped:
                output.append(stripped)
            continue
        if mentions and not block.startswith(("#", "- ", "* ")):
            output.append(text)
            output.append(f'> **{"; ".join(mentions)}** [Reference cited; wording follows in the transcript.]')
            continue
        output.append(text)
    return "\n\n".join(output).strip() + "\n"


def compact_scripture_callouts(markdown: str) -> str:
    """Remove redundant chapter parents when a specific verse is present."""

    lines: list[str] = []
    for line in markdown.splitlines():
        match = re.match(r"^(>\s*\*\*)([^*]+)(\*\*.*)$", line)
        if not match or ";" not in match.group(2):
            lines.append(line)
            continue
        references = [part.strip() for part in match.group(2).split(";") if part.strip()]
        compacted = [
            reference
            for reference in references
            if ":" in reference
            or not any(candidate.startswith(f"{reference}:") for candidate in references)
        ]
        lines.append(f"{match.group(1)}{'; '.join(compacted)}{match.group(3)}")
    return "\n".join(lines).rstrip() + "\n"


def format_lists(markdown: str) -> str:
    """Turn explicit First/Second/Finally runs into real Markdown bullets."""

    lines = markdown.splitlines()
    result: list[str] = []
    for line in lines:
        if line.startswith(("#", ">", "- ", "* ")) or not line.strip():
            result.append(line)
            continue
        if not re.match(r"^(?:First|Second|Third|Fourth|Fifth|Finally|Lastly)[,:]?\s", line):
            result.append(line)
            continue
        parts = re.split(r"(?=(?:First|Second|Third|Fourth|Fifth|Finally|Lastly)[,:]?\s)", line)
        parts = [part.strip() for part in parts if part.strip()]
        if len(parts) >= 2:
            for part in parts:
                result.append(f"- {part}")
        else:
            result.append(line)
    return "\n".join(result).strip() + "\n"


def normalize_edited_blocks(edited: str) -> list[str]:
    """Normalize prose while preserving headings, bullets, and blockquotes."""

    edited = ASR_STAGE_DIRECTION_RE.sub("", edited.replace(">>", " "))
    blocks: list[str] = []
    current: list[str] = []

    def flush() -> None:
        if not current:
            return
        plain = clean_text(" ".join(current))
        if plain:
            blocks.append(plain)
        current.clear()

    for raw_line in edited.splitlines():
        line = raw_line.strip()
        if not line:
            flush()
            continue
        if line.startswith(("#", ">", "- ", "* ")):
            flush()
            blocks.append(line)
        else:
            current.append(line)
    flush()
    return blocks


def build_manuscript(source: TranscriptSource, *, model: str | None = DEFAULT_MODEL, use_model: bool = True) -> str:
    if use_model and model:
        try:
            edited = rewrite_with_local_model(source, model)
        except Exception:
            edited = source.body
    else:
        edited = source.body
    # Remove model-invented duplicate title headings; the caller adds one.
    edited = MODEL_LABEL_RE.sub("", edited)
    edited = re.sub(r"^#\s+.+?$", "", edited, flags=re.MULTILINE).strip()
    edited = re.sub(
        rf"^##\s+{re.escape(source.title)}\s*$",
        "",
        edited,
        flags=re.MULTILINE | re.IGNORECASE,
    ).strip()
    blocks = normalize_edited_blocks(edited)
    structured = insert_structural_headings(source.title, blocks)
    markdown = "\n\n".join(structured)
    markdown = format_lists(markdown)
    markdown = format_scripture_blocks(markdown)
    markdown = compact_scripture_callouts(markdown)
    missing = missing_reference_mentions(source.body, markdown)
    if missing:
        # Keep every source citation visible even when a caption sentence
        # combines several references in a way the structural formatter
        # cannot safely split.  This is a provenance marker, not invented
        # Scripture wording.
        markdown += "\n\n## Scripture References Preserved\n\n"
        markdown += "\n\n".join(
            f"> **{reference}** [Reference cited; source wording is retained only where spoken.]"
            for reference in missing
        )
        markdown += "\n"
    header = [
        f"# {source.title}",
        "",
        "## Polished Manuscript",
        "",
        f"- **WATV Media page:** {source.source_page}",
        f"- **YouTube video:** {source.youtube_url}",
        f"- **Caption source:** {source.caption_source}",
        "- **Editorial note:** Teaching content is retained; filler and obvious transcription clutter are removed. Scripture wording is preserved only when spoken in the source transcript.",
        "",
        "---",
        "",
    ]
    return "\n".join(header) + markdown.lstrip()


def load_word_helpers():
    if not HELPER_PATH.exists():
        return None
    spec = importlib.util.spec_from_file_location("browser_shield_word_helpers", HELPER_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def parse_inline(paragraph: Any, text: str, wh: Any, *, size: float = 11) -> None:
    tokens = re.split(r"(\*\*.*?\*\*|\*.*?\*)", text)
    for token in tokens:
        if not token:
            continue
        if token.startswith("**") and token.endswith("**"):
            run = paragraph.add_run(token[2:-2])
            wh.set_font(run, size=size, bold=True)
        elif token.startswith("*") and token.endswith("*"):
            run = paragraph.add_run(token[1:-1])
            wh.set_font(run, size=size, italic=True)
        else:
            run = paragraph.add_run(token)
            wh.set_font(run, size=size)


def add_scripture(doc: Any, line: str, wh: Any) -> None:
    from docx.shared import Inches, Pt

    match = re.match(r'^>\s*\*\*(.+?)\*\*\s*(.*)$', line)
    if not match:
        paragraph = doc.add_paragraph(style="Callout")
        wh.shade(paragraph, wh.LIGHT_FILL)
        wh.set_paragraph_border(paragraph, "left", wh.GOLD, 12, 10)
        parse_inline(paragraph, line.lstrip("> "), wh, size=10.5)
        return
    ref, text = match.groups()
    paragraph = doc.add_paragraph(style="Callout")
    paragraph.paragraph_format.left_indent = Inches(0.2)
    paragraph.paragraph_format.right_indent = Inches(0.2)
    paragraph.paragraph_format.space_before = Pt(6)
    paragraph.paragraph_format.space_after = Pt(8)
    wh.shade(paragraph, "EAF1F8")
    wh.set_paragraph_border(paragraph, "left", wh.DARK_BLUE, 16, 10)
    run = paragraph.add_run(ref + "  ")
    wh.set_font(run, size=10.5, color=wh.DARK_BLUE, bold=True)
    run = paragraph.add_run(text)
    wh.set_font(run, size=10.5, italic=True)


def build_docx(source: TranscriptSource, markdown: str, output: Path) -> None:
    from docx import Document
    from docx.shared import Pt

    wh = load_word_helpers()
    if wh is None:
        raise RuntimeError(f"Missing reusable Word helpers: {HELPER_PATH}")
    document = Document()
    wh.configure_styles(document)
    wh.configure_section(document.sections[0])

    title = document.add_paragraph()
    title.paragraph_format.space_after = Pt(4)
    run = title.add_run(source.title)
    wh.set_font(run, size=24, color=wh.NAVY, bold=True)
    subtitle = document.add_paragraph()
    run = subtitle.add_run("Polished Manuscript")
    wh.set_font(run, size=12, color=wh.DARK_BLUE, italic=True)
    metadata = document.add_paragraph()
    metadata.paragraph_format.space_after = Pt(12)
    wh.set_font(metadata.add_run(f"Source: {source.youtube_url} • WATV page: {source.source_page}"), size=9, color=wh.MUTED)
    note = document.add_paragraph(style="Callout")
    wh.shade(note, wh.LIGHT_FILL)
    wh.set_paragraph_border(note, "left", wh.GOLD, 10, 10)
    wh.set_font(note.add_run("Editorial note: "), size=9, color=wh.GOLD, bold=True)
    wh.set_font(note.add_run("Teaching content is retained; filler and obvious transcription clutter are removed. Scripture wording is preserved only when spoken in the source transcript."), size=9, color=wh.MUTED)

    in_body = False
    for raw_line in markdown.splitlines():
        line = raw_line.strip()
        if line == "---":
            in_body = True
            continue
        if not in_body or not line:
            continue
        if line.startswith("# "):
            continue
        if line.startswith("## "):
            document.add_heading(line[3:].strip(), level=2)
        elif line.startswith("### "):
            document.add_heading(line[4:].strip(), level=3)
        elif line.startswith(">"):
            add_scripture(document, line, wh)
        elif line.startswith(("- ", "* ")):
            paragraph = document.add_paragraph(style="List Bullet")
            paragraph.paragraph_format.space_after = Pt(3)
            parse_inline(paragraph, line[2:].strip(), wh)
        else:
            paragraph = document.add_paragraph()
            paragraph.paragraph_format.space_after = Pt(6)
            paragraph.paragraph_format.line_spacing = 1.15
            parse_inline(paragraph, line, wh)
    document.core_properties.title = source.title[:240]
    document.core_properties.subject = "WATV Media sermon — polished manuscript"
    document.core_properties.author = "Browser Shield local manuscript pipeline"
    output.parent.mkdir(parents=True, exist_ok=True)
    document.save(output)


def _manuscript_names(source: TranscriptSource, suffix: str = "") -> tuple[str, str]:
    stem = f"{source.title}{suffix} - {source.source_family} - Polished Manuscript"
    return f"{stem}.md", f"{stem}.docx"


def _manuscript_paths(names: tuple[str, str]) -> tuple[Path, Path]:
    destination_dir = paths.site_directory(DEFAULT_DRIVE_SITE)
    return (
        destination_dir / paths.sanitize_filename(names[0]),
        destination_dir / paths.sanitize_filename(names[1]),
    )


def manuscript_output_identity_matches(source: TranscriptSource, names: tuple[str, str]) -> bool:
    md_path, docx_path = _manuscript_paths(names)
    if not all(path.is_file() and path.stat().st_size > 0 for path in (md_path, docx_path)):
        return False
    markdown = md_path.read_text(encoding="utf-8", errors="replace")
    if source.source_page and source.source_page not in markdown:
        return False
    if source.youtube_url and source.youtube_url not in markdown:
        return False
    docx_text = _docx_text(docx_path)
    return (
        (not source.source_page or source.source_page in docx_text)
        and (not source.youtube_url or source.youtube_url in docx_text)
    )


def manuscript_output_matches(source: TranscriptSource, names: tuple[str, str]) -> bool:
    """Verify identity and the key manuscript quality guards for resume."""

    if not manuscript_output_identity_matches(source, names):
        return False
    md_path, docx_path = _manuscript_paths(names)
    markdown = md_path.read_text(encoding="utf-8", errors="replace")
    docx_text = _docx_text(docx_path)
    required = ("## Polished Manuscript", "## Opening and Main Theme")
    if any(marker not in markdown for marker in required):
        return False
    if any(marker not in docx_text for marker in ("Polished Manuscript", "Opening and Main Theme")):
        return False
    if MODEL_LABEL_RE.search(markdown) or MALFORMED_MARKER_RE.search(markdown):
        return False
    preserved_section = markdown.split("## Scripture References Preserved", 1)
    if len(preserved_section) == 2 and "wording follows" in preserved_section[1]:
        return False
    if MODEL_LABEL_RE.search(docx_text) or MALFORMED_MARKER_RE.search(docx_text):
        return False
    if compact_scripture_callouts(markdown) != markdown:
        return False
    source_tokens, result_tokens = source_token_alignment(source.body, markdown)
    if result_tokens - source_tokens:
        return False
    if token_retention(source.body, markdown) < MIN_OUTPUT_TOKEN_RETENTION:
        return False
    if token_multiplicity_excess(source.body, markdown):
        return False
    if not ordered_token_alignment(source.body, markdown):
        return False
    return references_preserved(source.body, markdown)


def output_names(source: TranscriptSource) -> tuple[str, str]:
    base = _manuscript_names(source)
    if manuscript_output_matches(source, base):
        return base
    if manuscript_output_identity_matches(source, base):
        # Repair a malformed manuscript in place when it is clearly this
        # sermon; only a different page/video identity receives a suffix.
        return base
    destination_dir = paths.site_directory(DEFAULT_DRIVE_SITE)
    base_paths = [destination_dir / paths.sanitize_filename(name) for name in base]
    if not any(path.exists() for path in base_paths):
        return base
    suffix = f" - {source.youtube_url.rsplit('=', 1)[-1]}" if "=" in source.youtube_url else ""
    candidate = _manuscript_names(source, suffix) if suffix else base
    # A duplicate-title archive uses the stable video ID.  If that identity
    # already exists, rewrite it; otherwise create the candidate without
    # touching the other sermon’s title-only files.
    return candidate


def write_outputs(source: TranscriptSource, markdown: str) -> dict[str, str]:
    md_name, docx_name = output_names(source)
    md_path = paths.write_text(DEFAULT_DRIVE_SITE, md_name, markdown)
    docx_path = paths.write_via_temp(
        DEFAULT_DRIVE_SITE,
        docx_name,
        lambda temporary: build_docx(source, markdown, temporary),
    )
    return {"markdown": str(md_path), "docx": str(docx_path)}


def discover_sources(root: Path, family: str = "all") -> list[Path]:
    # Drive's trusted filename sanitizer converts spaces to underscores, so
    # the separator before the source family is rendered as ``_-_``.
    patterns = {
        "captions": ("*YouTube_Captions_-_Clean_Reading.md",),
        "whisper": ("*Whisper_Local_-_Clean_Reading.md",),
        "all": ("*YouTube_Captions_-_Clean_Reading.md", "*Whisper_Local_-_Clean_Reading.md"),
    }.get(family)
    if patterns is None:
        raise ValueError(f"Unknown source family: {family}")
    return sorted({path for pattern in patterns for path in root.glob(pattern)})


def write_manuscript_report(args: argparse.Namespace, files: list[Path], results: list[dict[str, Any]]) -> Path:
    report = {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "source_root": str(args.root),
        "model": None if args.no_model else args.model,
        "family": args.family,
        "requested": len(files),
        "completed": sum(1 for result in results if result.get("ok") and not result.get("skipped")),
        "skipped": sum(1 for result in results if result.get("skipped")),
        "failed": sum(1 for result in results if not result.get("ok")),
        "scripture_policy": "Preserve spoken wording; do not invent or silently insert unverified NIV text",
        "results": results,
    }
    report_name = (
        "WATV Media Sermon Polished Manuscript Batch Report - "
        f"{args.family.title()}.json"
    )
    return paths.write_text(
        DEFAULT_DRIVE_SITE,
        report_name,
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=paths.site_directory(DEFAULT_DRIVE_SITE))
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--no-model", action="store_true", help="Use deterministic formatting only")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--family", choices=("all", "captions", "whisper"), default="all")
    args = parser.parse_args(argv)
    files = discover_sources(args.root, args.family)
    if args.limit:
        files = files[: args.limit]
    if not files:
        print(json.dumps({"ok": False, "error": f"No clean-reading sources found in {args.root}"}))
        return 1
    results = []
    for source_path in files:
        source = parse_source(source_path)
        md_name, docx_name = output_names(source)
        destination_dir = paths.site_directory(DEFAULT_DRIVE_SITE)
        md_destination = destination_dir / paths.sanitize_filename(md_name)
        docx_destination = destination_dir / paths.sanitize_filename(docx_name)
        if args.resume and manuscript_output_matches(source, (md_name, docx_name)):
            results.append({"ok": True, "skipped": True, "title": source.title})
            write_manuscript_report(args, files, results)
            continue
        started = time.time()
        try:
            manuscript = build_manuscript(source, model=None if args.no_model else args.model, use_model=not args.no_model)
            outputs = write_outputs(source, manuscript)
            result = {"ok": True, "title": source.title, "seconds": round(time.time() - started, 1), "outputs": outputs}
            results.append(result)
            print(json.dumps({"status": "completed", **result}, ensure_ascii=False), flush=True)
            write_manuscript_report(args, files, results)
        except Exception as error:
            result = {"ok": False, "title": source.title, "error": str(error)}
            results.append(result)
            print(json.dumps({"status": "failed", **result}, ensure_ascii=False), flush=True)
            write_manuscript_report(args, files, results)
    report_path = write_manuscript_report(args, files, results)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["report_file"] = str(report_path)
    print(json.dumps({"ok": report["failed"] == 0, **report}, ensure_ascii=False, indent=2))
    return 0 if report["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
