"""Generate the invented Testov and Zoravin archive and its site settings."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from artwork import image_bytes, medal, pdf_bytes, portrait, record


def text(en: str, ru: str) -> dict[str, str]:
    return {"en": en, "ru": ru}


def year(value: int) -> dict[str, str]:
    return {"text": str(value), "quality": "exact", "from": str(value)}


def event(kind: str, value: int, **fields) -> dict:
    return {"type": kind, "date": year(value), **fields}


def person(
    key: str,
    english: str,
    russian: str,
    sex: str,
    born: int,
    died: int | None,
    **fields,
) -> dict:
    names = []
    for lang, full_name in text(english, russian).items():
        given, surname = full_name.split(" ", 1)
        names.append({"lang": lang, "type": "birth", "given": given, "surname": surname})
    events = [event("birth", born)]
    if died:
        events.append(event("death", died))
    return {
        "id": key,
        "names": names,
        "sex": sex,
        "events": events,
        "visibility": "public" if died else "family",
        **fields,
    }


def family(key: str, partners: list[str], children: list[str], married: int | None = None) -> dict:
    entry = {"id": key, "partners": partners, "children": children, "visibility": "public"}
    if married:
        entry["events"] = [event("marriage", married)]
    return entry


def write_bundle(root: Path) -> None:
    bundle = root / "bundle"
    files = bundle / "files"
    files.mkdir(parents=True)
    media = []

    def asset(raw: bytes, kind: str, mime: str = "image/png", visibility: str = "public", **fields):
        digest = hashlib.sha256(raw).hexdigest()
        (files / digest).write_bytes(raw)
        media.append(
            {"sha256": digest, "kind": kind, "mime": mime, "visibility": visibility, **fields}
        )
        return digest

    def photo(image, title: tuple[str, str], when: int, people: tuple[str, ...], **fields):
        return asset(
            image_bytes(image),
            "photo",
            title=text(*title),
            date=year(when),
            depicted=[{"person_id": key, "visibility": "public"} for key in people],
            **fields,
        )

    village = {"text": text("Birch Ford", "Берёзовый Брод")}
    miller = person(
        "I1",
        "Ivan Testov",
        "Иван Тестов",
        "male",
        1859,
        1931,
        occupations=[text("Millwright", "Мельничный мастер")],
        summary=text(
            "Built and repaired watermills along the fictional Birch River.",
            "Строил и ремонтировал водяные мельницы на вымышленной реке Берёзовой.",
        ),
    )
    miller["events"][0]["place"] = village
    miller["events"].extend(
        [
            event("residence", 1885, place=village),
            event("residence", 1883, place=village, alternative=True),
        ]
    )
    teacher = person(
        "I3",
        "Nikolai Testov",
        "Николай Тестов",
        "male",
        1887,
        1960,
        occupations=[text("Village teacher", "Сельский учитель")],
        summary=text(
            "Taught at Birch Ford school and ran a Sunday reading room. Elena repaired its books.",
            "Преподавал в берёзовобродской школе и вёл воскресную читальню. Елена чинила её книги.",
        ),
        research="new",
        found_on="2026-11-25",
    )
    teacher["events"].extend(
        [
            event(
                "education", 1907, place={"text": text("North Bank Seminary", "Заречная семинария")}
            ),
            event("residence", 1913, place=village),
            event("award", 1938, award="A1"),
        ]
    )
    elena = person(
        "I8",
        "Elena Zoravina",
        "Елена Зоравина",
        "female",
        1890,
        1968,
        occupations=[text("Bookbinder", "Переплётчица")],
    )
    for lang, given, surname, base in (
        ("en", "Elena", "Testova", "Testov"),
        ("ru", "Елена", "Тестова", "Тестов"),
    ):
        elena["names"].append(
            {
                "lang": lang,
                "type": "married",
                "given": given,
                "surname": surname,
                "surname_base": base,
            }
        )

    persons = [
        miller,
        person("I2", "Anna Klenova", "Анна Клёнова", "female", 1863, 1942),
        teacher,
        person("I4", "Vera Testova", "Вера Тестова", "female", 1898, 1975),
        person("I5", "Pavel Zoravin", "Павел Зоравин", "male", 1861, 1939),
        person("I6", "Sofia Mostova", "Софья Мостова", "female", 1867, 1952),
        person("I7", "Mikhail Zoravin", "Михаил Зоравин", "male", 1895, 1969),
        elena,
        person("I9", "Lev Testov", "Лев Тестов", "male", 1916, 1999),
        person("I10", "Raisa Testova", "Раиса Тестова", "female", 1922, 2008),
        person("I11", "Velesa Miraveld", "Велеса Миравельд", "female", 1962, None),
        person("I12", "Tavio Miraveld", "Тавио Миравельд", "male", 1992, None),
        person(
            "I13",
            "Yefim Zoravin",
            "Ефим Зоравин",
            "male",
            1868,
            1946,
            certainty="candidate",
            certainty_note=text(
                "The surname and district match, but the records do not establish a relationship.",
                "Фамилия и уезд совпадают, но документы не подтверждают родство.",
            ),
        ),
    ]
    families = [
        family("F1", ["I1", "I2"], ["I3", "I4"], 1885),
        family("F2", ["I5", "I6"], ["I8", "I7"], 1888),
        family("F3", ["I3", "I8"], ["I9", "I10"], 1912),
        family("F4", ["I9"], ["I11"]),
        {**family("F5", ["I11"], ["I12"]), "visibility": "family"},
    ]

    photo(
        portrait(((520, True),), 7),
        ("Ivan Testov in his workshop coat", "Иван Тестов в рабочем пиджаке"),
        1902,
        ("I1",),
        caption=text("Synthetic studio portrait.", "Синтетический студийный портрет."),
    )
    wedding = portrait(((345, True), (695, False)), 13)
    wedding_photo = photo(
        wedding,
        ("Nikolai and Elena’s wedding portrait", "Свадебный портрет Николая и Елены"),
        1912,
        ("I3", "I8"),
        caption=text(
            "An illustrated wedding photo for the demo.", "Условная свадебная фотография."
        ),
    )
    photo(
        wedding.crop((516, 135, 882, 670)),
        ("Elena, detail of the wedding portrait", "Елена, фрагмент свадебного портрета"),
        1912,
        ("I8",),
        crop_of=wedding_photo,
    )
    photo(
        portrait(((500, False),), 28),
        ("Lev Testov, studio portrait", "Лев Тестов, студийный портрет"),
        1946,
        ("I9",),
    )
    emblem = asset(
        image_bytes(medal()),
        "emblem",
        credit={
            "source_url": "https://github.com/UncleGene/kinship-site/tree/main/examples/demo",
            "license": "MIT",
            "attribution": "Illustration generated for the kinship-site demo",
        },
    )

    birth = record(
        "Birth register",
        "BOOK 4  /  LEAF 18  /  ENTRY 27",
        (
            ("Entry", "27 · School district of Birch Ford"),
            ("Child", "Nikolai Testov"),
            ("Born", "14 March 1887"),
            ("Parents", "Ivan Testov and Anna Klenova"),
            ("Occupation", "Father: millwright"),
        ),
        "The clerk entered the household on the following leaf.",
    )
    birth_scan = asset(image_bytes(birth), "document")
    asset(image_bytes(birth.crop((77, 398, 914, 665))), "document", crop_of=birth_scan)
    marriage_scan = asset(
        image_bytes(
            record(
                "Marriage register",
                "BOOK 8  /  LEAF 12  /  ENTRY 6",
                (
                    ("Married", "7 June 1912"),
                    ("Groom", "Nikolai Testov, village teacher"),
                    ("Bride", "Elena Zoravina, bookbinder"),
                    ("Witness", "Mikhail Zoravin"),
                ),
                "The two households lived on opposite banks of the river.",
            )
        ),
        "document",
    )
    letter = asset(
        pdf_bytes(
            [
                record(
                    "Letter from the school",
                    "SCHOOL PAPERS  /  FOLDER 2  /  PAGE 1",
                    (
                        ("From", "Nikolai Testov"),
                        ("Written", "3 November 1936"),
                        ("Subject", "Books for the Sunday reading room"),
                    ),
                    "Elena has rebound the primers. We need one more shelf.",
                ),
                record(
                    "Reading room list",
                    "SCHOOL PAPERS  /  FOLDER 2  /  PAGE 2",
                    (
                        ("Shelf A", "Arithmetic and primers"),
                        ("Shelf B", "Travel and natural history"),
                        ("Open", "Sundays after the morning lesson"),
                    ),
                    "The last column of the list is undated.",
                ),
            ]
        ),
        "document",
        mime="application/pdf",
    )
    family_memo = asset(
        image_bytes(
            record(
                "Family correspondence",
                "PRIVATE DEMO RECORD  /  HOUSEHOLD NOTE",
                (("Recipient", "Velesa Miraveld"), ("Subject", "Family reading room memories")),
                "This entirely fictional record is reserved for the family preview.",
            )
        ),
        "document",
        visibility="family",
    )

    documents = [
        {
            "id": "D1",
            "type": "birth_record",
            "persons": ["I3", "I1", "I2"],
            "principals": ["I3"],
            "media": [birth_scan],
            "date": year(1887),
            "place": village,
            "archive_ref": "Birch Ford Demo Archive, book 4, leaf 18, entry 27",
            "transcription": text(
                "Entry 27. Nikolai, son of Ivan Testov, millwright, and Anna Klenova, "
                "was born on 14 March 1887.",
                "Запись 27. Николай, сын мельничного мастера Ивана Тестова и Анны Клёновой, "
                "родился 14 марта 1887 года.",
            ),
            "research": "new",
            "found_on": "2026-11-24",
            "visibility": "public",
        },
        {
            "id": "D2",
            "type": "marriage_record",
            "persons": ["I3", "I8", "I7"],
            "principals": ["I3", "I8"],
            "media": [marriage_scan],
            "date": year(1912),
            "archive_ref": "Birch Ford Demo Archive, book 8, leaf 12, entry 6",
            "visibility": "public",
        },
        {
            "id": "D3",
            "type": "letter",
            "persons": ["I3", "I8"],
            "title": text("School letter and reading room list", "Школьное письмо и список книг"),
            "media": [letter],
            "date": year(1936),
            "visibility": "public",
        },
        {
            "id": "D4",
            "title": text("Velesa’s family correspondence", "Семейная переписка Велесы"),
            "persons": ["I11"],
            "media": [family_memo],
            "visibility": "family",
        },
    ]
    evidence = [
        {
            "id": "C1",
            "persons": ["I3"],
            "documents": ["D1"],
            "date": year(1887),
            "text": text(
                "The register corrects Nikolai’s birth year from 1888 to 1887.",
                "Метрическая запись уточняет год рождения Николая: 1887-й вместо 1888-го.",
            ),
            "status": "single-source",
            "research": "corrected",
            "found_on": "2026-11-25",
            "visibility": "public",
        },
        {
            "id": "C2",
            "persons": ["I8", "I3"],
            "subject": ["I8"],
            "documents": ["D3"],
            "date": year(1936),
            "status": "unresolved",
            "research": "new",
            "found_on": "2026-11-26",
            "visibility": "public",
            "text": text(
                "Elena may have organized the reading room as well as repairing its books.",
                "Возможно, Елена организовывала читальню, а не только переплетала её книги.",
            ),
            "arguments": {
                "for": {
                    "en": ["The letter mentions her work on the primers."],
                    "ru": ["В письме упоминается её работа над букварями."],
                },
                "against": {
                    "en": ["The opening-hours list names no organizer."],
                    "ru": ["В расписании имя организатора не названо."],
                },
            },
        },
        {
            "id": "C3",
            "persons": ["I9", "I11"],
            "documents": ["D4"],
            "text": text("A private recollection from Velesa.", "Личное воспоминание Велесы."),
            "status": "single-source",
            "visibility": "family",
        },
    ]
    narratives = [
        {
            "id": "N1",
            "title": text("Two households, one school", "Две семьи и одна школа"),
            "text": text(
                "**The marriage register** links the families in 1912. Two decades later, "
                "a school letter records both households’ work on the reading room.",
                "**Брачная запись** связывает две семьи в 1912 году. Через два десятилетия "
                "школьное письмо рассказывает об их работе в читальне.",
            ),
            "persons": ["I3", "I8"],
            "documents": ["D2", "D3"],
            "roots": ["I3", "I8"],
            "visibility": "public",
        },
        {
            "id": "N2",
            "title": text("A date corrected", "Исправленная дата"),
            "text": text(
                "The register gives **1887** for Nikolai’s birth. The enlarged excerpt shows "
                "the original entry, and the full scan shows its place in the register.",
                "В метрике указан **1887 год**. На увеличенном фрагменте видна запись, "
                "а на полном скане — её место в книге.",
            ),
            "persons": ["I3"],
            "documents": ["D1"],
            "kind": "finding",
            "roots": ["I3"],
            "week_of": "2026-11-23",
            "visibility": "public",
        },
        {
            "id": "N3",
            "title": text("Question for Velesa", "Вопрос для Велесы"),
            "text": text(
                "Do you remember who kept the reading room keys?",
                "Помнишь, у кого хранились ключи от читальни?",
            ),
            "persons": ["I9", "I11"],
            "documents": ["D4"],
            "kind": "question",
            "readers": ["I11"],
            "visibility": "family",
        },
    ]
    records = {
        "manifest": {
            "schema_version": "1.10.0",
            "generated_at": "2026-11-30T12:00:00Z",
            "languages": ["en", "ru"],
            "roots": ["I3", "I8"],
        },
        "persons": persons,
        "families": families,
        "media": media,
        "documents": documents,
        "evidence": evidence,
        "narratives": narratives,
        "awards": [
            {
                "id": "A1",
                "name": text("Birch Ford teaching medal", "Медаль Берёзового Брода"),
                "image": emblem,
                "visibility": "public",
            }
        ],
    }
    site = {
        "title": text("The Testov and Zoravin family archive", "Архив семей Тестовых и Зоравиных"),
        "intro": text(
            "A fictional family archive. Explore the two branches, compare a register scan "
            "with its transcription, or follow an open research question. Lev Testov’s tree "
            "shows how a living relative appears to public visitors. The illustrated photos, "
            "records and people are all invented.",
            "Вымышленный семейный архив. Посмотрите две ветви, сравните скан записи с "
            "расшифровкой или проследите открытый исследовательский вопрос. На дереве "
            "Льва Тестова видно, как обозначен живой родственник в открытой версии. "
            "Все люди, документы и иллюстрации вымышлены.",
        ),
    }
    for name, data in records.items():
        write_json(bundle / f"{name}.json", data)
    write_json(root / "site.json", site)


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    write_bundle(parser.parse_args().output)
