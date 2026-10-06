#!/usr/bin/env python3
"""Deterministic checks for the cloud archive: Drive writer, state, parity.

No network: a fake Drive v3 server lives in this file.  Run with::

    python3 tests/drive_writer.test.py
"""

from __future__ import annotations

import gzip
import hashlib
import importlib.util
import json
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


_TEST_OUTPUT_ROOT = tempfile.mkdtemp(prefix="browser_shield_drive_test_root_")
os.environ["BROWSER_SHIELD_OUTPUT_ROOT"] = _TEST_OUTPUT_ROOT
for _name in ("OPS_BEAT_URL", "OPS_TOKEN_CLOUD"):
    os.environ.pop(_name, None)

PROJECT = Path(__file__).resolve().parents[1]
TOOLS = PROJECT / "tools"
sys.path.insert(0, str(TOOLS))


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, TOOLS / filename)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


ARCHIVE = _load("emergency_archive_drive_test", "emergency_archive.py")
DRIVE = _load("drive_writer", "drive_writer.py")
STATE = _load("archive_state_test", "archive_state.py")
PARITY = _load("archive_parity_test", "archive_parity.py")

if not str(Path(ARCHIVE.default_heartbeat_path()).resolve()).startswith(str(Path(_TEST_OUTPUT_ROOT).resolve())):
    raise RuntimeError("REFUSING TO RUN: heartbeat path escapes the test temp root")


class FakeResponse:
    def __init__(self, status: int, payload=None, content: bytes | None = None):
        self.status_code = status
        self._payload = payload
        if content is not None:
            self.content = content
        else:
            self.content = json.dumps(payload).encode() if payload is not None else b""

    def json(self):
        return self._payload


class FakeDrive:
    """Just enough of Drive v3 for the writer: files, folders, appProperties."""

    def __init__(self):
        self.files: dict[str, dict] = {}
        self.blobs: dict[str, bytes] = {}
        self.counter = 0
        self.token_calls = 0
        self.calls: list[tuple[str, str]] = []
        self.fail_next: list[int] = []
        self.corrupt_next_upload = False
        self.expire_token_once = False

    # requests.Session surface
    def post(self, url, data=None, timeout=None):
        self.token_calls += 1
        assert url == DRIVE.TOKEN_URL
        assert data["grant_type"] == "refresh_token"
        return FakeResponse(200, {"access_token": f"tok{self.token_calls}", "expires_in": 3600})

    def request(self, method, url, params=None, json=None, data=None, headers=None, timeout=None):
        self.calls.append((method, url))
        if self.fail_next:
            return FakeResponse(self.fail_next.pop(0), {"error": {"errors": [{"reason": "backendError"}]}})
        if self.expire_token_once:
            self.expire_token_once = False
            return FakeResponse(401, {"error": {"status": "UNAUTHENTICATED"}})
        params = params or {}
        if method == "GET" and url.endswith("/files"):
            return FakeResponse(200, {"files": [self._public(f) for f in self._search(params["q"])]})
        match = re.search(r"/files/([^/?]+)$", url)
        if method == "GET" and match:
            fid = match.group(1)
            if params.get("alt") == "media":
                return FakeResponse(200, content=self.blobs[fid])
            return FakeResponse(200, self._public(self.files[fid]))
        if method == "POST" and url == f"{DRIVE.API_URL}/files":
            return FakeResponse(200, self._public(self._create(json, None)))
        if method == "POST" and url == f"{DRIVE.UPLOAD_URL}/files":
            meta, blob = self._multipart(headers, data)
            return FakeResponse(200, self._public(self._create(meta, blob)))
        if method == "PATCH" and url.startswith(f"{DRIVE.UPLOAD_URL}/files/"):
            meta, blob = self._multipart(headers, data)
            fid = url.rsplit("/", 1)[1]
            record = self.files[fid]
            props = dict(record.get("appProperties", {}))
            for key, value in (meta.get("appProperties") or {}).items():
                if value is None:
                    props.pop(key, None)
                else:
                    props[key] = value
            record["appProperties"] = props
            self._store_blob(fid, blob)
            return FakeResponse(200, self._public(record))
        if method == "PATCH" and match:
            fid = match.group(1)
            self.files[fid].update(json or {})
            return FakeResponse(200, {"id": fid, "trashed": True})
        raise AssertionError(f"unexpected Drive call {method} {url}")

    # helpers
    def _create(self, meta, blob):
        self.counter += 1
        fid = f"f{self.counter}"
        self.files[fid] = {
            "id": fid,
            "name": meta["name"],
            "mimeType": meta.get("mimeType", ""),
            "parents": list(meta.get("parents", ["root"])),
            "appProperties": {k: v for k, v in (meta.get("appProperties") or {}).items() if v is not None},
            "trashed": False,
        }
        if blob is not None:
            self._store_blob(fid, blob)
        return self.files[fid]

    def _store_blob(self, fid, blob):
        self.blobs[fid] = blob
        md5 = hashlib.md5(blob).hexdigest()
        if self.corrupt_next_upload:
            self.corrupt_next_upload = False
            md5 = "0" * 32
        self.files[fid]["md5Checksum"] = md5
        self.files[fid]["size"] = str(len(blob))

    @staticmethod
    def _multipart(headers, data):
        boundary = headers["Content-Type"].split("boundary=")[1]
        parts = data.split(f"--{boundary}".encode())
        meta_part = parts[1].split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n", 1)[0]
        blob_part = parts[2].split(b"\r\n\r\n", 1)[1]
        assert blob_part.endswith(b"\r\n")
        return json.loads(meta_part), blob_part[:-2]

    @staticmethod
    def _public(record):
        return {k: v for k, v in record.items() if k != "trashed"}

    def _search(self, q):
        clauses = []
        app = re.search(r"appProperties has \{ key='([^']*)' and value='([^']*)' \}", q)
        rest = q
        if app:
            rest = re.sub(r"\s+and\s*$", "", rest.replace(app.group(0), "").strip())
        for clause in [c.strip() for c in rest.split(" and ") if c.strip()]:
            clauses.append(clause)
        out = []
        for record in self.files.values():
            ok = True
            if app and record.get("appProperties", {}).get(app.group(1)) != app.group(2):
                ok = False
            for clause in clauses:
                if clause == "trashed = false":
                    ok = ok and not record["trashed"]
                elif m := re.fullmatch(r"'([^']*)' in parents", clause):
                    ok = ok and m.group(1) in record["parents"]
                elif m := re.fullmatch(r"name = '(.*)'", clause):
                    ok = ok and record["name"] == m.group(1).replace("\\'", "'")
                elif m := re.fullmatch(r"mimeType = '([^']*)'", clause):
                    ok = ok and record["mimeType"] == m.group(1)
                elif m := re.fullmatch(r"mimeType != '([^']*)'", clause):
                    ok = ok and record["mimeType"] != m.group(1)
                else:
                    raise AssertionError(f"unsupported clause {clause!r}")
            if ok:
                out.append(record)
        return out

    def by_name(self, name):
        return [f for f in self.files.values() if f["name"] == name and not f["trashed"]]


def make_writer(fake: FakeDrive, mirror: Path, **kwargs):
    client = DRIVE.DriveClient("cid", "csecret", "rtoken", session=fake, sleeper=lambda _s: None)
    return DRIVE.DriveWriter(client, mirror, **kwargs)


def make_article(title="The Truth", url="https://watv.org/bible_word/the-truth"):
    return ARCHIVE.Article(title, url, "watv.org", "2026-10-05T08:10:00+00:00", f"<h1>{title}</h1><p>Body text.</p>", f"{title}\nBody text.")


class DriveWriterTests(unittest.TestCase):
    def test_root_folder_created_once_and_reused(self):
        fake = FakeDrive()
        with tempfile.TemporaryDirectory() as temp:
            first = make_writer(fake, Path(temp) / "a")
            second = make_writer(fake, Path(temp) / "b")
        self.assertEqual(first.root_id, second.root_id)
        roots = fake.by_name("Browser Shield (cloud)")
        self.assertEqual(len(roots), 1)
        self.assertEqual(roots[0]["parents"], ["root"])
        self.assertEqual(roots[0]["appProperties"], {"browser_shield_root": "1"})

    def test_no_create_fails_when_folder_missing(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(DRIVE.DriveError):
                make_writer(FakeDrive(), Path(temp), create_root=False)

    def test_article_pair_uploads_with_app_properties_and_verified_md5(self):
        fake = FakeDrive()
        with tempfile.TemporaryDirectory() as temp:
            writer = make_writer(fake, Path(temp))
            article = make_article()
            md_path, docx_path = ARCHIVE.write_article_outputs(article, "watv.org-truth", paths_module=writer)
            self.assertTrue(md_path.is_file() and docx_path.is_file())
            self.assertEqual(md_path.parent, Path(temp) / "watv.org-truth")
            md_remote = fake.by_name(md_path.name)[0]
            docx_remote = fake.by_name(docx_path.name)[0]
            self.assertEqual(md_remote["appProperties"]["url"], article.url)
            self.assertEqual(md_remote["appProperties"]["sha256"], hashlib.sha256(md_path.read_bytes()).hexdigest())
            self.assertEqual(docx_remote["appProperties"]["url"], article.url)
            self.assertEqual(md_remote["mimeType"], "text/markdown")
            self.assertEqual(fake.blobs[md_remote["id"]], md_path.read_bytes())
            site_folder = fake.by_name("watv.org-truth")[0]
            self.assertEqual(md_remote["parents"], [site_folder["id"]])
            self.assertEqual(site_folder["parents"], [writer.root_id])
            self.assertTrue(writer.artifact_exists("watv.org-truth/" + md_path.name))
            self.assertTrue(writer.artifact_exists(md_path))
            self.assertEqual(writer.stats()["drive_uploads"], 2)

    def test_rewrite_updates_in_place_and_identical_bytes_skip_upload(self):
        fake = FakeDrive()
        with tempfile.TemporaryDirectory() as temp:
            writer = make_writer(fake, Path(temp))
            writer.write_text("s", "a.md", "one", metadata={"url": "https://e.org/a"})
            calls = len(fake.calls)
            writer.write_text("s", "a.md", "one", metadata={"url": "https://e.org/a"})
            self.assertEqual(len(fake.calls), calls, "identical bytes must not re-upload")
            writer.write_text("s", "a.md", "two", metadata={"url": "https://e.org/a"})
            remotes = fake.by_name("a.md")
            self.assertEqual(len(remotes), 1)
            self.assertEqual(fake.blobs[remotes[0]["id"]], b"two")
            self.assertEqual(writer.stats()["drive_updates"], 1)

    def test_md5_mismatch_raises_trashes_and_leaves_no_mirror_file(self):
        fake = FakeDrive()
        with tempfile.TemporaryDirectory() as temp:
            writer = make_writer(fake, Path(temp))
            fake.corrupt_next_upload = True
            with self.assertRaisesRegex(DRIVE.DriveError, "md5 mismatch"):
                writer.write_text("s", "bad.md", "content")
            self.assertEqual(fake.by_name("bad.md"), [])
            self.assertFalse((Path(temp) / "s" / "bad.md").exists())
            self.assertFalse(writer.artifact_exists("s/bad.md"))

    def test_docx_failure_rolls_back_markdown_on_drive(self):
        fake = FakeDrive()
        with tempfile.TemporaryDirectory() as temp:
            writer = make_writer(fake, Path(temp))
            with patch.object(ARCHIVE, "_write_docx", side_effect=RuntimeError("simulated DOCX failure")):
                with self.assertRaisesRegex(RuntimeError, "simulated DOCX failure"):
                    ARCHIVE.write_article_outputs(make_article(), "watv.org-truth", paths_module=writer)
            self.assertEqual([f for f in fake.files.values() if f["name"].endswith(".md") and not f["trashed"]], [])
            self.assertEqual(list(Path(temp).rglob("*.md")), [])

    def test_retries_server_errors_and_refreshes_expired_token(self):
        fake = FakeDrive()
        with tempfile.TemporaryDirectory() as temp:
            writer = make_writer(fake, Path(temp))
            fake.fail_next = [503, 429]
            writer.write_text("s", "a.md", "x")
            fake.expire_token_once = True
            writer.write_text("s", "b.md", "y")
        self.assertEqual(fake.token_calls, 2)
        self.assertEqual(len(fake.by_name("a.md")), 1)

    def test_token_failure_never_echoes_secrets(self):
        class Refusing(FakeDrive):
            def post(self, url, data=None, timeout=None):
                return FakeResponse(400, {"error": "invalid_grant", "client_id": "cid"})

        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(DRIVE.DriveError) as ctx:
                make_writer(Refusing(), Path(temp))
        self.assertNotIn("csecret", str(ctx.exception))
        self.assertNotIn("rtoken", str(ctx.exception))

    def test_missing_credentials_rejected(self):
        with self.assertRaises(DRIVE.DriveError):
            DRIVE.DriveClient.from_env({})

    def test_long_url_round_trips_through_chunks(self):
        url = "https://watv.org/faith_life/" + "%EC%95%88" * 40
        props = DRIVE.encode_url_properties(url)
        self.assertIn("url_parts", props)
        for key, value in props.items():
            self.assertLessEqual(len(key.encode()) + len(value.encode()), DRIVE.APP_PROPERTY_LIMIT)
        self.assertEqual(DRIVE.decode_url_properties(props), url)
        self.assertEqual(DRIVE.decode_url_properties(DRIVE.encode_url_properties("https://e.org/x")), "https://e.org/x")

    def test_sanitize_matches_paths_module(self):
        sys.path.insert(0, str(PROJECT / "apps" / "helper-daemon"))
        import paths

        for name in ("a/b:c?.md", "  spaced  name .docx", "", "..."):
            self.assertEqual(DRIVE.sanitize_filename(name), paths.sanitize_filename(name))

    def test_index_build_save_load_and_done_urls(self):
        fake = FakeDrive()
        with tempfile.TemporaryDirectory() as temp:
            writer = make_writer(fake, Path(temp) / "m")
            ARCHIVE.write_article_outputs(make_article(), "watv.org-truth", paths_module=writer)
            index = DRIVE.DriveIndex.build(writer.client, writer.root_id)
            self.assertEqual(len(index.entries), 2)
            self.assertEqual(list(index.done_urls()), ["https://watv.org/bible_word/the-truth"])
            saved = index.save(Path(temp) / "drive-index.json")
            loaded = DRIVE.DriveIndex.load(saved)
            self.assertEqual(loaded.to_json(), index.to_json())
            self.assertEqual(DRIVE.DriveIndex.load(Path(temp) / "missing.json").entries, {})


class ArchiveWithDriveTests(unittest.TestCase):
    def test_relative_paths_and_reset_missing_done_use_drive_index(self):
        fake = FakeDrive()
        with tempfile.TemporaryDirectory() as temp:
            mirror = Path(temp) / "mirror"
            writer = make_writer(fake, mirror)
            article = make_article()
            store = ARCHIVE.ArchiveStore(Path(temp) / "db.sqlite3", output_root=writer.output_root())
            store.enqueue("watv.org/truth", [ARCHIVE.DiscoveredItem(article.url)])
            md_path, docx_path = ARCHIVE.write_article_outputs(article, "watv.org-truth", paths_module=writer)
            store.record_success("watv.org/truth", article.url, article.title, article.captured_at, md_path, docx_path)
            row = store.conn.execute("SELECT md_path, docx_path FROM items").fetchone()
            self.assertEqual(tuple(row), (f"watv.org-truth/{md_path.name}", f"watv.org-truth/{docx_path.name}"))
            # Local mirror gone (a fresh runner) but Drive still has both files.
            for p in mirror.rglob("*"):
                if p.is_file():
                    p.unlink()
            self.assertEqual(store.reset_missing_done("watv.org/truth", exists=writer.artifact_exists), 0)
            # Someone trashed the DOCX on Drive: the next run re-queues the page.
            fake.by_name(docx_path.name)[0]["trashed"] = True
            writer.refresh_index()
            self.assertEqual(store.reset_missing_done("watv.org/truth", exists=writer.artifact_exists), 1)
            self.assertEqual(store.counts("watv.org/truth")["pending"], 1)
            store.close()

    def test_relativize_existing_absolute_mac_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "Browser Shield"
            (root / "watv.org-truth").mkdir(parents=True)
            md = root / "watv.org-truth" / "x.md"
            docx = root / "watv.org-truth" / "x.docx"
            md.write_text("m")
            docx.write_text("d")
            db = Path(temp) / "db.sqlite3"
            legacy = ARCHIVE.ArchiveStore(db)
            legacy.enqueue("watv.org/truth", [ARCHIVE.DiscoveredItem("https://watv.org/bible_word/x")])
            legacy.record_success("watv.org/truth", "https://watv.org/bible_word/x", "x", "t", md, docx)
            self.assertEqual(legacy.conn.execute("SELECT md_path FROM items").fetchone()[0], str(md))
            legacy.close()
            store = ARCHIVE.ArchiveStore(db, output_root=root)
            self.assertEqual(store.conn.execute("SELECT md_path, docx_path FROM items").fetchone()[:], ("watv.org-truth/x.md", "watv.org-truth/x.docx"))
            self.assertEqual(store.conn.execute("SELECT md_path FROM manifest").fetchone()[0], "watv.org-truth/x.md")
            self.assertEqual(store.reset_missing_done("watv.org/truth"), 0)
            docx.unlink()
            self.assertEqual(store.reset_missing_done("watv.org/truth"), 1)
            store.close()

    def test_run_report_json_has_no_outputs_and_compaction(self):
        with tempfile.TemporaryDirectory() as temp:
            store = ARCHIVE.ArchiveStore(Path(temp) / "db.sqlite3")
            run_id = store.start_run("watv.org/truth")
            store.finish_run(run_id, {"status": "complete", "outputs": [{"url": "u"}] * 3, "archived": 3})
            stored = json.loads(store.conn.execute("SELECT report_json FROM runs").fetchone()[0])
            self.assertNotIn("outputs", stored)
            store.conn.execute(
                "INSERT INTO runs(run_id,site,started_at,status,report_json) VALUES('old','watv.org/truth','t','complete',?)",
                (json.dumps({"outputs": [{"url": "a"}, {"url": "b"}], "archived": 2}),),
            )
            store.conn.commit()
            self.assertEqual(store.compact_run_reports(), 1)
            old = json.loads(store.conn.execute("SELECT report_json FROM runs WHERE run_id='old'").fetchone()[0])
            self.assertEqual(old, {"archived": 2, "outputs_count": 2})
            store.close()

    def test_refresh_docx_through_drive_renames_and_trashes_old_pair(self):
        fake = FakeDrive()
        with tempfile.TemporaryDirectory() as temp:
            seed_writer = make_writer(fake, Path(temp) / "seed")
            source_url = "https://watv.org/bible_word/the-truth"
            legacy_md = (
                "---\ntitle: \"The Truth\"\n"
                f"url: \"{source_url}\"\n"
                "domain: \"watv.org\"\ncaptured_at: \"2026-08-11T00:00:00+00:00\"\n---\n\n# The Truth\n\nA preserved Watv article.\n"
            )
            seed_writer.write_text("watv.org-truth", "legacy-truth-capture.md", legacy_md, metadata={"url": source_url})
            seed_writer.write_text("watv.org-truth", "legacy-truth-capture.docx", "old docx", metadata={"url": source_url})

            mirror = Path(temp) / "runner-mirror"
            writer = make_writer(fake, mirror)
            writer.refresh_index()
            self.assertEqual(writer.materialize_site("watv.org-truth"), 1)
            self.assertEqual(writer.materialize_site("watv.org-truth"), 0, "matching copies are not downloaded twice")
            store = ARCHIVE.ArchiveStore(Path(temp) / "db.sqlite3", output_root=mirror)
            report = ARCHIVE.refresh_site_docx(
                "watv.org/truth",
                paths_module=writer,
                store=store,
                ledger=ARCHIVE.RebuildLedger(Path(temp) / "ledger.json"),
                deep_verify=True,
            )
            store.close()
            self.assertEqual((report["refreshed"], report["renamed"], report["failed"], report["evicted"]), (1, 1, 0, 0))
            stem = ARCHIVE._safe_stem("The Truth", source_url)
            live = sorted(f["name"] for f in fake.files.values() if not f["trashed"] and f["mimeType"] != DRIVE.FOLDER_MIME)
            self.assertEqual(live, [f"{stem}.docx", f"{stem}.md"])
            trashed = sorted(f["name"] for f in fake.files.values() if f["trashed"])
            self.assertEqual(trashed, ["legacy-truth-capture.docx", "legacy-truth-capture.md"])
            new_md = fake.by_name(f"{stem}.md")[0]
            self.assertEqual(new_md["appProperties"]["url"], source_url)


class MainWiringTests(unittest.TestCase):
    def test_main_drive_api_discover_saves_index_and_beats(self):
        fake = FakeDrive()
        beats: list[tuple[str, str]] = []

        def fake_beat(job, status, **_kwargs):
            beats.append((job, status))
            return False

        class QuietRunner:
            def __init__(self, store, **kwargs):
                self.store = store
                self.paths = kwargs["paths_module"]
                self.last_report = None

            def run_site(self, key, **_kwargs):
                self.paths.write_text("watv.org-truth", "probe.md", "x", metadata={"url": "https://watv.org/x"})
                return {"site": key, "slug": "watv.org-truth", "status": "discovery_only", "discovered": 1, "archived": 0, "failed": 0, "pending": 1}

        real_client = DRIVE.DriveClient

        def client_from_env(*_a, **_k):
            return real_client("cid", "secret", "rt", session=fake, sleeper=lambda _s: None)

        with tempfile.TemporaryDirectory() as temp:
            index_path = Path(temp) / "state" / "drive-index.json"
            with patch.object(ARCHIVE, "ArchiveRunner", QuietRunner), patch.object(ARCHIVE, "send_ops_beat", fake_beat), patch.object(
                DRIVE.DriveClient, "from_env", classmethod(lambda cls, *a, **k: client_from_env())
            ):
                code = ARCHIVE.main(
                    [
                        "--site", "watv.org/truth", "--discover", "--writer", "drive-api",
                        "--db", str(Path(temp) / "db.sqlite3"),
                        "--drive-mirror", str(Path(temp) / "mirror"),
                        "--drive-index", str(index_path),
                        "--report-dir", str(Path(temp) / "reports"),
                        "--heartbeat-file", str(Path(temp) / "hb.jsonl"),
                        "--ledger-path", str(Path(temp) / "ledger.json"),
                    ]
                )
            self.assertEqual(code, 0)
            saved = json.loads(index_path.read_text())
            self.assertIn("watv.org-truth/probe.md", saved["entries"])
            self.assertEqual(beats, [("browser-shield-watv-emergency-archive", "start"), ("browser-shield-watv-emergency-archive", "ok")])
            heartbeat = json.loads((Path(temp) / "hb.jsonl").read_text().splitlines()[-1])
            self.assertTrue(heartbeat["ok"])
            self.assertIn("drive uploads: 1", heartbeat["detail"])

    def test_ops_beat_noop_without_env_and_payload_with_env(self):
        self.assertFalse(ARCHIVE.send_ops_beat("job", "start", env={}))
        sent = {}

        class Resp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def opener(request, timeout=None):
            sent["url"] = request.full_url
            sent["headers"] = dict(request.header_items())
            sent["body"] = json.loads(request.data)
            return Resp()

        ok = ARCHIVE.send_ops_beat(
            "browser-shield-watv-emergency-archive",
            "ok",
            detail="archived: 1",
            duration_s=12.34,
            env={"OPS_BEAT_URL": "https://example.supabase.co/functions/v1/beat", "OPS_TOKEN_CLOUD": "t0k", "OPS_HOST": "gha", "GITHUB_RUN_ID": "42"},
            opener=opener,
        )
        self.assertTrue(ok)
        body = sent["body"]
        self.assertEqual((body["v"], body["job"], body["host"], body["status"], body["run_id"], body["duration_s"]), (1, "browser-shield-watv-emergency-archive", "gha", "ok", "42", 12.3))
        self.assertRegex(body["ts"], r"\+00:00$")
        self.assertEqual(sent["headers"].get("X-ops-token"), "t0k")

    def test_ops_beat_failure_is_swallowed(self):
        def opener(_request, timeout=None):
            raise OSError("down")

        self.assertFalse(ARCHIVE.send_ops_beat("j", "ok", env={"OPS_BEAT_URL": "https://x", "OPS_TOKEN_CLOUD": "t"}, opener=opener))


class StateTests(unittest.TestCase):
    def _make_db(self, path: Path, urls: list[str], status="done"):
        store = ARCHIVE.ArchiveStore(path)
        store.enqueue("watv.org/truth", [ARCHIVE.DiscoveredItem(u) for u in urls])
        store.conn.execute("UPDATE items SET status=?, md_path='watv.org-truth/' || substr(url, -1) || '.md', docx_path='watv.org-truth/' || substr(url, -1) || '.docx'", (status,))
        store.conn.commit()
        store.close()

    def test_dump_restore_round_trip_is_deterministic(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "a.sqlite3"
            self._make_db(db, ["https://watv.org/bible_word/a", "https://watv.org/bible_word/b"])
            out = Path(temp) / "state" / "state.sql.gz"
            STATE.dump(db, out, None)
            first = out.read_bytes()
            STATE.dump(db, out, None)
            self.assertEqual(out.read_bytes(), first, "same state must give identical bytes")
            restored = Path(temp) / "b.sqlite3"
            result = STATE.restore(out, restored, Path(temp) / "baseline.json")
            self.assertEqual((result["items"], result["done"], result["fresh"]), (2, 2, False))
            self.assertIn("INSERT INTO", gzip.decompress(first).decode())

    def test_restore_without_dump_is_fresh(self):
        with tempfile.TemporaryDirectory() as temp:
            result = STATE.restore(Path(temp) / "none.sql.gz", Path(temp) / "db.sqlite3", None)
            self.assertTrue(result["fresh"])
            self.assertEqual(result["items"], 0)

    def test_dump_refuses_to_shrink_state(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "a.sqlite3"
            self._make_db(db, ["https://watv.org/bible_word/a", "https://watv.org/bible_word/b"])
            out = Path(temp) / "state.sql.gz"
            STATE.dump(db, out, None)
            baseline = Path(temp) / "baseline.json"
            STATE.restore(out, Path(temp) / "work.sqlite3", baseline)
            empty = Path(temp) / "empty.sqlite3"
            ARCHIVE.ArchiveStore(empty).close()
            with self.assertRaises(SystemExit):
                STATE.dump(empty, Path(temp) / "new.sql.gz", baseline)

    def test_summary_lists_counts_only(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "a.sqlite3"
            self._make_db(db, ["https://watv.org/bible_word/a"])
            store = ARCHIVE.ArchiveStore(db)
            store.finish_run(store.start_run("watv.org/truth"), {"status": "complete"}, "complete")
            store.close()
            reports = Path(temp) / "reports"
            reports.mkdir()
            (reports / "watv.org-truth.json").write_text(json.dumps({"site": "watv.org/truth", "status": "complete", "discovered": 5, "archived": 5}))
            text = STATE.summary(db, reports)
            self.assertIn("| watv.org/truth | complete | 5 |", text)
            self.assertIn("Last successful run per site", text)
            self.assertIn("1 items, 1 done", text)

    def test_seed_from_index_recovers_done_rows(self):
        with tempfile.TemporaryDirectory() as temp:
            index = {
                "root_id": "r",
                "entries": {
                    "watv.org-truth/a.md": {"id": "1", "url": "https://watv.org/bible_word/a/"},
                    "watv.org-truth/a.docx": {"id": "2", "url": "https://watv.org/bible_word/a/"},
                    "watv.org-truth/orphan.md": {"id": "3", "url": "https://watv.org/bible_word/o"},
                },
            }
            path = Path(temp) / "drive-index.json"
            path.write_text(json.dumps(index))
            db = Path(temp) / "db.sqlite3"
            self.assertEqual(STATE.seed_from_index(path, db), {"recovered": 1, "skipped": 1})
            conn = sqlite3.connect(db)
            self.assertEqual(conn.execute("SELECT site,url,status,md_path FROM items").fetchall(), [("watv.org/truth", "https://watv.org/bible_word/a", "done", "watv.org-truth/a.md")])
            conn.close()


class ParityTests(unittest.TestCase):
    def _db(self, path: Path, done: list[str], failed: list[str] = (), runs_days: int = 0):
        store = ARCHIVE.ArchiveStore(path)
        store.enqueue("watv.org/truth", [ARCHIVE.DiscoveredItem(u) for u in [*done, *failed]])
        store.conn.execute("UPDATE items SET discovered_at='2026-09-01T00:00:00+00:00'")
        for u in done:
            store.conn.execute("UPDATE items SET status='done' WHERE url=?", (u,))
        for u in failed:
            store.conn.execute("UPDATE items SET status='failed' WHERE url=?", (u,))
        from datetime import datetime, timedelta, timezone

        for offset in range(1, runs_days + 1):
            stamp = (datetime.now(timezone.utc) - timedelta(days=offset)).replace(microsecond=0).isoformat()
            store.conn.execute(
                "INSERT INTO runs(run_id,site,started_at,ended_at,status) VALUES(?,?,?,?,?)",
                (f"r{offset}", "watv.org/truth", stamp, stamp, "complete"),
            )
        store.conn.commit()
        store.close()

    def test_parity_passes_and_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            mac = Path(temp) / "mac.sqlite3"
            cloud = Path(temp) / "cloud.sqlite3"
            urls = [f"https://watv.org/bible_word/{c}" for c in "abc"]
            self._db(mac, urls, failed=["https://watv.org/bible_word/z"])
            self._db(cloud, urls, runs_days=7)
            STATE.dump(cloud, Path(temp) / "cloud.sql.gz", None)
            args = ["--mac-db", str(mac), "--cloud-dump", str(Path(temp) / "cloud.sql.gz"), "--site", "watv.org/truth"]
            with patch("sys.stdout"):
                self.assertEqual(PARITY.main(args), 0)
            self._db(Path(temp) / "short.sqlite3", urls[:2], runs_days=3)
            args = ["--mac-db", str(mac), "--cloud-db", str(Path(temp) / "short.sqlite3"), "--site", "watv.org/truth"]
            report = PARITY.run(_ns(args))
            self.assertFalse(report["pass"])
            self.assertEqual(report["sites"]["watv.org/truth"]["urls"]["only_mac_outside_grace"], [urls[2]])
            self.assertEqual(len(report["freshness"]["missing"]), 4)

    def test_content_check_ignores_capture_time(self):
        with tempfile.TemporaryDirectory() as temp:
            mac_root = Path(temp) / "mac"
            cloud_root = Path(temp) / "cloud"
            url = "https://watv.org/bible_word/a"
            for root, stamp in ((mac_root, "2026-09-01"), (cloud_root, "2026-10-05")):
                (root / "watv.org-truth").mkdir(parents=True)
                (root / "watv.org-truth" / "a.md").write_text(f"---\ncaptured_at: \"{stamp}\"\n---\n\n# A\n\nSame body.\n")
                from docx import Document

                doc = Document()
                doc.add_paragraph("A")
                doc.add_paragraph("Same body.")
                doc.save(root / "watv.org-truth" / "a.docx")
            for name, root in (("mac", mac_root), ("cloud", cloud_root)):
                store = ARCHIVE.ArchiveStore(Path(temp) / f"{name}.sqlite3", output_root=root)
                store.enqueue("watv.org/truth", [ARCHIVE.DiscoveredItem(url)])
                store.record_success("watv.org/truth", url, "A", "t", root / "watv.org-truth" / "a.md", root / "watv.org-truth" / "a.docx")
                store.close()
            args = _ns(["--mac-db", str(Path(temp) / "mac.sqlite3"), "--cloud-db", str(Path(temp) / "cloud.sqlite3"), "--site", "watv.org/truth", "--mac-root", str(mac_root), "--cloud-root", str(cloud_root), "--days", "0"])
            report = PARITY.run(args)
            content = report["sites"]["watv.org/truth"]["content"]
            self.assertEqual((content["sampled"], content["docx_checked"], content["mismatched"]), (1, 1, []))
            self.assertTrue(report["pass"])
            (cloud_root / "watv.org-truth" / "a.md").write_text("---\ncaptured_at: \"x\"\n---\n\n# A\n\nChanged.\n")
            self.assertFalse(PARITY.run(args)["pass"])


def _ns(argv):
    args = PARITY.build_parser().parse_args(argv)
    args.sites = args.sites or list(PARITY.DEFAULT_SITES)
    return args


if __name__ == "__main__":
    unittest.main(verbosity=2)
