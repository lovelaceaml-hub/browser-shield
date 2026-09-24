"""Trusted output paths for Browser Shield daemon artifacts.

The daemon never accepts an output directory from an HTTP caller.  Every
artifact is written locally first, then moved into the mounted Google Drive
folder.  ``shutil.move`` is atomic only while both paths are on the same local
filesystem; Drive upload remains the File Provider's responsibility.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Callable


LOGGER = logging.getLogger(__name__)
DEFAULT_DRIVE_ROOT = Path(
    "~/Library/CloudStorage/GoogleDrive-lovelace.aml@gmail.com/My Drive/Automation/Browser Shield"
).expanduser()
TEST_OUTPUT_ROOT_ENV = "BROWSER_SHIELD_OUTPUT_ROOT"


def output_root() -> Path:
    """Return the trusted Drive root (or an explicit daemon test override)."""
    override = os.environ.get(TEST_OUTPUT_ROOT_ENV)
    return Path(override).expanduser() if override else DEFAULT_DRIVE_ROOT


def sanitize_filename(name: str, fallback: str = "document") -> str:
    cleaned = re.sub(r'[\\/*?:"<>|]', "", name)
    cleaned = re.sub(r"\s+", "_", cleaned).strip(". ")
    return cleaned or fallback


def site_directory(site_slug: str = "_other") -> Path:
    """Create and return a trusted per-site Drive folder."""
    safe_slug = sanitize_filename(site_slug, fallback="_other")
    destination = output_root() / safe_slug
    destination.mkdir(parents=True, exist_ok=True)
    return destination


def is_output_path(target_path: str | Path) -> bool:
    """True only for a path inside Browser Shield's trusted output root."""
    try:
        target = Path(target_path).expanduser().resolve(strict=False)
        root = output_root().resolve(strict=False)
        return os.path.commonpath([str(target), str(root)]) == str(root)
    except (OSError, ValueError):
        return False


def write_via_temp(site_slug: str, filename: str, writer: Callable[[Path], None]) -> Path:
    """Write an artifact locally, move it into Drive, and verify it exists."""
    destination_dir = site_directory(site_slug)
    destination = destination_dir / sanitize_filename(filename)
    fd, temp_name = tempfile.mkstemp(prefix="browser-shield-", suffix=destination.suffix)
    os.close(fd)
    temporary = Path(temp_name)
    try:
        writer(temporary)
        if not temporary.is_file() or temporary.stat().st_size <= 0:
            raise RuntimeError(f"Refusing empty Browser Shield output: {filename}")
        shutil.move(str(temporary), str(destination))
        if not destination.is_file() or destination.stat().st_size <= 0:
            raise RuntimeError(f"Output move did not produce a usable file: {destination}")
        LOGGER.info("Wrote Browser Shield artifact to %s", destination)
        return destination
    finally:
        if temporary.exists():
            temporary.unlink()


def write_text(site_slug: str, filename: str, content: str) -> Path:
    """Atomically write UTF-8 text through the trusted output path."""
    return write_via_temp(site_slug, filename, lambda temporary: temporary.write_text(content, encoding="utf-8"))
