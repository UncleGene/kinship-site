"""An award's name and image reach the public part only through a public award event:
one on a public person that is no alternative (ADR-067, R-23, ADR-002)."""

from __future__ import annotations

import json

import pytest

from kinship.build import MANIFEST
from kinship.leaks import LeakError, scan
from kinship.public import make_public
from kinship.validate import BundleError, load_bundle
from pages import built, page, public_files
from synthetic import add_award, write_bundle

LIVING = "I4"  # family-only in the synthetic bundle


def _public_text(site):
    return "\n".join(
        p.read_text("utf-8") for p in public_files(site) if p.suffix in (".html", ".json")
    )


def test_a_living_persons_award_stays_in_the_family_area(tmp_path):
    shas = []
    site = built(tmp_path, lambda d, f: shas.append(add_award(d, f, holders=(LIVING,))))
    text = _public_text(site)
    assert "Order of Testing" not in text and "Орден Пробы" not in text
    assert all(shas[0][:16] not in p.name for p in public_files(site))


def test_an_award_only_an_alternative_event_names_stays_family(tmp_path):
    def mutate(data, files):
        add_award(data, files)
        add_award(data, files, award="A2", name=("Иной", "Other"), rgb=(5, 6, 7), alternative=True)

    public = make_public(load_bundle(write_bundle(tmp_path, mutate)))
    assert [a["id"] for a in public.awards] == ["A1"]
    assert len([m for m in public.media if m["kind"] == "emblem"]) == 1


def test_the_public_model_carries_only_awards_public_events_use(tmp_path):
    def mutate(data, files):
        add_award(data, files)
        add_award(
            data, files, holders=(LIVING,), award="A2", name=("Тайный", "Secret"), rgb=(5, 6, 7)
        )

    public = make_public(load_bundle(write_bundle(tmp_path, mutate)))
    assert [a["id"] for a in public.awards] == ["A1"]
    assert len([m for m in public.media if m["kind"] == "emblem"]) == 1


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        # written public, but only a living person holds it
        (
            lambda d, f: (
                add_award(d, f, holders=(LIVING,)),
                d["awards.json"][0].update(visibility="public"),
            ),
            "a public award no public award event uses",
        ),
        (
            lambda d, f: (
                add_award(d, f, holders=(LIVING,)),
                d["media.json"][-1].update(visibility="public"),
            ),
            "a public emblem no public award event uses",
        ),
        # a public person's award written family
        (
            lambda d, f: (add_award(d, f), d["awards.json"][0].update(visibility="family")),
            "a family award a public award event uses",
        ),
        (
            lambda d, f: (add_award(d, f), d["media.json"][-1].update(visibility="family")),
            "a family emblem a public award event uses",
        ),
    ],
)
def test_award_visibility_that_disagrees_with_its_use_stops_validation(tmp_path, mutate, message):
    with pytest.raises(BundleError, match=message):
        load_bundle(write_bundle(tmp_path, mutate))


def test_the_leak_scanner_finds_a_family_only_award_name(tmp_path):
    bundle = load_bundle(
        write_bundle(tmp_path / "b", lambda d, f: add_award(d, f, holders=(LIVING,)))
    )
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("<p>Order of Testing</p>", encoding="utf-8")
    with pytest.raises(LeakError, match="award A1"):
        scan(site, bundle, frozenset())


def test_a_withheld_persons_award_stays_out_of_the_public_part(tmp_path):
    """ADR-050: I23 is public but withheld; written public by the use rule, his award must
    still reach no public page, emblem or scan exemption."""
    from test_branches import nearest_and_withheld

    shas = []

    def mutate(data, files):
        nearest_and_withheld(data, files)
        shas.append(add_award(data, files, holders=("I23",)))

    public = make_public(load_bundle(write_bundle(tmp_path / "b", mutate)))
    assert public.awards == ()
    assert not any(m["kind"] == "emblem" for m in public.media)
    site = built(tmp_path, mutate)
    assert "Order of Testing" not in _public_text(site)
    assert all(shas[0][:16] not in p.name for p in public_files(site))


def test_a_public_award_page_names_only_public_holders(tmp_path):
    """I1 is public and I4 living: the public award page lists I1 alone, the family page
    both (R-23)."""
    site = built(tmp_path, lambda d, f: add_award(d, f, holders=("I1", LIVING)))
    public = page(site, "/en/award/A1/")
    assert 'href="/en/person/I1/"' in public
    assert f"/person/{LIVING}/" not in public and "Maria" not in public
    family = page(site, "/family/en/award/A1/")
    assert f'href="/family/en/person/{LIVING}/"' in family


def test_a_family_only_award_has_only_a_protected_noindex_page(tmp_path):
    site = built(tmp_path, lambda d, f: add_award(d, f, holders=(LIVING,)))
    assert not (site / "award").exists() and not (site / "awards").exists()
    html = page(site, "/family/en/award/A1/")
    assert '<meta name="robots" content="noindex, nofollow">' in html
    manifest = json.loads((site.parent / MANIFEST).read_text("utf-8"))
    assert "/family/en/award/A1/index.html" in manifest["files"]
