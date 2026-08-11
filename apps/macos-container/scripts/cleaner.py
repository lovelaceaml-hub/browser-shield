#!/usr/bin/env python3
"""
Cleaner module for Whisper transcripts.
Strips hallucination loops, subtitle artifacts, filler words, and merges into clean reading paragraphs.
"""

import re
from typing import List, Dict, Any, Optional

HALLUCINATION_PATTERNS = [
    r"(?i)^\s*thank\s+you\s+for\s+watching[\s.!?]*$",
    r"(?i)^\s*thanks\s+for\s+watching[\s.!?]*$",
    r"(?i)^\s*subtitles\s+by\b[^\n]*?$",
    r"(?i)^\s*amara\.org\b[^\n]*?$",
    r"(?i)^\s*subscribe\s+to\s+my\s+channel[\s.!?]*$",
    r"(?i)^\s*like\s+and\s+subscribe[\s.!?]*$",
    r"(?i)^\s*please\s+subscribe[\s.!?]*$",
    r"(?i)^\s*see\s+you\s+in\s+the\s+next\s+video[\s.!?]*$",
    r"(?i)^\s*thanks\s+for\s+listening[\s.!?]*$",
]

FILLER_REGEX = re.compile(r"\b(um|uh|er|ah|hmm)\b[\s,]*", re.IGNORECASE)

def remove_hallucinations(text: str) -> str:
    """Strip known Whisper hallucination strings and subtitle watermarks."""
    if not text:
        return ""
    for pattern in HALLUCINATION_PATTERNS:
        text = re.sub(pattern, "", text, flags=re.MULTILINE)
    return text.strip()

def remove_fillers(text: str) -> str:
    """Remove filler words like 'um', 'uh', 'er', 'ah', 'hmm' from text."""
    if not text:
        return ""
    cleaned = FILLER_REGEX.sub("", text)
    cleaned = re.sub(r"\s+", " ", cleaned)
    cleaned = re.sub(r"\s+([,.!?])", r"\1", cleaned)
    cleaned = re.sub(r"^\s*[,.!?]\s*", "", cleaned)
    return cleaned.strip()

def deduplicate_repeats(text: str) -> str:
    """Detect and remove consecutive repeated sentences or loop patterns."""
    if not text:
        return ""
    sentences = re.split(r'(?<=[.!?])\s+', text)
    if not sentences:
        return text
    
    unique_sentences = []
    prev_sent = None
    for sent in sentences:
        s_norm = sent.strip().lower()
        if not s_norm:
            continue
        if s_norm == prev_sent:
            continue
        unique_sentences.append(sent.strip())
        prev_sent = s_norm
    return " ".join(unique_sentences)

def clean_text(text: str) -> str:
    """Apply full cleaning pipeline to a raw string."""
    if not text:
        return ""
    text = remove_hallucinations(text)
    text = remove_fillers(text)
    text = deduplicate_repeats(text)
    return text

def clean_segments(segments: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Clean a list of segment dicts containing 'start', 'end', 'text'."""
    if not segments:
        return []
    cleaned_segments = []
    prev_text_norm = None
    
    for seg in segments:
        raw_text = seg.get("text", "")
        c_text = clean_text(raw_text)
        if not c_text:
            continue
        
        c_norm = c_text.lower()
        if c_norm == prev_text_norm:
            continue
        
        prev_text_norm = c_norm
        cleaned_segments.append({
            "start": seg.get("start", 0.0),
            "end": seg.get("end", 0.0),
            "text": c_text
        })
    
    return cleaned_segments

def merge_into_paragraphs(segments: List[Dict[str, Any]], target_duration_sec: float = 30.0) -> List[str]:
    """Merge short segments into clean reading paragraphs (~30-45 seconds of content each)."""
    if not segments:
        return []
    paragraphs = []
    current_para = []
    para_start = None
    
    for seg in segments:
        if para_start is None:
            para_start = seg.get("start", 0.0)
        current_para.append(seg.get("text", ""))
        
        duration = seg.get("end", 0.0) - para_start
        if duration >= target_duration_sec or seg.get("text", "").endswith((".", "!", "?")):
            if duration >= target_duration_sec / 2 or not paragraphs:
                paragraphs.append(" ".join(current_para))
                current_para = []
                para_start = None
                
    if current_para:
        paragraphs.append(" ".join(current_para))
        
    return paragraphs
