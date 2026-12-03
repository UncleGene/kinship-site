"""The leak scanner reads every public output file and stops the build on any ID or full
name of a non-public record (R-04), with acknowledged namesakes exempt (ADR-010)."""

from __future__ import annotations

import dataclasses
import json

import pytest

from kinship import build as build_module
from kinship import icon
from kinship.cli import main
from kinship.leaks import LeakError, scan
from kinship.validate import load_bundle
from synthetic import add_namesake, build_site, site_path, write_bundle


def person(data, pid):
    return next(p for p in data["persons.json"] if p["id"] == pid)


def with_occupation(text):
    """Mutation putting free text on the public I1's page, as researchers' notes might."""

    def mutate(data, files):
        person(data, "I1")["occupations"] = [{"ru": text, "en": text}]

    return mutate


def build_fails(tmp_path, mutate) -> str:
    out = tmp_path / "build"
    with pytest.raises(LeakError) as caught:
        build_site(write_bundle(tmp_path, mutate), out)
    assert not out.exists()
    return str(caught.value)


# --- Names ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text", ["мельник у Мария Верескова", "МАРИЯ  ВЕРЕСКОВА", "Maria Vereskova's mill"]
)
def test_living_full_name_in_public_text_stops_the_build(tmp_path, text):
    message = build_fails(tmp_path, with_occupation(text))
    assert "person/I1/index.html" in message
    assert "I4" in message
    assert "мария верескова" in message.casefold() or "maria vereskova" in message.casefold()


def test_yo_and_ye_spellings_are_the_same_name(tmp_path):
    def mutate(data, files):
        person(data, "I5")["names"][0]["given"] = "Семён"
        with_occupation("Семен Лозин")(data, files)

    assert "I5" in build_fails(tmp_path, mutate)


def test_name_with_patronymic_as_pages_render_it_is_caught(tmp_path):
    def mutate(data, files):
        person(data, "I4")["names"][0]["patronymic"] = "Ивановна"
        with_occupation("Мария Ивановна Верескова")(data, files)

    assert "I4" in build_fails(tmp_path, mutate)


def test_a_longer_word_is_not_the_name(tmp_path):
    build_site(write_bundle(tmp_path, with_occupation("Maria Vereskovaya")), tmp_path / "build")


def test_given_name_alone_is_not_a_full_name(tmp_path):
    build_site(write_bundle(tmp_path, with_occupation("Мария")), tmp_path / "build")


# --- IDs ------------------------------------------------------------------------------


@pytest.mark.parametrize("record", ["I5", "F3", "D2", "C2"])
def test_non_public_record_id_in_public_text_stops_the_build(tmp_path, record):
    message = build_fails(tmp_path, with_occupation(f"see {record}."))
    assert f"'{record}'" in message


def test_non_public_media_hash_in_public_text_stops_the_build(tmp_path):
    hashes = {}

    def mutate(data, files):
        sha = next(m["sha256"] for m in data["media.json"] if m["visibility"] != "public")
        hashes["sha"] = sha
        with_occupation(f"scan {sha}")(data, files)

    message = build_fails(tmp_path, mutate)
    assert hashes["sha"] in message


def test_id_inside_a_longer_token_is_not_that_id(tmp_path):
    build_site(write_bundle(tmp_path, with_occupation("model XI5 and I55")), tmp_path / "build")


def test_living_person_forced_public_past_the_filter_is_caught(tmp_path, monkeypatch):
    """The scanner works without R-03: a filter bug that lets I4 through still fails."""
    make_public = build_module.make_public

    def leaky(bundle):
        site = make_public(bundle)
        leaked = {**person({"persons.json": bundle.persons}, "I4"), "visibility": "public"}
        return dataclasses.replace(site, persons={**site.persons, "I4": leaked})

    monkeypatch.setattr(build_module, "make_public", leaky)
    message = build_fails(tmp_path, None)
    assert "person/I4/index.html" in message


def test_cli_build_reports_the_leak_and_writes_nothing(tmp_path, capsys):
    bundle = write_bundle(tmp_path, with_occupation("Мария Верескова"))
    assert (
        main(
            [
                "build",
                "--bundle",
                str(bundle),
                "--site",
                str(site_path(bundle)),
                "--out",
                str(tmp_path / "out"),
            ]
        )
        == 1
    )
    err = capsys.readouterr().err
    assert "I4" in err and "build stopped" in err
    assert not (tmp_path / "out").exists()


# --- Namesakes (ADR-010) --------------------------------------------------------------


def test_unlisted_namesake_of_a_public_person_stops_the_build(tmp_path):
    message = build_fails(tmp_path, lambda data, files: add_namesake(data, shares=False))
    assert "I7" in message and "'петр вересков'" in message  # reported folded (R-04)


def test_listed_namesake_passes_and_the_pair_is_reported(tmp_path, capsys):
    bundle = write_bundle(tmp_path, lambda data, files: add_namesake(data))
    built = build_site(bundle, tmp_path / "build")
    assert built.exempt == [("I7", "I1")]
    assert (
        main(
            [
                "build",
                "--bundle",
                str(bundle),
                "--site",
                str(site_path(bundle)),
                "--out",
                str(tmp_path / "build"),
            ]
        )
        == 0
    )
    assert "I7" in capsys.readouterr().out


@pytest.mark.parametrize("text", ["Петя Вересков", "see I7"])
def test_listed_namesakes_other_variants_and_id_still_fail(tmp_path, text):
    def mutate(data, files):
        add_namesake(data)
        with_occupation(text)(data, files)

    assert "I7" in build_fails(tmp_path, mutate)


# --- Reading the output ---------------------------------------------------------------


@pytest.fixture
def bundle(tmp_path):
    return load_bundle(write_bundle(tmp_path))


def site_with(tmp_path, files):
    site = tmp_path / "site"
    for name, content in files.items():
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        (site / name).write_text(content, encoding="utf-8")
    return site


@pytest.mark.parametrize(
    "html",
    [
        "<p><b>Мария</b>\n<i>Верескова</i></p>",
        "<p>Мария&nbsp;Верескова</p>",
        '<img alt="Мария Верескова" src="x.png">',
        '<a title="I4" href="/">x</a>',
    ],
)
def test_tags_entities_and_attributes_are_read(tmp_path, bundle, html):
    with pytest.raises(LeakError, match="I4"):
        scan(site_with(tmp_path, {"index.html": html}), bundle, frozenset())


def test_file_names_are_scanned(tmp_path, bundle):
    with pytest.raises(LeakError, match="I5"):
        scan(site_with(tmp_path, {"notes/I5.txt": "nothing"}), bundle, frozenset())


def test_family_area_is_not_scanned(tmp_path, bundle):
    scan(
        site_with(tmp_path, {"family/person/I4/index.html": "Мария Верескова"}), bundle, frozenset()
    )


def test_placeholder_ids_are_exempt_by_exact_match(tmp_path, bundle):
    site = site_with(tmp_path, {"index.html": "<p>I4 I5</p>"})
    with pytest.raises(LeakError, match="I5") as caught:
        scan(site, bundle, frozenset({"I4"}))
    assert "'I4'" not in str(caught.value)


def test_a_public_file_of_unknown_type_cannot_be_scanned(tmp_path, bundle):
    with pytest.raises(LeakError, match="cannot scan"):
        scan(site_with(tmp_path, {"data.bin": "x"}), bundle, frozenset())


def test_media_are_checked_by_name_only(tmp_path, bundle):
    scan(site_with(tmp_path, {"media/0a1b.jpg": "I4 binary bytes"}), bundle, frozenset())


def test_json_escapes_cannot_hide_a_name(tmp_path, bundle):
    escaped = json.dumps([{"k": "Мария Верескова"}], ensure_ascii=True)
    assert "Мария" not in escaped
    with pytest.raises(LeakError, match="I4"):
        scan(site_with(tmp_path, {"search/index.json": escaped}), bundle, frozenset())


def test_scripts_are_scanned(tmp_path, bundle):
    with pytest.raises(LeakError, match="I5"):
        scan(site_with(tmp_path, {"search/search.js": "// see I5"}), bundle, frozenset())


def test_invalid_json_cannot_be_scanned(tmp_path, bundle):
    with pytest.raises(LeakError, match="cannot scan invalid JSON"):
        scan(site_with(tmp_path, {"search/index.json": "{not json"}), bundle, frozenset())


def test_site_introduction_naming_a_living_person_stops_the_build(tmp_path):
    def intro(data, files):
        data["site.json"]["intro"] = {"ru": "Мария Верескова собрала эти документы."}

    message = build_fails(tmp_path, intro)
    assert "index.html" in message and "I4" in message


def test_public_finding_naming_a_living_person_stops_the_build(tmp_path):
    def finding(data, files):
        data["narratives.json"][0]["text"]["ru"] = "Мария Верескова помнит мельницу."

    message = build_fails(tmp_path, finding)
    assert "I4" in message and "findings/index.html" in message


def test_bold_markup_inside_a_name_does_not_hide_it(tmp_path):
    """ADR-051: a public narrative's **bold** becomes a tag; a living person's name split
    by it is still a full name."""

    def mutate(data, files):
        n7 = next(n for n in data["narratives.json"] if n["id"] == "N7")  # public
        n7["text"] = {"ru": "Нашли: **Мария**\nВерескова.", "en": "Found."}  # ru only

    message = build_fails(tmp_path, mutate)
    assert "I4" in message and "мария верескова" in message.casefold()


@pytest.mark.parametrize("name", icon.NAMES)
def test_the_site_icon_passes_unscanned_only_as_drawn(tmp_path, bundle, name):
    """The icon files are the only binaries outside media/ and pass only byte for byte as
    the code draws them; anything else under their names stops the build."""
    site = site_with(tmp_path, {"index.html": "<p>ok</p>"})
    icon.write(site)
    scan(site, bundle, frozenset())
    (site / name).write_bytes(icon.files()[name] + "Мария Верескова".encode())
    with pytest.raises(LeakError, match=name):
        scan(site, bundle, frozenset())
