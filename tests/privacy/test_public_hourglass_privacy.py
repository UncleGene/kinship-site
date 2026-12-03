"""ADR-048: public person pages show the family area's hourglass, built from the public
model only. A hidden relative is a plain placeholder card with a neutral label and no
link, years or ID; labels and cards follow public family records only (ADR-009); no slot
implies a placeholder's sex; and nothing links to a relatives or report page."""

from __future__ import annotations

import re

from pages import built, page, public_files

CARD = r'<(a|span) class="node[^"]*"( href="[^"]*")?( data-id="([^"]*)")? data-marks="[^"]*">'
CARD += r'(?:<span class="label">([^<]*)</span>)?<span class="who">([^<]*)</span>'


def cards(html: str) -> list[dict[str, str]]:
    tree = html[html.index('<div class="hourglass"') : html.index('<aside class="panel"')]
    return [
        {"tag": m[0], "href": m[1], "id": m[3], "label": m[4], "who": m[5]}
        for m in re.findall(CARD, tree)
    ]


def test_public_person_pages_show_the_hourglass(tmp_path):
    site = built(tmp_path)
    shown = cards(page(site, "/en/person/I3/"))
    assert {c["href"] for c in shown} >= {' href="/en/person/I1/"', ' href="/en/person/I2/"'}


def test_a_hidden_relative_is_a_plain_neutral_card(tmp_path):
    """I4, I3's living daughter, is a placeholder: no link, ID or years, and the neutral
    "child", where the family area says "daughter"."""
    site = built(tmp_path)
    hidden = [c for c in cards(page(site, "/en/person/I3/")) if c["tag"] == "span"]
    assert [(c["href"], c["id"], c["label"]) for c in hidden] == [("", "", "child")]
    family = cards(page(site, "/family/en/person/I3/"))
    assert [c["label"] for c in family if c["id"] == "I4"] == ["daughter"]


def test_a_hidden_relative_has_the_neutral_russian_term(tmp_path):
    """Russian terms are gendered: the placeholder gets the neutral form."""
    site = built(tmp_path)
    hidden = [c for c in cards(page(site, "/person/I3/")) if c["tag"] == "span"]
    assert [c["label"] for c in hidden] == ["ребёнок"]
    family = cards(page(site, "/family/person/I3/"))
    assert [c["label"] for c in family if c["id"] == "I4"] == ["дочь"]


def test_public_cards_follow_public_family_records_only(tmp_path):
    """I5 is I4's partner only in a family-only record: on I3's family tree, not on the
    public one, where I3's daughter stands alone."""
    site = built(tmp_path)
    assert "I5" in {c["id"] for c in cards(page(site, "/family/en/person/I3/"))}
    assert len([c for c in cards(page(site, "/en/person/I3/")) if c["tag"] == "span"]) == 1


def test_no_slot_implies_a_placeholders_sex(tmp_path):
    """With a hidden father, the public mother takes the first slot of the couple and the
    placeholder the second, where the family area puts the father first."""

    def mutate(data, files):
        i1 = next(p for p in data["persons.json"] if p["id"] == "I1")
        i1["visibility"] = "family"

    site = built(tmp_path, mutate)
    html = page(site, "/en/person/I3/")
    couple = html[html.index('<div class="pair">') :]
    first = cards(
        '<div class="hourglass">' + couple[: couple.index("</div>")] + '<aside class="panel"'
    )
    assert [c["href"] for c in first] == [' href="/en/person/I2/"', ""]
    assert first[1]["label"] == "parent"


def test_no_relatives_or_report_link_on_public_pages(tmp_path):
    for f in public_files(built(tmp_path)):
        text = f.read_text(encoding="utf-8", errors="replace")
        assert "/audience/" not in text, f
        assert "/report/" not in text, f
