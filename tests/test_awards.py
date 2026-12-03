"""Contract 1.9.0 (ADR-067, R-23): award facts name an entry of awards.json, whose image is
a credited media item of kind emblem; every reference resolves."""

from __future__ import annotations

import pytest

from kinship.validate import CONTRACT_VERSION, BundleError, load_bundle
from pages import built, page
from synthetic import add_award, write_bundle


def test_an_award_with_its_emblem_and_a_note_loads(tmp_path):
    bundle = load_bundle(write_bundle(tmp_path, lambda d, f: add_award(d, f, note={"en": "No 7"})))
    assert [a["id"] for a in bundle.awards] == ["A1"]
    assert CONTRACT_VERSION == "1.10.0"


def test_an_emblem_is_published_but_is_no_photo(tmp_path):
    shas = []
    site = built(tmp_path, lambda d, f: shas.append(add_award(d, f)))
    assert any(shas[0][:16] in p.name for p in (site / "media").rglob("*"))
    assert shas[0][:16] not in page(site, "/en/photos/")


def test_an_award_without_an_image_loads_and_publishes_no_emblem(tmp_path):
    bundle = load_bundle(write_bundle(tmp_path, lambda d, f: add_award(d, f, rgb=None)))
    assert "image" not in bundle.awards[0]
    assert not any(m["kind"] == "emblem" for m in bundle.media)


def _event(data, **fields):
    data["persons.json"][0]["events"].append(fields)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d, f: (add_award(d, f), _event(d, type="award")), "names no award"),
        (lambda d, f: (add_award(d, f), _event(d, type="award", award="A9")), "unknown award A9"),
        (lambda d, f: (add_award(d, f), _event(d, type="birth", award="A1")), "not of type award"),
        (lambda d, f: _event(d, type="birth", note={"en": "x"}), "a note on an event with no"),
        (
            lambda d, f: (
                add_award(d, f),
                d["families.json"][0]
                .setdefault("events", [])
                .append({"type": "award", "award": "A1"}),
            ),
            "an award is a person's event",
        ),
        (
            lambda d, f: (add_award(d, f), d["media.json"][-1].pop("credit")),
            "an emblem needs a credit",
        ),
        (
            lambda d, f: (
                add_award(d, f),
                d["media.json"][-1].update(depicted=[{"person_id": "I1", "visibility": "public"}]),
            ),
            "an emblem depicts no one",
        ),
        (
            lambda d, f: (
                add_award(d, f),
                d["awards.json"][0].update(image=d["media.json"][0]["sha256"]),
            ),
            "names no emblem",
        ),
        (
            lambda d, f: (add_award(d, f), d["awards.json"][0].update(image="0" * 64)),
            "names no emblem",
        ),
        (
            lambda d, f: (add_award(d, f), d["media.json"][-1].update(mime="image/gif")),
            "an emblem is PNG or JPEG",
        ),
    ],
)
def test_a_malformed_award_stops_validation(tmp_path, mutate, message):
    with pytest.raises(BundleError, match=message):
        load_bundle(write_bundle(tmp_path, mutate))
