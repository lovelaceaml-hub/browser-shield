#!/usr/bin/env python3
"""
Adversarial Stress Test Suite for build_master_volume.py
Tests Master Volume Handbook compiler against missing fields, non-dict items, nested HTML structures,
extremely long articles, illegal XML characters, and filesystem output boundaries.
"""

import sys
import os
import json
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "macos-container" / "scripts"))
import build_master_volume

def run_compiler_tests():
    results = []

    def log_test(name, passed, details):
        results.append({
            "test": name,
            "passed": passed,
            "details": details
        })
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {name}: {details}")

    print("=== RUNNING MASTER VOLUME COMPILER STRESS TESTS ===")

    tmp_dir = tempfile.mkdtemp(prefix="bs_compiler_stress_")

    # Test 1: Missing metadata fields (None values for title, domain, capturedAt)
    try:
        out_file = os.path.join(tmp_dir, "missing_fields.docx")
        articles = [
            {
                "title": None,
                "domain": None,
                "capturedAt": None,
                "url": None,
                "content": "<p>Article with None metadata fields.</p>"
            }
        ]
        build_master_volume.compile_articles(articles, out_file)
        log_test("Missing Metadata Fields (None values)", True, f"Successfully created {out_file}")
    except Exception as e:
        log_test("Missing Metadata Fields (None values)", False, f"Exception raised: {e}")

    # Test 2: Non-dict article items in list (e.g. string or None)
    try:
        out_file = os.path.join(tmp_dir, "invalid_item.docx")
        articles = ["Just a string article", None]
        build_master_volume.compile_articles(articles, out_file)
        log_test("Non-Dict Article Items", True, f"Handled non-dict items")
    except Exception as e:
        log_test("Non-Dict Article Items", False, f"Exception raised: {e}")

    # Test 3: Nested HTML containers (div / article tag wrapping content)
    try:
        out_file = os.path.join(tmp_dir, "nested_html.docx")
        articles = [
            {
                "title": "Nested Container Test",
                "domain": "example.com",
                "content_html": "<div><h1>Nested Header 1</h1><p>Paragraph 1 inside div</p><h2>Nested Header 2</h2><p>Paragraph 2 inside div</p></div>"
            }
        ]
        build_master_volume.compile_articles(articles, out_file)
        
        import docx
        doc = docx.Document(out_file)
        
        # Check if the nested headers inside the article div were parsed into separate elements
        # If div was flattened, text "Nested Header 1Paragraph 1 inside div..." is glued together
        body_text_blocks = [p.text for p in doc.paragraphs if "Nested Header" in p.text or "Paragraph 1 inside div" in p.text]
        properly_split = len(body_text_blocks) >= 4
        
        log_test("Nested HTML Container Parsing (div/article)", properly_split,
                 f"Body text blocks count: {len(body_text_blocks)}, Content blocks: {body_text_blocks}")
    except Exception as e:
        log_test("Nested HTML Container Parsing (div/article)", False, f"Exception: {e}")

    # Test 4: Extremely long article (1,000 paragraphs)
    try:
        out_file = os.path.join(tmp_dir, "long_article.docx")
        long_paragraphs = "".join([f"<p>Paragraph {i}: " + ("lorem ipsum " * 20) + "</p>" for i in range(1000)])
        articles = [
            {
                "title": "Extremely Long Handbook Volume",
                "domain": "test.org",
                "content_html": long_paragraphs
            }
        ]
        build_master_volume.compile_articles(articles, out_file)
        log_test("Extremely Long Article Compilation (1000 paras)", os.path.exists(out_file),
                 f"Docx file size: {os.path.getsize(out_file)} bytes")
    except Exception as e:
        log_test("Extremely Long Article Compilation (1000 paras)", False, f"Exception: {e}")

    # Test 5: Illegal XML / Control Characters in Title & Content (\x00, \x0b, \x0c, \x1f)
    try:
        out_file = os.path.join(tmp_dir, "control_chars.docx")
        articles = [
            {
                "title": "Title with Null \x00 and Vertical Tab \x0b",
                "domain": "control.org",
                "content": "<p>Content with \x00 null byte and \x1f unit separator.</p>"
            }
        ]
        build_master_volume.compile_articles(articles, out_file)
        log_test("Illegal XML Control Characters", os.path.exists(out_file),
                 f"Docx file size: {os.path.getsize(out_file)} bytes")
    except Exception as e:
        log_test("Illegal XML Control Characters", False, f"Exception: {e}")

    # Test 6: Special Characters in Filename Sanitization
    try:
        bad_name = "   /../*?::|<<>>  My Master Volume Title!!  "
        clean_name = build_master_volume.sanitize_filename(bad_name)
        valid_filename = clean_name != "" and "/" not in clean_name and ":" not in clean_name
        log_test("Filename Sanitization Edge Cases", valid_filename,
                 f"Input: '{bad_name}' -> Output: '{clean_name}'")
    except Exception as e:
        log_test("Filename Sanitization Edge Cases", False, f"Exception: {e}")

    return results

if __name__ == "__main__":
    res = run_compiler_tests()
    all_passed = all(r["passed"] for r in res)
    sys.exit(0 if all_passed else 1)
