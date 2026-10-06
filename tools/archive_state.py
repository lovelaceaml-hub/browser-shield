#!/usr/bin/env python3
"""Move the cloud archive's SQLite state in and out of git.

The GitHub Actions job keeps its checkpoint on the orphan branch
``archive-state`` as ``state.sql.gz`` (a gzipped text SQL dump) plus
``drive-index.json``.  This tool is the only thing that reads or writes those
files::

    python3 tools/archive_state.py restore --dump state/state.sql.gz --db work/archive.sqlite3 --baseline work/baseline.json
    python3 tools/archive_state.py dump    --db work/archive.sqlite3 --out state/state.sql.gz --baseline work/baseline.json
    python3 tools/archive_state.py summary --db work/archive.sqlite3 --reports work/reports
    python3 tools/archive_state.py seed-from-index --index state/drive-index.json --db work/archive.sqlite3

``dump`` refuses to write when the database lost items compared with the
restored baseline (rows are never deleted by a normal run), so a broken run can
never replace good state with an empty one.  ``seed-from-index`` rebuilds the
"done" rows from Drive's own appProperties if the branch is ever lost.
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Sequence


SLUG_TO_SITE = {
    "watv.org-truth": "watv.org/truth",
    "watv.org-faith-life": "watv.org/faith-life",
    "ahnsahnghong.com": "ahnsahnghong.com",
    "jerusalemmother.com": "jerusalemmother.com",
    "churchofgod.wiki": "churchofgod.wiki",
    "watvmedia.org": "watvmedia.org",
}


def counts(db: Path) -> dict[str, Any]:
    if not Path(db).is_file():
        return {"items": 0, "done": 0, "runs": 0}
    conn = sqlite3.connect(str(db))
    try:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "items" not in tables:
            return {"items": 0, "done": 0, "runs": 0}
        items = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        done = conn.execute("SELECT COUNT(*) FROM items WHERE status='done'").fetchone()[0]
        runs = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0] if "runs" in tables else 0
        return {"items": int(items), "done": int(done), "runs": int(runs)}
    finally:
        conn.close()


def restore(dump: Path, db: Path, baseline: Path | None) -> dict[str, Any]:
    db = Path(db)
    db.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(db) + suffix)
        if candidate.exists():
            candidate.unlink()
    fresh = not Path(dump).is_file()
    if not fresh:
        script = gzip.decompress(Path(dump).read_bytes()).decode("utf-8")
        conn = sqlite3.connect(str(db))
        try:
            conn.executescript(script)
            conn.commit()
        finally:
            conn.close()
    result = {**counts(db), "fresh": fresh}
    if baseline:
        Path(baseline).parent.mkdir(parents=True, exist_ok=True)
        Path(baseline).write_text(json.dumps(result) + "\n", encoding="utf-8")
    return result


def dump(db: Path, out: Path, baseline: Path | None) -> dict[str, Any]:
    now = counts(db)
    if baseline and Path(baseline).is_file():
        before = json.loads(Path(baseline).read_text(encoding="utf-8"))
        if now["items"] < int(before.get("items", 0)) or now["done"] < int(before.get("done", 0)) - 25:
            raise SystemExit(
                f"refusing to save state: items {before.get('items')} -> {now['items']}, "
                f"done {before.get('done')} -> {now['done']}"
            )
    conn = sqlite3.connect(str(db))
    try:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        buffer = io.StringIO()
        for line in conn.iterdump():
            buffer.write(line + "\n")
    finally:
        conn.close()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary = out.with_name(f".{out.name}.{os.getpid()}.tmp")
    # mtime=0 keeps identical state byte-identical, so git sees no change.
    with open(temporary, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=9) as handle:
        handle.write(buffer.getvalue().encode("utf-8"))
    os.replace(temporary, out)
    return {**now, "bytes": out.stat().st_size}


def summary(db: Path, reports: Path | None, *, now: datetime | None = None) -> str:
    """Markdown for the Actions job summary: counts only, never content."""
    now = now or datetime.now(timezone.utc)
    lines = ["## Browser Shield cloud archive", ""]
    report_rows = []
    if reports and Path(reports).is_dir():
        for path in sorted(Path(reports).glob("*.json")):
            try:
                report_rows.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
    if report_rows:
        lines += ["| Site | Status | Discovered | New | Processed | Archived | Failed | Pending |", "|---|---|---|---|---|---|---|---|"]
        for r in report_rows:
            lines.append(
                f"| {r.get('site', '?')} | {r.get('status', '?')} | {r.get('discovered', 0)} | {r.get('queued_new', 0)} | "
                f"{r.get('processed_this_run', r.get('refreshed', 0))} | {r.get('archived', r.get('current', 0))} | "
                f"{r.get('failed', 0)} | {r.get('pending', 0)} |"
            )
        lines.append("")
    if Path(db).is_file():
        conn = sqlite3.connect(str(db))
        try:
            lines.append("Last successful run per site (status complete or partial):")
            lines.append("")
            for site, ended in conn.execute(
                "SELECT site, MAX(ended_at) FROM runs WHERE status IN ('complete','partial') GROUP BY site ORDER BY site"
            ):
                age = ""
                try:
                    delta = now - datetime.fromisoformat(str(ended))
                    age = f" ({delta.days} d {delta.seconds // 3600} h ago)"
                except ValueError:
                    pass
                lines.append(f"- {site}: {ended}{age}")
            week_ago = (now - timedelta(days=7)).isoformat()
            failed = conn.execute("SELECT COUNT(*) FROM runs WHERE status='failed' AND started_at >= ?", (week_ago,)).fetchone()[0]
            lines.append(f"- failed runs in the last 7 days: {failed}")
        finally:
            conn.close()
    c = counts(db)
    lines += ["", f"State: {c['items']} items, {c['done']} done, {c['runs']} runs."]
    return "\n".join(lines) + "\n"


def seed_from_index(index_path: Path, db: Path) -> dict[str, int]:
    """Recreate 'done' rows from the Drive index (state-branch recovery)."""
    tools_dir = Path(__file__).resolve().parent
    if str(tools_dir) not in sys.path:
        sys.path.insert(0, str(tools_dir))
    import importlib.util

    spec = importlib.util.spec_from_file_location("emergency_archive_for_seed", tools_dir / "emergency_archive.py")
    assert spec and spec.loader
    archive = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = archive  # dataclasses look their module up here
    spec.loader.exec_module(archive)
    payload = json.loads(Path(index_path).read_text(encoding="utf-8"))
    entries = payload.get("entries", {})
    store = archive.ArchiveStore(db)
    added = 0
    skipped = 0
    try:
        for rel, entry in sorted(entries.items()):
            if not rel.endswith(".md") or not entry.get("url"):
                continue
            slug = rel.split("/", 1)[0]
            site = SLUG_TO_SITE.get(slug)
            docx_rel = rel[:-3] + ".docx"
            if not site or docx_rel not in entries:
                skipped += 1
                continue
            url = archive.canonical_url(str(entry["url"]))
            now = archive.utc_now()
            with store.conn:
                store.conn.execute(
                    "INSERT OR IGNORE INTO items(site,url,status,discovered_at,updated_at) VALUES(?,?,'pending',?,?)",
                    (site, url, now, now),
                )
                title = Path(rel).stem
                store.conn.execute(
                    "INSERT OR REPLACE INTO manifest(site,url,title,captured_at,md_path,docx_path) VALUES(?,?,?,?,?,?)",
                    (site, url, title, "recovered-from-drive-index", rel, docx_rel),
                )
                store.conn.execute(
                    "UPDATE items SET status='done', title=COALESCE(title, ?), md_path=?, docx_path=?, error=NULL, updated_at=? WHERE site=? AND url=?",
                    (title, rel, docx_rel, now, site, url),
                )
            added += 1
    finally:
        store.close()
    return {"recovered": added, "skipped": skipped}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_restore = sub.add_parser("restore")
    p_restore.add_argument("--dump", type=Path, required=True)
    p_restore.add_argument("--db", type=Path, required=True)
    p_restore.add_argument("--baseline", type=Path)
    p_dump = sub.add_parser("dump")
    p_dump.add_argument("--db", type=Path, required=True)
    p_dump.add_argument("--out", type=Path, required=True)
    p_dump.add_argument("--baseline", type=Path)
    p_summary = sub.add_parser("summary")
    p_summary.add_argument("--db", type=Path, required=True)
    p_summary.add_argument("--reports", type=Path)
    p_seed = sub.add_parser("seed-from-index")
    p_seed.add_argument("--index", type=Path, required=True)
    p_seed.add_argument("--db", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "restore":
        print(json.dumps(restore(args.dump, args.db, args.baseline)))
    elif args.command == "dump":
        print(json.dumps(dump(args.db, args.out, args.baseline)))
    elif args.command == "summary":
        sys.stdout.write(summary(args.db, args.reports))
    elif args.command == "seed-from-index":
        print(json.dumps(seed_from_index(args.index, args.db)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
