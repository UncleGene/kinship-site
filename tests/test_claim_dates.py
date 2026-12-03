"""A person's claims as a biography: ordered by the date of the fact they state, with its
year or range beside each (contract 1.5.0, ADR-060)."""

from __future__ import annotations

import re

import pytest

from kinship.fmt import format_year
from kinship.validate import BundleError, load_bundle
from pages import built, page
from synthetic import write_bundle

DATES = {  # invented claims about I1 (the fixture's C1 is 2 March 1850)
    "T1": {"text": "about 1880", "quality": "about", "from": "1880"},
    "T2": {"text": "1871-1874", "quality": "between", "from": "1871", "to": "1874-05"},
    "T3": None,  # undated
    "T4": {"text": "before 1849", "quality": "before", "to": "1849"},
    "T5": {"text": "1860", "quality": "exact", "from": "1860"},  # in question
    "T6": {"text": "1855", "quality": "exact", "from": "1855"},  # in question
}
DOUBTS = ("T5", "T6")


def dated_facts(data, files):
    for cid, date in DATES.items():
        claim = {
            "id": cid,
            "text": {"ru": f"Факт {cid}.", "en": f"Fact {cid}."},
            "persons": ["I1"],
            "status": "unresolved" if cid in DOUBTS else "corroborated",
            "documents": [],
            "visibility": "family" if cid in DOUBTS else "public",
        }
        if date:
            claim["date"] = date
        data["evidence.json"].append(claim)
    data["manifest.json"]["counts"]["claims"] += len(DATES)


@pytest.mark.parametrize(
    ("date", "lang", "shown"),
    [
        ({"text": "2 March 1850", "quality": "exact", "from": "1850-03-02"}, "en", "1850"),
        ({"text": "c. 1900", "quality": "about", "from": "1900"}, "en", "c. 1900"),
        ({"text": "c. 1900", "quality": "estimated", "from": "1900"}, "ru", "ок. 1900"),
        (
            {"text": "1890-95", "quality": "between", "from": "1890", "to": "1895"},
            "en",
            "1890–1895",
        ),
        ({"text": "1912", "quality": "between", "from": "1912-03", "to": "1912-05"}, "en", "1912"),
        ({"text": "before 1849", "quality": "before", "to": "1849"}, "ru", "до 1849"),
        ({"text": "after 1920", "quality": "after", "from": "1920"}, "en", "after 1920"),
        ({"text": "in his youth"}, "en", "in his youth"),
    ],
)
def test_a_claim_date_shows_as_its_year_or_range(date, lang, shown):
    assert format_year(date, lang) == shown


def test_a_persons_claims_follow_the_facts_dates_with_undated_last(tmp_path):
    site = built(tmp_path, dated_facts)
    for prefix in ("", "/family"):
        html = page(site, f"{prefix}/en/person/I1/")
        claims = html[html.index('<h2 id="overview">') :]
        if prefix:  # the family area leads with T5 and T6, in question (ADR-059)
            claims = claims.split("</ul>", 1)[1]
        dated, undated = claims.split('<h3 id="undated">No date</h3>')
        # T4 before 1849, C1 1850, T2 from 1871, T1 about 1880; T3 has no date
        assert re.findall(r"Fact (T\d)\.|(Pyotr was born)", dated) == [
            ("T4", ""),
            ("", "Pyotr was born"),
            ("T2", ""),
            ("T1", ""),
        ]
        assert re.findall(r'<span class="when">([^<]*)</span>', dated.split("</ul>")[0]) == [
            "before 1849",
            "1850",
            "1871–1874",
            "c. 1880",
        ]
        assert "Fact T3." in undated.split("</ul>")[0]
    # the "in question" block follows the facts' dates too: T6 (1855) before T5 (1860)
    family = page(site, "/family/en/person/I1/").split('<h2 id="overview">')[1]
    block = family.split("</ul>")[0]
    assert re.findall(r"Fact (T[56])\.", block) == ["T6", "T5"]
    ru = page(site, "/person/I1/")
    assert '<h3 id="undated">Без даты</h3>' in ru
    assert '<span class="when">до 1849</span>' in ru


def test_without_dated_claims_the_list_keeps_its_plain_form(tmp_path):
    def undated(data, files):
        for claim in data["evidence.json"]:
            claim.pop("date", None)

    html = page(built(tmp_path, undated), "/en/person/I1/")
    claims = html[html.index('<h2 id="overview">') :]
    assert 'id="undated"' not in claims
    assert "timeline" not in claims and 'class="when"' not in claims


def test_the_schema_checks_a_claim_date(tmp_path):
    def bad(data, files):
        data["evidence.json"][0]["date"] = {"text": "1890s", "quality": "between", "from": "1890"}

    load_bundle(write_bundle(tmp_path / "ok"))  # the fixture's dated C1 is valid
    with pytest.raises(BundleError) as caught:
        load_bundle(write_bundle(tmp_path / "bad", bad))
    assert "evidence.json" in str(caught.value)
