#!/usr/bin/env python3
"""
Adversarial Stress Test Suite for Whisper cleaner.py
Tests cleaner logic against extreme repetition, empty inputs, unicode, special chars,
hallucination pattern over-matching, filler edge cases, and paragraph merging boundary conditions.
"""

import sys
import os
import json
from pathlib import Path

# Add python scripts path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "macos-container" / "scripts"))
import cleaner

def run_cleaner_tests():
    results = []

    def log_test(name, passed, details):
        results.append({
            "test": name,
            "passed": passed,
            "details": details
        })
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {name}: {details}")

    print("=== RUNNING WHISPER CLEANER STRESS TESTS ===")

    # Test 1: Empty and None inputs
    try:
        t1 = cleaner.clean_text("") == ""
        t2 = cleaner.clean_text(None) == ""
        t3 = cleaner.clean_segments([]) == []
        t4 = cleaner.merge_into_paragraphs([]) == []
        log_test("Empty and None Inputs", t1 and t2 and t3 and t4, f"empty inputs handled gracefully")
    except Exception as e:
        log_test("Empty and None Inputs", False, f"Exception raised: {e}")

    # Test 2: Hallucination pattern over-matching (Truncation bug)
    try:
        input_text = "Thank you for watching this presentation on climate change where we analyzed 50 papers."
        cleaned = cleaner.remove_hallucinations(input_text)
        # Check if content after "watching" was destroyed
        destroyed = "climate change" not in cleaned
        log_test("Hallucination Over-matching Truncation", not destroyed, 
                 f"Input: '{input_text}' -> Output: '{cleaned}'. Content destroyed: {destroyed}")
    except Exception as e:
        log_test("Hallucination Over-matching Truncation", False, f"Exception: {e}")

    # Test 3: 1-sentence repetition loop vs 2-sentence alternating repetition loop
    try:
        single_loop = "Hello world. Hello world. Hello world."
        cleaned_single = cleaner.deduplicate_repeats(single_loop)
        single_passed = cleaned_single == "Hello world."

        alt_loop = "Please subscribe to the channel. Thank you for watching. Please subscribe to the channel. Thank you for watching."
        cleaned_alt = cleaner.deduplicate_repeats(alt_loop)
        # 2-sentence loop test: Does deduplicate_repeats detect alternating sentence loops?
        alt_passed = cleaned_alt.count("Please subscribe") == 1
        log_test("Repetition Loop Detection (1-sent vs 2-sent loop)", single_passed and alt_passed,
                 f"Single loop output: '{cleaned_single}' (pass={single_passed}). Alt 2-sent loop output: '{cleaned_alt}' (pass={alt_passed})")
    except Exception as e:
        log_test("Repetition Loop Detection", False, f"Exception: {e}")

    # Test 4: Repetition without sentence punctuation
    try:
        no_punct_loop = "subscribe now subscribe now subscribe now"
        cleaned_np = cleaner.deduplicate_repeats(no_punct_loop)
        np_passed = cleaned_np == "subscribe now"
        log_test("Repetition Without Punctuation", np_passed,
                 f"Input: '{no_punct_loop}' -> Output: '{cleaned_np}'")
    except Exception as e:
        log_test("Repetition Without Punctuation", False, f"Exception: {e}")

    # Test 5: Filler words and trailing punctuation artifacts
    try:
        filler_input = "I think so, um."
        cleaned_filler = cleaner.remove_fillers(filler_input)
        # Check if trailing ", ." or invalid punctuation artifact remains
        has_punctuation_artifact = ", ." in cleaned_filler or cleaned_filler.endswith(" ,") or cleaned_filler.endswith(" .")
        log_test("Filler Removal Punctuation Artifacts", not has_punctuation_artifact,
                 f"Input: '{filler_input}' -> Output: '{cleaned_filler}'. Artifact present: {has_punctuation_artifact}")
    except Exception as e:
        log_test("Filler Removal Punctuation Artifacts", False, f"Exception: {e}")

    # Test 6: Filler word false positives inside actual words (e.g. "summer", "hum", "brother")
    try:
        word_input = "In the summer we heard a hum from the brother."
        cleaned_words = cleaner.remove_fillers(word_input)
        words_intact = "summer" in cleaned_words and "hum" in cleaned_words and "brother" in cleaned_words
        log_test("Filler Word Word-Boundary Safety", words_intact,
                 f"Input: '{word_input}' -> Output: '{cleaned_words}'")
    except Exception as e:
        log_test("Filler Word Word-Boundary Safety", False, f"Exception: {e}")

    # Test 7: Unicode, Emoji, and Korean/Multilingual Transcripts
    try:
        unicode_input = "안녕하세요 🎉, um, 이것은 테스트입니다! Thank you for watching!"
        cleaned_unicode = cleaner.clean_text(unicode_input)
        unicode_passed = "안녕하세요 🎉" in cleaned_unicode and "이것은 테스트입니다!" in cleaned_unicode and "um" not in cleaned_unicode.lower()
        log_test("Multilingual & Emoji Clean Text", unicode_passed,
                 f"Input: '{unicode_input}' -> Output: '{cleaned_unicode}'")
    except Exception as e:
        log_test("Multilingual & Emoji Clean Text", False, f"Exception: {e}")

    # Test 8: Zero duration / missing timestamps in merge_into_paragraphs
    try:
        segs_zero_time = [
            {"start": 0.0, "end": 0.0, "text": "First sentence."},
            {"start": 0.0, "end": 0.0, "text": "Second sentence."},
            {"start": 0.0, "end": 0.0, "text": "Third sentence."},
            {"start": 0.0, "end": 0.0, "text": "Fourth sentence."}
        ]
        paras = cleaner.merge_into_paragraphs(segs_zero_time, target_duration_sec=30.0)
        # Check paragraph distribution
        log_test("Zero Duration Segment Paragraph Merging", len(paras) > 0,
                 f"Produced {len(paras)} paragraphs: {paras}")
    except Exception as e:
        log_test("Zero Duration Segment Paragraph Merging", False, f"Exception: {e}")

    return results

if __name__ == "__main__":
    res = run_cleaner_tests()
    all_passed = all(r["passed"] for r in res)
    sys.exit(0 if all_passed else 1)
