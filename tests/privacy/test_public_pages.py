"""Public pages hold only the public model (R-03, R-04, ADR-002) and a failed build writes
nothing (R-02)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import kinship
from kinship import build as build_module
from kinship.build import BuildError
from kinship.fmt import CatalogueError
from kinship.public import PrivacyError
from kinship.render import render_public
from kinship.validate import BundleError, load_bundle
from pages import Page, all_pages, built, page, public_files
from synthetic import build_site, write_bundle

NON_PUBLIC_STRINGS = ["Мария", "Maria", "Дмитрий", "Dmitry", "Справка", "Certificate"]
PACKAGE = Path(kinship.__file__).parent


# --- Templates receive only the public model ----------------------------------------


@pytest.mark.parametrize("module", ["render.py", "views.py", "fmt.py"])
def test_rendering_modules_never_import_the_full_bundle_model(module):
    tree = ast.parse((PACKAGE / module).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
            imported.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            imported.update(a.name for a in node.names)
    forbidden = ("kinship.validate", "kinship.build", "kinship.public.make_public")
    assert not [name for name in imported if name.startswith(forbidden)]


def test_render_refuses_anything_but_the_public_model(tmp_path):
    bundle = load_bundle(write_bundle(tmp_path))
    with pytest.raises(TypeError, match="only from the public model"):
        render_public(bundle, tmp_path / "out", {"en": "T"}, {})
    assert not (tmp_path / "out").exists()


# --- Output content -----------------------------------------------------------------


def test_public_output_contains_no_non_public_text_or_id(tmp_path):
    """Searches bytes, so published media are covered as well as pages."""
    for path in public_files(built(tmp_path, base_url="https://example.org")):
        data = path.read_bytes()
        for secret in NON_PUBLIC_STRINGS:
            assert secret.encode() not in data, path
        for source_id in ("I4", "I5", "F3", "D2", "C2"):
            assert f"/{source_id}/".encode() not in data, path
            assert f'"{source_id}"'.encode() not in data, path


def test_public_output_never_references_the_family_area(tmp_path):
    """R-06: the robots.txt disallow line is the only public mention of /family/."""
    site = built(tmp_path, base_url="https://example.org")
    robots = (site / "robots.txt").read_text(encoding="utf-8").splitlines()
    assert robots.count("Disallow: /family/") == 1
    for path in public_files(site):
        lines = path.read_bytes().splitlines()
        if path == site / "robots.txt":
            lines.remove(b"Disallow: /family/")
        assert not [line for line in lines if b"/family" in line], path


def test_no_person_page_for_non_public_persons(tmp_path):
    out = built(tmp_path)
    for pid in ("I4", "I5"):
        assert not (out / "person" / pid).exists()
        assert not (out / "en" / "person" / pid).exists()


def test_placeholder_renders_as_a_label_without_a_link(tmp_path):
    out = built(tmp_path)
    # I4, the family-only daughter of the public I3, shares his surname (ADR-020)
    for url, label in (
        ("/person/I3/", "&lt;скрыто&gt; Верескова"),
        ("/en/person/I3/", "&lt;private&gt; Vereskova"),
    ):
        html = page(out, url)
        assert label in html
        assert not [t for t in Page(html).anchor_text if "скрыто" in t or "private" in t]


def test_placeholder_ids_are_not_published(tmp_path):
    for html in all_pages(built(tmp_path)).values():
        assert "private-" not in html


# --- A failed build writes nothing (R-02) -------------------------------------------


def invalid(data, files):
    data["persons.json"][3]["visibility"] = "Family:vereskov"


def leftovers(tmp_path: Path) -> set[str]:
    return {p.name for p in tmp_path.iterdir()} - {"bundle", "site.json", "build"}


def test_invalid_bundle_writes_no_output(tmp_path):
    with pytest.raises(BundleError):
        build_site(write_bundle(tmp_path, invalid), tmp_path / "build")
    assert not (tmp_path / "build").exists()
    assert leftovers(tmp_path) == set()


def test_failed_build_keeps_the_previous_output(tmp_path):
    out = built(tmp_path).parent
    before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
    bundle = tmp_path / "bundle"
    persons = (bundle / "persons.json").read_text(encoding="utf-8")
    (bundle / "persons.json").write_text(persons.replace('"public"', '"Public"', 1), "utf-8")
    with pytest.raises(BundleError):
        build_site(bundle, out)
    assert {p: p.read_bytes() for p in out.rglob("*") if p.is_file()} == before
    assert leftovers(tmp_path) == set()


def test_filter_failure_writes_no_output(tmp_path, monkeypatch):
    def refuse(bundle):
        raise PrivacyError("synthetic")

    monkeypatch.setattr(build_module, "make_public", refuse)
    with pytest.raises(PrivacyError):
        build_site(write_bundle(tmp_path), tmp_path / "build")
    assert not (tmp_path / "build").exists()
    assert leftovers(tmp_path) == set()


@pytest.mark.parametrize("renderer", ["render_public", "render_family"])
def test_rendering_failure_midway_writes_no_output(tmp_path, monkeypatch, renderer):
    def half_render(model, root, *args, **kwargs):
        root.mkdir(parents=True, exist_ok=True)
        (root / "index.html").write_text("partial", encoding="utf-8")
        raise RuntimeError("synthetic")

    monkeypatch.setattr(build_module, renderer, half_render)
    with pytest.raises(RuntimeError):
        build_site(write_bundle(tmp_path), tmp_path / "build")
    assert not (tmp_path / "build").exists()
    assert leftovers(tmp_path) == set()


def test_language_without_a_catalogue_fails_the_build(tmp_path):
    def mutate(data, files):
        data["manifest.json"]["languages"] = ["ru", "en", "de"]

    with pytest.raises(CatalogueError):
        build_site(write_bundle(tmp_path, mutate), tmp_path / "build")
    assert not (tmp_path / "build").exists()


# --- Output directory safety --------------------------------------------------------


def test_rebuild_replaces_the_previous_output(tmp_path):
    out = built(tmp_path).parent
    (out / "site" / "stale.html").write_text("old", encoding="utf-8")
    build_site(tmp_path / "bundle", out)
    assert not (out / "site" / "stale.html").exists()
    assert (out / "site" / "index.html").is_file()


def test_refuses_to_replace_a_directory_that_is_not_a_build(tmp_path):
    out = tmp_path / "build"
    out.mkdir()
    (out / "notes.txt").write_text("keep me", encoding="utf-8")
    with pytest.raises(BuildError):
        build_site(write_bundle(tmp_path), out)
    assert (out / "notes.txt").read_text(encoding="utf-8") == "keep me"


@pytest.mark.parametrize("where", ["bundle", "bundle/build", "."])
def test_refuses_output_overlapping_the_bundle(tmp_path, where):
    bundle = write_bundle(tmp_path)
    with pytest.raises(BuildError):
        build_site(bundle, tmp_path / where)
    assert (bundle / "persons.json").is_file()
