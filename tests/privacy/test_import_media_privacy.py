"""The importer's media visibility fails closed (R-22, ADR-066): a photo is public only
when someone public is in it, and then carries no title if anyone in it is not; a scanned
page is public only when allowed and everyone on it is public; a crop is never above its
original; the item's own visibility only restricts."""

from __future__ import annotations

from test_import_gedcom import DEAD
from test_import_media import image, media_bundle, sha

TITLE = {"en": "Petr and Ivan"}


def test_a_photo_of_living_people_only_is_family(tmp_path):
    photo = image(tmp_path, "p.png", (1, 2, 3))
    bundle, _ = media_bundle(tmp_path, [{"path": photo, "persons": ["I3"]}], status_overrides=DEAD)
    assert bundle.media[0]["visibility"] == "family"


def test_a_photo_without_persons_or_statuses_is_family(tmp_path):
    a, b = image(tmp_path, "a.png", (1, 2, 3)), image(tmp_path, "b.png", (3, 2, 1))
    bundle, _ = media_bundle(tmp_path, [{"path": a}, {"path": b, "persons": ["I1"]}])
    assert {m["visibility"] for m in bundle.media} == {"family"}


def test_a_public_photo_showing_a_living_person_loses_its_title(tmp_path):
    photo = image(tmp_path, "p.png", (1, 2, 3))
    bundle, _ = media_bundle(
        tmp_path,
        [{"path": photo, "persons": ["I1", "I3"], "title": TITLE}],
        status_overrides=DEAD,
    )
    (m,) = bundle.media
    assert m["visibility"] == "public" and "title" not in m
    assert {"person_id": "I3", "visibility": "family"} in m["depicted"]


def test_a_crop_of_a_living_person_hides_the_title_of_its_original(tmp_path):
    group, face = image(tmp_path, "g.png", (1, 2, 3)), image(tmp_path, "f.png", (3, 2, 1))
    bundle, _ = media_bundle(
        tmp_path,
        [
            {"path": group, "persons": ["I1"], "title": TITLE},
            {"path": face, "persons": ["I3"], "crop_of": group},
        ],
        status_overrides=DEAD,
    )
    by_sha = {m["sha256"]: m for m in bundle.media}
    assert "title" not in by_sha[sha(group)]
    assert by_sha[sha(face)]["visibility"] == "family"


def test_a_crop_is_never_above_its_original(tmp_path):
    group, face = image(tmp_path, "g.png", (1, 2, 3)), image(tmp_path, "f.png", (3, 2, 1))
    bundle, _ = media_bundle(
        tmp_path,
        [
            {"path": group, "persons": ["I1"], "visibility": "family"},
            {"path": face, "persons": ["I1"], "crop_of": group},
        ],
        status_overrides=DEAD,
    )
    assert {m["visibility"] for m in bundle.media} == {"family"}


def test_a_scanned_page_needs_public_ok_and_everyone_public(tmp_path):
    a, b, c = (image(tmp_path, f"{n}.png", (n, n, n)) for n in (1, 2, 3))
    bundle, _ = media_bundle(
        tmp_path,
        [
            {"path": a, "kind": "document", "persons": ["I1"]},
            {"path": b, "kind": "document", "persons": ["I1", "I3"], "public_ok": True},
            {"path": c, "kind": "document", "persons": ["I1"], "public_ok": True},
        ],
        status_overrides=DEAD,
    )
    vis = {m["sha256"]: m["visibility"] for m in bundle.media}
    assert vis == {sha(a): "family", sha(b): "family", sha(c): "public"}


def test_an_item_visibility_restricts_but_never_widens(tmp_path):
    a, b = image(tmp_path, "a.png", (1, 2, 3)), image(tmp_path, "b.png", (3, 2, 1))
    bundle, _ = media_bundle(
        tmp_path,
        [
            {"path": a, "persons": ["I1"], "visibility": "family"},
            {"path": b, "persons": ["I3"], "visibility": "public"},
        ],
        status_overrides=DEAD,
    )
    assert {m["visibility"] for m in bundle.media} == {"family"}
