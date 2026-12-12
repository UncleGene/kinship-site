"""Contract 1.12.0: an open claim that is no open question says why (kind: estimate, note,
account, derived with depends_on) or is accepted for the tree; it is not "in question", and
a person page folds kinds into their own group. Events take a kind beside status
hypothesis, shown in place of the hypothesis mark. Claim text carries narratives' light
markup. The importer reads all of it (config 1.4.0, GEDCOM `_KIND`)."""

from __future__ import annotations

import re

import pytest
from test_import_claims import claims_bundle
from test_import_gedcom import EN, imported, people, setup

from kinship.importer import ImportFailure, import_gedcom
from kinship.validate import BundleError, load_bundle
from pages import built, page
from synthetic import write_bundle

ARGUMENTS = {"for": {"en": ["Same parents"]}, "against": {"en": ["Another name"]}}


def claim(cid: str, status: str = "hypothesis", **fields) -> dict:
    return {
        "id": cid,
        "text": {"ru": f"Утверждение {cid}.", "en": f"Statement {cid}."},
        "persons": ["I1"],
        "status": status,
        "documents": [],
        "visibility": "public",
        **fields,
    }


def with_claims(*claims: dict, events: list | None = None):
    def mutate(data, files):
        data["evidence.json"].extend(claims)
        data["manifest.json"]["counts"]["claims"] += len(claims)
        if events is not None:
            i1 = next(p for p in data["persons.json"] if p["id"] == "I1")
            kinds = {e["type"] for e in events}  # these replace I1's events of their type
            i1["events"] = [e for e in i1.get("events", []) if e["type"] not in kinds] + events

    return mutate


# --- the contract ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "claims",
    [
        [claim("C3", kind="estimate")],
        [claim("C3", "unresolved", kind="note")],
        [claim("C3", kind="account")],
        [claim("C3", accepted=True, arguments=ARGUMENTS)],
        [claim("C3"), claim("C4", "unresolved", kind="derived", depends_on=["C3"])],
    ],
)
def test_kinds_and_acceptance_validate(tmp_path, claims):
    bundle = load_bundle(write_bundle(tmp_path, with_claims(*claims)))
    assert {c["id"] for c in bundle.claims} >= {c["id"] for c in claims}


@pytest.mark.parametrize(
    "claims",
    [
        [claim("C3", "single-source", kind="estimate")],  # settled: no kind
        [claim("C3", kind="guess")],
        [claim("C3", kind="estimate", arguments=ARGUMENTS)],  # a kind is no question
        [claim("C3", kind="estimate", accepted=True)],
        [claim("C3", "unresolved", accepted=True)],  # only a hypothesis is accepted
        [claim("C3", accepted=False)],
        [claim("C3", kind="derived")],  # derived names what it rests on
        [claim("C3", kind="estimate", depends_on=["C1"])],
        [claim("C3", depends_on=["C1"])],
        [claim("C3", kind="derived", depends_on=["C9"])],  # unknown claim
        [claim("C3", kind="derived", depends_on=["C3"])],  # itself
        [claim("C3", kind="derived", depends_on=[])],
    ],
)
def test_malformed_kinds_stop_validation(tmp_path, claims):
    with pytest.raises(BundleError):
        load_bundle(write_bundle(tmp_path, with_claims(*claims)))


@pytest.mark.parametrize(
    "event, valid",
    [
        ({"type": "death", "status": "hypothesis", "kind": "estimate"}, True),
        ({"type": "death", "status": "hypothesis", "kind": "account"}, True),
        ({"type": "death", "kind": "estimate"}, False),
        ({"type": "death", "status": "conflicting", "kind": "estimate"}, False),
        ({"type": "death", "status": "hypothesis", "kind": "note"}, False),
    ],
)
def test_event_kind_needs_a_hypothesis(tmp_path, event, valid):
    path = write_bundle(tmp_path, with_claims(events=[event]))
    if valid:
        load_bundle(path)
    else:
        with pytest.raises(BundleError):
            load_bundle(path)


# --- the pages ------------------------------------------------------------------------

KINDS = (
    claim("C3", kind="estimate", text={"en": "Presumed dead before 1930."}),
    claim("C4", accepted=True, arguments=ARGUMENTS, text={"en": "The same man as in the census."}),
    claim("C5", kind="derived", depends_on=["C4"], text={"en": "His son Ivan."}),
    claim("C6", arguments=ARGUMENTS, text={"en": "Perhaps a miller."}),
)


def section(html: str, start: str, end: str) -> str:
    i = html.index(start)
    return html[i : html.index(end, i)]


@pytest.mark.parametrize("url", ["/en/person/I1/", "/family/en/person/I1/"])
def test_only_real_questions_are_in_question(tmp_path, url):
    html = page(built(tmp_path, with_claims(*KINDS)), url)
    head = re.search(r'<h3 class="in-question">.*?</h3>', html)[0]
    assert head.endswith(" 1</h3>")  # C6 alone
    doubts = section(html, '<h3 class="in-question">', "</ul>")
    assert "Perhaps a miller." in doubts
    assert "Presumed dead" not in doubts and "census" not in doubts


@pytest.mark.parametrize("url", ["/en/person/I1/", "/family/en/person/I1/"])
def test_kinds_fold_into_their_own_group(tmp_path, url):
    html = page(built(tmp_path, with_claims(*KINDS)), url)
    group = section(html, '<details class="shared kinds">', "</details>")
    assert "<summary>Estimates, notes and accounts: 2</summary>" in group
    assert '<span class="tag tag-kind">estimate</span>' in group
    assert '<span class="tag tag-kind">follows from another claim</span>' in group
    assert "Presumed dead before 1930." in group and "His son Ivan." in group
    assert "census" not in group.replace("The same man as in the census", "")


@pytest.mark.parametrize("url", ["/en/person/I1/", "/family/en/person/I1/"])
def test_an_accepted_claim_is_listed_with_its_arguments(tmp_path, url):
    html = page(built(tmp_path, with_claims(*KINDS)), url)
    item = re.search(r'<li id="claim-C4">.*?</li>\n', html, re.S)[0]
    assert '<span class="tag tag-accepted">accepted for the tree</span> hypothesis' in item
    assert "Same parents" in item and "Another name" in item
    assert html.count('id="claim-C4"') == 1


def test_a_derived_claim_links_what_it_rests_on(tmp_path):
    site = built(tmp_path, with_claims(*KINDS))
    for url in ("/en/person/I1/", "/family/en/person/I1/"):
        item = re.search(r'<li id="claim-C5">.*?</li>\n', page(site, url), re.S)[0]
        assert re.search(
            rf'Rests on: <a href="{url}#claim-C4">The same man as in the census\.</a>', item
        )


def test_a_family_account_is_not_said_twice(tmp_path):
    account = claim("C3", kind="account", source_type="family")
    html = page(built(tmp_path, with_claims(account)), "/person/I1/")
    item = re.search(r'<li id="claim-C3">.*?</li>\n', html, re.S)[0]
    assert "по рассказам родственников" in item
    assert "без документа" not in item


def test_claim_text_carries_light_markup(tmp_path):
    long = "**Pyotr** was a miller. " + "He worked at the mill by the river. " * 12
    bold = claim("C3", "single-source", text={"en": long + "\n\nA second paragraph."})
    html = page(built(tmp_path, with_claims(bold)), "/en/person/I1/")
    item = re.search(r'<li id="claim-C3">.*?</li>\n', html, re.S)[0]
    assert "<strong>Pyotr</strong> was a miller." in item
    assert "<p>A second paragraph.</p>" in item
    excerpt = re.search(r'<span class="excerpt">(.*?)</span>', item)[1]
    assert excerpt.startswith("Pyotr was a miller.")  # markers dropped where text is cut
    assert "**" not in html


@pytest.mark.parametrize(
    "event, mark",
    [
        ({"type": "death", "status": "hypothesis"}, "probably"),
        ({"type": "death", "status": "hypothesis", "kind": "estimate"}, "estimate"),
        ({"type": "death", "status": "hypothesis", "kind": "account"}, "family account"),
        (
            {
                "type": "death",
                "status": "hypothesis",
                "kind": "estimate",
                "date": {"text": "about 1925", "quality": "about", "from": "1925"},
            },
            None,
        ),
    ],
)
def test_an_event_kind_replaces_the_hypothesis_mark(tmp_path, event, mark):
    html = page(built(tmp_path, with_claims(events=[event])), "/en/person/I1/")
    fact = re.search(r"Death</dt><dd[^>]*>(.*?)</dd>", html, re.S)[1]
    for word in ("probably", "estimate", "family account"):
        assert (f" · {word}" in fact) == (word == mark), (word, fact)


# --- the importer ---------------------------------------------------------------------


def config_claim(cid: str, **fields) -> dict:
    return {
        "id": cid,
        "text": {"en": f"Statement {cid}."},
        "persons": ["I1"],
        "status": "hypothesis",
        "public_ok": True,
        **fields,
    }


def test_the_importer_writes_kinds_and_acceptance(tmp_path):
    bundle, _ = claims_bundle(
        tmp_path,
        [
            config_claim("@C-1@", accepted=True),
            config_claim("C-2", kind="derived", depends_on=["@C-1@", "C-1"]),
            config_claim("C-3", kind="estimate", accepted=False),
        ],
    )
    claims = {c["id"]: c for c in bundle.claims}
    assert claims["C-1"]["accepted"] is True and "kind" not in claims["C-1"]
    assert claims["C-2"]["kind"] == "derived" and claims["C-2"]["depends_on"] == ["C-1"]
    assert claims["C-3"]["kind"] == "estimate" and "accepted" not in claims["C-3"]


@pytest.mark.parametrize(
    "evidence, message",
    [
        ([config_claim("C-1", kind="derived")], "exactly when kind is derived"),
        ([config_claim("C-1", kind="derived", depends_on=["C-9"])], "names no other claim"),
        ([config_claim("C-1", kind="derived", depends_on=["C-1"])], "names no other claim"),
    ],
)
def test_the_importer_refuses_a_broken_dependency(tmp_path, evidence, message):
    with pytest.raises(ImportFailure, match=message):
        claims_bundle(tmp_path, evidence)


def test_the_importer_reads_an_event_kind(tmp_path):
    en = EN.replace("2 _STATUS hypothesis", "2 _STATUS hypothesis\n2 _KIND Estimate")
    i5 = people(imported(tmp_path, en=en))["I5"]
    residence = next(e for e in i5["events"] if e["type"] == "residence")
    assert residence["status"] == "hypothesis" and residence["kind"] == "estimate"


@pytest.mark.parametrize(
    "replacement, message",
    [
        ("2 _STATUS hypothesis\n2 _KIND guess", "_KIND must be one of"),
        ("2 _KIND account", "needs _STATUS hypothesis"),
    ],
)
def test_the_importer_refuses_a_bad_event_kind(tmp_path, replacement, message):
    en = EN.replace("2 _STATUS hypothesis", replacement)
    with pytest.raises(ImportFailure, match=message):
        import_gedcom(setup(tmp_path, en=en), tmp_path / "bundle")
