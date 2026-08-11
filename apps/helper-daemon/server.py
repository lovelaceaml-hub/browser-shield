#!/usr/bin/env python3
"""
Browser Shield Mac Helper Daemon HTTP Server.
Runs on http://127.0.0.1:8765 (or configurable port).
Handles status, transcription, crawling, article capture, master volume docx compilation, job tracking, and document management.
"""

import os
import sys
import json
import uuid
import re
import urllib.parse
import urllib.request
import subprocess
import threading
import time
import argparse
import tempfile
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from html.parser import HTMLParser

# Path resolutions
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS_DIR = PROJECT_ROOT / "apps" / "macos-container" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

try:
    import build_master_volume
    import transcriber_pipeline
    import cleaner
except ImportError as e:
    print(f"Warning: Module import issue: {e}", file=sys.stderr)

PORT = int(os.environ.get("PORT", "8765"))
HOST = os.environ.get("HOST", "127.0.0.1")

JOBS_LOCK = threading.Lock()
JOBS = {}  # job_id -> dict

MONITORS_LOCK = threading.Lock()
MONITORS = {}  # monitor_id -> dict

def is_valid_host(host_header: str) -> bool:
    if not host_header:
        return False
    host_clean = host_header.split(",")[0].strip().lower()
    hostname = host_clean.split(":")[0]
    return hostname in {"127.0.0.1", "localhost"}

def sanitize_filename(name: str) -> str:
    name = re.sub(r'[\\/*?:"<>|]', "", name)
    name = re.sub(r'\s+', "_", name)
    return name.strip("_") or "doc"

DRIVE_ROOT = os.path.expanduser("~/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My Drive/Anthony Mac Storage/Browser Shield")

def get_default_captures_dir() -> str:
    if os.path.exists(os.path.dirname(DRIVE_ROOT)):
        d = os.path.join(DRIVE_ROOT, "Website Captures")
        os.makedirs(d, exist_ok=True)
        return d
    return os.path.expanduser("~/Downloads/Website Captures")

def get_default_transcripts_dir() -> str:
    if os.path.exists(os.path.dirname(DRIVE_ROOT)):
        d = os.path.join(DRIVE_ROOT, "Video Transcripts")
        os.makedirs(d, exist_ok=True)
        return d
    return os.path.expanduser("~/Documents/Video Transcripts")

def is_path_allowed(target_path: str) -> bool:
    if not target_path:
        return False
    try:
        real_target = os.path.realpath(target_path)
    except Exception:
        return False

    allowed_bases = [
        os.path.realpath(os.path.expanduser("~/Downloads/Website Captures")),
        os.path.realpath(os.path.expanduser("~/Documents/Video Transcripts")),
        os.path.realpath(get_default_captures_dir()),
        os.path.realpath(get_default_transcripts_dir()),
        os.path.realpath("/tmp"),
        os.path.realpath(os.path.expanduser("/tmp")),
        os.path.realpath(tempfile.gettempdir())
    ]

    for base in allowed_bases:
        try:
            common = os.path.commonpath([real_target, base])
            if common == base:
                return True
        except Exception:
            continue
    return False

class LinkExtractor(HTMLParser):
    def __init__(self, base_url: str):
        super().__init__()
        self.base_url = base_url
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "a":
            for name, value in attrs:
                if name.lower() == "href" and value:
                    val_str = value.strip()
                    if not val_str or val_str.startswith("#") or val_str.lower().startswith("javascript:"):
                        continue
                    abs_url = urllib.parse.urljoin(self.base_url, val_str)
                    parsed = urllib.parse.urlparse(abs_url)
                    if parsed.scheme in ("http", "https"):
                        clean_url = urllib.parse.urlunparse((
                            parsed.scheme,
                            parsed.netloc,
                            parsed.path,
                            parsed.params,
                            parsed.query,
                            ""
                        ))
                        if clean_url not in self.links:
                            self.links.append(clean_url)

def extract_links_from_url(url: str, timeout: int = 10) -> list:
    import ssl
    ctx = ssl._create_unverified_context()
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            html_bytes = resp.read()
            html_text = html_bytes.decode("utf-8", errors="ignore")
            parser = LinkExtractor(url)
            parser.feed(html_text)
            return parser.links
    except Exception as e:
        print(f"Error crawling URL {url}: {e}", file=sys.stderr)
        return []

def crawl_url_depth(start_url: str, depth: int = 1, max_links: int = 50) -> list:
    visited = set()
    to_visit = [(start_url, 1)]
    discovered = []

    while to_visit and len(discovered) < max_links:
        current_url, current_depth = to_visit.pop(0)
        if current_url in visited:
            continue
        visited.add(current_url)

        links = extract_links_from_url(current_url)
        for link in links:
            if link not in discovered:
                discovered.append(link)
                if current_depth < depth and len(discovered) < max_links:
                    if urllib.parse.urlparse(link).netloc == urllib.parse.urlparse(start_url).netloc:
                        to_visit.append((link, current_depth + 1))

    return discovered

class BrowserShieldDaemonHandler(BaseHTTPRequestHandler):
    def _set_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Requested-With")

    def _send_json(self, data: dict, status_code: int = 200):
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self._set_cors_headers()
        self.end_headers()
        self.wfile.write(json.dumps(data, indent=2).encode("utf-8"))

    def _send_error(self, message: str, status_code: int = 400):
        self._send_json({"ok": False, "error": message}, status_code=status_code)

    def do_OPTIONS(self):
        self.send_response(204)
        self._set_cors_headers()
        self.end_headers()

    def _verify_host(self) -> bool:
        host = self.headers.get("Host", "")
        if not is_valid_host(host):
            self._send_error("Forbidden: Invalid Host header", status_code=403)
            return False
        return True

    def do_GET(self):
        try:
            if not self._verify_host():
                return

            parsed_url = urllib.parse.urlparse(self.path)
            path = parsed_url.path.rstrip("/")
            query = urllib.parse.parse_qs(parsed_url.query)

            if path == "" or path == "/status":
                with JOBS_LOCK:
                    active_count = sum(1 for j in JOBS.values() if j.get("status") in ("queued", "running"))
                self._send_json({
                    "ok": True,
                    "version": "2.0.0",
                    "daemon": "BrowserShieldHelper",
                    "activeJobs": active_count
                })
                return

            if path == "/jobs":
                type_filter = query.get("type", [None])[0]
                with JOBS_LOCK:
                    job_list = list(JOBS.values())
                if type_filter and type_filter != "all":
                    job_list = [j for j in job_list if j.get("type") == type_filter]
                self._send_json({"jobs": job_list})
                return

            if path.startswith("/jobs/"):
                job_id = path[len("/jobs/"):]
                with JOBS_LOCK:
                    job = JOBS.get(job_id)
                if not job:
                    self._send_error(f"Job not found: {job_id}", status_code=404)
                    return
                self._send_json(job)
                return

            if path == "/monitors":
                with MONITORS_LOCK:
                    m_list = list(MONITORS.values())
                self._send_json({"monitors": m_list})
                return

            if path == "/documents":
                category_filter = query.get("category", [None])[0]
                docs = self._list_documents(category_filter=category_filter)
                self._send_json({"documents": docs})
                return

            if path == "/open":
                target_path = query.get("file", [None])[0]
                job_id = query.get("job", [None])[0]

                if not target_path and job_id:
                    with JOBS_LOCK:
                        job = JOBS.get(job_id)
                    if job and job.get("result"):
                        res = job["result"]
                        target_path = res.get("main_file") or res.get("clean_docx") or res.get("timestamped_docx") or res.get("handbook_path") or res.get("docx_path")

                if not target_path or not os.path.exists(target_path):
                    self._send_error("File or directory not found", status_code=404)
                    return

                if not is_path_allowed(target_path):
                    self._send_error("Forbidden: Path outside allowed output directories", status_code=403)
                    return

                try:
                    subprocess.run(["open", "-R", target_path], check=True)
                    self._send_json({"ok": True, "path": target_path})
                except Exception as e:
                    self._send_error(f"Failed to open file in Finder: {e}", status_code=500)
                return

            self._send_error("Route not found", status_code=404)
        except Exception as e:
            self._send_error(f"Request processing error: {e}", status_code=400)

    def do_POST(self):
        try:
            if not self._verify_host():
                return

            parsed_url = urllib.parse.urlparse(self.path)
            path = parsed_url.path.rstrip("/")

            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length) if content_length > 0 else b"{}"

            try:
                body = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception:
                self._send_error("Invalid JSON payload", status_code=400)
                return

            if not isinstance(body, dict):
                self._send_error("Invalid JSON payload: expected a JSON object", status_code=400)
                return

            if path == "/transcribe":
                url = body.get("url")
                if not url:
                    self._send_error("Missing required parameter: url")
                    return

                audio_only = body.get("audio_only", True)
                language = body.get("language", None)
                output_dir = body.get("output_dir", None)

                job_id = f"job_{uuid.uuid4().hex[:8]}"
                job_record = {
                    "id": job_id,
                    "type": "transcribe",
                    "url": url,
                    "status": "queued",
                    "progress": 0,
                    "detail": "Queued for transcription",
                    "error": None,
                    "created": datetime.now().isoformat(),
                    "result": None
                }

                with JOBS_LOCK:
                    JOBS[job_id] = job_record

                threading.Thread(
                    target=self._run_transcription_worker,
                    args=(job_id, url, audio_only, language, output_dir),
                    daemon=True
                ).start()

                self._send_json({
                    "id": job_id,
                    "status": "queued",
                    "title": url,
                    "message": "Transcription job enqueued successfully"
                }, status_code=202)
                return

            if path == "/crawl":
                url = body.get("url")
                if not url:
                    self._send_error("Missing required parameter: url")
                    return

                mode = body.get("mode", "category")
                depth = body.get("depth", 2)

                job_id = f"crawl_{uuid.uuid4().hex[:8]}"
                job_record = {
                    "id": job_id,
                    "type": "crawl",
                    "url": url,
                    "mode": mode,
                    "depth": depth,
                    "status": "queued",
                    "progress": 0,
                    "detail": "Crawl job initialized",
                    "discovered_links": [],
                    "created": datetime.now().isoformat(),
                    "result": None
                }

                with JOBS_LOCK:
                    JOBS[job_id] = job_record

                threading.Thread(
                    target=self._run_crawl_worker,
                    args=(job_id, url, mode, depth),
                    daemon=True
                ).start()

                self._send_json({
                    "id": job_id,
                    "status": "queued",
                    "discovered_links": [],
                    "message": "Crawl job enqueued"
                }, status_code=202)
                return

            if path == "/capture":
                art_data_raw = body.get("article_json")
                if art_data_raw is not None:
                    if isinstance(art_data_raw, str):
                        try:
                            art_data = json.loads(art_data_raw)
                        except Exception:
                            self._send_error("Invalid article_json payload", status_code=400)
                            return
                    else:
                        art_data = art_data_raw
                    if not isinstance(art_data, dict):
                        self._send_error("Invalid article_json payload: expected a dictionary object", status_code=400)
                        return
                else:
                    art_data = body

                title = art_data.get("title", "Captured Article")
                url = art_data.get("url", "")
                domain = art_data.get("domain") or urllib.parse.urlparse(url).netloc or "web"
                content = art_data.get("content_html") or art_data.get("content") or art_data.get("text") or art_data.get("mainText") or ""
                captured_at = art_data.get("capturedAt") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")

                out_dir = body.get("output_dir") or get_default_captures_dir()
                domain_dir = os.path.join(out_dir, sanitize_filename(domain))
                os.makedirs(domain_dir, exist_ok=True)

                safe_title = sanitize_filename(title)
                md_path = os.path.join(domain_dir, f"{safe_title}.md")
                docx_path = os.path.join(domain_dir, f"{safe_title}.docx")

                md_text = f"# {title}\n\n**Source:** {url}  \n**Domain:** {domain}  \n**Captured:** {captured_at}  \n\n---\n\n{content}\n"
                with open(md_path, "w", encoding="utf-8") as f:
                    f.write(md_text)

                article_obj = {
                    "title": title,
                    "url": url,
                    "domain": domain,
                    "capturedAt": captured_at,
                    "content": content
                }
                try:
                    build_master_volume.compile_articles([article_obj], docx_path, title=title)
                except Exception as e:
                    print(f"Warning: docx generation failed: {e}", file=sys.stderr)

                self._send_json({
                    "ok": True,
                    "title": title,
                    "docx_path": docx_path,
                    "md_path": md_path
                })
                return

            if path == "/compile":
                articles = body.get("articles") or body.get("articles_json") or []
                if isinstance(articles, str):
                    try:
                        articles = json.loads(articles)
                    except Exception:
                        articles = []

                if not isinstance(articles, list):
                    articles = []

                title = body.get("title") or "Website Captures — Master Volume Handbook"
                subtitle = body.get("subtitle") or "Compiled Web Articles & Sovereignty Archive"
                out_dir = body.get("output_dir") or get_default_captures_dir()

                if not articles:
                    self._send_error("Missing articles array in compile payload")
                    return

                safe_name = sanitize_filename(title)
                handbook_path = os.path.join(out_dir, f"{safe_name}.docx")

                try:
                    build_master_volume.build_master_volume_docx(articles, handbook_path, title=title, subtitle=subtitle)
                    self._send_json({
                        "ok": True,
                        "handbook_path": handbook_path,
                        "articles_compiled": len(articles)
                    })
                except Exception as e:
                    self._send_error(f"Failed to compile master volume: {e}", status_code=500)
                return

            if path == "/monitors":
                url = body.get("url")
                if not url:
                    self._send_error("Missing required parameter: url")
                    return

                m_id = body.get("id") or f"mon_{uuid.uuid4().hex[:8]}"
                title = body.get("title") or url
                interval_hours = int(body.get("intervalHours", 24))
                enabled = body.get("enabled", True)

                mon_record = {
                    "id": m_id,
                    "url": url,
                    "title": title,
                    "intervalHours": interval_hours,
                    "enabled": enabled,
                    "lastCheckedAt": datetime.now().isoformat(),
                    "knownLinksCount": 0
                }

                with MONITORS_LOCK:
                    MONITORS[m_id] = mon_record

                self._send_json({"ok": True, "monitor": mon_record})
                return

            if path == "/monitors/delete":
                m_id = body.get("id")
                if not m_id:
                    self._send_error("Missing monitor id")
                    return

                with MONITORS_LOCK:
                    removed = MONITORS.pop(m_id, None)

                self._send_json({"ok": True, "removed": bool(removed)})
                return

            self._send_error("Route not found", status_code=404)
        except Exception as e:
            self._send_error(f"Request processing error: {e}", status_code=400)

    def _run_transcription_worker(self, job_id: str, url: str, audio_only: bool, language: str, output_dir: str):
        with JOBS_LOCK:
            if job_id in JOBS:
                JOBS[job_id]["status"] = "running"
                JOBS[job_id]["progress"] = 10
                JOBS[job_id]["detail"] = "Downloading audio stream with yt-dlp"

        try:
            res = transcriber_pipeline.run_transcription_pipeline(
                url=url,
                audio_only=audio_only,
                language=language,
                output_dir=output_dir
            )
            with JOBS_LOCK:
                if job_id in JOBS:
                    JOBS[job_id]["status"] = "completed"
                    JOBS[job_id]["progress"] = 100
                    JOBS[job_id]["detail"] = "Transcription completed successfully"
                    JOBS[job_id]["result"] = res
                    JOBS[job_id]["main_file"] = res.get("clean_docx")
        except Exception as e:
            with JOBS_LOCK:
                if job_id in JOBS:
                    JOBS[job_id]["status"] = "failed"
                    JOBS[job_id]["error"] = str(e)
                    JOBS[job_id]["detail"] = f"Error: {e}"

    def _run_crawl_worker(self, job_id: str, url: str, mode: str, depth: int):
        with JOBS_LOCK:
            if job_id in JOBS:
                JOBS[job_id]["status"] = "running"
                JOBS[job_id]["progress"] = 30
                JOBS[job_id]["detail"] = f"Extracting links from {url}"

        try:
            discovered = crawl_url_depth(url, depth=depth)
            with JOBS_LOCK:
                if job_id in JOBS:
                    JOBS[job_id]["status"] = "completed"
                    JOBS[job_id]["progress"] = 100
                    JOBS[job_id]["detail"] = "Crawl finished"
                    JOBS[job_id]["discovered_links"] = discovered
                    JOBS[job_id]["result"] = {"discovered_links": discovered}
        except Exception as e:
            with JOBS_LOCK:
                if job_id in JOBS:
                    JOBS[job_id]["status"] = "failed"
                    JOBS[job_id]["error"] = str(e)
                    JOBS[job_id]["detail"] = f"Crawl failed: {e}"
                    JOBS[job_id]["discovered_links"] = []
                    JOBS[job_id]["result"] = {"discovered_links": [], "error": str(e)}

    def _list_documents(self, category_filter: str = None) -> list:
        documents = []

        dirs_to_scan = []
        if not category_filter or category_filter == "captures":
            dirs_to_scan.append(("captures", get_default_captures_dir()))
            dirs_to_scan.append(("captures", os.path.expanduser("~/Downloads/Website Captures")))
        if not category_filter or category_filter == "transcripts":
            dirs_to_scan.append(("transcripts", get_default_transcripts_dir()))
            dirs_to_scan.append(("transcripts", os.path.expanduser("~/Documents/Video Transcripts")))

        seen_paths = set()
        for cat, base_dir in dirs_to_scan:
            if not os.path.exists(base_dir):
                continue
            for root, _, files in os.walk(base_dir):
                for f in files:
                    if f.endswith((".docx", ".md")):
                        full_path = os.path.realpath(os.path.join(root, f))
                        if full_path in seen_paths:
                            continue
                        seen_paths.add(full_path)
                        try:
                            stat = os.stat(full_path)
                            documents.append({
                                "title": os.path.splitext(f)[0],
                                "path": full_path,
                                "size": stat.st_size,
                                "modifiedAt": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                                "category": cat
                            })
                        except Exception:
                            pass

        documents.sort(key=lambda d: d.get("modifiedAt", ""), reverse=True)
        return documents

def _run_site_monitor_worker():
    """Background monitor thread that periodically checks monitored sites for new URLs."""
    while True:
        try:
            time.sleep(300) # Check every 5 minutes
            with MONITORS_LOCK:
                monitors = list(MONITORS.values())

            for mon in monitors:
                if not mon.get("enabled"):
                    continue
                url = mon.get("url")
                if not url:
                    continue
                try:
                    links = extract_links_from_url(url)
                    with MONITORS_LOCK:
                        if mon["id"] in MONITORS:
                            MONITORS[mon["id"]]["lastCheckedAt"] = datetime.now().isoformat()
                            MONITORS[mon["id"]]["knownLinksCount"] = len(links)
                except Exception as err:
                    print(f"Site monitor error checking {url}: {err}", file=sys.stderr)
        except Exception:
            pass

def run_server(port: int = PORT, host: str = HOST):
    server_address = (host, port)
    httpd = HTTPServer(server_address, BrowserShieldDaemonHandler)
    threading.Thread(target=_run_site_monitor_worker, daemon=True).start()
    print(f"Browser Shield Helper Daemon running on http://{host}:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping daemon...")
        httpd.server_close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Browser Shield Mac Helper Daemon")
    parser.add_argument("--port", type=int, default=PORT, help="Port to listen on")
    parser.add_argument("--host", default=HOST, help="Host to bind to")
    args = parser.parse_args()

    PORT = args.port
    HOST = args.host
    run_server(port=args.port, host=args.host)
