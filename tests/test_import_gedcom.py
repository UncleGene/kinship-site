"""`kinship import gedcom` (R-22, ADR-066), core: persons, families, events, places and
fail-closed living status, on an invented two-language GEDCOM written here."""

from __future__ import annotations

import datetime
import json
from pathlib import Path

import pytest

from kinship.build import build
from kinship.cli import main
from kinship.importer import ImportFailure, import_gedcom
from kinship.validate import CONTRACT_VERSION, _schema, load_bundle
from synthetic import write_gedcom

EN = """0 HEAD
0 @I1@ INDI
1 NAME Ivan /Testov/
1 SEX M
1 BIRT
2 DATE 12 DEC 1880
2 PLAC Testovsk
1 DEAT
2 DATE 1950
1 OCCU miller
0 @I2@ INDI
1 NAME Anna /Testova/
2 _MARNM Testova
1 SEX F
1 BIRT
2 DATE ABT 1885
1 DEAT
0 @I3@ INDI
1 NAME Petr /Testov/
1 SEX M
1 BIRT
2 DATE 1960
0 @I5@ INDI
1 NAME Boris /Testov/
2 NICK Borya
1 SEX M
1 BIRT
2 DATE 1915
1 RESI
2 PLAC Testovsk
2 _STATUS hypothesis
1 EVEN
2 TYPE Alternate birth
2 DATE 1916
1 DEAT
2 DATE 1990
0 @F1@ FAM
1 HUSB @I1@
1 WIFE @I2@
1 CHIL @I5@
1 MARR
2 DATE @#DJULIAN@ 12 DEC 1910
2 PLAC Testovsk
0 @F2@ FAM
1 HUSB @I5@
1 CHIL @I3@
0 TRLR
"""

RU = """0 HEAD
0 @I1@ INDI
1 NAME Иван /Тестов/
1 SEX M
1 BIRT
2 DATE 12 DEC 1880
2 PLAC Тестовск
1 DEAT
2 DATE 1950
1 OCCU мельник
0 @I2@ INDI
1 NAME Анна /Тестова/
1 SEX F
0 @I3@ INDI
1 NAME Пётр /Тестов/
1 SEX M
0 @I5@ INDI
1 NAME Борис /Тестов/
1 SEX M
0 @F1@ FAM
1 HUSB @I1@
1 WIFE @I2@
1 MARR
2 DATE @#DJULIAN@ 12 DEC 1910
2 PLAC Тестовск
0 TRLR
"""

DEAD = {"I1": "deceased", "I2": "deceased", "I5": "deceased"}


def setup(tmp_path: Path, en: str = EN, ru: str = RU, **cfg) -> Path:
    (tmp_path / "en.ged").write_text(en, encoding="utf-8")
    (tmp_path / "ru.ged").write_text(ru, encoding="utf-8")
    config = {
        "config_version": "1.0.0",
        "languages": ["ru", "en"],
        "gedcom": [
            {"lang": "en", "path": str(tmp_path / "en.ged")},
            {"lang": "ru", "path": str(tmp_path / "ru.ged")},
        ],
        **cfg,
    }
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    return path


def imported(tmp_path: Path, **cfg):
    out = tmp_path / "bundle"
    import_gedcom(setup(tmp_path, **cfg), out)
    return load_bundle(out)


def people(bundle) -> dict:
    return {p["id"]: p for p in bundle.persons}


# --- records ------------------------------------------------------------------------


def test_events_names_and_places_join_across_languages(tmp_path):
    p = people(imported(tmp_path, status_overrides=DEAD))
    birth = p["I1"]["events"][0]
    assert birth["place"]["text"] == {"en": "Testovsk", "ru": "Тестовск"}
    assert p["I1"]["occupations"] == [{"en": "miller", "ru": "мельник"}]
    names = {(n["lang"], n["type"], n.get("given"), n.get("surname")) for n in p["I5"]["names"]}
    assert ("ru", "birth", "Борис", "Тестов") in names
    assert ("en", "nickname", "Borya", None) in names
    assert ("en", "married", None, "Testova") in {
        (n["lang"], n["type"], n.get("given"), n.get("surname")) for n in p["I2"]["names"]
    }
    residence = next(e for e in p["I5"]["events"] if e["type"] == "residence")
    assert residence["status"] == "hypothesis"
    # a place matched in one record supplies its translation wherever the text recurs
    assert residence["place"]["text"] == {"en": "Testovsk", "ru": "Тестовск"}
    alternative = [e for e in p["I5"]["events"] if e.get("alternative")]
    assert alternative == [
        {
            "type": "birth",
            "date": {"text": "1916", "quality": "exact", "from": "1916"},
            "alternative": True,
        }
    ]


def test_alternate_events_can_be_left_out(tmp_path):
    p = people(imported(tmp_path, alternate_events=False))
    assert not [e for e in p["I5"]["events"] if e.get("alternative")]


def test_register_records_found_dates_and_roots(tmp_path):
    bundle = imported(
        tmp_path,
        status_overrides=DEAD,
        research_persons=["I3"],
        person_found_on={"I5": {"found_on": "2026-11-02", "found_on_quality": "approximate"}},
        extra_persons=[
            {
                "id": "P1",
                "names": [{"lang": "en", "type": "birth", "given": "Vera"}],
                "status": "deceased",
            }
        ],
        extra_families=[{"id": "R1", "partners": ["I1", "I2"], "children": ["P1"]}],
        roots=["I3"],
    )
    p = people(bundle)
    assert p["I3"]["research"] == "new"
    assert p["I5"]["found_on"] == "2026-11-02"
    assert p["P1"] == {
        "id": "P1",
        "names": [{"lang": "en", "type": "birth", "given": "Vera"}],
        "sex": "unknown",
        "visibility": "public",
        "research": "new",
    }
    f1 = next(f for f in bundle.families if f["id"] == "F1")
    assert f1["children"] == ["I5", "P1"]  # same partners: the child joins F1
    assert bundle.manifest["roots"] == ["I3"]


def test_the_bundle_carries_this_release_contract_and_builds(tmp_path):
    config = setup(tmp_path, status_overrides=DEAD, site={"title": {"en": "T", "ru": "Т"}})
    import_gedcom(config, tmp_path / "bundle", tmp_path / "site.json")
    bundle = load_bundle(tmp_path / "bundle")
    assert bundle.manifest["schema_version"] == CONTRACT_VERSION
    assert _schema()["$comment"].startswith(f"Contract {CONTRACT_VERSION} ")
    built = build(tmp_path / "bundle", tmp_path / "dist", tmp_path / "site.json")
    assert built.public and built.family


def test_a_gedcom_file_alone_imports_builds_and_passes_the_gate(tmp_path, capsys):
    """The README's path (R-22): one GEDCOM file and a config, no method-layer input."""
    config = write_gedcom(tmp_path)
    bundle, site = tmp_path / "bundle", tmp_path / "site.json"
    assert main(["import", "gedcom", "--config", str(config), "--out", str(bundle),
                 "--site-out", str(site)]) == 0  # fmt: skip
    assert main(["validate", "--bundle", str(bundle), "--site", str(site)]) == 0
    assert main(["build", "--bundle", str(bundle), "--site", str(site),
                 "--out", str(tmp_path / "dist")]) == 0  # fmt: skip
    assert main(["gate", str(tmp_path / "dist"), "--bundle", str(bundle),
                 "--site", str(site)]) == 0  # fmt: skip
    assert people(load_bundle(bundle))["I3"]["visibility"] == "family"
    site_dir = tmp_path / "dist" / "site"
    assert (site_dir / "family" / "person" / "I3" / "index.html").exists()
    assert not (site_dir / "person" / "I3").exists()


def test_output_is_identical_apart_from_generated_at(tmp_path):
    config = setup(tmp_path, status_overrides=DEAD, roots=["I3"])
    first = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
    import_gedcom(config, tmp_path / "a", now=first)
    import_gedcom(config, tmp_path / "b", now=first + datetime.timedelta(days=1))
    names = sorted(p.name for p in (tmp_path / "a").iterdir())
    assert names == sorted(p.name for p in (tmp_path / "b").iterdir())
    for name in names:
        if name == "manifest.json":
            a, b = (json.loads((tmp_path / d / name).read_text("utf-8")) for d in "ab")
            assert a.pop("generated_at") != b.pop("generated_at")
            assert a == b
        elif name != "files":
            assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()


# --- failures leave nothing behind --------------------------------------------------


@pytest.mark.parametrize(
    "cfg, en, ru, message",
    [
        ({}, EN.replace("2 _STATUS hypothesis", "2 _STATUS maybe"), RU, "_STATUS"),
        ({}, EN, RU.replace("1 SEX F", "1 SEX M"), "does not match the primary file"),
        ({"roots": ["I5", "I3"]}, EN, RU, "blood relatives"),
        ({"research_persons": ["I9"]}, EN, RU, "research_persons"),
        ({"extra_families": [{"id": "R1", "partners": ["I9"]}]}, EN, RU, "not in the bundle"),
        ({"person_found_on": {"I1": "2026-02-30"}}, EN, RU, "calendar day"),
    ],
)
def test_a_failed_import_writes_nothing(tmp_path, cfg, en, ru, message):
    out = tmp_path / "bundle"
    with pytest.raises(ImportFailure, match=message):
        import_gedcom(setup(tmp_path, en, ru, **cfg), out)
    assert not out.exists()
    assert not (tmp_path / "bundle.partial").exists()


def test_a_non_empty_output_directory_is_refused(tmp_path):
    out = tmp_path / "bundle"
    out.mkdir()
    (out / "keep.txt").write_text("x", encoding="utf-8")
    with pytest.raises(ImportFailure, match="not empty"):
        import_gedcom(setup(tmp_path), out)
    assert [p.name for p in out.iterdir()] == ["keep.txt"]


def test_the_command_prints_counts_and_reports_errors(tmp_path, capsys):
    config = setup(tmp_path, status_overrides=DEAD)
    assert main(["import", "gedcom", "--config", str(config), "--out", str(tmp_path / "b")]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["persons"] == 4 and summary["public_persons"] == 3
    bad = setup(tmp_path, schema_version="1.7.0")
    assert main(["import", "gedcom", "--config", str(bad), "--out", str(tmp_path / "c")]) == 1
    assert "nothing imported" in capsys.readouterr().err


def test_a_failed_site_write_leaves_no_bundle(tmp_path):
    config = setup(tmp_path, site={"title": {"en": "T"}})
    out = tmp_path / "bundle"
    with pytest.raises(OSError):
        import_gedcom(config, out, tmp_path / "missing-dir" / "site.json")
    assert not out.exists()
    assert not (tmp_path / "bundle.partial").exists()


def test_a_leftover_partial_directory_is_not_deleted(tmp_path):
    leftover = tmp_path / "bundle.partial"
    leftover.mkdir()
    with pytest.raises(ImportFailure, match="leftover"):
        import_gedcom(setup(tmp_path), tmp_path / "bundle")
    assert leftover.exists()
