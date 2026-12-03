"""ADR-070: an uncertain person's mark and reason follow the person's visibility. A public
person keeps them on public pages (the doubt is never hidden where the person is shown); a
family-only person's reason never reaches public output."""

from __future__ import annotations

from test_certainty import NOTE, add_uncertain

from kinship.public import make_public
from kinship.validate import load_bundle
from pages import built, page, public_files
from synthetic import write_bundle

HIDDEN = {
    "ru": "Запись из Заболотья, связь не показана.",
    "en": "A Zabolotye record, link unknown.",
}


def add_both(data, files):
    """P8, a public candidate, and P9, a living lead (family only); invented."""
    add_uncertain(data)
    data["persons.json"].append(
        {
            "id": "P9",
            "names": [
                {"lang": "ru", "type": "birth", "given": "Агафья", "surname": "Озёрная"},
                {"lang": "en", "type": "birth", "given": "Agafya", "surname": "Ozyornaya"},
            ],
            "sex": "female",
            "research": "new",
            "certainty": "lead",
            "certainty_note": HIDDEN,
            "visibility": "family",
        }
    )
    data["manifest.json"]["counts"]["persons"] += 1


def test_public_model_keeps_the_mark_only_on_public_persons(tmp_path):
    site = make_public(load_bundle(write_bundle(tmp_path, add_both)))
    assert site.persons["P8"]["certainty"] == "candidate"
    assert site.persons["P8"]["certainty_note"] == NOTE
    assert "P9" not in site.persons


def test_public_page_of_a_public_uncertain_person_shows_the_doubt(tmp_path):
    html = page(built(tmp_path, add_both), "/en/person/P8/")
    assert 'class="uncertain-notice"' in html and NOTE["en"] in html


def test_family_only_reason_never_reaches_public_output(tmp_path):
    site = built(tmp_path, add_both)
    for f in public_files(site):
        if f.suffix in (".html", ".json", ".js", ".xml", ".txt"):
            text = f.read_text(encoding="utf-8")
            for value in (*HIDDEN.values(), "Озёрная", "Ozyornaya", "/person/P9/"):
                assert value not in text, (f, value)
    assert HIDDEN["en"] in page(site, "/family/en/person/P9/")
