"""Public and family parts are separated (R-06), the protected-paths manifest (R-07), and
build output never lands in a repository unless ignored (R-09)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from kinship import build as build_module
from kinship.build import BuildError
from kinship.family import render_family
from kinship.views import Area, Lang, Writer
from pages import all_pages, built, page, public_files
from synthetic import build_site, write_bundle

NOINDEX = '<meta name="robots" content="noindex, nofollow">'


def test_every_family_page_is_noindex_and_no_public_page_is(tmp_path):
    site = built(tmp_path)
    family = all_pages(site, family=True)
    assert family
    for url, html in family.items():
        assert NOINDEX in html, url
    for url, html in all_pages(site).items():
        assert "noindex" not in html, url


def test_manifest_lists_every_family_file_and_lives_outside_the_served_tree(tmp_path):
    site = built(tmp_path)
    out = site.parent
    assert not (site / "protected-paths.json").exists()
    manifest = json.loads((out / "protected-paths.json").read_text(encoding="utf-8"))
    on_disk = sorted(
        "/" + p.relative_to(site).as_posix() for p in (site / "family").rglob("*") if p.is_file()
    )
    assert manifest == {"protected_prefixes": ["/family/"], "files": on_disk}


def test_build_marker_lives_outside_the_served_tree(tmp_path):
    site = built(tmp_path)
    assert (site.parent / ".kinship-build").is_file()
    assert not [p for p in site.rglob(".*")]


def test_family_writer_cannot_write_outside_its_area(tmp_path):
    area = Area(
        prefix="",  # a family area that forgot its /family prefix
        noindex=True,
        title={"en": "T"},
        languages=["en"],
        persons={},
        households=(),
    )
    with pytest.raises(RuntimeError, match="outside"):
        # refused at its first file: the stylesheet, written when the writer starts
        writer = Writer(area, tmp_path, confine=tmp_path / "family")
        writer.write(Lang(area, "en"), "home.html", "/", page={"title": None, "groups": []})
    assert list(tmp_path.iterdir()) == []


# --- R-09: never into a repository unless ignored ------------------------------------


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout


@pytest.fixture
def repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    git(repo, "init", "-q")
    (repo / ".gitignore").write_text("/dist/\n", encoding="utf-8")
    (repo / "docs" / "a.md").write_text("synthetic\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "init")
    return repo


def test_refuses_output_inside_a_repository_unless_ignored(tmp_path, repo):
    with pytest.raises(BuildError, match="not ignored"):
        build_site(write_bundle(tmp_path), repo / "docs" / "site")
    assert not (repo / "docs" / "site").exists()
    assert git(repo, "status", "--porcelain") == ""


def test_builds_into_an_ignored_directory_without_touching_git_status(tmp_path, repo):
    build_site(write_bundle(tmp_path), repo / "dist")
    assert (repo / "dist" / "site" / "index.html").is_file()
    assert git(repo, "status", "--porcelain") == ""


def test_refuses_an_ignored_directory_holding_tracked_files(tmp_path, repo):
    (repo / "dist").mkdir()
    (repo / "dist" / ".kinship-build").write_text("x\n", encoding="utf-8")
    (repo / "dist" / "keep.md").write_text("tracked\n", encoding="utf-8")
    git(repo, "add", "-f", "dist/keep.md")
    with pytest.raises(BuildError, match="tracked"):
        build_site(write_bundle(tmp_path), repo / "dist")
    assert (repo / "dist" / "keep.md").is_file()


def test_a_family_page_outside_the_family_area_fails_the_build(tmp_path, monkeypatch):
    def leaky(bundle, root, site, media, *rest):
        urls = render_family(bundle, root, site, media)
        (root / "person" / "I4").mkdir(parents=True)
        (root / "person" / "I4" / "index.html").write_text("living person", encoding="utf-8")
        return urls

    monkeypatch.setattr(build_module, "render_family", leaky)
    with pytest.raises(BuildError, match="unexpected public output"):
        build_site(write_bundle(tmp_path), tmp_path / "build")
    assert not (tmp_path / "build").exists()


def test_git_errors_other_than_no_repository_fail_closed(tmp_path, monkeypatch):
    def dubious(cwd, *args):
        return subprocess.CompletedProcess(args, 128, "", "fatal: detected dubious ownership")

    monkeypatch.setattr(build_module, "_git", dubious)
    with pytest.raises(BuildError, match="dubious ownership"):
        build_site(write_bundle(tmp_path), tmp_path / "build")
    assert not (tmp_path / "build").exists()


def test_without_git_any_output_below_a_dot_git_directory_is_refused(tmp_path, repo, monkeypatch):
    def no_git(cwd, *args):
        raise FileNotFoundError("git")

    monkeypatch.setattr(build_module, "_git", no_git)
    with pytest.raises(BuildError, match="git is needed"):
        build_site(write_bundle(tmp_path), repo / "dist")
    build_site(tmp_path / "bundle", tmp_path / "build")  # outside any repository: allowed
    assert (tmp_path / "build" / "site" / "index.html").is_file()


def test_staging_stays_inside_the_ignored_output_while_building(tmp_path, repo, monkeypatch):
    seen = []

    def watching(bundle, root, site, media, *rest):
        urls = render_family(bundle, root, site, media)
        seen.append(git(repo, "status", "--porcelain", "--untracked-files=all"))
        return urls

    monkeypatch.setattr(build_module, "render_family", watching)
    build_site(write_bundle(tmp_path), repo / "dist")
    assert seen == [""]


def test_install_moves_the_manifest_out_first_and_in_last(tmp_path, monkeypatch):
    out = built(tmp_path).parent
    moves = []
    original = Path.rename

    def recording(self, target):
        moves.append((self.parent == out, self.name))
        return original(self, target)

    monkeypatch.setattr(Path, "rename", recording)
    build_site(tmp_path / "bundle", out)
    assert moves == [
        (True, "protected-paths.json"),
        (True, "site"),
        (False, "site"),
        (False, "protected-paths.json"),
    ]


def test_failed_install_restores_the_previous_build(tmp_path, monkeypatch):
    out = built(tmp_path).parent
    before = {p: p.read_bytes() for p in out.rglob("*") if p.is_file()}
    original = Path.rename

    def failing(self, target):
        staged = self.parent.name.startswith(".kinship-new-")
        if staged and self.name == "protected-paths.json":
            raise OSError("synthetic")
        return original(self, target)

    monkeypatch.setattr(Path, "rename", failing)
    with pytest.raises(OSError):
        build_site(tmp_path / "bundle", out)
    assert {p: p.read_bytes() for p in out.rglob("*") if p.is_file()} == before


@pytest.mark.parametrize("base_url", [None, "https://example.org"])
def test_robots_disallows_the_family_area(tmp_path, base_url):
    robots = (built(tmp_path, base_url=base_url) / "robots.txt").read_text(encoding="utf-8")
    expected = "User-agent: *\nDisallow: /family/\n"
    if base_url:
        expected += "Sitemap: https://example.org/sitemap.xml\n"
    assert robots == expected


def test_next_build_removes_leftovers_of_an_interrupted_build(tmp_path):
    out = built(tmp_path).parent
    for name in (".kinship-new-abc", ".kinship-old-def"):
        (out / name / "site").mkdir(parents=True)
    build_site(tmp_path / "bundle", out)
    assert sorted(p.name for p in out.iterdir()) == [
        ".kinship-build",
        "protected-paths.json",
        "site",
    ]


def test_failed_render_into_an_existing_empty_directory_leaves_it_empty(tmp_path, monkeypatch):
    out = tmp_path / "build"
    out.mkdir()

    def broken(bundle, root, site, media, *rest):
        raise RuntimeError("synthetic")

    monkeypatch.setattr(build_module, "render_family", broken)
    with pytest.raises(RuntimeError):
        build_site(write_bundle(tmp_path), out)
    assert list(out.iterdir()) == []


def test_same_bundle_builds_byte_identical_output(tmp_path):
    """R-03: two builds of one bundle give the same files with the same bytes."""
    bundle = write_bundle(tmp_path)
    trees = []
    for name in ("a", "b"):
        out = tmp_path / name
        build_site(bundle, out, base_url="https://example.org")
        trees.append(
            {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*") if p.is_file()}
        )
    assert trees[0] == trees[1]


def test_text_written_for_a_living_reader_reaches_no_public_file(tmp_path):
    """ADR-033: N4 is a public finding about the public I1, written for the living I4; its
    title, text and reader stay in the family area."""
    site = built(tmp_path)
    for path in public_files(site):
        data = path.read_bytes()
        for trace in ("Для Марии".encode(), b"For Maria", b"stood by the river", b'"readers"'):
            assert trace not in data, (path, trace)
    # ADR-071: personal letters (readers) stay on the person page below the bio; branch
    # narratives are removed. Letters also appear in the printed report.
    maria = page(site, "/family/en/person/I4/")
    assert "For Maria" in maria and "stood by the river" in maria
    assert "For Maria" in page(site, "/family/en/person/I4/report/")
    assert "For Maria" not in page(site, "/family/en/person/I3/")
