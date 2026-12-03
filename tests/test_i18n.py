"""Russian and English interface (R-12): complete catalogues, no untranslated strings."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from kinship.fmt import catalogue
from kinship.validate import BundleError, load_bundle
from pages import all_pages, built, page
from synthetic import add_award, write_bundle

TEMPLATES = Path(__file__).resolve().parents[1] / "src" / "kinship" / "templates"
LANGS = ("ru", "en")
NOT_TRANSLATED = {"(PDF)", "&amp;"}  # a format name and a symbol, the same in every language


def shape(value):
    """A catalogue's structure with every string reduced to its placeholder count."""
    if isinstance(value, dict):
        return {k: shape(v) for k, v in value.items()}
    if isinstance(value, list):
        return [shape(v) for v in value]
    if isinstance(value, str):
        assert value.strip(), "empty interface string"
        return value.count("{}")
    return value


def test_catalogues_have_the_same_keys_and_placeholders():
    assert shape(catalogue("ru")) == shape(catalogue("en"))


def test_templates_have_no_literal_interface_text():
    found = {}
    for template in TEMPLATES.glob("*.html"):
        text = template.read_text(encoding="utf-8")
        text = re.sub(r"\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\}", "", text, flags=re.S)
        text = re.sub(r"<(style|script)\b.*?</\1>|<[^>]*>", "\n", text, flags=re.S)
        words = {w.strip() for w in text.splitlines() if re.search(r"\w", w)} - NOT_TRANSLATED
        if words:
            found[template.name] = words
    assert found == {}


def strings(value) -> set[str]:
    if isinstance(value, dict):
        return set().union(*(strings(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(strings(v) for v in value))
    return {value} if isinstance(value, str) and "{}" not in value else set()


class Text(HTMLParser):
    """Text nodes outside elements marked with another language."""

    def __init__(self, lang: str):
        super().__init__()
        self.lang, self.stack, self.nodes = lang, [], []

    def handle_starttag(self, tag, attrs):
        if tag not in ("meta", "link", "br", "img", "input"):
            self.stack.append(dict(attrs).get("lang", self.stack[-1] if self.stack else None))

    def handle_endtag(self, tag):
        self.stack.pop()

    def handle_data(self, data):
        if data.strip() and (not self.stack or self.stack[-1] in (None, self.lang)):
            self.nodes.append(data.strip())


def test_no_page_shows_an_interface_string_of_the_other_language(tmp_path):
    site = built(tmp_path)
    ru, en = (strings(catalogue(lang)) for lang in LANGS)
    foreign = {"ru": en - ru, "en": ru - en}
    found = {}
    for url, html in {**all_pages(site), **all_pages(site, family=True)}.items():
        lang = "en" if "/en/" in url else "ru"
        parser = Text(lang)
        parser.feed(html)
        if hits := set(parser.nodes) & foreign[lang]:
            found[url] = hits
    assert found == {}


def test_every_event_type_renders_its_label_in_both_languages(tmp_path):
    types = list(catalogue("en")["event_type"])

    def mutate(data, files):
        events = data["persons.json"][0].setdefault("events", [])
        events.extend({"type": t} for t in types if t != "award")
        add_award(data, files)  # an award event names its award (ADR-067)

    site = built(tmp_path, mutate)
    for lang, url in (("ru", "/person/I1/"), ("en", "/en/person/I1/")):
        html = page(site, url)
        for label in catalogue(lang)["event_type"].values():
            assert f">{label}<" in html, (lang, label)


def assert_error(tmp_path, mutate, *fragments: str) -> None:
    with pytest.raises(BundleError) as exc:
        load_bundle(write_bundle(tmp_path, mutate))
    messages = [str(issue) for issue in exc.value.issues]
    assert any(all(f in m for f in fragments) for m in messages), messages


def test_event_type_without_a_label_stops_validation(tmp_path):
    def mutate(data, files):
        data["persons.json"][0].setdefault("events", []).append({"type": "unlabelled_rite"})

    assert_error(tmp_path, mutate, "persons.json", "I1", "'unlabelled_rite'", "ru, en")


def test_family_event_type_without_a_label_stops_validation(tmp_path):
    def mutate(data, files):
        data["families.json"][0].setdefault("events", []).append({"type": "engagement"})

    assert_error(tmp_path, mutate, "families.json", "'engagement'", "no label")


def test_event_types_the_research_exporter_emits_are_labelled():
    # research handoff of 2026-11-07: GEDCOM tags beyond the original set
    for lang in LANGS:
        labels = catalogue(lang)["event_type"]
        assert {
            *("immigration", "emigration", "education", "graduation", "naturalization"),
            *("occupation", "military_service", "census", "christening", "bar_mitzvah"),
            "cremation",
        } <= labels.keys()
