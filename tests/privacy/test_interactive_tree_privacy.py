"""ADR-073: the public tree's data comes from the public model. A hidden relative is a name
saying they are private and nothing else, and their place among partners and children tells
neither their sex nor when they were born. A research root is never the starting person."""

from __future__ import annotations

import json
from pathlib import Path

from kinship.public import solo_photos
from pages import built
from synthetic import add_roots


def data(site: Path, url: str) -> dict:
    return json.loads((site / url.strip("/") / "data.json").read_text(encoding="utf-8"))


def ids(tree: dict, places: list[int]) -> list[str | None]:
    return [tree["people"][i].get("id") for i in places]


def test_public_data_holds_public_people_and_bare_placeholders_only(tmp_path):
    def mutate(files, _):
        public.update(p["id"] for p in files["persons.json"] if p["visibility"] == "public")

    public: set[str] = set()
    site = built(tmp_path, mutate)
    for url, label in (("/tree/", "скрыт"), ("/en/tree/", "private")):
        people = data(site, url)["people"]
        assert {p["id"] for p in people if "id" in p} == public
        hidden = [p for p in people if "id" not in p]
        assert hidden and all(p.keys() == {"n", "y"} and p["y"] == "" for p in hidden)
        assert all(label in p["n"].lower() for p in hidden)
        text = (site / url.strip("/") / "data.json").read_text(encoding="utf-8")
        assert "/family/" not in text and "Maria" not in text and "Мария" not in text
    assert len(data(site, "/family/tree/")["people"]) > len(public)


def test_a_hidden_fathers_place_does_not_tell_his_sex(tmp_path):
    def mutate(files, _):
        next(p for p in files["persons.json"] if p["id"] == "I1")["visibility"] = "family"

    tree = data(built(tmp_path, mutate), "/tree/")
    family = next(f for f in tree["families"] if "I3" in ids(tree, f["c"]))
    assert ids(tree, family["p"]) == ["I2", None]


def test_a_hidden_childs_place_does_not_tell_when_they_were_born(tmp_path):
    """Two hidden children, the eldest by birth and by record, still come last, in the
    order of their opaque IDs and not of the records."""

    def mutate(files, _):
        family = next(f for f in files["families.json"] if "I3" in f["children"])
        for pid, year in (("I31", "1802"), ("I30", "1801")):
            born = {"type": "birth", "date": {"text": year, "quality": "exact", "from": year}}
            name = {"lang": "ru", "type": "birth", "given": "Глеб", "surname": "Вересков"}
            person = {"id": pid, "names": [name], "sex": "male", "events": [born]}
            files["persons.json"].append({**person, "visibility": "family"})
            family["children"].insert(0, pid)
        files["manifest.json"]["counts"]["persons"] += 2

    site = built(tmp_path, mutate)
    tree = data(site, "/tree/")
    family = next(f for f in tree["families"] if "I3" in ids(tree, f["c"]))
    assert ids(tree, family["c"]) == ["I3", None, None]
    full = data(site, "/family/tree/")
    family = next(f for f in full["families"] if "I3" in ids(full, f["c"]))
    assert ids(full, family["c"]) == ["I30", "I31", "I3"]


def test_the_public_tree_never_starts_at_a_research_root(tmp_path):
    roots: list[str] = []

    def mutate(files, more):
        add_roots(files, more)
        roots.extend(files["manifest.json"]["roots"])

    site = built(tmp_path, mutate)
    family, public = data(site, "/family/tree/"), data(site, "/tree/")
    assert family["people"][family["start"]]["id"] == roots[0]
    assert public["people"][public["start"]].get("id") not in {*roots, None}


def portraits(tree: dict) -> dict[str, str]:
    return {p["id"]: p["i"] for p in tree["people"] if "i" in p}


def test_a_photo_shared_with_a_hidden_person_is_nobodys_public_portrait(tmp_path):
    """The public copy of the fixture's photo of I3 and the family-only I4 names I3 alone;
    used as I3's portrait it would put I4's face under I3's name."""

    def mutate(files, _):
        files["media.json"] = [m for m in files["media.json"] if "crop_of" not in m]
        files["manifest.json"]["counts"]["media"] -= 1

    site = built(tmp_path, mutate)
    for url in ("/tree/", "/en/tree/", "/family/tree/"):
        assert portraits(data(site, url)).keys() == {"I1"}


def test_a_close_up_from_a_shared_photo_is_the_portrait(tmp_path):
    """I3 alone, cut from the photo shared with I4: the close-up is used, never the whole."""
    site = built(tmp_path)
    for url in ("/tree/", "/family/tree/"):
        shown = portraits(data(site, url))
        assert shown.keys() == {"I1", "I3"}
        # the whole photo has a page of its own, a close-up has none
        assert not (site / "photo" / Path(shown["I3"]).stem).exists()
        assert (site / "photo" / Path(shown["I1"]).stem).exists()


def test_close_ups_come_first_and_a_photo_with_crops_is_no_portrait():
    def photo(sha, *people, **extra):
        return {
            "sha256": sha,
            "kind": "photo",
            "depicted": [{"person_id": p} for p in people],
        } | extra

    media = [
        photo("whole", "I1"),
        photo("named-once", "I2"),  # others are in it too: a crop was cut for one of them
        photo("other", "I3", crop_of="named-once"),
        photo("close", "I1", crop_of="group"),
        photo("group", "I1", "I3"),
        {**photo("record", "I4"), "kind": "document"},
    ]
    assert list(solo_photos(media).items()) == [("other", "I3"), ("close", "I1"), ("whole", "I1")]
