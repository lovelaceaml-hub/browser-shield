#!/usr/bin/env python3
"""
Empirical Challenge Harness for Worker M2 Iteration 2 Python Backend Suite.
Tests cleaner.py, transcriber_pipeline.py, build_master_volume.py, and server.py.
"""

import os
import sys
import tempfile
import docx
from pathlib import Path

# Add project scripts to path
PROJECT_ROOT = Path("/Users/anthony/Projects/browser-shield")
SCRIPTS_DIR = PROJECT_ROOT / "apps" / "macos-container" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import cleaner
import transcriber_pipeline
import build_master_volume

def test_cleaner_hallucination_overbroad():
    print("--- Test 1: Cleaner Hallucination Overbroad Regex ---")
    text = "Thank you for watching this presentation. Today we will discuss quantum physics, high performance algorithms, and modern backend architecture."
    cleaned = cleaner.remove_hallucinations(text)
    print(f"Original: '{text}'")
    print(f"Cleaned : '{cleaned}'")
    if cleaned != text:
        print("FAIL: remove_hallucinations stripped legitimate content after trigger phrase!")
        return False
    return True

def test_cleaner_filler_corruption():
    print("\n--- Test 2: Cleaner Filler Regex Sentence Corruption ---")
    test_cases = [
        "Do you know if the server is running?",
        "Everything you know is wrong.",
        "Ah, the result is good."
    ]
    all_passed = True
    for text in test_cases:
        cleaned = cleaner.remove_fillers(text)
        print(f"Original: '{text}'")
        print(f"Cleaned : '{cleaned}'")
        if "you know" in text and "you know" not in cleaned:
            print(f"FAIL: remove_fillers corrupted legitimate phrase '{text}' -> '{cleaned}'")
            all_passed = False
    return all_passed

def test_transcriber_duration_none_crash():
    print("\n--- Test 3: Transcriber Duration None Handling ---")
    metadata = {
        "title": "Live Stream Test",
        "uploader": "Tester",
        "duration": None,
        "url": "https://example.com/live",
        "site": "YouTube"
    }
    segments = [{"start": 0.0, "end": 5.0, "text": "Hello world"}]
    with tempfile.TemporaryDirectory() as tmp_dir:
        out_path = os.path.join(tmp_dir, "test_ts.docx")
        try:
            transcriber_pipeline.generate_timestamped_docx(metadata, segments, out_path)
            print("PASS: generate_timestamped_docx handled duration=None without crashing.")
            return True
        except Exception as e:
            print(f"FAIL: generate_timestamped_docx crashed with exception: {e}")
            return False

def test_master_volume_container_html_flattening():
    print("\n--- Test 4: Master Volume Container HTML Flattening ---")
    html_sample = (
        "<div>"
        "<h1>Article Main Title</h1>"
        "<p>First paragraph with details.</p>"
        "<h2>Subsection</h2>"
        "<p>Second paragraph with details.</p>"
        "<ul><li>Item 1</li><li>Item 2</li></ul>"
        "</div>"
    )
    doc = docx.Document()
    build_master_volume.parse_html_to_docx(doc, html_sample)
    
    print(f"Paragraphs count in doc: {len(doc.paragraphs)}")
    for idx, p in enumerate(doc.paragraphs):
        print(f"Paragraph {idx}: style='{p.style.name}', text='{p.text[:60]}...'")
        
    headings = [p for p in doc.paragraphs if p.style.name.startswith("Heading")]
    print(f"Headings found: {len(headings)}")
    if len(headings) == 0:
        print("FAIL: Container-wrapped HTML (<div>...</div>) lost all heading structure!")
        return False
    return True

def test_dual_transcripts_generation():
    print("\n--- Test 5: Dual Transcripts Generation & TOC Verification ---")
    with tempfile.TemporaryDirectory() as tmp_dir:
        res = transcriber_pipeline.run_transcription_pipeline(
            url="mock",
            output_dir=tmp_dir
        )
        print(f"Pipeline Result: {res}")
        ts_exists = os.path.exists(res["timestamped_docx"])
        cl_docx_exists = os.path.exists(res["clean_docx"])
        cl_md_exists = os.path.exists(res["clean_md"])
        print(f"Timestamped docx exists: {ts_exists}")
        print(f"Clean docx exists: {cl_docx_exists}")
        print(f"Clean md exists: {cl_md_exists}")
        
        if not (ts_exists and cl_docx_exists and cl_md_exists):
            print("FAIL: Missing one of the output files!")
            return False
            
        # Inspect contents of timestamped docx
        doc_ts = docx.Document(res["timestamped_docx"])
        print(f"Timestamped docx paragraph count: {len(doc_ts.paragraphs)}")
        
        # Inspect clean docx
        doc_cl = docx.Document(res["clean_docx"])
        print(f"Clean docx paragraph count: {len(doc_cl.paragraphs)}")
        
        return True

def test_master_volume_compilation_and_toc():
    print("\n--- Test 6: Master Volume Compilation & TOC Field ---")
    articles = [
        {
            "title": "Quantum Computing 101",
            "url": "https://example.com/qc",
            "domain": "example.com",
            "capturedAt": "2026-08-07 10:00:00",
            "content": "<h1>Introduction</h1><p>Quantum computing relies on qubits.</p>"
        },
        {
            "title": "Browser Sovereignty",
            "url": "https://example.com/sovereignty",
            "domain": "example.com",
            "capturedAt": "2026-08-07 11:00:00",
            "content": "<h1>Overview</h1><p>Browser Shield provides web sovereignty.</p>"
        }
    ]
    with tempfile.TemporaryDirectory() as tmp_dir:
        out_docx = os.path.join(tmp_dir, "master_test.docx")
        build_master_volume.build_master_volume_docx(articles, out_docx)
        print(f"Master volume built at: {out_docx}")
        
        doc = docx.Document(out_docx)
        print(f"Master volume paragraph count: {len(doc.paragraphs)}")
        
        # Check TOC XML field
        has_toc = False
        for p in doc.paragraphs:
            if 'w:fldSimple' in p._p.xml and 'TOC' in p._p.xml:
                has_toc = True
                break
        print(f"Contains TOC XML field: {has_toc}")
        
        headings = [p.text for p in doc.paragraphs if p.style.name.startswith("Heading")]
        print(f"Headings in document: {headings}")
        
        return has_toc

if __name__ == "__main__":
    results = {}
    results["test1_hallucination"] = test_cleaner_hallucination_overbroad()
    results["test2_filler"] = test_cleaner_filler_corruption()
    results["test3_duration_none"] = test_transcriber_duration_none_crash()
    results["test4_html_container"] = test_master_volume_container_html_flattening()
    results["test5_dual_transcripts"] = test_dual_transcripts_generation()
    results["test6_master_toc"] = test_master_volume_compilation_and_toc()
    
    print("\n================ SUMMARY ================")
    for k, v in results.items():
        print(f"{k}: {'PASS' if v else 'FAIL'}")
