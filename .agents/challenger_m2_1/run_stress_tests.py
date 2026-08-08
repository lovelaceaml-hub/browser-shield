#!/usr/bin/env python3
"""
Empirical Stress Test Harness for Milestone M2 (Mac Helper Daemon & Python Suite).
Constructed by Challenger 1 to stress-test Worker M2 Gen 2's implementation.
"""

import os
import sys
import json
import time
import urllib.request
import urllib.error
import urllib.parse
import http.client
import socket
import threading
import subprocess
from pathlib import Path

# Set up imports
PROJECT_ROOT = Path("/Users/anthony/Projects/browser-shield")
SCRIPTS_DIR = PROJECT_ROOT / "apps" / "macos-container" / "scripts"
DAEMON_DIR = PROJECT_ROOT / "apps" / "helper-daemon"
sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(DAEMON_DIR))

import cleaner
import build_master_volume
import server

TEST_PORT = 8799
TEST_HOST = "127.0.0.1"

findings = []

def record_finding(category: str, title: str, description: str, traceback_info: str = ""):
    findings.append({
        "category": category,
        "title": title,
        "description": description,
        "traceback": traceback_info
    })
    print(f"❌ [BUG FOUND] [{category}] {title}: {description}")

print("==================================================")
print("RUNNING EMPIRICAL STRESS TESTS — PYTHON MODULES")
print("==================================================")

# -------------------------------------------------------------------
# Test Suite 1: cleaner.py Stress Testing
# -------------------------------------------------------------------
print("\n--- Testing cleaner.py ---")

# 1.1 None and Empty Handling
try:
    assert cleaner.clean_text(None) == ""
    assert cleaner.clean_text("") == ""
    assert cleaner.clean_segments([]) == []
    assert cleaner.clean_segments(None) == []
    assert cleaner.merge_into_paragraphs([]) == []
    assert cleaner.merge_into_paragraphs(None) == []
    print("  ✓ Empty & None inputs handled safely")
except Exception as e:
    record_finding("cleaner.py", "Null Handling Flaw", f"cleaner failed on empty/None input: {e}")

# 1.2 Non-string / Malformed segment dicts
try:
    malformed_segments = [
        {"start": 0.0, "end": 2.0, "text": None},
        {"start": 2.0, "end": 4.0, "text": 12345},
        {"start": "invalid", "end": "invalid", "text": "valid text"},
        {}
    ]

    try:
        res = cleaner.clean_segments(malformed_segments)
        print(f"  clean_segments malformed result: {res}")
    except Exception as e:
        record_finding("cleaner.py", "Malformed Segment Dict Crash", f"clean_segments crashed on non-string text / missing fields: {e}")

    try:
        res = cleaner.merge_into_paragraphs(malformed_segments)
        print(f"  merge_into_paragraphs malformed result: {res}")
    except Exception as e:
        record_finding("cleaner.py", "Merge Paragraphs Timestamp Type Crash", f"merge_into_paragraphs crashed when start/end are strings or missing: {e}")
except Exception as e:
    record_finding("cleaner.py", "Unhandled Segment Exception", str(e))

# 1.3 Extreme text length & Hallucination Loops
try:
    repeat_text = ("Thank you for watching! Subscribe to my channel! um uh er " * 10000)
    start_t = time.time()
    cleaned = cleaner.clean_text(repeat_text)
    elapsed = time.time() - start_t
    print(f"  ✓ 10,000 repeat text cleaned in {elapsed:.4f}s (length reduced from {len(repeat_text)} to {len(cleaned)})")
except Exception as e:
    record_finding("cleaner.py", "Extreme Text Performance Flaw", f"clean_text failed on extreme text length: {e}")

# 1.4 Special UTF-8 Characters
try:
    utf8_text = "Hello 🚀 世界 ! 🔥 um ... uh ... ﷽  zero-width\u200bspace"
    cleaned = cleaner.clean_text(utf8_text)
    print(f"  ✓ UTF-8 special characters cleaned: '{cleaned}'")
except Exception as e:
    record_finding("cleaner.py", "UTF-8 Handling Flaw", f"clean_text crashed on UTF-8 special characters: {e}")


# -------------------------------------------------------------------
# Test Suite 2: build_master_volume.py Stress Testing
# -------------------------------------------------------------------
print("\n--- Testing build_master_volume.py ---")

# 2.1 XML Control Characters (\x00-\x1f) in Article Content
try:
    out_docx = "/tmp/test_xml_control_chars.docx"
    control_char_article = [
        {
            "title": "Article with \x00 Null and \x07 Bell & \x1b ESC",
            "url": "https://example.com/test",
            "domain": "example.com",
            "capturedAt": "2026-08-07",
            "content": "Paragraph with XML illegal control chars: \x00 \x01 \x08 \x0b \x0c \x0e \x1f"
        }
    ]
    try:
        build_master_volume.compile_articles(control_char_article, out_docx)
        print("  ✓ Control characters handled without crash")
    except Exception as e:
        record_finding("build_master_volume.py", "XML Illegal Control Character Crash",
                       f"compile_articles crashed when article contained XML illegal control characters: {e}")
except Exception as e:
        record_finding("build_master_volume.py", "Unexpected Error", str(e))

# 2.2 None / Missing Metadata in Article Dict
try:
    out_docx = "/tmp/test_missing_meta.docx"
    missing_meta_articles = [
        {
            "title": None,
            "url": None,
            "domain": None,
            "capturedAt": None,
            "content": None
        }
    ]
    try:
        build_master_volume.compile_articles(missing_meta_articles, out_docx)
        print("  ✓ Missing metadata (None values) handled without crash")
    except Exception as e:
        record_finding("build_master_volume.py", "NoneType Metadata Crash",
                       f"compile_articles crashed when article metadata fields were None: {e}")
except Exception as e:
    record_finding("build_master_volume.py", "Unexpected Error", str(e))

# 2.3 Non-dict elements in articles list (e.g. [None] or ["invalid"])
try:
    out_docx = "/tmp/test_nondict.docx"
    try:
        build_master_volume.compile_articles([None], out_docx)
        print("  ✓ Non-dict article element handled without crash")
    except Exception as e:
        record_finding("build_master_volume.py", "Non-Dict Article Item Crash",
                       f"compile_articles crashed when articles list contained non-dict elements: {e}")
except Exception as e:
    record_finding("build_master_volume.py", "Unexpected Error", str(e))

# 2.4 Extreme Text Length (100,000 words)
try:
    out_docx = "/tmp/test_extreme_text.docx"
    large_text = "Word " * 100000
    large_article = [
        {
            "title": "Large Article Test",
            "url": "https://example.com/large",
            "domain": "example.com",
            "capturedAt": "2026-08-07",
            "content": f"<p>{large_text}</p>"
        }
    ]
    start_t = time.time()
    build_master_volume.compile_articles(large_article, out_docx)
    elapsed = time.time() - start_t
    print(f"  ✓ 100,000 word article compiled in {elapsed:.2f}s")
except Exception as e:
    record_finding("build_master_volume.py", "Extreme Content Length Crash",
                   f"compile_articles failed on 100,000 word document: {e}")


# -------------------------------------------------------------------
# Test Suite 3: Mac Helper Daemon REST API Server Stress Testing
# -------------------------------------------------------------------
print("\n--- Testing server.py Daemon HTTP API ---")

# Start daemon background process on TEST_PORT
server_cmd = [sys.executable, str(DAEMON_DIR / "server.py"), "--port", str(TEST_PORT), "--host", TEST_HOST]
daemon_proc = subprocess.Popen(server_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**os.environ, "MOCK_WHISPER": "1"})

# Wait for server startup
time.sleep(1.0)

try:
    # 3.1 Non-UTF8 Binary Payload in POST
    print("\n  [Testing non-UTF8 Binary Body POST]")
    try:
        req = urllib.request.Request(f"http://{TEST_HOST}:{TEST_PORT}/transcribe", data=b"\x80\xff\xfe\xfd", headers={"Content-Type": "application/json", "Host": "127.0.0.1"}, method="POST")
        with urllib.request.urlopen(req) as resp:
            pass
    except urllib.error.HTTPError as e:
        if e.code == 400:
            print("  ✓ Server correctly returned HTTP 400 Bad Request on non-UTF8 binary payload")
        else:
            record_finding("server.py", "Unexpected HTTP Status on Non-UTF8 Payload", f"Returned HTTP {e.code} instead of 400")
    except Exception as e:
        record_finding("server.py", "Unhandled Non-UTF8 Binary Payload Exception",
                       f"Server connection dropped or crashed on non-UTF8 binary POST: {e}")

    # 3.2 Non-Object / Non-Dict JSON Body (e.g. raw integer 12345 or JSON string or list)
    print("\n  [Testing Non-Object JSON Payload POST]")
    for test_payload in [b"12345", b'"just a string"', b'[1, 2, 3]']:
        try:
            req = urllib.request.Request(f"http://{TEST_HOST}:{TEST_PORT}/transcribe", data=test_payload, headers={"Content-Type": "application/json", "Host": "127.0.0.1"}, method="POST")
            with urllib.request.urlopen(req) as resp:
                pass
        except urllib.error.HTTPError as e:
            if e.code in (400, 422):
                print(f"  ✓ Non-object JSON {test_payload} returned HTTP {e.code}")
            else:
                record_finding("server.py", "Unhandled Exception on Non-Object JSON", f"Returned HTTP {e.code} for payload {test_payload}")
        except Exception as e:
            record_finding("server.py", "AttributeError / Server Crash on Non-Object JSON Payload",
                           f"Server dropped connection on non-object JSON body {test_payload}: {e}")

    # 3.3 Host Header / DNS Rebinding Bypasses
    print("\n  [Testing Host Header Validation & DNS Rebinding]")
    
    # 3.3a Unauthorized external Host (evil.com)
    try:
        req = urllib.request.Request(f"http://{TEST_HOST}:{TEST_PORT}/status", headers={"Host": "evil.com"})
        with urllib.request.urlopen(req) as resp:
            record_finding("server.py", "DNS Rebinding Vulnerability", "Server accepted Host: evil.com (returned 200 OK)")
    except urllib.error.HTTPError as e:
        if e.code == 403:
            print("  ✓ Host: evil.com rejected with 403 Forbidden")
        else:
            record_finding("server.py", "Host Validation Status Code Issue", f"Host: evil.com returned HTTP {e.code} instead of 403")
    except Exception as e:
        record_finding("server.py", "Host Validation Exception", str(e))

    # 3.3b Subdomain spoofing Host (127.0.0.1.evil.com)
    try:
        req = urllib.request.Request(f"http://{TEST_HOST}:{TEST_PORT}/status", headers={"Host": "127.0.0.1.evil.com"})
        with urllib.request.urlopen(req) as resp:
            record_finding("server.py", "Subdomain Host Spoofing Vulnerability", "Server accepted Host: 127.0.0.1.evil.com")
    except urllib.error.HTTPError as e:
        if e.code == 403:
            print("  ✓ Host: 127.0.0.1.evil.com rejected with 403 Forbidden")

    # 3.3c Multi-Host header (Host: localhost, evil.com)
    try:
        req = urllib.request.Request(f"http://{TEST_HOST}:{TEST_PORT}/status", headers={"Host": "localhost, evil.com"})
        with urllib.request.urlopen(req) as resp:
            record_finding("server.py", "Multi-Host Header Bypass Vulnerability", "Server accepted Host: 'localhost, evil.com' because it splits on comma and only checks first value!")
    except urllib.error.HTTPError as e:
        if e.code == 403:
            print("  ✓ Multi-Host header rejected with 403")

    # 3.4 Security of /open endpoint (Path Traversal & Arbitrary File Disclosure)
    print("\n  [Testing GET /open Security & Path Traversal]")
    try:
        # Check if GET /open?file=/etc/passwd opens system files
        req = urllib.request.Request(f"http://{TEST_HOST}:{TEST_PORT}/open?file=/etc/passwd", headers={"Host": "127.0.0.1"})
        with urllib.request.urlopen(req) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("ok"):
                record_finding("server.py", "Arbitrary File Disclosure / System File Access via /open",
                               "GET /open accepts arbitrary system paths like /etc/passwd and triggers system open -R on arbitrary local files without restricting to download/transcript directories!")
    except urllib.error.HTTPError as e:
        if e.code in (403, 400):
            print("  ✓ /open restricted system files safely")
    except Exception as e:
        record_finding("server.py", "/open Exception", str(e))

    # 3.5 High Concurrency Load (50 parallel requests)
    print("\n  [Testing High Concurrency Load - 50 Concurrent Requests]")
    concurrent_success = 0
    concurrent_errors = 0

    def make_req(idx):
        global concurrent_success, concurrent_errors
        try:
            req = urllib.request.Request(f"http://{TEST_HOST}:{TEST_PORT}/status", headers={"Host": "127.0.0.1"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status == 200:
                    concurrent_success += 1
        except Exception:
            concurrent_errors += 1

    threads = [threading.Thread(target=make_req, args=(i,)) for i in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    print(f"  Concurrency test completed: {concurrent_success}/50 successful, {concurrent_errors} errors")
    if concurrent_errors > 0:
        record_finding("server.py", "Concurrency Failure", f"50 concurrent GET /status requests resulted in {concurrent_errors} failed requests")

finally:
    daemon_proc.terminate()
    daemon_proc.wait()

print("\n==================================================")
print(f"STRESS TEST COMPLETE — FOUND {len(findings)} ISSUES/BUGS")
print("==================================================")

for idx, f in enumerate(findings, 1):
    print(f"\n--- Finding #{idx} ---")
    print(f"Category: {f['category']}")
    print(f"Title: {f['title']}")
    print(f"Description: {f['description']}")

