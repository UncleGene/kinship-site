"""ADR-072: a published document keeps its mark, so a record not shown to be about the family
never looks to the public as if it were; a family-only one stays out of public output."""

from __future__ import annotations

import json

from test_document_relevance import REJECTED, add_unrelated

from pages import built, page, public_files


def test_a_public_document_keeps_the_mark(tmp_path):
    site = built(tmp_path, lambda data, files: add_unrelated(data, visibility="public"))
    assert REJECTED in page(site, "/en/document/D8/")
    assert REJECTED in page(site, "/en/documents/")
    entries = json.loads((site / "en/search/index.json").read_text(encoding="utf-8"))
    assert [e["q"] for e in entries if e["u"] == "/en/document/D8/"] == ["rejected match"]


def test_a_family_only_marked_document_stays_out_of_public_output(tmp_path):
    site = built(tmp_path, add_unrelated)
    assert REJECTED in page(site, "/family/en/document/D8/")
    for f in public_files(site):
        if f.suffix in (".html", ".json", ".js", ".xml", ".txt"):
            text = f.read_text(encoding="utf-8")
            for value in ("Kamyshino", "Камышина", "/document/D8/", "rejected match"):
                assert value not in text, (f, value)
