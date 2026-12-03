"""`kinship import gedcom` award facts (config 1.2.0, contract 1.9.0, ADR-067, R-23): EVEN
<award name> with TYPE Military Award, matched to the config's award list, a NOTE as the
event's note, and credited emblem images; on invented awards and images generated here."""

from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path

import pytest
from PIL import Image
from test_import_gedcom import DEAD, EN, RU, setup

from kinship.build import build
from kinship.importer import ConfigError, ImportFailure, import_gedcom
from kinship.validate import load_bundle

CREDIT = {
    "source_url": "https://example.org/emblem",
    "license": "CC0",
    "attribution": "Synthetic fixture",
}


def emblem(tmp_path: Path, name: str, size=(600, 400), fmt: str = "PNG") -> str:
    buf = io.BytesIO()
    Image.new("RGB", size, (190, 30, 40)).save(buf, format=fmt)
    path = tmp_path / name
    path.write_bytes(buf.getvalue())
    return str(path)


def sha(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def with_awards(text: str, person: str, facts: str) -> str:
    """The GEDCOM text with award facts appended to one person's record."""
    head, rest = text.split(f"0 @{person}@ INDI\n", 1)
    return f"{head}0 @{person}@ INDI\n{facts}{rest}"


EN_FACTS = """1 EVEN Order of Testing
2 TYPE Military Award
2 DATE 1944
2 PLAC Testovsk
2 NOTE certificate no. 0001
1 EVEN  Medal for Trials
2 TYPE military award
"""
RU_FACTS = """1 EVEN Орден Пробы
2 TYPE Military Award
2 DATE 1944
2 PLAC Тестовск
2 NOTE удостоверение № 0001
1 EVEN Медаль за испытания
2 TYPE Military Award
"""


def awards_list(tmp_path: Path, **images) -> list[dict]:
    order = {"id": "order", "name": {"en": "Order of Testing", "ru": "Орден Пробы"}}
    medal = {"id": "medal", "name": {"en": "Medal for Trials", "ru": "Медаль за испытания"}}
    for entry in (order, medal):
        if entry["id"] in images:
            entry.update(image=images[entry["id"]], credit=CREDIT)
    return [order, medal]


def run(tmp_path: Path, en=None, ru=None, **cfg):
    out = tmp_path / "bundle"
    summary = import_gedcom(
        setup(
            tmp_path,
            en=en or with_awards(EN, "I1", EN_FACTS),
            ru=ru or with_awards(RU, "I1", RU_FACTS),
            config_version="1.2.0",
            **cfg,
        ),
        out,
    )
    return load_bundle(out), summary


def test_award_facts_list_and_emblems(tmp_path):
    image = emblem(tmp_path, "order.png")
    bundle, summary = run(
        tmp_path, awards=awards_list(tmp_path, order=image), status_overrides=DEAD
    )
    i1 = next(p for p in bundle.persons if p["id"] == "I1")
    awards = [e for e in i1["events"] if e["type"] == "award"]
    assert awards == [
        {
            "type": "award",
            "date": awards[0]["date"],
            "place": {"text": {"en": "Testovsk", "ru": "Тестовск"}},
            "award": "order",
            "note": {"en": "certificate no. 0001", "ru": "удостоверение № 0001"},
        },
        {"type": "award", "award": "medal"},  # value trimmed, TYPE case ignored
    ]
    assert bundle.awards == [
        {
            "id": "order",
            "name": {"en": "Order of Testing", "ru": "Орден Пробы"},
            "visibility": "public",
            "image": sha(image),
        },
        {
            "id": "medal",
            "name": {"en": "Medal for Trials", "ru": "Медаль за испытания"},
            "visibility": "public",
        },
    ]
    assert [m for m in bundle.media if m["kind"] == "emblem"] == [
        {
            "sha256": sha(image),
            "kind": "emblem",
            "mime": "image/png",
            "credit": CREDIT,
            "visibility": "public",
        }
    ]
    assert (tmp_path / "bundle" / "files" / sha(image)).read_bytes() == Path(image).read_bytes()
    assert bundle.manifest["counts"]["awards"] == 2
    assert (summary["awards"], summary["public_awards"], summary["award_events"]) == (2, 2, 2)
    site = tmp_path / "site.json"
    site.write_text('{"title": {"en": "T", "ru": "Т"}}', encoding="utf-8")
    build(tmp_path / "bundle", tmp_path / "dist", site)
    page = (tmp_path / "dist" / "site" / "en" / "award" / "order" / "index.html").read_text()
    assert "Order of Testing" in page and "Synthetic fixture" in page


def test_one_image_for_two_awards_is_stored_once(tmp_path):
    image = emblem(tmp_path, "shared.jpg", fmt="JPEG")
    bundle, _ = run(
        tmp_path, awards=awards_list(tmp_path, order=image, medal=image), status_overrides=DEAD
    )
    emblems = [m for m in bundle.media if m["kind"] == "emblem"]
    assert len(emblems) == 1 and emblems[0]["mime"] == "image/jpeg"
    assert {a["image"] for a in bundle.awards} == {sha(image)}


def test_no_awards_in_config_writes_no_award_list(tmp_path):
    bundle, summary = run(tmp_path, en=EN, ru=RU, status_overrides=DEAD)
    assert bundle.awards == [] and not (tmp_path / "bundle" / "awards.json").exists()
    assert "awards" not in bundle.manifest["counts"] and summary["award_events"] == 0


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (
            {"en": with_awards(EN, "I1", "1 EVEN Order of Nothing\n2 TYPE Military Award\n")},
            "'Order of Nothing' (en) is not in the awards list",
        ),
        (
            {"ru": with_awards(RU, "I1", "1 EVEN Медаль за испытания\n2 TYPE Military Award\n")},
            "the ru file lists other award facts than the primary file (1 there, 2 in the",
        ),
        (  # the primary file lists none of this person's awards
            {"en": EN},
            "the ru file lists other award facts than the primary file (2 there, 0 in the",
        ),
    ],
)
def test_award_facts_that_match_no_entry_stop_the_import(tmp_path, change, message):
    with pytest.raises(ImportFailure, match=re.escape(message)):
        run(tmp_path, awards=awards_list(tmp_path), status_overrides=DEAD, **change)
    assert not (tmp_path / "bundle").exists()


def test_an_award_fact_without_an_award_list_stops_the_import(tmp_path):
    with pytest.raises(ImportFailure, match=re.escape("'Order of Testing' (en) is not in")):
        run(tmp_path, status_overrides=DEAD)


def test_award_list_mistakes_stop_the_import(tmp_path):
    twice = awards_list(tmp_path)
    twice[1]["id"] = "order"
    with pytest.raises(ImportFailure, match="id order given twice"):
        run(tmp_path, awards=twice)
    same_name = awards_list(tmp_path)
    same_name[1]["name"]["en"] = " Order of Testing "
    with pytest.raises(ImportFailure, match="two entries share the en name 'Order of Testing'"):
        run(tmp_path, awards=same_name)


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (lambda t: emblem(t, "small.png", size=(511, 300)), "511 px on its long side, under 512"),
        (lambda t: emblem(t, "order.gif", fmt="GIF"), "must be PNG or JPEG, got GIF"),
        (lambda t: str(t / "missing.png"), "cannot be read"),
    ],
)
def test_award_images_the_site_cannot_use_stop_the_import(tmp_path, make, message):
    with pytest.raises(ImportFailure, match=message):
        run(tmp_path, awards=awards_list(tmp_path, order=make(tmp_path)), status_overrides=DEAD)
    assert not (tmp_path / "bundle").exists()


def test_award_image_also_listed_as_media_stops_the_import(tmp_path):
    image = emblem(tmp_path, "order.png")
    with pytest.raises(ImportFailure, match="also listed in media"):
        run(
            tmp_path,
            awards=awards_list(tmp_path, order=image),
            media=[{"path": image, "persons": ["I1"]}],
            status_overrides=DEAD,
        )


def test_an_image_needs_a_credit_and_a_credit_an_image(tmp_path):
    no_credit = awards_list(tmp_path)
    no_credit[0]["image"] = emblem(tmp_path, "order.png")
    with pytest.raises(ConfigError, match="'credit' is a dependency of 'image'"):
        run(tmp_path, awards=no_credit)
    no_image = awards_list(tmp_path)
    no_image[0]["credit"] = CREDIT
    with pytest.raises(ConfigError, match="'image' is a dependency of 'credit'"):
        run(tmp_path, awards=no_image)


def test_one_image_with_two_credits_stops_the_import(tmp_path):
    image = emblem(tmp_path, "shared.png")
    entries = awards_list(tmp_path, order=image, medal=image)
    entries[1]["credit"] = dict(CREDIT, attribution="Someone else")
    with pytest.raises(ImportFailure, match="credited otherwise elsewhere"):
        run(tmp_path, awards=entries, status_overrides=DEAD)
