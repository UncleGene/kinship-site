"""Automated release-gate checks (`kinship gate`) on fixture builds."""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

import pytest

import kinship.gate
from kinship.cli import main
from kinship.gate import run
from pages import built
from synthetic import site_path


def gate(tmp_path) -> dict[str, str]:
    out = tmp_path / "build"
    return {r.name: r.status for r in run(out, tmp_path / "bundle", site_path(tmp_path / "bundle"))}


def failed(tmp_path) -> set[str]:
    return {name for name, status in gate(tmp_path).items() if status == "FAIL"}


def test_fixture_build_passes_every_check(tmp_path, capsys):
    built(tmp_path)
    assert failed(tmp_path) == set()
    args = ["gate", str(tmp_path / "build"), "--bundle", str(tmp_path / "bundle")]
    assert main([*args, "--site", str(site_path(tmp_path / "bundle"))]) == 0
    assert capsys.readouterr().out.splitlines()[-1].startswith("PASS")


def test_a_relative_output_path_passes_too(tmp_path, monkeypatch, capsys):
    built(tmp_path)
    monkeypatch.chdir(tmp_path)
    args = ["gate", "build", "--bundle", "bundle", "--site", str(site_path(tmp_path / "bundle"))]
    assert main(args) == 0
    assert capsys.readouterr().out.splitlines()[-1].startswith("PASS")


def test_a_bundle_changed_after_the_build_fails(tmp_path):
    built(tmp_path)
    later = time.time() + 10
    os.utime(tmp_path / "bundle" / "persons.json", (later, later))
    assert "build is newer than its bundle and site configuration" in failed(tmp_path)


def test_a_public_link_into_the_family_area_fails(tmp_path):
    site = built(tmp_path)
    home = site / "en" / "index.html"
    home.write_text(home.read_text().replace("</main>", '<a href="/family/">x</a></main>'))
    assert {
        "public output never points into the family area",
        "internal links resolve",
    } & failed(tmp_path) == {"public output never points into the family area"}


def test_a_broken_link_and_a_missing_noindex_fail(tmp_path):
    site = built(tmp_path)
    page = site / "person" / "I1" / "index.html"
    page.write_text(page.read_text().replace("</main>", '<a href="/person/NOPE/">x</a></main>'))
    family = site / "family" / "person" / "I1" / "index.html"
    family.write_text(family.read_text().replace("noindex, nofollow", "index"))
    assert {"internal links resolve", "family files protected and noindex"} <= failed(tmp_path)


def test_a_wrong_kinship_label_fails(tmp_path):
    site = built(tmp_path)
    page = site / "family" / "person" / "I6" / "index.html"
    page.write_text(page.read_text().replace(">сын<", ">дочь<"))
    assert "relatives diagrams fully and correctly labelled" in failed(tmp_path)


def test_interface_text_in_the_wrong_language_fails(tmp_path):
    site = built(tmp_path)
    page = site / "en" / "person" / "I1" / "index.html"
    page.write_text(page.read_text().replace("</main>", "<p>Документы</p></main>"))
    assert "interface text in the page language" in failed(tmp_path)


def test_a_russian_name_on_an_english_page_fails_when_an_english_one_exists(tmp_path):
    site = built(tmp_path)
    page = site / "en" / "index.html"
    html = page.read_text()
    english = html.index('href="/en/person/I1/">') + len('href="/en/person/I1/">')
    end = html.index("</a>", english)
    page.write_text(html[:english] + '<span lang="ru">Пётр Вересков</span>' + html[end:])
    assert "names in the page language when the bundle has them" in failed(tmp_path)


def test_a_check_whose_markup_disappears_fails_instead_of_passing(tmp_path):
    site = built(tmp_path)
    for page in (site / "family").rglob("index.html"):
        if page.parent.parent.name == "person":  # every family person page (ADR-032)
            page.write_text(page.read_text().replace('class="node', 'class="other'))
    assert "relatives diagrams fully and correctly labelled" in failed(tmp_path)


def test_default_output_names_no_record_on_failure(tmp_path, capsys):
    site = built(tmp_path)
    page = site / "person" / "I1" / "index.html"
    page.write_text(page.read_text().replace("</main>", '<a href="/person/NOPE/">x</a></main>'))
    args = ["gate", str(tmp_path / "build"), "--bundle", str(tmp_path / "bundle")]
    assert main([*args, "--site", str(site_path(tmp_path / "bundle"))]) == 1
    out = capsys.readouterr().out
    assert "FAIL  internal links resolve" in out and "I1" not in out and "NOPE" not in out


def test_a_family_only_status_in_public_text_fails(tmp_path):
    site = built(tmp_path)
    page = site / "person" / "I1" / "index.html"
    page.write_text(page.read_text().replace("</main>", "<p>расхождение с древом</p></main>"))
    assert "public output never points into the family area" in failed(tmp_path)


def test_a_former_spouse_after_a_divorce_passes_the_label_check(tmp_path):
    """ADR-023, ADR-031: the root's spouse from a marriage that ended is 'former'."""

    def divorced(data, files):
        data["families.json"][0]["events"].append({"type": "divorce"})  # F1: I1 and I2

    site = built(tmp_path, divorced)
    reader = (site / "family" / "person" / "I1" / "index.html").read_text()
    assert "бывшая жена" in reader
    assert "relatives diagrams fully and correctly labelled" not in failed(tmp_path)


def _gate_exit(tmp_path, *extra: str) -> int:
    args = ["gate", str(tmp_path / "build"), "--bundle", str(tmp_path / "bundle")]
    return main([*args, "--site", str(site_path(tmp_path / "bundle")), *extra])


def test_strict_turns_a_skipped_check_into_a_failure(tmp_path, monkeypatch, capsys):
    """Without Node both Node checks skip: the default still passes, --strict fails (M5)."""
    built(tmp_path)
    monkeypatch.setattr(kinship.gate.shutil, "which", lambda _: None)
    assert _gate_exit(tmp_path) == 0
    assert capsys.readouterr().out.splitlines()[-1].startswith("PASS")
    assert _gate_exit(tmp_path, "--strict") == 1
    captured = capsys.readouterr()
    assert captured.out.splitlines()[-1].startswith("FAIL") and "2 skipped" in captured.out
    assert "--strict" in captured.err


def test_axe_runs_without_a_checkout_from_node_packages_in_the_working_directory(
    tmp_path, monkeypatch
):
    """An installed package has no checkout: the packaged runner uses ./node_modules (M5)."""
    checkout = Path(kinship.gate.__file__).resolve().parents[2]
    if shutil.which("node") is None or not kinship.gate._has_node_packages(checkout):
        if os.environ.get("CI"):
            pytest.fail("node and `npm ci` are required in CI for the accessibility check")
        pytest.skip("run `npm ci` (Node) to enable the accessibility check")
    built(tmp_path)
    monkeypatch.setattr(kinship.gate, "ROOT", tmp_path / "site-packages")  # no checkout
    axe = "axe finds no violations (one page per kind)"
    monkeypatch.chdir(tmp_path)
    assert gate(tmp_path)[axe] == "SKIP"
    monkeypatch.chdir(checkout)  # a directory holding node_modules with axe-core and jsdom
    assert gate(tmp_path)[axe] == "PASS"


def test_axe_samples_one_page_per_kind_including_per_record_subpages():
    """Every person's report is one kind with the others, not one each: a large site's
    sample stays dozens of pages instead of exhausting Node's heap. Awards and branches,
    whose pages differ, and each language and area keep their own samples."""
    pages = [
        "/", "/en/", "/person/I1/", "/person/I2/", "/en/person/I2/", "/document/D1/",
        "/document/D2/", "/family/person/I1/report/", "/family/person/I2/report/",
        "/family/en/person/I2/report/", "/award/lenin/", "/award/red-star/", "/awards/",
        "/branch/1/", "/branch/other/", "/documents/branches/", "/audience/a/x/",
        "/audience/b/y/", "/audience/a/",
    ]  # fmt: skip
    assert kinship.gate._sample_pages(pages) == [
        "/", "/audience/a/", "/audience/a/x/", "/award/lenin/", "/award/red-star/", "/awards/",
        "/branch/1/", "/branch/other/", "/document/D1/", "/documents/branches/", "/en/",
        "/en/person/I2/", "/family/en/person/I2/report/", "/family/person/I1/report/",
        "/person/I1/",
    ]  # fmt: skip
