"""Evidence claims on person and document pages (R-17, ADR-019)."""

from __future__ import annotations

from pages import built, page


def test_public_person_and_document_pages_show_public_claims(tmp_path):
    site = built(tmp_path)
    for url, heading in (
        ("/person/I1/", "Что установлено"),
        ("/document/D1/", "Что подтверждает этот документ"),
    ):
        html = page(site, url)
        claims = html[html.index(heading) :]
        assert "Пётр родился в 1850 году." in claims
        assert "подтверждено несколькими источниками" in claims and "уверенность: высокая" in claims
    assert 'href="/document/D1/"' in page(site, "/person/I1/")
    en = page(site, "/en/person/I1/")
    assert "confirmed by several sources" in en and "confidence: high" in en


def test_family_pages_show_family_claims(tmp_path):
    html = page(built(tmp_path), "/family/person/I4/")
    assert "Справка о Марии." in html and "один источник" in html


def test_pages_render_without_the_evidence_layer(tmp_path):
    def no_evidence(data, files):
        del data["evidence.json"]
        data["manifest.json"]["counts"].pop("claims", None)

    site = built(tmp_path, no_evidence)
    for url in ("/person/I1/", "/document/D1/", "/family/person/I4/"):
        # the heading may appear for personal letters (ADR-071); the claims list must not
        assert '<ul class="changes' not in page(site, url)
