"""`kinship import gedcom` media (R-22, ADR-066): photos, scanned pages and crops from the
config's media list, stored once by content, on invented images generated here."""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

import pytest
from PIL import Image
from test_import_gedcom import DEAD, setup

from kinship.build import build
from kinship.importer import ImportFailure, import_gedcom
from kinship.validate import load_bundle


def image(tmp_path: Path, name: str, rgb: tuple[int, int, int]) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), rgb).save(buf, format="JPEG" if name.endswith(".jpg") else "PNG")
    path = tmp_path / name
    path.write_bytes(buf.getvalue())
    return str(path)


def sha(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def media_bundle(tmp_path: Path, media, **cfg):
    out = tmp_path / "bundle"
    summary = import_gedcom(setup(tmp_path, media=media, **cfg), out)
    return load_bundle(out), summary


def test_media_records_files_and_crops(tmp_path):
    group = image(tmp_path, "group.jpg", (200, 10, 10))
    face = image(tmp_path, "face.png", (10, 200, 10))
    copy = tmp_path / "copy.jpg"
    copy.write_bytes(Path(group).read_bytes())
    bundle, summary = media_bundle(
        tmp_path,
        [
            {
                "path": group,
                "persons": ["@I1@"],
                "title": {"en": "Wedding"},
                "date": "ABT 1910",
                "research": "new",
            },
            {"path": face, "persons": ["I2"], "crop_of": group},
            {"path": str(copy), "persons": ["I5"]},  # same bytes: stored once
        ],
        status_overrides=DEAD,
    )
    by_sha = {m["sha256"]: m for m in bundle.media}
    assert len(bundle.media) == 2 and bundle.manifest["counts"]["media"] == 2
    original = by_sha[sha(group)]
    assert original == {
        "sha256": sha(group),
        "kind": "photo",
        "mime": "image/jpeg",
        "visibility": "public",
        "title": {"en": "Wedding"},
        "date": original["date"],
        "depicted": [  # the crop's person is tagged on the original
            {"person_id": "I1", "visibility": "public"},
            {"person_id": "I2", "visibility": "public"},
        ],
        "research": "new",
    }
    assert original["date"]["quality"] == "about"
    assert by_sha[sha(face)]["crop_of"] == sha(group)
    assert (tmp_path / "bundle" / "files" / sha(group)).read_bytes() == Path(group).read_bytes()
    assert sorted(p.name for p in (tmp_path / "bundle" / "files").iterdir()) == sorted(by_sha)
    assert summary["media"] == 2 and summary["crops"] == 1
    site = tmp_path / "site.json"
    site.write_text('{"title": {"en": "T", "ru": "Т"}}', encoding="utf-8")
    built = build(tmp_path / "bundle", tmp_path / "dist", site)
    assert built.public and built.family


def test_unknown_persons_are_left_out(tmp_path):
    photo = image(tmp_path, "p.png", (1, 2, 3))
    bundle, _ = media_bundle(tmp_path, [{"path": photo, "persons": ["I9", "I1"]}])
    assert bundle.media[0]["depicted"] == [{"person_id": "I1", "visibility": "family"}]


@pytest.mark.parametrize(
    "media, message",
    [
        ([{"path": "{dir}/absent.png"}], "cannot be read"),
        ([{"path": "{dir}/a.txt"}], "media types the site rejects"),
        ([{"path": "{dir}/a.png", "crop_of": "{dir}/b.png"}], "original not in the media list"),
        ([{"path": "{dir}/a.png", "crop_of": "{dir}/a.png"}], "its own original"),
        (
            [
                {"path": "{dir}/a.png"},
                {"path": "{dir}/b.png", "crop_of": "{dir}/a.png", "kind": "document"},
            ],
            "differ in kind",
        ),
        (
            [
                {"path": "{dir}/a.png"},
                {"path": "{dir}/b.png", "crop_of": "{dir}/a.png"},
                {"path": "{dir}/c.png", "crop_of": "{dir}/b.png"},
            ],
            "the original is itself a crop",
        ),
        (
            [{"path": "{dir}/dup.png", "crop_of": "{dir}/a.png"}, {"path": "{dir}/a.png"}],
            "a crop of itself",
        ),
        (
            [
                {"path": "{dir}/a.png"},
                {"path": "{dir}/b.png", "crop_of": "{dir}/a.png"},
                {"path": "{dir}/dupb.png"},
                {"path": "{dir}/c.png", "crop_of": "{dir}/dupb.png"},
            ],
            "an original is itself a crop",
        ),
    ],
)
def test_bad_media_stop_the_import_and_write_nothing(tmp_path, media, message):
    image(tmp_path, "a.png", (1, 1, 1))
    image(tmp_path, "b.png", (2, 2, 2))
    image(tmp_path, "c.png", (3, 3, 3))
    (tmp_path / "dup.png").write_bytes((tmp_path / "a.png").read_bytes())
    (tmp_path / "dupb.png").write_bytes((tmp_path / "b.png").read_bytes())
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    items = [{k: v.replace("{dir}", str(tmp_path)) for k, v in m.items()} for m in media]
    out = tmp_path / "bundle"
    with pytest.raises(ImportFailure, match=message):
        import_gedcom(setup(tmp_path, media=items), out)
    assert not out.exists()
    assert not (tmp_path / "bundle.partial").exists()
