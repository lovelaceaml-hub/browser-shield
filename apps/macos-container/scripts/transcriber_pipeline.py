#!/usr/bin/env python3
"""
Video Transcriber Pipeline script.
Downloads video/audio via yt-dlp, transcribes using mlx-whisper (or whisper fallback),
and generates dual transcript files (timestamped + clean reading) as .docx and .md.
"""

import sys
import os
import re
import argparse
import tempfile
from pathlib import Path
from typing import Dict, Any, List, Optional

import docx
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT

script_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(script_dir))
import cleaner

def sanitize_filename(name: str) -> str:
    """Sanitize title for use as a filesystem filename."""
    name = re.sub(r'[\\/*?:"<>|]', "", name)
    name = re.sub(r'\s+', "_", name)
    return name.strip("_") or "video_transcript"

def format_timestamp(seconds: float) -> str:
    """Format seconds float into [HH:MM:SS] string."""
    total_sec = int(seconds)
    hours = total_sec // 3600
    minutes = (total_sec % 3600) // 60
    secs = total_sec % 60
    if hours > 0:
        return f"[{hours:02d}:{minutes:02d}:{secs:02d}]"
    else:
        return f"[{minutes:02d}:{secs:02d}]"

def download_audio_yt_dlp(url: str, tmp_dir: str) -> Dict[str, Any]:
    """Download audio file using yt-dlp and extract metadata."""
    if os.path.exists(url) and os.path.isfile(url):
        return {
            "title": Path(url).stem,
            "uploader": "Local File",
            "duration": 0,
            "url": url,
            "site": "Local",
            "audio_file": url
        }

    if url == "mock" or url.startswith("mock:") or os.environ.get("MOCK_WHISPER") == "1":
        mock_file = os.path.join(tmp_dir, "mock_audio.mp3")
        with open(mock_file, "wb") as f:
            f.write(b"MOCK_AUDIO_DATA")
        return {
            "title": "Mock Test Video Transcript",
            "uploader": "Mock Uploader",
            "duration": 60,
            "url": url,
            "site": "MockSite",
            "audio_file": mock_file
        }

    import yt_dlp
    
    out_template = os.path.join(tmp_dir, "%(id)s.%(ext)s")
    ydl_opts = {
        'format': 'bestaudio/best',
        'outtmpl': out_template,
        'postprocessors': [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': '192',
        }],
        'quiet': True,
        'no_warnings': True,
    }
    
    target_url = url
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        try:
            info = ydl.extract_info(target_url, download=True)
        except Exception as err:
            # Fallback: extract embedded YouTube or m3u8/mp4 URLs from html
            print(f"Direct yt-dlp download failed ({err}), attempting embedded video extraction...", file=sys.stderr)
            embedded_url = None
            try:
                import urllib.request
                import ssl
                ctx = ssl._create_unverified_context()
                req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)'})
                with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
                    html = resp.read().decode('utf-8', errors='ignore')
                    yt_match = re.search(r'(https?://(?:www\.)?youtube\.com/(?:watch\?v=|embed/)[A-Za-z0-9_-]+)', html)
                    m3u8_match = re.search(r'(https?://[^\s"\'<>]+\.(?:m3u8|m4a|mp4)[^\s"\'<>]*)', html)
                    if yt_match:
                        embedded_url = yt_match.group(1)
                    elif m3u8_match:
                        embedded_url = m3u8_match.group(1)
            except Exception as e_parse:
                print(f"Embedded URL extraction failed: {e_parse}", file=sys.stderr)

            if embedded_url:
                print(f"Found embedded stream URL: {embedded_url}", file=sys.stderr)
                target_url = embedded_url
                info = ydl.extract_info(target_url, download=True)
            else:
                raise err

        title = info.get('title', 'Untitled Video')
        uploader = info.get('uploader', info.get('channel', 'Unknown Author'))
        duration = info.get('duration') or 0
        webpage_url = info.get('webpage_url', url)
        site = info.get('extractor_key', 'Video')
        
        vid_id = info.get('id')
        audio_file = os.path.join(tmp_dir, f"{vid_id}.mp3")
        if not os.path.exists(audio_file):
            files = list(Path(tmp_dir).glob("*.*"))
            if files:
                audio_file = str(files[0])
            else:
                raise FileNotFoundError("yt-dlp failed to create an audio download file.")
                
        return {
            "title": title,
            "uploader": uploader,
            "duration": duration,
            "url": webpage_url,
            "site": site,
            "audio_file": audio_file
        }

def transcribe_audio(audio_path: str, language: Optional[str] = None) -> List[Dict[str, Any]]:
    """Transcribe audio using mlx-whisper GPU acceleration with whisper fallback."""
    if audio_path == "mock" or os.environ.get("MOCK_WHISPER") == "1" or "mock" in audio_path:
        return [
            {"start": 0.0, "end": 12.0, "text": "Welcome to the Browser Shield video transcriber pipeline test."},
            {"start": 12.0, "end": 28.0, "text": "Um, you know, we filter Whisper hallucination loops and filler words automatically."},
            {"start": 28.0, "end": 45.0, "text": "Thank you for watching! Subtitles by Amara.org. Dual outputs are saved as timestamped and clean docx."}
        ]

    try:
        import mlx_whisper
        model_name = "mlx-community/whisper-small-mlx"
        if language == "ko":
            model_name = "mlx-community/whisper-medium-mlx"
        
        kwargs = {}
        if language and language != "auto":
            kwargs["language"] = language
            
        result = mlx_whisper.transcribe(audio_path, path_or_hf_repo=model_name, **kwargs)
        segments = result.get("segments", [])
        return [{
            "start": seg.get("start", 0.0),
            "end": seg.get("end", 0.0),
            "text": seg.get("text", "").strip()
        } for seg in segments]
    except Exception as e_mlx:
        print(f"mlx_whisper failed or not available ({e_mlx}), trying whisper fallback...", file=sys.stderr)
        
    try:
        import whisper
        model = whisper.load_model("small")
        kwargs = {}
        if language and language != "auto":
            kwargs["language"] = language
        result = model.transcribe(audio_path, **kwargs)
        segments = result.get("segments", [])
        return [{
            "start": seg.get("start", 0.0),
            "end": seg.get("end", 0.0),
            "text": seg.get("text", "").strip()
        } for seg in segments]
    except Exception as e_w:
        raise RuntimeError(f"Whisper transcription failed: {e_w}")

def generate_timestamped_docx(metadata: Dict[str, Any], segments: List[Dict[str, Any]], output_path: str):
    """Generate styled timestamped Word document (.docx)."""
    doc = docx.Document()
    
    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.LEFT
    r_title = p_title.add_run(metadata.get('title', 'Video Transcript'))
    r_title.font.name = 'Arial'
    r_title.font.size = Pt(22)
    r_title.font.bold = True
    r_title.font.color.rgb = RGBColor(0x11, 0x18, 0x27)
    
    p_sub = doc.add_paragraph()
    r_sub = p_sub.add_run("Timestamped Video Transcript")
    r_sub.font.name = 'Arial'
    r_sub.font.size = Pt(13)
    r_sub.font.italic = True
    r_sub.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)
    
    table = doc.add_table(rows=4, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    
    dur_sec = int(metadata.get('duration') or 0)
    dur_str = f"{dur_sec // 60}m {dur_sec % 60}s"

    rows_data = [
        ("Source URL:", metadata.get('url', '')),
        ("Author / Channel:", metadata.get('uploader', '')),
        ("Duration:", dur_str),
        ("Engine / Site:", f"{metadata.get('site', 'Web')} (Whisper Transcribed)")
    ]
    
    for idx, (label, val) in enumerate(rows_data):
        row = table.rows[idx]
        cell_lbl, cell_val = row.cells[0], row.cells[1]
        
        p0 = cell_lbl.paragraphs[0]
        r0 = p0.add_run(label)
        r0.font.bold = True
        r0.font.size = Pt(10)
        r0.font.color.rgb = RGBColor(0x37, 0x41, 0x51)
        
        p1 = cell_val.paragraphs[0]
        r1 = p1.add_run(val)
        r1.font.size = Pt(10)
        r1.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)

    doc.add_paragraph().paragraph_format.space_after = Pt(12)
    
    h2 = doc.add_heading(level=2)
    r_h2 = h2.add_run("Transcript Timeline")
    r_h2.font.name = 'Arial'
    r_h2.font.color.rgb = RGBColor(0x1E, 0x40, 0xAF)
    
    for seg in segments:
        ts_str = format_timestamp(seg.get("start", 0.0))
        text = seg.get("text", "").strip()
        if not text:
            continue
            
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(6)
        
        r_ts = p.add_run(f"{ts_str}  ")
        r_ts.font.name = 'Arial'
        r_ts.font.bold = True
        r_ts.font.size = Pt(10)
        r_ts.font.color.rgb = RGBColor(0x1E, 0x40, 0xAF)
        
        r_txt = p.add_run(text)
        r_txt.font.name = 'Calibri'
        r_txt.font.size = Pt(11)
        r_txt.font.color.rgb = RGBColor(0x11, 0x18, 0x27)
        
    doc.save(output_path)

def generate_clean_docx(metadata: Dict[str, Any], clean_paragraphs: List[str], output_path: str):
    """Generate clean reading Word document (.docx)."""
    doc = docx.Document()
    
    p_title = doc.add_paragraph()
    r_title = p_title.add_run(metadata.get('title', 'Clean Video Transcript'))
    r_title.font.name = 'Arial'
    r_title.font.size = Pt(22)
    r_title.font.bold = True
    r_title.font.color.rgb = RGBColor(0x11, 0x18, 0x27)
    
    p_sub = doc.add_paragraph()
    r_sub = p_sub.add_run("Clean Reading Edition (Hallucinations & Fillers Stripped)")
    r_sub.font.name = 'Arial'
    r_sub.font.size = Pt(13)
    r_sub.font.italic = True
    r_sub.font.color.rgb = RGBColor(0x05, 0x96, 0x69)
    
    p_meta = doc.add_paragraph()
    r_meta = p_meta.add_run(f"Source: {metadata.get('uploader')} • {metadata.get('url')}")
    r_meta.font.size = Pt(9.5)
    r_meta.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)
    p_meta.paragraph_format.space_after = Pt(18)
    
    for para_text in clean_paragraphs:
        if not para_text.strip():
            continue
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(10)
        p.paragraph_format.line_spacing = 1.15
        
        r_txt = p.add_run(para_text)
        r_txt.font.name = 'Calibri'
        r_txt.font.size = Pt(11.5)
        r_txt.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)
        
    doc.save(output_path)

def generate_clean_md(metadata: Dict[str, Any], clean_paragraphs: List[str], output_path: str):
    """Generate Markdown representation of clean reading transcript."""
    lines = [
        f"# {metadata.get('title', 'Clean Video Transcript')}",
        "",
        f"**Source:** [{metadata.get('uploader', 'Source')}]({metadata.get('url', '')})  ",
        f"**Edition:** Clean Reading (Hallucinations & Fillers Filtered)  ",
        "",
        "---",
        ""
    ]
    for para in clean_paragraphs:
        if para.strip():
            lines.append(para.strip())
            lines.append("")
            
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

def run_transcription_pipeline(
    url: str,
    audio_only: bool = True,
    language: Optional[str] = None,
    output_dir: Optional[str] = None
) -> Dict[str, Any]:
    """Execute complete download, transcription, cleaning, and dual docx/md generation pipeline."""
    if not output_dir:
        drive_root = os.path.expanduser("~/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My Drive/Anthony Mac Storage/Browser Shield")
        if os.path.exists(os.path.dirname(drive_root)):
            output_dir = os.path.join(drive_root, "Video Transcripts")
        else:
            output_dir = os.path.expanduser("~/Documents/Video Transcripts")
    
    os.makedirs(output_dir, exist_ok=True)
    
    with tempfile.TemporaryDirectory() as tmp_dir:
        meta = download_audio_yt_dlp(url, tmp_dir)
        raw_segments = transcribe_audio(meta["audio_file"], language=language)
        cleaned_segs = cleaner.clean_segments(raw_segments)
        clean_paras = cleaner.merge_into_paragraphs(cleaned_segs)
        
        safe_title = sanitize_filename(meta["title"])
        ts_docx_path = os.path.join(output_dir, f"{safe_title}_timestamped.docx")
        cl_docx_path = os.path.join(output_dir, f"{safe_title}_clean.docx")
        cl_md_path = os.path.join(output_dir, f"{safe_title}_clean.md")
        
        generate_timestamped_docx(meta, raw_segments, ts_docx_path)
        generate_clean_docx(meta, clean_paras, cl_docx_path)
        generate_clean_md(meta, clean_paras, cl_md_path)
        
        return {
            "ok": True,
            "title": meta["title"],
            "url": meta["url"],
            "uploader": meta["uploader"],
            "duration": meta["duration"],
            "timestamped_docx": ts_docx_path,
            "clean_docx": cl_docx_path,
            "clean_md": cl_md_path,
            "segments_count": len(raw_segments)
        }

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Browser Shield Video Transcriber Pipeline")
    parser.add_argument("url", help="URL of video to transcribe")
    parser.add_argument("--audio-only", action="store_true", default=True, help="Download audio only")
    parser.add_argument("--language", default=None, help="Language code override (e.g., en, ko)")
    parser.add_argument("--out", default=None, help="Output directory path")
    
    args = parser.parse_args()
    try:
        res = run_transcription_pipeline(
            url=args.url,
            audio_only=args.audio_only,
            language=args.language,
            output_dir=args.out
        )
        print(f"SUCCESS: {res['title']}")
        print(f"Timestamped docx: {res['timestamped_docx']}")
        print(f"Clean docx: {res['clean_docx']}")
        print(f"Clean md: {res['clean_md']}")
    except Exception as err:
        print(f"ERROR: {err}", file=sys.stderr)
        sys.exit(1)
