"""The importer's award visibility fails closed (ADR-067, ADR-002): an award entry and its
emblem are public only when an award fact of a public person uses them; an award held only by
a living person, or by nobody, stays family-only, and neither its name, its image nor a
living holder's note reaches the public part."""

from __future__ import annotations

from pathlib import Path

from test_import_awards import awards_list, emblem, run, sha, with_awards
from test_import_gedcom import DEAD, EN, RU

from kinship.build import build

LIVING_EN = "1 EVEN Medal for Trials\n2 TYPE Military Award\n2 NOTE living note 7731\n"
LIVING_RU = "1 EVEN Медаль за испытания\n2 TYPE Military Award\n2 NOTE живая заметка 7731\n"
PUBLIC_EN = "1 EVEN Order of Testing\n2 TYPE Military Award\n2 NOTE public note 4410\n"
PUBLIC_RU = "1 EVEN Орден Пробы\n2 TYPE Military Award\n2 NOTE публичная заметка 4410\n"


def public_text(dist: Path) -> str:
    site = dist / "site"
    return "\n".join(
        p.read_text("utf-8", "replace")
        for p in site.rglob("*")
        if p.is_file()
        and "family" not in p.relative_to(site).parts
        and p.suffix in (".html", ".json", ".xml", ".txt", ".js")
    )


def test_an_award_only_a_living_person_holds_stays_family_only(tmp_path):
    medal, order = emblem(tmp_path, "medal.png"), emblem(tmp_path, "order.png", size=(512, 600))
    en = with_awards(with_awards(EN, "I3", LIVING_EN), "I1", PUBLIC_EN)  # I3 has no status
    ru = with_awards(with_awards(RU, "I3", LIVING_RU), "I1", PUBLIC_RU)
    bundle, _ = run(
        tmp_path,
        en=en,
        ru=ru,
        awards=awards_list(tmp_path, order=order, medal=medal),
        status_overrides=DEAD,
    )
    vis = {a["id"]: a["visibility"] for a in bundle.awards}
    assert vis == {"order": "public", "medal": "family"}
    emblems = {m["sha256"]: m["visibility"] for m in bundle.media if m["kind"] == "emblem"}
    assert emblems == {sha(order): "public", sha(medal): "family"}

    site = tmp_path / "site.json"
    site.write_text('{"title": {"en": "T", "ru": "Т"}}', encoding="utf-8")
    build(tmp_path / "bundle", tmp_path / "dist", site)
    text = public_text(tmp_path / "dist")
    assert "Order of Testing" in text and "public note 4410" in text  # the check can see
    for hidden in ("Medal for Trials", "Медаль за испытания", "7731", sha(medal)[:16]):
        assert hidden not in text
    assert not (tmp_path / "dist" / "site" / "en" / "award" / "medal").exists()
    family = tmp_path / "dist" / "site" / "family" / "en" / "award" / "medal" / "index.html"
    assert "Medal for Trials" in family.read_text("utf-8")


def test_an_award_nobody_holds_stays_family_only(tmp_path):
    medal = emblem(tmp_path, "medal.png")
    bundle, _ = run(
        tmp_path, en=EN, ru=RU, awards=awards_list(tmp_path, medal=medal), status_overrides=DEAD
    )
    assert {a["visibility"] for a in bundle.awards} == {"family"}
    assert [m["visibility"] for m in bundle.media if m["kind"] == "emblem"] == ["family"]


def test_a_living_persons_award_hides_their_note_even_when_the_award_is_public(tmp_path):
    en = with_awards(with_awards(EN, "I3", PUBLIC_EN.replace("4410", "7731")), "I1", PUBLIC_EN)
    ru = with_awards(with_awards(RU, "I3", PUBLIC_RU.replace("4410", "7731")), "I1", PUBLIC_RU)
    bundle, _ = run(tmp_path, en=en, ru=ru, awards=awards_list(tmp_path), status_overrides=DEAD)
    assert {a["id"]: a["visibility"] for a in bundle.awards}["order"] == "public"
    site = tmp_path / "site.json"
    site.write_text('{"title": {"en": "T", "ru": "Т"}}', encoding="utf-8")
    build(tmp_path / "bundle", tmp_path / "dist", site)
    text = public_text(tmp_path / "dist")
    assert "public note 4410" in text and "7731" not in text
