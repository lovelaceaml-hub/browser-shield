#!/usr/bin/env python3
"""Drive API writer for the cloud emergency archive (GitHub Actions).

This is the cloud twin of ``apps/helper-daemon/paths.py``.  It keeps the same
interface (``output_root``, ``write_via_temp``, ``write_text``) so
``tools/emergency_archive.py`` does not care where captures land, and adds the
hooks the archive needs when there is no mounted Drive folder:

* ``artifact_exists`` answers ``reset_missing_done`` from a Drive index.
* ``materialize_site`` downloads Markdown so ``--refresh-docx`` can run offline.
* ``remove`` and ``copy_file`` keep Drive in step with a refresh rename.

Design rules (docs/CLOUD-ARCHIVE.md):

* Scope ``drive.file`` only.  The token can only see files this OAuth app
  created, so it can never read the rest of My Drive.
* The job creates one app-owned folder, ``Browser Shield (cloud)``, at the My
  Drive root on its first run.  Anthony may drag it anywhere; the app keeps
  access to what it created.
* Every file carries ``appProperties`` with the source URL and the SHA-256 of
  its bytes, so the index (and even the SQLite state) can be rebuilt from Drive
  alone.
* Every upload is verified against Drive's own ``md5Checksum`` before the
  archive records the capture.

Each artifact is also kept in a local mirror directory (the runner's temp
space), which is what ``output_root`` returns.  That lets the archive keep its
existing "file exists and is not empty" checks unchanged.

Command line (used by the workflows)::

    python3 tools/drive_writer.py whoami            # create or find the folder, print counts
    python3 tools/drive_writer.py index --out drive-index.json

Credentials come from the environment: ``GDRIVE_CLIENT_ID``,
``GDRIVE_CLIENT_SECRET``, ``GDRIVE_REFRESH_TOKEN`` and, optionally,
``GDRIVE_FOLDER_ID`` to pin the root folder.  Nothing here prints a secret.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping

import requests


LOGGER = logging.getLogger("browser_shield.drive_writer")

TOKEN_URL = "https://oauth2.googleapis.com/token"
API_URL = "https://www.googleapis.com/drive/v3"
UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3"
FOLDER_MIME = "application/vnd.google-apps.folder"
DEFAULT_ROOT_NAME = "Browser Shield (cloud)"
ROOT_MARKER_KEY = "browser_shield_root"
RETRYABLE = frozenset({429, 500, 502, 503, 504})
FILE_FIELDS = "id,name,md5Checksum,size,appProperties,parents,mimeType"
# Drive limits each appProperties entry to 124 bytes of key plus value (UTF-8).
APP_PROPERTY_LIMIT = 124
URL_CHUNK_BYTES = 100
MIME_TYPES = {
    ".md": "text/markdown",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".json": "application/json",
    ".txt": "text/plain",
}


class DriveError(RuntimeError):
    """A Drive API call failed after retries, or returned something unusable."""

    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def sanitize_filename(name: str, fallback: str = "document") -> str:
    """Identical to ``paths.sanitize_filename`` so both writers name files alike."""
    cleaned = re.sub(r'[\\/*?:"<>|]', "", name)
    cleaned = re.sub(r"\s+", "_", cleaned).strip(". ")
    return cleaned or fallback


def _q(value: str) -> str:
    """Quote a value for a Drive ``q`` search string."""
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def encode_url_properties(url: str) -> dict[str, str]:
    """Store a source URL in appProperties, splitting it when it is long.

    Short URLs use one ``url`` key.  Longer ones use ``url_parts`` plus
    ``url_1`` ... ``url_N`` chunks, each well under Drive's 124-byte limit.
    """

    if not url:
        return {}
    encoded = url.encode("utf-8")
    if len(encoded) + len("url") <= APP_PROPERTY_LIMIT:
        return {"url": url}
    chunks: list[str] = []
    current = b""
    for char in url:
        piece = char.encode("utf-8")
        if len(current) + len(piece) > URL_CHUNK_BYTES:
            chunks.append(current.decode("utf-8"))
            current = b""
        current += piece
    if current:
        chunks.append(current.decode("utf-8"))
    if len(chunks) > 20:
        raise ValueError("source URL is too long to store in Drive appProperties")
    props = {"url_parts": str(len(chunks))}
    for index, chunk in enumerate(chunks, start=1):
        props[f"url_{index}"] = chunk
    return props


def decode_url_properties(props: Mapping[str, str] | None) -> str:
    if not props:
        return ""
    if props.get("url"):
        return str(props["url"])
    try:
        parts = int(props.get("url_parts", "0"))
    except ValueError:
        return ""
    return "".join(str(props.get(f"url_{index}", "")) for index in range(1, parts + 1))


class DriveClient:
    """Small Drive v3 REST client: OAuth refresh, retries, multipart upload."""

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        *,
        session: Any | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
        retries: int = 4,
        timeout: float = 60.0,
    ):
        if not (client_id and client_secret and refresh_token):
            raise DriveError("Drive credentials are missing (GDRIVE_CLIENT_ID, GDRIVE_CLIENT_SECRET, GDRIVE_REFRESH_TOKEN)")
        self._client_id = client_id
        self._client_secret = client_secret
        self._refresh_token = refresh_token
        self.session = session or requests.Session()
        self.sleeper = sleeper
        self.clock = clock
        self.retries = max(0, int(retries))
        self.timeout = timeout
        self._access_token: str | None = None
        self._expires_at = 0.0

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None, **kwargs: Any) -> "DriveClient":
        env = os.environ if env is None else env
        return cls(
            env.get("GDRIVE_CLIENT_ID", ""),
            env.get("GDRIVE_CLIENT_SECRET", ""),
            env.get("GDRIVE_REFRESH_TOKEN", ""),
            **kwargs,
        )

    # -- auth -------------------------------------------------------------
    def _token(self, *, force: bool = False) -> str:
        if not force and self._access_token and self.clock() < self._expires_at - 60:
            return self._access_token
        response = self.session.post(
            TOKEN_URL,
            data={
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "refresh_token": self._refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=self.timeout,
        )
        status = int(getattr(response, "status_code", 0) or 0)
        if status != 200:
            # Never echo the body: an error body can quote the client id.
            raise DriveError(f"OAuth token refresh failed with HTTP {status}", status_code=status)
        payload = response.json()
        token = payload.get("access_token")
        if not token:
            raise DriveError("OAuth token refresh returned no access token")
        self._access_token = str(token)
        self._expires_at = self.clock() + float(payload.get("expires_in", 3600))
        return self._access_token

    # -- transport --------------------------------------------------------
    def request(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        json_body: Any = None,
        data: bytes | None = None,
        headers: Mapping[str, str] | None = None,
        expect_json: bool = True,
    ) -> Any:
        refreshed = False
        attempt = 0
        while True:
            request_headers = {"Authorization": f"Bearer {self._token()}"}
            if headers:
                request_headers.update(headers)
            try:
                response = self.session.request(
                    method,
                    url,
                    params=dict(params or {}),
                    json=json_body,
                    data=data,
                    headers=request_headers,
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                if attempt >= self.retries:
                    raise DriveError(f"Drive request failed: {method} {url}: {type(exc).__name__}") from exc
                self.sleeper(min(32.0, 2.0**attempt))
                attempt += 1
                continue
            status = int(getattr(response, "status_code", 0) or 0)
            if status == 401 and not refreshed:
                refreshed = True
                self._token(force=True)
                continue
            if (status in RETRYABLE or (status == 403 and _is_rate_limit(response))) and attempt < self.retries:
                self.sleeper(min(32.0, 2.0**attempt))
                attempt += 1
                continue
            if status >= 400:
                raise DriveError(f"Drive API {method} {url} returned HTTP {status}: {_error_reason(response)}", status_code=status)
            if not expect_json:
                return response
            if status == 204 or not getattr(response, "content", b"x"):
                return {}
            return response.json()

    # -- files ------------------------------------------------------------
    def list_files(self, query: str, *, fields: str = FILE_FIELDS) -> Iterator[dict[str, Any]]:
        page_token: str | None = None
        while True:
            params: dict[str, Any] = {
                "q": query,
                "fields": f"nextPageToken,files({fields})",
                "pageSize": 1000,
                "spaces": "drive",
            }
            if page_token:
                params["pageToken"] = page_token
            payload = self.request("GET", f"{API_URL}/files", params=params)
            for item in payload.get("files", []) or []:
                yield item
            page_token = payload.get("nextPageToken")
            if not page_token:
                return

    def get_file(self, file_id: str, *, fields: str = FILE_FIELDS) -> dict[str, Any]:
        return self.request("GET", f"{API_URL}/files/{file_id}", params={"fields": fields})

    def create_folder(self, name: str, parent_id: str | None = None, app_properties: Mapping[str, str] | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"name": name, "mimeType": FOLDER_MIME}
        if parent_id:
            body["parents"] = [parent_id]
        if app_properties:
            body["appProperties"] = dict(app_properties)
        return self.request("POST", f"{API_URL}/files", params={"fields": FILE_FIELDS}, json_body=body)

    def upload(
        self,
        name: str,
        content: bytes,
        *,
        parent_id: str | None = None,
        mime_type: str = "application/octet-stream",
        app_properties: Mapping[str, str] | None = None,
        file_id: str | None = None,
    ) -> dict[str, Any]:
        """Create (or, with ``file_id``, replace) a file in one multipart call."""
        metadata: dict[str, Any] = {"name": name, "mimeType": mime_type}
        if app_properties:
            metadata["appProperties"] = dict(app_properties)
        if parent_id and not file_id:
            metadata["parents"] = [parent_id]
        boundary = f"bs-{uuid.uuid4().hex}"
        body = b"".join(
            [
                f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode(),
                json.dumps(metadata, ensure_ascii=False).encode("utf-8"),
                f"\r\n--{boundary}\r\nContent-Type: {mime_type}\r\n\r\n".encode(),
                content,
                f"\r\n--{boundary}--\r\n".encode(),
            ]
        )
        headers = {"Content-Type": f"multipart/related; boundary={boundary}"}
        params = {"uploadType": "multipart", "fields": FILE_FIELDS}
        if file_id:
            return self.request("PATCH", f"{UPLOAD_URL}/files/{file_id}", params=params, data=body, headers=headers)
        return self.request("POST", f"{UPLOAD_URL}/files", params=params, data=body, headers=headers)

    def download(self, file_id: str) -> bytes:
        response = self.request("GET", f"{API_URL}/files/{file_id}", params={"alt": "media"}, expect_json=False)
        return bytes(getattr(response, "content", b"") or b"")

    def trash(self, file_id: str) -> None:
        """Move to Drive Trash (recoverable for 30 days); never a hard delete."""
        self.request("PATCH", f"{API_URL}/files/{file_id}", params={"fields": "id,trashed"}, json_body={"trashed": True})


def _is_rate_limit(response: Any) -> bool:
    return "ratelimitexceeded" in _error_reason(response).lower().replace(" ", "")


def _error_reason(response: Any) -> str:
    try:
        payload = response.json()
        error = payload.get("error", {}) if isinstance(payload, dict) else {}
        reasons = [str(e.get("reason", "")) for e in error.get("errors", []) if isinstance(e, dict)]
        return ",".join(r for r in reasons if r) or str(error.get("status", "")) or "unknown"
    except Exception:
        return "unknown"


@dataclass
class DriveIndex:
    """Relative path (``<slug>/<file>``) to Drive file facts."""

    root_id: str = ""
    folders: dict[str, str] = field(default_factory=dict)
    entries: dict[str, dict[str, Any]] = field(default_factory=dict)
    duplicates: list[str] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return {
            "version": 1,
            "root_id": self.root_id,
            "folders": dict(sorted(self.folders.items())),
            "entries": dict(sorted(self.entries.items())),
            "duplicates": sorted(self.duplicates),
        }

    @classmethod
    def from_json(cls, payload: Mapping[str, Any]) -> "DriveIndex":
        return cls(
            root_id=str(payload.get("root_id", "")),
            folders={str(k): str(v) for k, v in dict(payload.get("folders", {})).items()},
            entries={str(k): dict(v) for k, v in dict(payload.get("entries", {})).items()},
            duplicates=[str(x) for x in payload.get("duplicates", [])],
        )

    def save(self, path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        temporary.write_text(json.dumps(self.to_json(), indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(temporary, path)
        return path

    @classmethod
    def load(cls, path: Path) -> "DriveIndex":
        path = Path(path)
        if not path.is_file():
            return cls()
        return cls.from_json(json.loads(path.read_text(encoding="utf-8")))

    @classmethod
    def build(cls, client: DriveClient, root_id: str) -> "DriveIndex":
        """List the app folder from Drive itself (the source of truth)."""
        index = cls(root_id=root_id)
        folder_query = f"{_q(root_id)} in parents and mimeType = {_q(FOLDER_MIME)} and trashed = false"
        for folder in client.list_files(folder_query, fields="id,name"):
            if folder["name"] in index.folders:
                index.duplicates.append(folder["name"] + "/")
                continue
            index.folders[folder["name"]] = folder["id"]
        for slug, folder_id in index.folders.items():
            file_query = f"{_q(folder_id)} in parents and trashed = false and mimeType != {_q(FOLDER_MIME)}"
            for item in client.list_files(file_query):
                rel = f"{slug}/{item['name']}"
                if rel in index.entries:
                    index.duplicates.append(rel)
                    continue
                index.entries[rel] = _entry_from_file(item)
        return index

    def done_urls(self) -> dict[str, str]:
        """Source URL to relative Markdown path, from appProperties."""
        result: dict[str, str] = {}
        for rel, entry in self.entries.items():
            if rel.endswith(".md") and entry.get("url"):
                result[str(entry["url"])] = rel
        return result


def _entry_from_file(item: Mapping[str, Any]) -> dict[str, Any]:
    props = dict(item.get("appProperties") or {})
    return {
        "id": item.get("id", ""),
        "md5": item.get("md5Checksum", ""),
        "size": int(item.get("size", 0) or 0),
        "sha256": props.get("sha256", ""),
        "url": decode_url_properties(props),
    }


class DriveWriter:
    """Drop-in for ``paths.py`` that uploads each artifact to Drive."""

    SUPPORTS_METADATA = True

    def __init__(
        self,
        client: DriveClient,
        mirror_root: Path | str,
        *,
        root_folder_name: str = DEFAULT_ROOT_NAME,
        root_folder_id: str | None = None,
        index: DriveIndex | None = None,
        create_root: bool = True,
    ):
        self.client = client
        self.mirror_root = Path(mirror_root).expanduser()
        self.mirror_root.mkdir(parents=True, exist_ok=True)
        self.root_folder_name = root_folder_name
        self.index = index or DriveIndex()
        self.uploads = 0
        self.updates = 0
        self.trashed = 0
        self.downloads = 0
        self.root_id = root_folder_id or self.index.root_id or self._find_or_create_root(create_root)
        if self.index.root_id and self.index.root_id != self.root_id:
            LOGGER.warning("Drive index belongs to another root folder; starting a fresh index")
            self.index = DriveIndex()
        self.index.root_id = self.root_id

    @classmethod
    def from_env(cls, mirror_root: Path | str, *, index: DriveIndex | None = None, client: DriveClient | None = None, **kwargs: Any) -> "DriveWriter":
        return cls(
            client or DriveClient.from_env(),
            mirror_root,
            root_folder_id=os.environ.get("GDRIVE_FOLDER_ID") or None,
            index=index,
            **kwargs,
        )

    # -- folders ----------------------------------------------------------
    def _find_or_create_root(self, create: bool) -> str:
        query = (
            f"name = {_q(self.root_folder_name)} and mimeType = {_q(FOLDER_MIME)} and trashed = false "
            f"and appProperties has {{ key={_q(ROOT_MARKER_KEY)} and value='1' }}"
        )
        found = list(self.client.list_files(query, fields="id,name"))
        if len(found) > 1:
            raise DriveError(
                f"{len(found)} folders named {self.root_folder_name!r} belong to this app; "
                "set GDRIVE_FOLDER_ID to the one to use"
            )
        if found:
            return str(found[0]["id"])
        if not create:
            raise DriveError(f"Drive folder {self.root_folder_name!r} does not exist yet")
        created = self.client.create_folder(self.root_folder_name, None, {ROOT_MARKER_KEY: "1"})
        LOGGER.info("Created Drive folder %r", self.root_folder_name)
        return str(created["id"])

    def refresh_index(self) -> DriveIndex:
        self.index = DriveIndex.build(self.client, self.root_id)
        return self.index

    def _site_folder(self, slug: str) -> str:
        safe = sanitize_filename(slug, fallback="_other")
        folder_id = self.index.folders.get(safe)
        if folder_id:
            return folder_id
        query = f"{_q(self.root_id)} in parents and name = {_q(safe)} and mimeType = {_q(FOLDER_MIME)} and trashed = false"
        found = list(self.client.list_files(query, fields="id,name"))
        if found:
            folder_id = str(found[0]["id"])
        else:
            folder_id = str(self.client.create_folder(safe, self.root_id)["id"])
        self.index.folders[safe] = folder_id
        return folder_id

    # -- paths.py interface ----------------------------------------------
    def output_root(self) -> Path:
        return self.mirror_root

    def relative(self, path: Path | str) -> str:
        candidate = Path(path)
        if candidate.is_absolute():
            try:
                return candidate.resolve(strict=False).relative_to(self.mirror_root.resolve(strict=False)).as_posix()
            except ValueError:
                return candidate.as_posix()
        return candidate.as_posix()

    def write_via_temp(
        self,
        site_slug: str,
        filename: str,
        writer: Callable[[Path], None],
        metadata: Mapping[str, str] | None = None,
    ) -> Path:
        safe_slug = sanitize_filename(site_slug, fallback="_other")
        safe_name = sanitize_filename(filename)
        destination = self.mirror_root / safe_slug / safe_name
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".browser-shield-", suffix=destination.suffix, dir=str(destination.parent))
        os.close(fd)
        temporary = Path(temp_name)
        try:
            writer(temporary)
            if not temporary.is_file() or temporary.stat().st_size <= 0:
                raise RuntimeError(f"Refusing empty Browser Shield output: {filename}")
            content = temporary.read_bytes()
            self._upload_verified(safe_slug, safe_name, content, metadata)
            os.replace(temporary, destination)
            return destination
        finally:
            if temporary.exists():
                temporary.unlink()

    def write_text(self, site_slug: str, filename: str, content: str, metadata: Mapping[str, str] | None = None) -> Path:
        return self.write_via_temp(
            site_slug,
            filename,
            lambda temporary: temporary.write_text(content, encoding="utf-8"),
            metadata=metadata,
        )

    def _upload_verified(self, slug: str, name: str, content: bytes, metadata: Mapping[str, str] | None) -> dict[str, Any]:
        rel = f"{slug}/{name}"
        md5 = hashlib.md5(content).hexdigest()
        sha256 = hashlib.sha256(content).hexdigest()
        props: dict[str, str] = {"sha256": sha256}
        if metadata and metadata.get("url"):
            props.update(encode_url_properties(str(metadata["url"])))
        existing = self.index.entries.get(rel)
        if existing and existing.get("sha256") == sha256 and existing.get("md5") == md5:
            return existing  # identical bytes already on Drive
        mime = MIME_TYPES.get(Path(name).suffix.lower(), "application/octet-stream")
        if existing and existing.get("id"):
            if not props.get("url") and not props.get("url_parts") and existing.get("url"):
                props.update(encode_url_properties(str(existing["url"])))
            # Replace properties wholesale: clear old URL chunks first.
            stale = {key: None for key in ("url", "url_parts", *(f"url_{i}" for i in range(1, 21))) if key not in props}
            result = self.client.upload(name, content, mime_type=mime, app_properties={**stale, **props}, file_id=str(existing["id"]))
            self.updates += 1
        else:
            result = self.client.upload(name, content, parent_id=self._site_folder(slug), mime_type=mime, app_properties=props)
            self.uploads += 1
        remote_md5 = str(result.get("md5Checksum", ""))
        if remote_md5 != md5:
            if not existing:
                try:
                    self.client.trash(str(result.get("id", "")))
                except DriveError:
                    LOGGER.warning("could not trash an unverified upload of %s", rel)
            raise DriveError(f"Drive md5 mismatch for {rel}: local {md5}, Drive {remote_md5 or 'missing'}")
        entry = _entry_from_file(result)
        entry["sha256"] = sha256
        entry["md5"] = md5
        entry["size"] = len(content)
        if not entry.get("url") and metadata and metadata.get("url"):
            entry["url"] = str(metadata["url"])
        self.index.entries[rel] = entry
        return entry

    # -- archive hooks ----------------------------------------------------
    def artifact_exists(self, stored_path: str | Path) -> bool:
        """True when the DB's stored path names a file in the Drive index."""
        if not stored_path:
            return False
        entry = self.index.entries.get(self.relative(stored_path))
        return bool(entry and entry.get("id") and int(entry.get("size", 0) or 0) > 0)

    def remove(self, path: Path | str) -> None:
        rel = self.relative(path)
        entry = self.index.entries.pop(rel, None)
        if entry and entry.get("id"):
            self.client.trash(str(entry["id"]))
            self.trashed += 1
        local = self.mirror_root / rel
        if local.exists():
            local.unlink()

    def copy_file(self, source: Path, site_slug: str, filename: str, metadata: Mapping[str, str] | None = None) -> Path:
        data = Path(source).read_bytes()
        return self.write_via_temp(site_slug, filename, lambda temporary: temporary.write_bytes(data), metadata=metadata)

    def materialize_site(self, site_slug: str, *, suffixes: tuple[str, ...] = (".md",)) -> int:
        """Download this site's captures into the mirror (skips matching copies)."""
        safe_slug = sanitize_filename(site_slug, fallback="_other")
        fetched = 0
        for rel, entry in sorted(self.index.entries.items()):
            if not rel.startswith(f"{safe_slug}/") or not rel.endswith(suffixes):
                continue
            local = self.mirror_root / rel
            if local.is_file() and entry.get("md5") and hashlib.md5(local.read_bytes()).hexdigest() == entry["md5"]:
                continue
            data = self.client.download(str(entry["id"]))
            if entry.get("md5") and hashlib.md5(data).hexdigest() != entry["md5"]:
                raise DriveError(f"downloaded bytes do not match Drive md5 for {rel}")
            local.parent.mkdir(parents=True, exist_ok=True)
            temporary = local.with_name(f".{local.name}.{os.getpid()}.tmp")
            temporary.write_bytes(data)
            os.replace(temporary, local)
            fetched += 1
            self.downloads += 1
        return fetched

    def stats(self) -> dict[str, int]:
        return {
            "drive_uploads": self.uploads,
            "drive_updates": self.updates,
            "drive_trashed": self.trashed,
            "drive_downloads": self.downloads,
            "drive_files": len(self.index.entries),
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Drive helper for the cloud Browser Shield archive")
    sub = parser.add_subparsers(dest="command", required=True)
    whoami = sub.add_parser("whoami", help="Find (or create) the app folder and print counts only")
    whoami.add_argument("--no-create", action="store_true", help="Fail instead of creating the folder")
    index_cmd = sub.add_parser("index", help="Rebuild the Drive index from files.list")
    index_cmd.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    with tempfile.TemporaryDirectory(prefix="bs-drive-") as mirror:
        writer = DriveWriter.from_env(mirror, create_root=not getattr(args, "no_create", False))
        index = writer.refresh_index()
        if args.command == "index":
            index.save(args.out)
        print(
            json.dumps(
                {
                    "root_folder": writer.root_folder_name,
                    "root_id": writer.root_id,
                    "site_folders": sorted(index.folders),
                    "files": len(index.entries),
                    "markdown_with_url": len(index.done_urls()),
                    "duplicates": len(index.duplicates),
                }
            )
        )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except DriveError as exc:
        print(f"drive error: {exc}", file=sys.stderr)
        raise SystemExit(2)
