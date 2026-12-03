"""Helpers for tests over a built site: build the synthetic bundle and parse its pages."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest

from synthetic import build_site, write_bundle

VOID = {"meta", "link", "br", "img", "hr", "input"}


def built(tmp_path: Path, mutate=None, base_url: str | None = None) -> Path:
    """Build the synthetic bundle into tmp_path/build; return the served tree build/site."""
    out = tmp_path / "build"
    build_site(write_bundle(tmp_path, mutate), out, base_url=base_url)
    return out / "site"


def public_files(site: Path) -> list[Path]:
    """Every served file outside /family/."""
    return [
        p for p in site.rglob("*") if p.is_file() and "family" not in p.relative_to(site).parts[:1]
    ]


def page(out: Path, url: str) -> str:
    return (out / url.strip("/") / "index.html").read_text(encoding="utf-8")


class Page(HTMLParser):
    """Collects links, lang attributes and tag balance of one HTML page."""

    def __init__(self, html: str):
        super().__init__()
        self.links: list[tuple[str, dict[str, str | None]]] = []
        self.html_lang: str | None = None
        self.stack: list[str] = []
        self.errors: list[str] = []
        self.anchor_text: list[str] = []
        self._in_a = 0
        self.feed(html)
        self.close()
        if self.stack:
            self.errors.append(f"unclosed {self.stack}")

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "html":
            self.html_lang = attributes.get("lang")
        if tag in ("a", "link") and "href" in attributes:
            self.links.append((attributes["href"], attributes))
        if tag == "img" and "src" in attributes:
            self.links.append((attributes["src"], attributes))
        if tag == "a":
            self._in_a += 1
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag == "a":
            self._in_a -= 1
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"unexpected </{tag}> with open {self.stack}")
            return
        self.stack.pop()

    def handle_data(self, data):
        if self._in_a and data.strip():
            self.anchor_text.append(data.strip())

    def hrefs(self) -> list[str]:
        return [href for href, _ in self.links]


def all_pages(out: Path, family: bool = False) -> dict[str, str]:
    """Built pages keyed by URL path: the public ones, or with family=True only /family/."""
    found = {}
    for p in out.rglob("index.html"):
        rel = p.parent.relative_to(out).as_posix()
        url = "/" if rel == "." else f"/{rel}/"
        if url.startswith("/family/") == family:
            found[url] = p.read_text(encoding="utf-8")
    return found


ROOT = Path(__file__).resolve().parents[1]


def reader_panel(page_file: Path, pid: str) -> dict:
    """Run tests/reader_panel.cjs on a built page in jsdom, choosing pid's info link; skip
    without node and `npm ci`, except in CI."""
    node = shutil.which("node")
    if node is None or not (ROOT / "node_modules" / "jsdom").is_dir():
        if os.environ.get("CI"):
            pytest.fail("node and `npm ci` are required in CI")
        pytest.skip("needs node and `npm ci`")
    run = subprocess.run(
        [node, str(ROOT / "tests" / "reader_panel.cjs"), str(page_file), pid],
        capture_output=True,
        text=True,
        check=True,
        cwd=ROOT,
    )
    return json.loads(run.stdout)
