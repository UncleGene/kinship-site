"""R-09: no real data enters the repository. Images and PDFs are never committed;
fixtures generate them in code."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MEDIA_SUFFIXES = {
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".tif",
    ".tiff",
    ".bmp",
    ".heic",
    ".pdf",
    ".svg",
    ".avif",
    ".heif",
    ".jp2",
    ".psd",
    ".raw",
    ".mp4",
    ".mov",
    ".avi",
}


def test_no_images_or_pdfs_are_committed():
    try:
        out = subprocess.run(
            ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    tracked = [p for p in out.decode().split("\0") if p]
    offenders = [p for p in tracked if Path(p).suffix.lower() in MEDIA_SUFFIXES]
    assert offenders == []
