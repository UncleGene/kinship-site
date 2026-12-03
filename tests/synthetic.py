"""Synthetic fixture bundle. Every name, date, place and archive reference here is invented.

The bundle is written to a temporary directory at test time; its images are generated in
code, so no binary file is committed (R-09).
"""

from __future__ import annotations

import copy
import functools
import hashlib
import io
import json
from collections.abc import Callable
from pathlib import Path

from PIL import Image

# Colours make each generated image distinct, so each has its own sha256.
IMAGES = {
    "photo_family": (180, 120, 90),
    "photo_portrait": (90, 120, 180),
    "scan_public": (200, 200, 190),
    "scan_private": (190, 200, 200),
    "photo_crop": (120, 180, 90),
}


def _png(rgb: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), rgb).save(buf, format="PNG")
    return buf.getvalue()


def bundle_data(sha: dict[str, str]) -> dict[str, object]:
    """Return the bundle files as Python data, given the sha256 of each generated image."""
    return {
        "manifest.json": {
            "schema_version": "1.7.0",
            "generated_at": "2026-11-06T10:00:00Z",
            "languages": ["ru", "en"],
            "counts": {
                "persons": 6,
                "families": 4,
                "media": 5,
                "documents": 2,
                "claims": 2,
                "narratives": 7,
            },
            "generator": {"name": "synthetic-fixture", "version": "1"},
        },
        "persons.json": [
            {
                "id": "I1",
                "names": [
                    {"lang": "ru", "type": "birth", "given": "Пётр", "surname": "Вересков"},
                    {"lang": "en", "type": "birth", "given": "Pyotr", "surname": "Vereskov"},
                ],
                "sex": "male",
                "events": [
                    {
                        "type": "birth",
                        "date": {
                            "text": "2 March 1850 (Julian)",
                            "quality": "exact",
                            "from": "1850-03-14",
                            "calendar": "julian",
                            "julian": {"from": "1850-03-02"},
                        },
                        "place": {
                            "text": {"ru": "село Ольховка", "en": "Olkhovka village"},
                            "modern": {"ru": "Ольховка", "en": "Olkhovka"},
                        },
                    },
                    # contract 1.2.0 (ADR-047): another version and a hypothesis
                    {
                        "type": "birth",
                        "alternative": True,
                        "date": {"text": "1847", "quality": "exact", "from": "1847"},
                    },
                    {
                        "type": "residence",
                        "status": "hypothesis",
                        "place": {"text": {"ru": "хутор Заречье", "en": "Zarechye farmstead"}},
                    },
                    {"type": "death", "date": {"text": "1921", "quality": "exact", "from": "1921"}},
                ],
                "occupations": [{"ru": "мельник", "en": "miller"}],
                "research": "new",
                "found_on": "2026-11-09",
                "visibility": "public",
            },
            {
                "id": "I2",
                "names": [
                    {"lang": "ru", "type": "birth", "given": "Анна", "surname": "Сомова"},
                    {
                        "lang": "ru",
                        "type": "married",
                        "given": "Анна",
                        "surname": "Верескова",
                        "surname_base": "Вересков",
                    },
                    {
                        "lang": "en",
                        "type": "married",
                        "given": "Anna",
                        "surname": "Vereskova",
                        "surname_base": "Vereskov",
                    },
                ],
                "sex": "female",
                "events": [
                    {
                        "type": "birth",
                        "date": {"text": "before 1860", "quality": "before", "to": "1860"},
                    },
                    {"type": "death", "date": {"text": "1930", "quality": "exact", "from": "1930"}},
                ],
                "visibility": "public",
            },
            {
                "id": "I3",
                "names": [
                    {
                        "lang": "ru",
                        "type": "birth",
                        "given": "Иван",
                        "patronymic": "Петрович",
                        "surname": "Вересков",
                    },
                    {"lang": "en", "type": "birth", "given": "Ivan", "surname": "Vereskov"},
                ],
                "sex": "male",
                "events": [
                    {
                        "type": "birth",
                        "date": {"text": "about 1880", "quality": "about", "from": "1880"},
                    },
                    {"type": "death", "date": {"text": "1941", "quality": "exact", "from": "1941"}},
                ],
                "summary": {"ru": "Учитель сельской школы.", "en": "A village school teacher."},
                "visibility": "public",
            },
            {
                "id": "I4",
                "names": [
                    {"lang": "ru", "type": "birth", "given": "Мария", "surname": "Верескова"},
                    {"lang": "ru", "type": "married", "given": "Мария", "surname": "Лозина"},
                    {"lang": "en", "type": "birth", "given": "Maria", "surname": "Vereskova"},
                ],
                "sex": "female",
                "events": [
                    {"type": "birth", "date": {"text": "1950", "quality": "exact", "from": "1950"}}
                ],
                "visibility": "family",
            },
            {
                "id": "I5",
                "names": [
                    {"lang": "ru", "type": "birth", "given": "Дмитрий", "surname": "Лозин"},
                    {"lang": "en", "type": "birth", "given": "Dmitry", "surname": "Lozin"},
                ],
                "sex": "male",
                "events": [
                    {"type": "birth", "date": {"text": "1948", "quality": "exact", "from": "1948"}}
                ],
                "visibility": "family",
            },
            {
                "id": "I6",
                "names": [
                    {"lang": "ru", "type": "birth", "given": "Ольга", "surname": "Лозина"},
                    {"lang": "en", "type": "birth", "given": "Olga", "surname": "Lozina"},
                ],
                "sex": "female",
                "events": [
                    {
                        "type": "birth",
                        "date": {
                            "text": "between 1890 and 1895",
                            "quality": "between",
                            "from": "1890",
                            "to": "1895",
                        },
                    },
                    # contract 1.2.0 (ADR-047): conflicting versions, the most likely first
                    {
                        "type": "death",
                        "status": "conflicting",
                        "date": {"text": "1960", "quality": "exact", "from": "1960"},
                    },
                    {
                        "type": "death",
                        "status": "conflicting",
                        "date": {"text": "1963", "quality": "exact", "from": "1963"},
                    },
                ],
                "visibility": "public",
            },
        ],
        "families.json": [
            {
                "id": "F1",
                "partners": ["I1", "I2"],
                "children": ["I3"],
                "events": [
                    {
                        "type": "marriage",
                        "date": {"text": "1875", "quality": "exact", "from": "1875"},
                    }
                ],
                "visibility": "public",
            },
            {
                "id": "F2",
                "partners": ["I3"],
                "children": ["I4"],
                "research": "new",
                "found_on": "2026-11-10",
                "visibility": "public",
            },
            {"id": "F3", "partners": ["I4", "I5"], "children": [], "visibility": "family"},
            {"id": "F4", "partners": ["I6"], "children": ["I5"], "visibility": "public"},
        ],
        "media.json": [
            {
                "sha256": sha["photo_family"],
                "kind": "photo",
                "mime": "image/png",
                "title": {"ru": "Иван и Маша", "en": "Ivan and little Masha"},
                "caption": {"ru": "Семейное фото", "en": "Family photo"},
                "depicted": [
                    {"person_id": "I3", "visibility": "public"},
                    {"person_id": "I4", "visibility": "family"},
                ],
                "visibility": "public",
            },
            {
                "sha256": sha["photo_portrait"],
                "kind": "photo",
                "mime": "image/png",
                "depicted": [{"person_id": "I1", "visibility": "public"}],
                "research": "new",
                "found_on": "2026-11-04",
                "found_on_quality": "approximate",
                "visibility": "public",
            },
            {
                "sha256": sha["photo_crop"],
                "kind": "photo",
                "mime": "image/png",
                "crop_of": sha["photo_family"],
                "depicted": [{"person_id": "I3", "visibility": "public"}],
                "visibility": "public",
            },
            {
                "sha256": sha["scan_public"],
                "kind": "document",
                "mime": "image/png",
                "visibility": "public",
            },
            {
                "sha256": sha["scan_private"],
                "kind": "document",
                "mime": "image/png",
                "visibility": "family",
            },
        ],
        "documents.json": [
            {
                "id": "D1",
                "title": {"ru": "Метрическая запись", "en": "Parish register entry"},
                "media": [sha["scan_public"]],
                "archive_ref": "Synthetic archive, f. 1, op. 1, d. 1, l. 1",
                "persons": ["I1"],
                "type": "birth_record",  # contract 1.4.0 (ADR-052)
                "principals": ["I1"],
                "date": {"text": "1850", "quality": "exact", "from": "1850"},
                "research": "new",
                "found_on": "2026-11-06",
                "visibility": "public",
            },
            {
                "id": "D2",
                "title": {"ru": "Справка", "en": "Certificate"},
                "media": [sha["scan_private"]],
                "persons": ["I4"],
                "research": "confirmed",
                "visibility": "family",
            },
        ],
        "evidence.json": [
            {
                "id": "C1",
                "text": {"ru": "Пётр родился в 1850 году.", "en": "Pyotr was born in 1850."},
                "date": {"text": "2 March 1850", "quality": "exact", "from": "1850-03-02"},
                "persons": ["I1"],
                "status": "strongly-corroborated",
                "confidence": "high",
                "documents": ["D1"],
                "research": "corrected",
                "found_on": "2026-11-03",
                "found_on_quality": "approximate",
                "source_type": "family",
                "subject": ["I1"],
                "visibility": "public",
            },
            {
                "id": "C2",
                "text": {"ru": "Справка о Марии.", "en": "A certificate about Maria."},
                "persons": ["I4"],
                "status": "single-source",
                "documents": ["D2"],
                "visibility": "family",
            },
        ],
        "narratives.json": [
            {
                "id": "N1",
                "title": {"ru": "Мельница", "en": "The mill"},
                "text": {"ru": "Пётр держал мельницу.", "en": "Pyotr kept the mill."},
                "persons": ["I1"],
                "documents": ["D1"],
                "kind": "finding",
                "visibility": "public",
            },
            {
                "id": "N2",
                "title": {"ru": "Переезд", "en": "The move"},
                "text": {"ru": "Семья переехала.", "en": "The family moved."},
                "persons": ["I3", "I4"],
                "documents": [],
                "visibility": "public",
            },
            {
                "id": "N3",
                "title": {"ru": "Село", "en": "The village"},
                "text": {"ru": "О селе Ольховка.", "en": "About Olkhovka village."},
                "persons": [],
                "documents": [],
                "visibility": "public",
            },
            {
                "id": "N4",
                "title": {"ru": "Для Марии", "en": "For Maria"},
                "text": {"ru": "Мельница стояла у реки.", "en": "The mill stood by the river."},
                "persons": ["I1"],
                "documents": [],
                "kind": "finding",
                "readers": ["I4"],
                "visibility": "public",
            },
            {
                "id": "N5",
                "title": {"ru": "Кто был крёстным?", "en": "Who was the godfather?"},
                "text": {"ru": "Помните ли вы крёстного?", "en": "Do you remember the godfather?"},
                "persons": ["I3"],
                "documents": [],
                "kind": "question",
                "visibility": "family",
            },
            {
                "id": "N6",
                "title": {"ru": "Неделя 2 ноября", "en": "Week of 2 November"},
                "text": {
                    # contract 1.3.0 (ADR-051): light markup, paragraphs and **bold**
                    "ru": "Найдена **метрика Петра**.\n\nТётя помнит мельницу.",
                    "en": "**Pyotr's register entry** found.\n\nAn aunt remembers the mill.",
                },
                "persons": ["I1"],
                "documents": ["D1"],
                "week_of": "2026-11-02",
                "found_on": "2026-11-08",
                "visibility": "family",
            },
            {
                "id": "N7",
                "title": {"ru": "Неделя 2 ноября", "en": "Week of 2 November"},
                "text": {"ru": "Найдена метрика Петра.", "en": "Pyotr's register entry found."},
                "persons": ["I1"],
                "documents": ["D1"],
                "week_of": "2026-11-02",
                "found_on": "2026-11-08",
                "public_version_of": "N6",
                "visibility": "public",
            },
        ],
        "site.json": {
            "title": {"ru": "Семья Вересковых", "en": "The Vereskov family"},
        },
    }


def add_namesake(data: dict[str, object], shares: bool = True) -> None:
    """Add I7, a living namesake of the public I1 (invented), listing I1 when shares is set."""
    record = {
        "id": "I7",
        "names": [
            {"lang": "ru", "type": "birth", "given": "Пётр", "surname": "Вересков"},
            {"lang": "ru", "type": "variant", "given": "Петя", "surname": "Вересков"},
            {"lang": "en", "type": "birth", "given": "Pyotr", "surname": "Vereskov"},
        ],
        "sex": "male",
        "events": [{"type": "birth", "date": {"text": "1985", "quality": "exact", "from": "1985"}}],
        "visibility": "family",
    }
    if shares:
        record["shares_name_with"] = ["I1"]
    data["persons.json"].append(record)
    data["manifest.json"]["counts"]["persons"] += 1


def add_roots(data: dict[str, object], files: object = None) -> None:
    """Research roots (ADR-046): the living couple I4 and I5, each with one known parent,
    the public I3 and I6; N1 anchored to both."""
    data["manifest.json"]["roots"] = ["I4", "I5"]
    data["narratives.json"][0]["roots"] = ["I4", "I5"]  # N1


def write_bundle(
    root: Path, mutate: Callable[[dict[str, object], dict[str, bytes]], None] | None = None
) -> Path:
    """Write the synthetic bundle under root/bundle and its site configuration as
    root/site.json; mutate(data, files) may edit them first.

    `data` maps bundle file names (and "site.json") to their JSON content; `files` maps
    sha256 to bytes. Deleting a key from `data` omits that file.
    """
    images = {key: _png(rgb) for key, rgb in IMAGES.items()}
    sha = {key: hashlib.sha256(raw).hexdigest() for key, raw in images.items()}
    data = copy.deepcopy(bundle_data(sha))
    files = {sha[key]: raw for key, raw in images.items()}
    if mutate:
        mutate(data, files)
    bundle = root / "bundle"
    (bundle / "files").mkdir(parents=True)
    if "site.json" in data:
        site = data.pop("site.json")
        (root / "site.json").write_text(json.dumps(site, ensure_ascii=False), encoding="utf-8")
    for name, content in data.items():
        text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
        (bundle / name).write_text(text, encoding="utf-8")
    for name, raw in files.items():
        (bundle / "files" / name).write_bytes(raw)
    return bundle


# --- A GEDCOM file alone (R-22, M4) -----------------------------------------------------
# Invented people in one language, no method-layer input: the README's example, read from
# examples/minimal so the tests and the README walk the same file.

GEDCOM = (Path(__file__).resolve().parents[1] / "examples" / "minimal" / "tree.ged").read_text(
    encoding="utf-8"
)


def write_gedcom(root: Path) -> Path:
    """Write root/tree.ged and its importer config root/config.json; return the config path.
    I1 and I2 are passed as deceased; I3 has no status, so the import keeps him family-only."""
    (root / "tree.ged").write_text(GEDCOM, encoding="utf-8")
    config = {
        "config_version": "1.0.0",
        "languages": ["en"],
        "gedcom": [{"lang": "en", "path": str(root / "tree.ged")}],
        "status_overrides": {"I1": "deceased", "I2": "deceased"},
        "site": {"title": {"en": "The Testov family"}},
    }
    path = root / "config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    return path


# --- Media with embedded metadata (R-05) ----------------------------------------------
# Every string planted below is invented; tests assert none of it survives a build.

SECRET_NAME = "Agafya Vereskova"
SECRET_PLACE = "Lesnoye Synthetic"
JPEG_STRIP_ONLY = {0xD8, 0xD9, 0xDB, 0xC0, 0xC2, 0xC4, 0xDA, 0xDD, 0xE0}  # SOI…SOS, DRI, JFIF


def _xmp() -> bytes:
    return (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
        'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/" '
        f'Iptc4xmpExt:PersonInImage="{SECRET_NAME}"/></rdf:RDF></x:xmpmeta>'
    ).encode()


def _exif(orientation: int = 1) -> bytes:
    exif = Image.Exif()
    exif[0x0112] = orientation
    exif[0x013B] = SECRET_NAME  # Artist
    exif[0x010E] = SECRET_PLACE  # ImageDescription
    exif[0x8825] = {1: "N", 2: (55.0, 45.0, 0.0), 3: "E", 4: (37.0, 37.0, 0.0)}  # GPS
    return exif.tobytes()


@functools.cache  # the profile header carries its creation time: build it once per run
def _icc() -> bytes:
    from PIL import ImageCms

    return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def two_tone(size: tuple[int, int] = (40, 20)) -> Image.Image:
    """Red left half, blue right half: orientation is visible in the pixels."""
    image = Image.new("RGB", size, (220, 20, 20))
    image.paste((20, 20, 220), (size[0] // 2, 0, size[0], size[1]))
    return image


def jpeg_with_metadata(orientation: int = 1) -> bytes:
    """A JPEG with EXIF (artist, description, GPS, orientation), XMP, an ICC profile, a
    comment and an IPTC (Photoshop APP13) record naming an invented person."""
    buf = io.BytesIO()
    two_tone().save(
        buf,
        format="JPEG",
        exif=_exif(orientation),
        xmp=_xmp(),
        icc_profile=_icc(),
        comment=SECRET_NAME.encode(),
    )
    raw = buf.getvalue()
    iptc = b"\x1c\x02\x50" + len(SECRET_NAME).to_bytes(2, "big") + SECRET_NAME.encode()  # By-line
    resource = b"8BIM\x04\x04\x00\x00" + len(iptc).to_bytes(4, "big") + iptc
    payload = b"Photoshop 3.0\x00" + resource
    app13 = b"\xff\xed" + (len(payload) + 2).to_bytes(2, "big") + payload
    return raw[:2] + app13 + raw[2:]


def png_with_metadata() -> bytes:
    """A PNG with text, XMP (iTXt), EXIF (eXIf) and ICC (iCCP) chunks."""
    from PIL import PngImagePlugin

    info = PngImagePlugin.PngInfo()
    info.add_text("Author", SECRET_NAME)
    info.add_itxt("XML:com.adobe.xmp", _xmp().decode())
    buf = io.BytesIO()
    two_tone().save(buf, format="PNG", pnginfo=info, exif=_exif(), icc_profile=_icc())
    return buf.getvalue()


def tiff() -> bytes:
    buf = io.BytesIO()
    two_tone().save(buf, format="TIFF")
    return buf.getvalue()


def _raw_pdf(objects: list[bytes], trailer: bytes = b"") -> bytes:
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R %s>>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        trailer,
        xref,
    )
    return bytes(out)


def _stream(data: bytes, extra: bytes = b"") -> bytes:
    return b"<< /Length %d %s>>\nstream\n%s\nendstream" % (len(data), extra, data)


def pdf_with_metadata(trailer: bytes = b"", pages: int = 1, rotate: int = 0) -> bytes:
    """A PDF with document info, XMP, a text layer, an annotation with an author and an
    attached file, each naming an invented person."""
    name = SECRET_NAME.encode()
    text = b"BT /F1 14 Tf 20 50 Td (%s) Tj ET" % name
    page_ids = [11 + i for i in range(pages)]
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R /Metadata 7 0 R "
        b"/Names << /EmbeddedFiles << /Names [(note.txt) 8 0 R] >> >> >>",
        b"<< /Type /Pages /Kids [%s] /Count %d >>"
        % (b" ".join(b"%d 0 R" % i for i in page_ids), pages),
        b"null",  # 3: unused
        _stream(text),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Annot /Subtype /Text /Rect [150 60 170 80] /T (%s) /Contents (%s) >>"
        % (name, SECRET_PLACE.encode()),
        _stream(_xmp(), b"/Type /Metadata /Subtype /XML "),
        b"<< /Type /Filespec /F (note.txt) /EF << /F 9 0 R >> >>",
        _stream(b"%s lives in %s" % (name, SECRET_PLACE.encode()), b"/Type /EmbeddedFile "),
        b"<< /Author (%s) /Title (%s) /Producer (Synthetic) >>" % (name, SECRET_PLACE.encode()),
    ]
    for _ in page_ids:
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> /Annots [6 0 R] /Rotate %d >>" % rotate
        )
    return _raw_pdf(objects, b"/Info 10 0 R " + trailer)


_PAD = bytes.fromhex(
    "28bf4e5e4e758a4164004e56fffa01082e2e00b6d0683e802f0ca9fe6453697a"
)  # the standard security handler's password padding


def _rc4(key: bytes, data: bytes) -> bytes:
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) % 256
        s[i], s[j] = s[j], s[i]
    i = j = 0
    out = bytearray()
    for byte in data:
        i = (i + 1) % 256
        j = (j + s[i]) % 256
        s[i], s[j] = s[j], s[i]
        out.append(byte ^ s[(s[i] + s[j]) % 256])
    return bytes(out)


def encrypted_pdf(user_password: bool) -> bytes:
    """An RC4 (revision 2) encrypted PDF. Without a user password it opens with no prompt,
    which only the security-handler check catches; with one it cannot be opened."""
    owner = bytes(range(32))
    file_id = b"\x01" * 16
    permissions = -4
    key = hashlib.md5(
        _PAD + owner + permissions.to_bytes(4, "little", signed=True) + file_id
    ).digest()[:5]
    user = _rc4(key, _PAD) if not user_password else bytes(32)
    encrypt = b"/Encrypt << /Filter /Standard /V 1 /R 2 /O <%s> /U <%s> /P %d >> " % (
        owner.hex().encode(),
        user.hex().encode(),
        permissions,
    )
    ident = file_id.hex().encode()
    return pdf_with_metadata(encrypt + b"/ID [<%s> <%s>] " % (ident, ident))


def add_media(
    data: dict[str, object],
    files: dict[str, bytes],
    raw: bytes,
    mime: str,
    visibility: str = "public",
    kind: str = "photo",
) -> str:
    """Add a media record for raw bytes; return its sha256."""
    sha = hashlib.sha256(raw).hexdigest()
    files[sha] = raw
    data["media.json"].append({"sha256": sha, "kind": kind, "mime": mime, "visibility": visibility})
    data["manifest.json"]["counts"]["media"] += 1
    return sha


def add_award(
    data: dict[str, object],
    files: dict[str, bytes],
    holders: tuple[str, ...] = ("I1",),
    award: str = "A1",
    name: tuple[str, str] = ("Орден Пробы", "Order of Testing"),
    rgb: tuple[int, int, int] | None = (190, 30, 40),
    **event: object,
) -> str | None:
    """Add an invented award held by `holders` (one award event each, plus `event`'s
    fields), with an emblem image unless rgb is None; visibility as ADR-067 decides: public
    when a public holder's event is no alternative. Return the emblem's sha256."""
    persons = {p["id"]: p for p in data["persons.json"]}
    for pid in holders:
        persons[pid].setdefault("events", []).append({"type": "award", "award": award, **event})
    public = any(
        persons[pid]["visibility"] == "public" and not event.get("alternative") for pid in holders
    )
    visibility = "public" if public else "family"
    entry: dict[str, object] = {
        "id": award,
        "name": {"ru": name[0], "en": name[1]},
        "visibility": visibility,
    }
    sha = None
    if rgb is not None:
        sha = add_media(data, files, _png(rgb), "image/png", visibility, kind="emblem")
        data["media.json"][-1]["credit"] = {
            "source_url": "https://example.org/emblem",
            "license": "CC0",
            "attribution": "Synthetic fixture",
        }
        entry["image"] = sha
    data.setdefault("awards.json", []).append(entry)
    return sha


def site_path(bundle: Path) -> Path:
    """The site configuration written beside a synthetic bundle."""
    return bundle.parent / "site.json"


def build_site(bundle: Path, out: Path, **kwargs):
    """kinship.build.build with the synthetic site configuration."""
    from kinship.build import build

    return build(bundle, out, site_path(bundle), **kwargs)
