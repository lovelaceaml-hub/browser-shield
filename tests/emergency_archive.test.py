#!/usr/bin/env python3
"""Deterministic checks for the emergency archive utility.

Run directly with Python 3.13; no live network is used::

    /Library/Frameworks/Python.framework/Versions/3.13/bin/python3 tests/emergency_archive.test.py
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


PROJECT = Path(__file__).resolve().parents[1]
SCRIPT = PROJECT / "tools" / "emergency_archive.py"
SPEC = importlib.util.spec_from_file_location("emergency_archive_under_test", SCRIPT)
assert SPEC and SPEC.loader
ARCHIVE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = ARCHIVE
SPEC.loader.exec_module(ARCHIVE)


class FakeResponse:
    def __init__(self, text: str = "", status: int = 200, headers: dict[str, str] | None = None, url: str = ""):
        self.text = text
        self.content = text.encode("utf-8")
        self.status_code = status
        self.headers = headers or {}
        self.url = url


class FakeSession:
    def __init__(self, responses: dict[str, object]):
        self.responses = responses
        self.calls: list[str] = []

    def get(self, url: str, **_kwargs):
        self.calls.append(url)
        value = self.responses.get(url)
        if value is None:
            for prefix, candidate in self.responses.items():
                if url.startswith(prefix):
                    value = candidate
                    break
        if value is None:
            raise AssertionError(f"unexpected fake request: {url}")
        if isinstance(value, list):
            if not value:
                raise AssertionError(f"fake response list exhausted: {url}")
            return value.pop(0)
        return value


def public_resolver(*_args, **_kwargs):
    return [(None, None, None, None, ("93.184.216.34", 0))]


class EmergencyArchiveTests(unittest.TestCase):
    def make_client(self, responses, *, sleeper=None, retries=2):
        session = FakeSession(responses)
        limiter = ARCHIVE.HostRateLimiter(minimum=0, jitter=0, sleeper=sleeper or (lambda _seconds: None))
        client = ARCHIVE.HttpClient(
            session=session,
            resolver=public_resolver,
            limiter=limiter,
            retries=retries,
            sleeper=sleeper or (lambda _seconds: None),
        )
        return client, session

    def test_public_url_validation_and_aliases(self):
        self.assertEqual(ARCHIVE.resolve_site_key("ahnsahnghong"), "ahnsahnghong.com")
        self.assertEqual(ARCHIVE.resolve_site_key("watv.org/faith-life/"), "watv.org/faith-life")
        ok, reason = ARCHIVE.is_public_http_url("javascript:alert(1)", resolver=public_resolver)
        self.assertFalse(ok)
        self.assertIn("http", reason)

    def test_rate_limiter_enforces_minimum_and_jitter(self):
        current = [0.0]
        sleeps: list[float] = []

        def clock():
            return current[0]

        def sleep(seconds):
            sleeps.append(seconds)
            current[0] += seconds

        limiter = ARCHIVE.HostRateLimiter(2.0, 0.25, clock=clock, sleeper=sleep, random_source=lambda: 0.0)
        limiter.wait("example.com")
        current[0] = 0.5
        limiter.wait("example.com")
        self.assertEqual(len(sleeps), 1)
        self.assertGreaterEqual(sleeps[0], 1.5)

    def test_retry_after_is_honored(self):
        sleeps: list[float] = []
        responses = {
            "https://example.com/page": [
                FakeResponse(status=429, headers={"Retry-After": "3"}),
                FakeResponse("<html><title>Page</title><p>Text</p></html>", status=200),
            ]
        }
        client, session = self.make_client(responses, sleeper=sleeps.append, retries=1)
        response = client.get("https://example.com/page")
        self.assertEqual(response.status_code, 200)
        self.assertIn(3.0, sleeps)
        self.assertEqual(session.calls, ["https://example.com/page", "https://example.com/page"])

    def test_redirect_target_is_checked_against_robots_before_fetch(self):
        responses = {
            "https://example.com/robots.txt": FakeResponse("User-agent: *\nAllow: /\n"),
            "https://redirect.example.com/robots.txt": FakeResponse("User-agent: *\nDisallow: /private\n"),
            "https://example.com/start": FakeResponse(status=302, headers={"Location": "https://redirect.example.com/private/article"}),
            "https://redirect.example.com/private/article": FakeResponse("<p>must not fetch</p>"),
        }
        client, session = self.make_client(responses)
        robots = ARCHIVE.RobotsChecker(client)
        with self.assertRaisesRegex(ARCHIVE.FetchError, "robots.txt disallows redirect target"):
            client.get("https://example.com/start", redirect_checker=robots.can_fetch)
        self.assertNotIn("https://redirect.example.com/private/article", session.calls)
        self.assertIn("https://redirect.example.com/robots.txt", session.calls)

    def test_sitemap_filters_english_html_and_deduplicates(self):
        sitemap = """
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
          <url><loc>https://example.com/en/one/</loc></url>
          <url><loc>https://example.com/en/one</loc></url>
          <url><loc>https://example.com/ko/two</loc></url>
          <url><loc>https://example.com/en/image.jpg</loc></url>
        </urlset>
        """
        responses = {
            "https://example.com/robots.txt": FakeResponse("User-agent: *\nAllow: /\n"),
            "https://example.com/sitemap.xml": FakeResponse(sitemap),
        }
        client, _session = self.make_client(responses)
        robots = ARCHIVE.RobotsChecker(client)
        config = ARCHIVE.SiteConfig("example", "example", "https://example.com", sitemap_urls=("https://example.com/sitemap.xml",))
        result = ARCHIVE.SiteAdapter(config).discover(client, robots)
        self.assertEqual([item.url for item in result.items], ["https://example.com/en/one"])
        self.assertEqual(result.skipped, 0)

    def test_robots_denial_is_reported_and_not_queued(self):
        sitemap = "<urlset><url><loc>https://example.com/en/private</loc></url><url><loc>https://example.com/en/public</loc></url></urlset>"
        responses = {
            "https://example.com/robots.txt": FakeResponse("User-agent: *\nDisallow: /en/private\n"),
            "https://example.com/sitemap.xml": FakeResponse(sitemap),
        }
        client, _session = self.make_client(responses)
        result = ARCHIVE.SiteAdapter(ARCHIVE.SiteConfig("example", "example", "https://example.com", sitemap_urls=("https://example.com/sitemap.xml",))).discover(client, ARCHIVE.RobotsChecker(client))
        self.assertEqual([item.url for item in result.items], ["https://example.com/en/public"])
        self.assertEqual(result.skipped, 1)

    def test_atomic_outputs_and_manifest_after_both_files_exist(self):
        article = ARCHIVE.Article(
            "A Test Article",
            "https://example.com/en/article",
            "example.com",
            ARCHIVE.utc_now(),
            "<h1>A Test Article</h1><p>Body text.</p>",
            "A Test Article\nBody text.",
        )
        with tempfile.TemporaryDirectory() as temp:
            old_root = os.environ.get("BROWSER_SHIELD_OUTPUT_ROOT")
            os.environ["BROWSER_SHIELD_OUTPUT_ROOT"] = temp
            daemon_dir = PROJECT / "apps" / "helper-daemon"
            sys.path.insert(0, str(daemon_dir))
            import paths

            try:
                md_path, docx_path = ARCHIVE.write_article_outputs(article, "example.com", paths_module=paths)
                self.assertTrue(md_path.is_file() and md_path.stat().st_size > 0)
                self.assertTrue(docx_path.is_file() and docx_path.stat().st_size > 0)
                db_path = Path(temp) / "checkpoint.sqlite3"
                store = ARCHIVE.ArchiveStore(db_path)
                store.enqueue("example", [ARCHIVE.DiscoveredItem(article.url)])
                store.record_success("example", article.url, article.title, article.captured_at, md_path, docx_path)
                manifest = store.manifest_for_site("example")
                self.assertEqual(len(manifest), 1)
                docx_path.unlink()
                self.assertEqual(store.reset_missing_done("example"), 1)
                self.assertEqual(store.counts("example")["pending"], 1)
                store.close()
            finally:
                if old_root is None:
                    os.environ.pop("BROWSER_SHIELD_OUTPUT_ROOT", None)
                else:
                    os.environ["BROWSER_SHIELD_OUTPUT_ROOT"] = old_root

    def test_docx_failure_rolls_back_markdown_output(self):
        article = ARCHIVE.Article(
            "Rollback Article",
            "https://example.com/en/rollback",
            "example.com",
            ARCHIVE.utc_now(),
            "<p>Body text.</p>",
            "Body text.",
        )

        class FailingPaths:
            def __init__(self, root):
                self.root = Path(root)

            def write_text(self, site_slug, filename, content):
                target = self.root / site_slug / filename
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
                return target

            def write_via_temp(self, *_args, **_kwargs):
                raise RuntimeError("simulated DOCX failure")

        with tempfile.TemporaryDirectory() as temp:
            paths = FailingPaths(temp)
            with self.assertRaisesRegex(RuntimeError, "simulated DOCX failure"):
                ARCHIVE.write_article_outputs(article, "example.com", paths_module=paths)
            self.assertEqual(list(Path(temp).rglob("*.md")), [])

    def test_main_writes_failure_report_and_returns_nonzero(self):
        class FailingRunner:
            def __init__(self, *_args, **_kwargs):
                self.last_report = {
                    "site": "ahnsahnghong.com",
                    "slug": "ahnsahnghong.com",
                    "status": "failed",
                    "errors": ["simulated discovery failure"],
                }

            def run_site(self, *_args, **_kwargs):
                raise RuntimeError("simulated discovery failure")

        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "checkpoint.sqlite3"
            reports = Path(temp) / "reports"
            with patch.object(ARCHIVE, "ArchiveRunner", FailingRunner):
                code = ARCHIVE.main(
                    [
                        "--site",
                        "ahnsahnghong",
                        "--discover",
                        "--db",
                        str(db),
                        "--report-dir",
                        str(reports),
                    ]
                )
            report_path = reports / "ahnsahnghong.com.json"
            self.assertEqual(code, 1)
            self.assertTrue(report_path.is_file())
            payload = __import__("json").loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["status"], "failed")
            self.assertIn("simulated discovery failure", payload["errors"])

    def test_running_rows_resume_as_pending(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "checkpoint.sqlite3"
            first = ARCHIVE.ArchiveStore(db)
            first.enqueue("example", [ARCHIVE.DiscoveredItem("https://example.com/en/page")])
            first.mark_running("example", "https://example.com/en/page")
            first.close()
            second = ARCHIVE.ArchiveStore(db)
            self.assertEqual(second.counts("example")["pending"], 1)
            self.assertEqual(second.counts("example")["running"], 0)
            second.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
