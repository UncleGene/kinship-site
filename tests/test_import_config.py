"""The importer's config is a versioned interface validated before anything is read (R-22,
ADR-066); the lists it shares with the bundle contract come from the bundle schema."""

from __future__ import annotations

import json

import pytest

from kinship.importer import ConfigError, load_config

MINIMAL = {
    "config_version": "1.0.0",
    "languages": ["ru", "en"],
    "gedcom": [{"lang": "en", "path": "tree-en.ged"}, {"lang": "ru", "path": "tree-ru.ged"}],
}

FULL = {
    **MINIMAL,
    "aligned_gedcom": True,
    "alternate_events": False,
    "roots": ["I4", "I5"],
    "research_persons": ["I9"],
    "person_found_on": {"I9": "2026-11-02", "I8": {"found_on": "2026-11-03"}},
    "status_overrides": {"I1": "deceased", "I4": "living"},
    "living_years": 100,
    "media": [
        {"path": "a.jpg", "kind": "photo", "persons": ["I1"], "title": {"en": "Mill"}},
        {"path": "b.jpg", "crop_of": "a.jpg", "research": "new", "date": "ABT 1900"},
    ],
    "documents": [
        {
            "id": "D1",
            "pages": ["p1.png"],
            "persons": ["I1"],
            "public_ok": True,
            "type": "headstone",
            "principals": ["I1"],
            "date": {"text": "spring 1901"},
            "source_url": "https://archive.example.org/1",
            "found_on": "2026-11-02",
            "found_on_quality": "approximate",
        }
    ],
    "evidence": [
        {
            "id": "C1",
            "text": {"en": "Born in 1850."},
            "persons": ["I1"],
            "status": "single-source",
            "documents": ["D1"],
            "independence_groups": [["D1"]],
            "date": ["1849", "1851"],
            "links": [{"url": "https://records.example.org/card/1"}],
            "subject": ["I1"],
        }
    ],
    "narratives": [
        {"id": "N1", "title": {"en": "Mill"}, "text": {"en": "He kept it."}, "kind": "finding"}
    ],
    "extra_persons": [
        {"id": "P1", "names": [{"lang": "en", "type": "birth", "given": "Anna"}], "sex": "female"}
    ],
    "extra_families": [{"id": "R1", "partners": ["I1"], "children": ["P1"]}],
    "translations": {"place": {"Тестовск": {"en": "Testovsk"}}},
    "generator": {"name": "invented", "version": "0"},
    "site": {"title": {"en": "Invented family"}},
    "name_overrides": {"I1": [{"lang": "ru", "type": "variant", "given": "Петя"}]},
    "infer_surnames": ["father_to_child"],
    "feminine_surnames": ["ru"],
    "split_patronymics": ["ru"],
    "patronymics": {"I1": {"ru": ["Иванович", "Иванов"]}},
    "transliterate": {"from": "ru", "to": "en"},
    "surname_bases": ["ru", "en"],
    "shares_name_with": "all",
}


def write(tmp_path, data) -> str:
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(path)


def issues_of(tmp_path, data) -> list[str]:
    with pytest.raises(ConfigError) as exc:
        load_config(write(tmp_path, data))
    return [str(i) for i in exc.value.issues]


@pytest.mark.parametrize("data", [MINIMAL, FULL], ids=["minimal", "every key"])
def test_a_valid_config_loads(tmp_path, data):
    assert load_config(write(tmp_path, data)) == data


@pytest.mark.parametrize(
    "change, where",
    [
        ({"config_version": None}, "config_version"),
        ({"config_version": "2.0.0"}, "/config_version"),
        ({"schema_version": "1.7.0"}, "schema_version"),  # gone: the release writes it
        ({"title": "x"}, "title"),  # unknown key
        ({"living_years": "100"}, "/living_years"),
        ({"media": [{"path": "a.jpg", "caption": "x"}]}, "caption"),
        ({"documents": [{"id": "D1", "pages": ["p"], "type": "diary"}]}, "/documents/0/type"),
        (
            {"evidence": [{"id": "C1", "text": {"en": "x"}, "status": "likely"}]},
            "/evidence/0/status",
        ),
        (
            {
                "narratives": [
                    {"id": "N", "title": {"en": "t"}, "text": {"en": "t"}, "kind": "note"}
                ]
            },
            "kind",
        ),
        ({"extra_persons": [{"id": "P1", "names": [], "found_on_quality": "exact"}]}, "names"),
        (
            {
                "evidence": [
                    {
                        "id": "C1",
                        "text": {"en": "x"},
                        "status": "corroborated",
                        "links": [{"url": "x"}],
                    }
                ]
            },
            "url",
        ),
        ({"site": {"title": {"en": "t"}, "audiences": []}}, "audiences"),
    ],
)
def test_a_malformed_config_stops_before_anything_is_read(tmp_path, change, where):
    data = {**MINIMAL, **change}
    data = {k: v for k, v in data.items() if v is not None}
    assert any(where in i for i in issues_of(tmp_path, data))


def test_a_duplicate_key_or_unreadable_file_stops(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"config_version": "1.0.0", "config_version": "1.0.0"}', encoding="utf-8")
    with pytest.raises(ConfigError, match="duplicate key"):
        load_config(path)
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(tmp_path / "absent.json")


def test_a_newer_minor_config_is_accepted(tmp_path):
    assert load_config(write(tmp_path, {**MINIMAL, "config_version": "1.4.2"}))


def test_shared_lists_follow_the_bundle_schema(tmp_path):
    """Every document type, claim status and narrative kind the bundle accepts is accepted here."""
    from kinship.importer import FROM_BUNDLE, _schema_file, config_schema

    bundle = _schema_file("bundle-v1.schema.json")["$defs"]
    schema = config_schema()["$defs"]
    for name, file, field in FROM_BUNDLE:
        assert schema[name]["enum"] == bundle[file]["items"]["properties"][field]["enum"]
