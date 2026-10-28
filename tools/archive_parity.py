#!/usr/bin/env python3
"""Daily parity check: Mac archive database vs the cloud archive state.

Run on the Mac during the parallel week (docs/CLOUD-ARCHIVE.md, step B5).  It
never writes to either database: the Mac copy is opened read-only and
immutable, and the cloud state is restored into a temp file::

    cp "$HOME/Library/Application Support/Browser Shield/emergency-archive.sqlite3" /tmp/bs-mac.sqlite3
    git -C ~/Projects/browser-shield fetch origin archive-state
    git -C ~/Projects/browser-shield show origin/archive-state:state.sql.gz > /tmp/bs-cloud.sql.gz
    python3 tools/archive_parity.py --mac-db /tmp/bs-mac.sqlite3 --cloud-dump /tmp/bs-cloud.sql.gz \
        --mac-root "$HOME/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My Drive/Automation/Browser Shield" \
        --cloud-root "$HOME/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My Drive/Automation/Browser Shield (cloud)"

Checks (all must pass for 7 days before the Mac jobs are turned off):

1. URL sets: "done" URLs match, except pages first seen within ``--grace-hours``.
2. Failures: the cloud has no more terminal failures than the Mac.
3. Content: for ``--sample`` random shared URLs, the Markdown body (front matter
   capture time removed) is identical and the DOCX paragraph counts match.
   Skipped unless both ``--mac-root`` and ``--cloud-root`` are given.
4. Freshness: the cloud finished a run for every site on each of the last
   ``--days`` days.
5. Placeholders: an optional ``--refresh-report`` JSON reports ``evicted: 0``.

Prints a JSON report (counts and at most 20 example URLs per list, no page
content) and exits 0 when every check that ran passed, otherwise 1.
"""

from __future__ import annotations

import argparse
import gzip
import json
import random
import re
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Sequence


DEFAULT_SITES = ("watv.org/truth", "watv.org/faith-life")
EXAMPLES = 20


def open_readonly(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro&immutable=1", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def open_dump(dump: Path, workdir: Path) -> sqlite3.Connection:
    target = workdir / "cloud.sqlite3"
    conn = sqlite3.connect(str(target))
    conn.executescript(gzip.decompress(Path(dump).read_bytes()).decode("utf-8"))
    conn.commit()
    conn.row_factory = sqlite3.Row
    return conn


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def rows_by_url(conn: sqlite3.Connection, site: str, status: str) -> dict[str, sqlite3.Row]:
    return {str(r["url"]): r for r in conn.execute("SELECT * FROM items WHERE site=? AND status=?", (site, status))}


def first_seen(conn: sqlite3.Connection, site: str) -> dict[str, datetime | None]:
    return {str(r["url"]): _parse_ts(r["discovered_at"]) for r in conn.execute("SELECT url, discovered_at FROM items WHERE site=?", (site,))}


def check_urls(mac: sqlite3.Connection, cloud: sqlite3.Connection, site: str, now: datetime, grace: timedelta) -> dict[str, Any]:
    mac_done = set(rows_by_url(mac, site, "done"))
    cloud_done = set(rows_by_url(cloud, site, "done"))
    mac_seen = first_seen(mac, site)
    cloud_seen = first_seen(cloud, site)

    def recent(url: str) -> bool:
        stamps = [s for s in (mac_seen.get(url), cloud_seen.get(url)) if s is not None]
        return bool(stamps) and now - max(stamps) <= grace

    only_mac = sorted(mac_done - cloud_done)
    only_cloud = sorted(cloud_done - mac_done)
    hard_mac = [u for u in only_mac if not recent(u)]
    hard_cloud = [u for u in only_cloud if not recent(u)]
    return {
        "mac_done": len(mac_done),
        "cloud_done": len(cloud_done),
        "shared": len(mac_done & cloud_done),
        "only_mac": len(only_mac),
        "only_cloud": len(only_cloud),
        "only_mac_outside_grace": hard_mac[:EXAMPLES],
        "only_cloud_outside_grace": hard_cloud[:EXAMPLES],
        "pass": not hard_mac and not hard_cloud,
    }


def check_failures(mac: sqlite3.Connection, cloud: sqlite3.Connection, site: str) -> dict[str, Any]:
    mac_failed = set(rows_by_url(mac, site, "failed"))
    cloud_failed = set(rows_by_url(cloud, site, "failed"))
    return {
        "mac_failed": len(mac_failed),
        "cloud_failed": len(cloud_failed),
        "cloud_only_failures": sorted(cloud_failed - mac_failed)[:EXAMPLES],
        "pass": len(cloud_failed) <= len(mac_failed),
    }


def _strip_capture_time(markdown: str) -> str:
    return re.sub(r"^captured_at:.*$", "", markdown, count=1, flags=re.MULTILINE)


def _resolve(stored: str, root: Path | None) -> Path:
    path = Path(stored)
    if path.is_absolute() or root is None:
        return path
    return root / path


def _docx_paragraphs(path: Path) -> int | None:
    try:
        from docx import Document
    except ImportError:
        return None
    return len(Document(str(path)).paragraphs)


def check_content(
    mac: sqlite3.Connection,
    cloud: sqlite3.Connection,
    site: str,
    mac_root: Path,
    cloud_root: Path,
    sample: int,
    rng: random.Random,
) -> dict[str, Any]:
    mac_rows = rows_by_url(mac, site, "done")
    cloud_rows = rows_by_url(cloud, site, "done")
    shared = sorted(set(mac_rows) & set(cloud_rows))
    picked = rng.sample(shared, min(sample, len(shared)))
    mismatched: list[str] = []
    unreadable: list[str] = []
    docx_checked = 0
    for url in picked:
        try:
            mac_md = _resolve(mac_rows[url]["md_path"], mac_root)
            cloud_md = _resolve(cloud_rows[url]["md_path"], cloud_root)
            if _strip_capture_time(mac_md.read_text(encoding="utf-8")) != _strip_capture_time(cloud_md.read_text(encoding="utf-8")):
                mismatched.append(url)
                continue
            mac_paras = _docx_paragraphs(_resolve(mac_rows[url]["docx_path"], mac_root))
            cloud_paras = _docx_paragraphs(_resolve(cloud_rows[url]["docx_path"], cloud_root))
            if mac_paras is not None and cloud_paras is not None:
                docx_checked += 1
                if mac_paras != cloud_paras:
                    mismatched.append(url)
        except OSError:
            # errno 11 on the Mac means an online-only Drive placeholder.
            unreadable.append(url)
    return {
        "sampled": len(picked),
        "docx_checked": docx_checked,
        "mismatched": mismatched[:EXAMPLES],
        "unreadable": unreadable[:EXAMPLES],
        "pass": not mismatched and len(unreadable) < max(1, len(picked) // 2),
    }


def check_freshness(cloud: sqlite3.Connection, sites: Sequence[str], days: int, now: datetime) -> dict[str, Any]:
    missing: list[str] = []
    for offset in range(1, days + 1):
        day = (now - timedelta(days=offset)).date()
        for site in sites:
            found = False
            for row in cloud.execute("SELECT started_at FROM runs WHERE site=? AND status IN ('complete','partial')", (site,)):
                stamp = _parse_ts(row["started_at"])
                if stamp and stamp.date() == day:
                    found = True
                    break
            if not found:
                missing.append(f"{day.isoformat()} {site}")
    return {"days": days, "missing": missing, "pass": not missing}


def run(args: argparse.Namespace) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    rng = random.Random(args.seed)
    mac = open_readonly(args.mac_db)
    with tempfile.TemporaryDirectory(prefix="bs-parity-") as workdir:
        cloud = open_readonly(args.cloud_db) if args.cloud_db else open_dump(args.cloud_dump, Path(workdir))
        try:
            report: dict[str, Any] = {"generated_at": now.isoformat(timespec="seconds"), "sites": {}}
            all_pass = True
            for site in args.sites:
                result: dict[str, Any] = {
                    "urls": check_urls(mac, cloud, site, now, timedelta(hours=args.grace_hours)),
                    "failures": check_failures(mac, cloud, site),
                }
                if args.mac_root and args.cloud_root:
                    result["content"] = check_content(mac, cloud, site, args.mac_root, args.cloud_root, args.sample, rng)
                all_pass = all_pass and all(part["pass"] for part in result.values())
                report["sites"][site] = result
            if args.days > 0:
                report["freshness"] = check_freshness(cloud, args.sites, args.days, now)
                all_pass = all_pass and report["freshness"]["pass"]
            if args.refresh_report:
                refresh = json.loads(Path(args.refresh_report).read_text(encoding="utf-8"))
                evicted = int(refresh.get("evicted", 0)) if isinstance(refresh, dict) else 0
                report["placeholders"] = {"evicted": evicted, "pass": evicted == 0}
                all_pass = all_pass and evicted == 0
            report["pass"] = all_pass
            return report
        finally:
            cloud.close()
            mac.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Compare the Mac and cloud Browser Shield archives")
    parser.add_argument("--mac-db", type=Path, required=True, help="A COPY of the Mac emergency-archive.sqlite3")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--cloud-db", type=Path, help="A restored cloud SQLite file")
    source.add_argument("--cloud-dump", type=Path, help="state.sql.gz from the archive-state branch")
    parser.add_argument("--site", action="append", dest="sites", help="Site key (repeatable); default: both watv.org sections")
    parser.add_argument("--mac-root", type=Path, help="Mac-era Drive folder (enables the content check)")
    parser.add_argument("--cloud-root", type=Path, help="Cloud Drive folder as mounted on the Mac")
    parser.add_argument("--sample", type=int, default=20)
    parser.add_argument("--seed", type=int, default=None, help="Random seed for a repeatable sample")
    parser.add_argument("--grace-hours", type=float, default=36.0)
    parser.add_argument("--days", type=int, default=7, help="Freshness window; 0 skips the check")
    parser.add_argument("--refresh-report", type=Path, help="JSON report from a cloud refresh-docx run")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    args.sites = args.sites or list(DEFAULT_SITES)
    report = run(args)
    print(json.dumps(report, indent=2))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
