"""Mobile, accessible, light and dark (R-19, ADR-016)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from pages import built, page

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "src" / "kinship" / "a11y.cjs"
CSS = ROOT / "src" / "kinship" / "static" / "site.css"


def axe(files: list[Path]) -> dict[str, list[dict]]:
    """Run axe-core in jsdom over files; skip locally without Node packages, fail in CI."""
    node = shutil.which("node")
    if node is None or not (ROOT / "node_modules" / "axe-core").is_dir():
        if os.environ.get("CI"):
            pytest.fail("node and `npm ci` are required in CI for the accessibility check")
        pytest.skip("run `npm ci` (Node) to enable the accessibility check")
    result = subprocess.run(
        [node, str(RUNNER), *map(str, files)], capture_output=True, text=True, check=True, cwd=ROOT
    )
    return json.loads(result.stdout)


def test_axe_finds_no_violations_on_any_page_of_either_part(tmp_path):
    site = built(tmp_path)
    files = sorted(site.rglob("*.html"))
    assert any("family" in f.parts for f in files) and len(files) > 20
    found = {
        str(f.relative_to(site)): [(v["id"], v["impact"], v["nodes"][:3]) for v in vs]
        for f, vs in zip(files, axe(files).values(), strict=True)
        if vs
    }
    assert found == {}


def test_axe_runner_reports_violations(tmp_path):
    """Guards the check above against a runner that silently reports nothing."""
    bad = tmp_path / "bad.html"
    bad.write_text('<!doctype html><html><head><title>x</title></head><body><img src="a.png">')
    ids = {v["id"] for v in axe([bad])[str(bad)]}
    assert {"html-has-lang", "image-alt"} <= ids


# Colour contrast: jsdom has no layout, so the theme tokens are checked directly.


def tokens() -> tuple[dict[str, str], dict[str, str]]:
    css = CSS.read_text(encoding="utf-8")
    blocks = re.findall(r":root \{([^}]*)\}", css)
    assert len(blocks) == 2 and "@media (prefers-color-scheme: dark)" in css
    light, dark = (dict(re.findall(r"--([a-z]+):\s*(#[0-9a-f]{6})", b)) for b in blocks)
    return light, dark


def luminance(hex_colour: str) -> float:
    def channel(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_contrast_ratios():
    assert round(contrast("#ffffff", "#000000"), 2) == 21.0
    assert round(contrast("#767676", "#ffffff"), 2) == 4.54


@pytest.mark.parametrize("theme", [0, 1], ids=["light", "dark"])
def test_theme_tokens_meet_wcag_aa_contrast(theme):
    t = tokens()[theme]
    assert t.keys() == tokens()[0].keys()
    for text in ("fg", "muted", "link", "visited"):
        assert contrast(t[text], t["bg"]) >= 4.5, text  # 1.4.3 text
    for text, surface in (("fg", "card"), ("muted", "card"), ("link", "card"), ("fg", "soft")):
        assert contrast(t[text], t[surface]) >= 4.5, (text, surface)  # cards and badges
    for surface in ("lina", "linb", "linc", "lind"):  # the fan chart's family lines
        assert contrast(t["fg"], t[surface]) >= 4.5, surface
    for ui in ("male", "female"):  # the edge of a tree card
        assert contrast(t[ui], t["card"]) >= 3, ui
    for ui in ("line", "focus"):
        assert contrast(t[ui], t["bg"]) >= 3, ui  # 1.4.11 non-text


def test_colours_come_only_from_theme_tokens():
    """A literal colour outside the token blocks would not follow the dark theme."""
    css = CSS.read_text(encoding="utf-8")
    rules = re.sub(r":root \{[^}]*\}", "", css)
    assert not re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(", rules)
    used = set(re.findall(r"var\(--([a-z]+)\)", rules))
    declared = set(re.findall(r"--([a-z]+):", re.findall(r":root \{([^}]*)\}", css)[0]))
    assert used <= declared  # colour tokens, plus the font tokens


# Keyboard use beyond what axe sees without layout.


@pytest.mark.parametrize("url", ["/person/I3/", "/family/en/person/I3/"])
def test_skip_link_and_focusable_chart_regions(tmp_path, url):
    html = page(built(tmp_path), url)
    body = html[html.index("<body") :]  # family person pages are wide: <body class="wide">
    assert re.match(r'<body[^>]*>\s*<a class="skip" href="#main">', body)
    assert '<main id="main" tabindex="-1">' in html
    # the person's tree as a reader sees it, in both parts (ADR-032, ADR-048)
    tree = r'<div class="hourglass" id="tree" tabindex="0" role="region" '
    region = re.search(tree + r'aria-labelledby="([^"]+)">', html)
    assert region and f'<h2 id="{region[1]}">' in html
