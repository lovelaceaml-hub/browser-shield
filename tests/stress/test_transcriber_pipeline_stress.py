#!/usr/bin/env python3
"""
Adversarial Stress Test Suite for transcriber_pipeline.py
Tests video transcriber pipeline against mock and edge case inputs, output path creation,
timestamp formatting boundaries, and integration with cleaner module.
"""

import sys
from pathlib import Path
import os
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "macos-container" / "scripts"))
import transcriber_pipeline

def run_pipeline_tests():
    results = []

    def log_test(name, passed, details):
        results.append({
            "test": name,
            "passed": passed,
            "details": details
        })
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {name}: {details}")

    print("=== RUNNING TRANSCRIBER PIPELINE STRESS TESTS ===")

    tmp_dir = tempfile.mkdtemp(prefix="bs_transcriber_stress_")

    # Test 1: Timestamp Formatting (hours, minutes, seconds, zero, high values)
    try:
        ts0 = transcriber_pipeline.format_timestamp(0.0) == "[00:00]"
        ts1 = transcriber_pipeline.format_timestamp(65.4) == "[01:05]"
        ts2 = transcriber_pipeline.format_timestamp(3665.8) == "[01:01:05]"
        ts_passed = ts0 and ts1 and ts2
        log_test("Timestamp Formatting", ts_passed,
                 f"0s: {transcriber_pipeline.format_timestamp(0)}, 65s: {transcriber_pipeline.format_timestamp(65)}, 3665s: {transcriber_pipeline.format_timestamp(3665)}")
    except Exception as e:
        log_test("Timestamp Formatting", False, f"Exception: {e}")

    # Test 2: Full Mock Pipeline Run (Generating dual docx and clean md)
    try:
        os.environ["MOCK_WHISPER"] = "1"
        res = transcriber_pipeline.run_transcription_pipeline(
            url="mock:test_video_123",
            audio_only=True,
            output_dir=tmp_dir
        )
        ts_exists = os.path.exists(res["timestamped_docx"])
        cl_docx_exists = os.path.exists(res["clean_docx"])
        cl_md_exists = os.path.exists(res["clean_md"])
        pipeline_passed = res.get("ok") and ts_exists and cl_docx_exists and cl_md_exists
        log_test("Full Mock Pipeline Execution & Dual Outputs", pipeline_passed,
                 f"Generated files: ts_docx={ts_exists}, cl_docx={cl_docx_exists}, cl_md={cl_md_exists}")
    except Exception as e:
        log_test("Full Mock Pipeline Execution & Dual Outputs", False, f"Exception: {e}")

    # Test 3: Extremely long title filename sanitization
    try:
        long_title = "A " * 200 + "Very Long Video Title"
        sanitized = transcriber_pipeline.sanitize_filename(long_title)
        # Check if sanitized filename is within safe filesystem length (< 255 chars)
        safe_len = len(sanitized) <= 255
        log_test("Sanitize Extremely Long Title Filename", safe_len,
                 f"Sanitized length: {len(sanitized)} chars")
    except Exception as e:
        log_test("Sanitize Extremely Long Title Filename", False, f"Exception: {e}")

    return results

if __name__ == "__main__":
    res = run_pipeline_tests()
    all_passed = all(r["passed"] for r in res)
    sys.exit(0 if all_passed else 1)
