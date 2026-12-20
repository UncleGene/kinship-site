from __future__ import annotations

import pytest

from kinship.validate import BundleError, load_bundle
from pages import built, page, public_files
from synthetic import write_bundle

PRIVATE_ID = "school-note-private"
PRIVATE_LABEL = "the sealed school note"
PRIVATE_URL = f"/family/en/document/{PRIVATE_ID}/"


def inline_findings(data, files):
    data["manifest.json"]["schema_version"] = "1.13.0"
    original = next(n for n in data["narratives.json"] if n["id"] == "N6")
    public = next(n for n in data["narratives.json"] if n["id"] == "N7")
    private = {**data["documents.json"][1], "id": PRIVATE_ID}
    data["documents.json"].append(private)
    data["manifest.json"]["counts"]["documents"] += 1
    original.update(
        inline_documents=True,
        documents=[PRIVATE_ID],
        text={
            "ru": f"В [записке](doc:{PRIVATE_ID}).",
            "en": f"See [{PRIVATE_LABEL}](doc:{PRIVATE_ID}).",
        },
    )
    public.update(
        inline_documents=True,
        text={
            "ru": "См. [метрику](doc:D1).",
            "en": "See **[the <register>](doc:D1)**.",
        },
    )
    public.pop("week_of")  # exercise the homepage teaser as well as the full finding


def test_inline_citation_links_follow_audience_and_language(tmp_path):
    site = built(tmp_path, inline_findings)
    family = page(site, "/family/en/findings/")
    assert f'See <a href="{PRIVATE_URL}">{PRIVATE_LABEL}</a>.' in family
    assert (site / PRIVATE_URL.strip("/") / "index.html").is_file()
    assert 'See <strong><a href="/en/document/D1/">the &lt;register&gt;</a></strong>.' in page(
        site, "/en/findings/"
    )
    assert '<a href="/document/D1/">метрику</a>' in page(site, "/findings/")
    home = page(site, "/en/")
    assert "See the &lt;register&gt;." in home and "doc:D1" not in home
    report = page(site, "/family/en/person/I1/report/")
    assert f"See {PRIVATE_LABEL}." in report
    assert f'<a href="{PRIVATE_URL}">{PRIVATE_LABEL}</a>' not in report
    for path in public_files(site):
        if path.suffix in {".html", ".json", ".js", ".xml", ".txt"}:
            text = path.read_text(encoding="utf-8")
            assert PRIVATE_LABEL not in text and PRIVATE_ID not in text and PRIVATE_URL not in text


@pytest.mark.parametrize(
    ("text", "documents", "message"),
    [
        (f"[private note](doc:{PRIVATE_ID})", [PRIVATE_ID], "family-only document"),
        ("[unlisted source](doc:D1)", [], "not listed in documents"),
        ("[missing source](doc:Bogus)", ["Bogus"], "unknown inline document Bogus"),
        ("[unfinished source](doc:D1", ["D1"], "invalid inline document reference"),
        ("[unfinished label(doc:D1)", ["D1"], "invalid inline document reference"),
        ("[broken source]\n(doc:D1)", ["D1"], "invalid inline document reference"),
    ],
)
def test_invalid_public_inline_citation_fails_in_any_translation(
    tmp_path, text, documents, message
):
    def invalid(data, files):
        inline_findings(data, files)
        public = next(n for n in data["narratives.json"] if n["id"] == "N7")
        public["documents"] = documents
        public["text"] = {"ru": "Найдена метрика.", "en": text}

    with pytest.raises(BundleError, match=message) as error:
        load_bundle(write_bundle(tmp_path, invalid))
    assert "/text/en" in str(error.value)


def test_a_cited_document_with_a_protected_scan_withholds_the_finding(tmp_path):
    def shared_scan(data, files):
        inline_findings(data, files)
        public, _, private = data["documents.json"]
        private["media"] = public["media"]

    site = built(tmp_path, shared_scan)
    assert "the &lt;register&gt;" not in page(site, "/en/findings/")
    assert not (site / "en/document/D1/index.html").exists()
