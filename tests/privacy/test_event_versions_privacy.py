"""ADR-047: public pages show one version of each event. Alternatives stay in the family
area; of conflicting versions only the most likely is public, as a hypothesis, so no
public page says that the records disagree. ADR-046: a narrative's roots stay there too."""

from __future__ import annotations

from kinship.public import make_public
from kinship.validate import load_bundle
from synthetic import build_site, write_bundle

ALTERNATIVE_BIRTH = "1847"  # I1's other version of his birth
SECOND_DEATH = "1963"  # I6's less likely death record
DISAGREE = ("the records disagree", "источники расходятся")


def site_for(tmp_path, mutate=None):
    return make_public(load_bundle(write_bundle(tmp_path, mutate)))


def built(tmp_path, mutate=None):
    out = tmp_path / "out"
    build_site(write_bundle(tmp_path, mutate), out)
    site = out / "site"
    files = [p for p in site.rglob("*") if p.is_file()]
    public = [p for p in files if "family" not in p.relative_to(site).parts]
    family = [p for p in files if "family" in p.relative_to(site).parts]
    return public, family


def containing(files, text):
    return [p for p in files if text.encode() in p.read_bytes()]


def test_the_public_model_keeps_one_version_of_each_event(tmp_path):
    site = site_for(tmp_path)
    births = [e for e in site.persons["I1"]["events"] if e["type"] == "birth"]
    assert [e["date"]["from"] for e in births] == ["1850-03-14"]
    assert not any(e.get("alternative") for p in site.persons.values() for e in p["events"])
    deaths = [e for e in site.persons["I6"]["events"] if e["type"] == "death"]
    assert deaths == [
        {
            "type": "death",
            "status": "hypothesis",
            "date": {"text": "1960", "quality": "exact", "from": "1960"},
        }
    ]
    statuses = {e.get("status") for p in site.persons.values() for e in p["events"]}
    statuses |= {e.get("status") for f in site.families for e in f.events}
    assert "conflicting" not in statuses


def test_family_events_keep_one_version_on_public_pages(tmp_path):
    def mutate(data, files):
        f1 = next(f for f in data["families.json"] if f["id"] == "F1")

        def marriage(year, **marks):
            return {
                "type": "marriage",
                **marks,
                "date": {"text": year, "quality": "exact", "from": year},
            }

        f1["events"] = [
            marriage("1875", status="conflicting"),
            marriage("1876", status="conflicting"),
            marriage("1877", alternative=True),
        ]

    f1 = next(f for f in site_for(tmp_path, mutate).families if f.id == "F1")
    assert [(e["date"]["from"], e.get("status")) for e in f1.events] == [("1875", "hypothesis")]


def test_other_versions_and_disagreement_reach_family_pages_only(tmp_path):
    public, family = built(tmp_path)
    for text in (ALTERNATIVE_BIRTH, SECOND_DEATH, *DISAGREE):
        assert not containing(public, text), text
        assert containing(family, text), text


def test_a_hypothesis_shows_as_probable_on_public_pages(tmp_path):
    public, _ = built(tmp_path)

    def page(pid):
        return next(p for p in public if p.parts[-4:] == ("en", "person", pid, "index.html"))

    assert "1960 · probably" in page("I6").read_text("utf-8")
    assert "Zarechye farmstead · probably" in page("I1").read_text("utf-8")


def test_a_narratives_roots_stay_in_the_family_area(tmp_path):
    def mutate(data, files):
        data["manifest.json"]["roots"] = ["I1"]
        data["narratives.json"][0]["roots"] = ["I1"]  # N1, public

    site = site_for(tmp_path, mutate)
    assert site.narratives[0]["id"] == "N1" and "roots" not in site.narratives[0]
    assert "roots" not in site.manifest


def test_only_the_first_conflicting_version_is_public_wherever_the_others_are():
    """The filter fails closed even if validation let separated versions through."""
    from kinship.public import public_events

    def death(year):
        return {"type": "death", "status": "conflicting", "date": {"text": year, "from": year}}

    events = [death("1900"), {"type": "burial"}, death("1901"), death("1902")]
    shown = public_events(events)
    assert [e.get("date", {}).get("from") for e in shown] == ["1900", None]
    assert shown[0]["status"] == "hypothesis"
