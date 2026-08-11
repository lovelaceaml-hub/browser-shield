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

    def test_title_normalization_removes_html_and_wiki_wrapper_leaks(self):
        self.assertEqual(
            ARCHIVE.normalize_title('<span class="mw-page-title-main">Worship</span>'),
            "Worship",
        )
        self.assertEqual(
            ARCHIVE.normalize_title("span class=mw-page-title-mainWorshipspan"),
            "Worship",
        )
        self.assertEqual(
            ARCHIVE.normalize_title("span class=mw-page-title-main>Worship</span>"),
            "Worship",
        )
        self.assertEqual(ARCHIVE.normalize_title("  Café &amp; 東京  "), "Café & 東京")

    def test_single_docx_is_clean_article_not_handbook(self):
        from docx import Document

        article = ARCHIVE.Article(
            "Worship",
            "https://churchofgod.wiki/en/index.php?title=Worship",
            "churchofgod.wiki",
            "2026-08-11T00:00:00+00:00",
            "<h1>Worship</h1><h2>Meaning</h2><p>Body text.</p><ul><li>One point</li></ul>",
            "Worship\nMeaning\nBody text.\nOne point",
        )
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "article.docx"
            ARCHIVE._write_docx(article, target)
            document = Document(target)
            paragraphs = [paragraph.text for paragraph in document.paragraphs]
            joined = "\n".join(paragraphs)
            self.assertEqual(paragraphs[0], "Worship")
            self.assertIn("Source: https://churchofgod.wiki/en/index.php?title=Worship", joined)
            self.assertIn("Captured: 2026-08-11T00:00:00+00:00", joined)
            self.assertIn("Meaning", joined)
            self.assertIn("Body text.", joined)
            self.assertIn("One point", joined)
            for boilerplate in ("Articles Included", "Table of Contents", "Executive Summary", "Compiled On"):
                self.assertNotIn(boilerplate, joined)

    def test_long_title_uses_bounded_core_metadata_and_full_visible_heading(self):
        from docx import Document

        title = ("Watv Teaching " + ("Meaning and Practice " * 20)).strip()
        self.assertGreater(len(title), 255)
        article = ARCHIVE.Article(
            title,
            "https://watv.org/bible_word/long-title",
            "watv.org",
            "2026-08-11T00:00:00+00:00",
            f"<h1>{title}</h1><p>Long-title body text.</p>",
            f"{title}\nLong-title body text.",
        )
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "long-title.docx"
            ARCHIVE._write_docx(article, target)
            document = Document(target)
            paragraphs = [paragraph.text for paragraph in document.paragraphs]
            joined = "\n".join(paragraphs)
            self.assertEqual(document.core_properties.title, title[: ARCHIVE.DOCX_CORE_TITLE_LIMIT])
            self.assertEqual(paragraphs[0], title)
            self.assertIn("Long-title body text.", joined)
            for boilerplate in ("Articles Included", "Table of Contents", "Executive Summary", "Compiled On"):
                self.assertNotIn(boilerplate, joined)

    def test_output_frontmatter_and_filename_use_normalized_title(self):
        article = ARCHIVE.Article(
            "<span class=\"mw-page-title-main\">Worship</span>",
            "https://churchofgod.wiki/en/index.php?title=Worship",
            "churchofgod.wiki",
            "2026-08-11T00:00:00+00:00",
            "<p>Body.</p>",
            "Body.",
        )
        class LocalPaths:
            def __init__(self, root):
                self.root = Path(root)

            def write_text(self, slug, filename, content):
                target = self.root / slug / filename
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
                return target

            def write_via_temp(self, slug, filename, writer):
                target = self.root / slug / filename
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.with_suffix(target.suffix + ".tmp")
                writer(temporary)
                temporary.replace(target)
                return target

        with tempfile.TemporaryDirectory() as temp:
            md_path, _ = ARCHIVE.write_article_outputs(article, "churchofgod.wiki", paths_module=LocalPaths(temp))
            self.assertEqual(md_path.stem.split("-")[0], "Worship")
            self.assertIn('title: "Worship"', md_path.read_text(encoding="utf-8"))

    def test_offline_refresh_docx_reads_markdown_without_http(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            site_dir = root / "churchofgod.wiki"
            site_dir.mkdir()
            markdown_path = site_dir / "span_class=mw-page-title-mainWorshipspan-fake.md"
            source_url = "https://churchofgod.wiki/en/index.php?title=Worship"
            markdown_path.write_text(
                "---\n"
                'title: "<span class=\"mw-page-title-main\">Worship</span>"\n'
                f'url: "{source_url}"\n'
                'domain: "churchofgod.wiki"\n'
                'captured_at: "2026-08-11T00:00:00+00:00"\n'
                "---\n\n"
                "# <span class=\"mw-page-title-main\">Worship</span>\n\n"
                "A preserved offline paragraph.\n",
                encoding="utf-8",
            )
            old_docx = markdown_path.with_suffix(".docx")
            old_docx.write_bytes(b"legacy docx placeholder")
            checkpoint = root / "checkpoint.sqlite3"
            store = ARCHIVE.ArchiveStore(checkpoint)
            store.enqueue("churchofgod.wiki", [ARCHIVE.DiscoveredItem(source_url)])
            store.record_success(
                "churchofgod.wiki",
                source_url,
                "<span class=\"mw-page-title-main\">Worship</span>",
                "2026-08-11T00:00:00+00:00",
                markdown_path,
                old_docx,
            )
            store.close()
            old_root = os.environ.get("BROWSER_SHIELD_OUTPUT_ROOT")
            os.environ["BROWSER_SHIELD_OUTPUT_ROOT"] = str(root)
            try:
                with patch.object(ARCHIVE, "HttpClient", side_effect=AssertionError("offline refresh must not create HTTP client")):
                    code = ARCHIVE.main(
                        [
                            "--site",
                            "churchofgod.wiki",
                            "--refresh-docx",
                            "--db",
                            str(checkpoint),
                            "--report-dir",
                            str(root / "reports"),
                        ]
                    )
                self.assertEqual(code, 0)
                normalized_stem = ARCHIVE._safe_stem("Worship", source_url)
                refreshed_markdown = site_dir / f"{normalized_stem}.md"
                refreshed_docx = site_dir / f"{normalized_stem}.docx"
                self.assertTrue(refreshed_markdown.is_file())
                self.assertTrue(refreshed_docx.is_file())
                self.assertFalse(markdown_path.exists())
                self.assertFalse(old_docx.exists())
                self.assertIn(source_url, refreshed_markdown.read_text(encoding="utf-8"))
                report = __import__("json").loads((root / "reports" / "churchofgod.wiki.json").read_text())
                self.assertTrue(report["offline"])
                self.assertEqual(report["refreshed"], 1)
                self.assertEqual(report["renamed"], 1)
                self.assertEqual(report["failed"], 0)
                updated = ARCHIVE.ArchiveStore(checkpoint)
                manifest = updated.manifest_for_site("churchofgod.wiki")
                self.assertEqual(len(manifest), 1)
                self.assertEqual(manifest[0]["md_path"], str(refreshed_markdown))
                self.assertEqual(manifest[0]["docx_path"], str(refreshed_docx))
                item = updated.conn.execute(
                    "SELECT md_path, docx_path FROM items WHERE site=? AND url=?",
                    ("churchofgod.wiki", source_url),
                ).fetchone()
                self.assertEqual(tuple(item), (str(refreshed_markdown), str(refreshed_docx)))
                updated.close()
                from docx import Document

                text = "\n".join(paragraph.text for paragraph in Document(refreshed_docx).paragraphs)
                self.assertIn("Worship", text)
                self.assertIn("A preserved offline paragraph.", text)
                self.assertNotIn("mw-page-title-main", text)
            finally:
                if old_root is None:
                    os.environ.pop("BROWSER_SHIELD_OUTPUT_ROOT", None)
                else:
                    os.environ["BROWSER_SHIELD_OUTPUT_ROOT"] = old_root

    def test_offline_refresh_updates_watv_slash_key_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            site_dir = root / "watv.org-truth"
            site_dir.mkdir()
            source_url = "https://watv.org/bible_word/the-truth"
            markdown_path = site_dir / "legacy-truth-capture.md"
            markdown_path.write_text(
                "---\n"
                'title: "The Truth"\n'
                f'url: "{source_url}"\n'
                'domain: "watv.org"\n'
                'captured_at: "2026-08-11T00:00:00+00:00"\n'
                "---\n\n"
                "# The Truth\n\n"
                "A preserved Watv article.\n",
                encoding="utf-8",
            )
            old_docx = markdown_path.with_suffix(".docx")
            old_docx.write_bytes(b"legacy watv docx")
            checkpoint = root / "checkpoint.sqlite3"
            store = ARCHIVE.ArchiveStore(checkpoint)
            store.enqueue("watv.org/truth", [ARCHIVE.DiscoveredItem(source_url)])
            store.record_success(
                "watv.org/truth",
                source_url,
                "The Truth",
                "2026-08-11T00:00:00+00:00",
                markdown_path,
                old_docx,
            )
            store.close()
            old_root = os.environ.get("BROWSER_SHIELD_OUTPUT_ROOT")
            os.environ["BROWSER_SHIELD_OUTPUT_ROOT"] = str(root)
            try:
                with patch.object(ARCHIVE, "HttpClient", side_effect=AssertionError("offline refresh must not create HTTP client")):
                    code = ARCHIVE.main(
                        [
                            "--site",
                            "watv.org/truth",
                            "--refresh-docx",
                            "--db",
                            str(checkpoint),
                            "--report-dir",
                            str(root / "reports"),
                        ]
                    )
                self.assertEqual(code, 0)
                normalized_stem = ARCHIVE._safe_stem("The Truth", source_url)
                refreshed_markdown = site_dir / f"{normalized_stem}.md"
                refreshed_docx = site_dir / f"{normalized_stem}.docx"
                self.assertTrue(refreshed_markdown.is_file())
                self.assertTrue(refreshed_docx.is_file())
                self.assertFalse(markdown_path.exists())
                self.assertFalse(old_docx.exists())
                updated = ARCHIVE.ArchiveStore(checkpoint)
                manifest = updated.manifest_for_site("watv.org/truth")
                self.assertEqual(len(manifest), 1)
                self.assertEqual(manifest[0]["md_path"], str(refreshed_markdown))
                self.assertEqual(manifest[0]["docx_path"], str(refreshed_docx))
                item = updated.conn.execute(
                    "SELECT md_path, docx_path FROM items WHERE site=? AND url=?",
                    ("watv.org/truth", source_url),
                ).fetchone()
                self.assertEqual(tuple(item), (str(refreshed_markdown), str(refreshed_docx)))
                updated.close()
            finally:
                if old_root is None:
                    os.environ.pop("BROWSER_SHIELD_OUTPUT_ROOT", None)
                else:
                    os.environ["BROWSER_SHIELD_OUTPUT_ROOT"] = old_root

    def test_offline_refresh_preserves_originals_on_normalized_collision(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            site_dir = root / "churchofgod.wiki"
            site_dir.mkdir()
            source_url = "https://churchofgod.wiki/en/index.php?title=Worship"
            old_markdown = site_dir / "legacy-worship.md"
            old_markdown.write_text(
                "---\n"
                'title: "<span class=\"mw-page-title-main\">Worship</span>"\n'
                f'url: "{source_url}"\n'
                "---\n\n"
                "Preserve this source on collision.\n",
                encoding="utf-8",
            )
            old_docx = old_markdown.with_suffix(".docx")
            old_docx.write_bytes(b"legacy source docx")
            normalized_stem = ARCHIVE._safe_stem("Worship", source_url)
            conflicting_markdown = site_dir / f"{normalized_stem}.md"
            conflicting_docx = site_dir / f"{normalized_stem}.docx"
            conflicting_markdown.write_text("already normalized content\n", encoding="utf-8")
            conflicting_docx.write_bytes(b"do not overwrite")
            old_root = os.environ.get("BROWSER_SHIELD_OUTPUT_ROOT")
            os.environ["BROWSER_SHIELD_OUTPUT_ROOT"] = str(root)
            try:
                with patch.object(ARCHIVE, "HttpClient", side_effect=AssertionError("offline refresh must not create HTTP client")):
                    code = ARCHIVE.main(
                        [
                            "--site",
                            "churchofgod.wiki",
                            "--refresh-docx",
                            "--db",
                            str(root / "checkpoint.sqlite3"),
                            "--report-dir",
                            str(root / "reports"),
                        ]
                    )
                self.assertEqual(code, 1)
                self.assertTrue(old_markdown.is_file())
                self.assertTrue(old_docx.is_file())
                self.assertEqual(conflicting_markdown.read_text(encoding="utf-8"), "already normalized content\n")
                self.assertEqual(conflicting_docx.read_bytes(), b"do not overwrite")
                report = __import__("json").loads((root / "reports" / "churchofgod.wiki.json").read_text())
                self.assertEqual(report["failed"], 1)
                self.assertEqual(report["refreshed"], 0)
            finally:
                if old_root is None:
                    os.environ.pop("BROWSER_SHIELD_OUTPUT_ROOT", None)
                else:
                    os.environ["BROWSER_SHIELD_OUTPUT_ROOT"] = old_root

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

    def test_watv_section_sitemaps_use_live_post_type_slugs(self):
        index = """
        <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
          <sitemap><loc>https://watv.org/bible_word-sitemap.xml</loc></sitemap>
          <sitemap><loc>https://watv.org/faith_life-sitemap.xml</loc></sitemap>
          <sitemap><loc>https://watv.org/post-sitemap.xml</loc></sitemap>
        </sitemapindex>
        """
        truth = """
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
          <url><loc>https://watv.org/bible_word/regulation-on-veil/</loc></url>
          <url><loc>https://watv.org/bible_word/regulation-on-veil/</loc></url>
          <url><loc>https://watv.org/faith_life/not-truth/</loc></url>
        </urlset>
        """
        faith = """
        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
          <url><loc>https://watv.org/faith_life/hayward-ca-us/</loc></url>
          <url><loc>https://watv.org/faith_life/nyanong-koung-us/</loc></url>
          <url><loc>https://watv.org/bible_word/not-faith/</loc></url>
        </urlset>
        """

        def responses():
            values = {
                "https://watv.org/robots.txt": FakeResponse("User-agent: *\nAllow: /\n"),
                "https://watv.org/sitemap_index.xml": FakeResponse(index),
                "https://watv.org/bible_word-sitemap.xml": FakeResponse(truth),
                "https://watv.org/faith_life-sitemap.xml": FakeResponse(faith),
            }
            for i in range(1, 7):
                values[f"https://watv.org/bible_word-sitemap{i}.xml"] = FakeResponse(status=404)
            for i in range(1, 12):
                values[f"https://watv.org/faith_life-sitemap{i}.xml"] = FakeResponse(status=404)
            return values

        truth_client, _ = self.make_client(responses())
        truth_result = ARCHIVE.WordPressAdapter(ARCHIVE.SITE_CONFIGS["watv.org/truth"]).discover(
            truth_client, ARCHIVE.RobotsChecker(truth_client)
        )
        self.assertEqual(
            [item.url for item in truth_result.items],
            ["https://watv.org/bible_word/regulation-on-veil"],
        )
        self.assertGreaterEqual(truth_result.entry_points_succeeded, 2)

        faith_client, _ = self.make_client(responses())
        faith_result = ARCHIVE.WordPressAdapter(ARCHIVE.SITE_CONFIGS["watv.org/faith-life"]).discover(
            faith_client, ARCHIVE.RobotsChecker(faith_client)
        )
        self.assertEqual(
            [item.url for item in faith_result.items],
            [
                "https://watv.org/faith_life/hayward-ca-us",
                "https://watv.org/faith_life/nyanong-koung-us",
            ],
        )
        self.assertGreaterEqual(faith_result.entry_points_succeeded, 2)

    def test_zero_sitemap_discovery_is_failed_not_complete(self):
        responses = {"https://watv.org/robots.txt": FakeResponse("User-agent: *\nAllow: /\n")}
        for url in ARCHIVE.SITE_CONFIGS["watv.org/truth"].sitemap_urls:
            responses[url] = FakeResponse(status=404)
        client, _ = self.make_client(responses)
        with tempfile.TemporaryDirectory() as temp:
            store = ARCHIVE.ArchiveStore(Path(temp) / "checkpoint.sqlite3")
            runner = ARCHIVE.ArchiveRunner(store, client=client, robots=ARCHIVE.RobotsChecker(client), paths_module=object())
            report = runner.run_site("watv.org/truth", discover_only=True)
            self.assertEqual(report["status"], "failed")
            self.assertEqual(report["discovered"], 0)
            self.assertGreater(report["entry_points_attempted"], 0)
            self.assertEqual(report["entry_points_succeeded"], 0)
            self.assertTrue(any("entry point" in note for note in report["notes"]))
            store.close()

    def test_all_reports_failed_status_with_nonzero_exit(self):
        class FailedStatusRunner:
            def __init__(self, *_args, **_kwargs):
                self.last_report = None

            def run_site(self, site_key, **_kwargs):
                config = ARCHIVE.SITE_CONFIGS[site_key]
                return {
                    "site": site_key,
                    "slug": config.slug,
                    "status": "failed",
                    "discovered": 0,
                    "archived": 0,
                    "pending": 0,
                    "errors": ["all configured entry points failed"],
                }

        with tempfile.TemporaryDirectory() as temp:
            with patch.object(ARCHIVE, "ArchiveRunner", FailedStatusRunner):
                code = ARCHIVE.main(
                    [
                        "--all",
                        "--discover",
                        "--db",
                        str(Path(temp) / "checkpoint.sqlite3"),
                        "--report-dir",
                        str(Path(temp) / "reports"),
                    ]
                )
            self.assertEqual(code, 1)
            report_paths = list((Path(temp) / "reports").glob("*.json"))
            self.assertEqual(len(report_paths), len(ARCHIVE.SITE_CONFIGS))
            for report_path in report_paths:
                self.assertEqual(__import__("json").loads(report_path.read_text())["status"], "failed")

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
