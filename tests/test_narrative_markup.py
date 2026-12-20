"""ADR-051: narratives' light markup is rendered, and weekly summaries lead the home page."""

from __future__ import annotations

from kinship.fmt import plain, prose
from pages import built, page


def test_prose_makes_paragraphs_breaks_and_bold_and_escapes_everything_else():
    html = prose("A **b** <i>x</i> & y\nnext\n\n\n**c**")
    first = "<p>A <strong>b</strong> &lt;i&gt;x&lt;/i&gt; &amp; y<br>\nnext</p>"
    assert html == first + "\n<p><strong>c</strong></p>"
    assert prose("a ** b") == "<p>a ** b</p>"  # a stray marker shows as written
    assert plain("a **b** c") == "a b c"


def test_inline_document_markup_requires_opt_in_for_prose_and_excerpts():
    text = "See **[the register](doc:D1)**."
    assert prose(text) == "<p>See <strong>[the register](doc:D1)</strong>.</p>"
    assert plain(text) == "See [the register](doc:D1)."
    assert plain(text, inline_documents=True) == "See the register."
    assert plain("[A &amp; **B**](doc:D1)", inline_documents=True) == "A &amp; **B**"


def add_week(data, files):
    """A later public weekly summary, so the home page has an earlier week to link."""
    n7 = next(n for n in data["narratives.json"] if n["id"] == "N7")
    data["narratives.json"].append(
        {
            **{k: v for k, v in n7.items() if k != "public_version_of"},
            "id": "N8",
            "title": {"ru": "Неделя 9 ноября", "en": "Week of 9 November"},
            "text": {"ru": "Новая **находка**.\n\nВторой абзац.", "en": "A new **find**."},
            "week_of": "2026-11-09",
            "found_on": "2026-11-15",
        }
    )
    data["manifest.json"]["counts"]["narratives"] += 1


def test_the_home_page_shows_the_newest_week_in_full_and_links_earlier_weeks(tmp_path):
    site = built(tmp_path, add_week)
    home = page(site, "/")
    week = home[home.index('id="week-2026-11-09"') :]
    week = week[: week.index("</section>")]
    assert "<p>Новая <strong>находка</strong>.</p>\n<p>Второй абзац.</p>" in week
    assert "**" not in home and "finding-teaser" not in home  # no teasers beside the weeks
    earlier = home[home.index("Предыдущие недели") :]
    assert '<a href="/findings/#week-2026-11-02">' in earlier
    assert 'href="/findings/"' in home


def test_markup_renders_on_the_findings_page_in_both_parts(tmp_path):
    site = built(tmp_path)
    family = page(site, "/family/findings/")
    assert "<p>Найдена <strong>метрика Петра</strong>.</p>\n<p>Тётя помнит мельницу.</p>" in family
    english = page(site, "/family/en/findings/")
    assert "<strong>Pyotr&#39;s register entry</strong> found." in english
    for html in (family, english, page(site, "/family/"), page(site, "/family/en/")):
        assert "**" not in html


def test_the_schema_documents_the_markup_on_narratives_and_claims():
    import json
    from importlib import resources

    schema = json.loads(
        resources.files("kinship").joinpath("schema/bundle-v1.schema.json").read_text("utf-8")
    )
    defs = schema["$defs"]
    assert "Light markup" in defs["narratives"]["items"]["properties"]["text"]["description"]
    # contract 1.12.0: claim text carries the same markup
    assert "Light markup" in defs["evidence"]["items"]["properties"]["text"]["description"]
