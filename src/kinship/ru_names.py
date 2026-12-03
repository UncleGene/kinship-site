"""Russian naming rules for `kinship import gedcom` (R-22, ADR-066), used only when the config
asks for `transliterate`, `infer_surnames`, `feminine_surnames`, `surname_bases` or
`split_patronymics`.

Simplified BGN/PCGN transliteration; Russian surname gender forms (only unambiguous endings
change, uncertain forms stay empty); surnames inferred from the father or from all of a
father's children; the feminine form for women whose surname was entered in the masculine
form; one spelling per family name (contract 0.6.0 `surname_base`).
"""

from __future__ import annotations

import collections
import re
from typing import Any

Person = dict[str, Any]

RU_LATIN = dict(
    zip(
        "абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
        [
            "a", "b", "v", "g", "d", "e", "yo", "zh", "z", "i", "y", "k", "l", "m", "n", "o",
            "p", "r", "s", "t", "u", "f", "kh", "ts", "ch", "sh", "shch", "", "y", "", "e",
            "yu", "ya",
        ],
        strict=True,
    )
)  # fmt: skip
NAME_PARTS = ("given", "patronymic", "surname")
CYRILLIC = re.compile("[А-Яа-яЁё]")
# modern forms only: old-style ones (Лейбов, Хаимова) look like surnames or given names
PATRONYMIC = re.compile(r"^[А-ЯЁ][а-яё]{2,}(ич|овна|евна|ична)$")
# Only unambiguous pairs change with gender, on a stem of at least three letters (Лев stays).
# Cyrillic -ин/-ын gives -ина/-ына for a woman, never back (Калина is also a man's surname);
# Latin -in, adjectival forms and other surnames (-ич, -ман) never change.
GENDER_PAIRS = [
    ("ский", "ская"),
    ("цкий", "цкая"),
    ("ов", "ова"),
    ("ев", "ева"),
    ("ёв", "ёва"),
    ("skiy", "skaya"),
    ("sky", "skaya"),
    ("ov", "ova"),
    ("ev", "eva"),
]
AMBIGUOUS = re.compile(r"(ин|ын|ина|ына|ой|ый|ий|ая|in|yn|ina|yna|oy|iy|aya)$")


class NameRuleError(ValueError):
    """A naming option the module cannot apply."""


def translit_ru(text: str) -> str:
    """Russian -> Latin, simplified BGN/PCGN without diacritics (х kh, ц ts, щ shch, ё yo;
    ъ and ь dropped; no initial 'ye'). Case follows the source; an all-capitals word stays
    capitals."""

    def word(w: str) -> str:
        out = []
        for ch in w:
            lo = ch.lower()
            if lo not in RU_LATIN:
                out.append(ch)
                continue
            t = RU_LATIN[lo]
            out.append(t.capitalize() if ch != lo else t)
        r = "".join(out)
        return r.upper() if len(w) > 1 and w.isupper() else r

    return re.sub(r"\w+", lambda m: word(m.group(0)), text)


def surname_for(surname: str, sex: str, from_sex: str) -> str | None:
    """The family surname of a person of `from_sex` in the form for `sex`; None when
    unknowable."""
    if sex == from_sex and sex in ("male", "female"):
        return surname
    if re.search(r"(ин|ын)$", surname) and from_sex == "male" and sex == "female":
        if len(surname) - 2 >= 3:
            return surname + "а"
    for m, f in GENDER_PAIRS:
        for have in (f, m):
            if surname.endswith(have) and len(surname) - len(have) >= 3:
                base = surname[: -len(have)]
                if sex == "male":
                    return base + m
                if sex == "female":
                    return base + f
                return None
    if AMBIGUOUS.search(surname):
        return None
    return surname


def feminine_surnames(persons: list[Person], langs: list[str]) -> list[str]:
    """A woman's surname written in the masculine form (a common tree-entry slip) is shown in
    the feminine form in these languages, for every name type. Returns the ids changed."""
    changed = []
    for p in persons:
        if p["sex"] != "female":
            continue
        for n in p["names"]:
            s = n.get("surname")
            if n["lang"] in langs and s:
                f = surname_for(s, "female", "male")
                if f and f != s and not re.search(r"(а|ая)$", s):
                    n["surname"] = f
                    changed.append(p["id"])
    return sorted(set(changed))


def _masculine(surname: str, sex: str) -> list[str]:
    """The masculine forms of a woman's unambiguous feminine surname, else as written."""
    if sex == "female":
        forms = [
            surname[: -len(f)] + m
            for m, f in GENDER_PAIRS
            if surname.endswith(f) and len(surname) - len(f) >= 3
        ]
        if forms:
            return forms
    return [surname]


def _family_key(surname: str) -> str:
    """Spellings of one family name fold to one key: case, ё/е, Latin -sky/-skiy/-skii/-ski,
    and a y-glide after a vowel (Pelyayev/Pelyaev). Nothing else."""
    k = surname.casefold().replace("ё", "е")
    k = re.sub(r"(skiy|skii|sky|ski)$", "sky", k)
    return re.sub(r"([aeiou])y([ae])", r"\1\2", k)


def surname_bases(
    persons: list[Person], langs: list[str]
) -> tuple[list[str], dict[str, dict[str, list[str]]]]:
    """names[].surname_base: one spelling per family name and language, the masculine form
    most men write, else the most frequent masculine form (ties: first seen). Every name of
    the family written otherwise, men's included, gets it unless a base is already set;
    ambiguous feminine endings are left alone. Returns (ids changed, {lang: {spelling:
    [other spellings]}} for families with more than one spelling)."""
    men: collections.Counter[Any] = collections.Counter()
    every: collections.Counter[Any] = collections.Counter()
    order: dict[Any, int] = {}
    entries = []
    for p in persons:
        for n in p["names"]:
            s = n.get("surname")
            if n["lang"] not in langs or not s:
                continue
            forms = _masculine(s, p["sex"])
            if p["sex"] == "female" and forms == [s] and AMBIGUOUS.search(s):
                continue
            entries.append((p, n, forms))
            for f in forms:
                key = (n["lang"], _family_key(f))
                order.setdefault((key, f), len(order))
                every[(key, f)] += 1
                if p["sex"] == "male":
                    men[(key, f)] += 1
    spelling: dict[Any, str] = {}
    for key, f in sorted(every, key=lambda kf: (-men[kf], -every[kf], order[kf])):
        spelling.setdefault(key, f)
    changed, families = [], {}
    for p, n, forms in entries:
        base = spelling[(n["lang"], _family_key(forms[0]))]
        if n["surname"] != base:
            family = families.setdefault(n["lang"], {}).setdefault(base, set())
            if forms[0] != base:
                family.add(forms[0])
            if not n.get("surname_base"):
                n["surname_base"] = base
                changed.append(p["id"])
    listed = {lang: {b: sorted(v) for b, v in fs.items() if v} for lang, fs in families.items()}
    return sorted(set(changed)), {lang: fs for lang, fs in listed.items() if fs}


def infer_surnames(
    persons: list[Person],
    parents: dict[str, list[str]],
    children: dict[str, list[str]],
    rules: list[str],
) -> list[str]:
    """Missing birth surnames from close relatives, per language: `father_to_child` (the
    father's surname in the child's gender form), `children_to_father` (the surname all a
    father's children share). Repeats until nothing changes, so a chain reaches grandparents;
    never from a mother or a husband; never over an existing birth surname; nothing when the
    gender form is uncertain. Returns filled ids."""
    by = {p["id"]: p for p in persons}

    def births(p: Person, lang: str) -> list[dict[str, Any]]:
        return [n for n in p["names"] if n["type"] == "birth" and n["lang"] == lang]

    def surname(p: Person, lang: str) -> str | None:
        return next((n["surname"] for n in births(p, lang) if "surname" in n), None)

    langs = sorted({n["lang"] for p in persons for n in p["names"]}, key=lambda x: x != "ru")
    filled: set[str] = set()
    changed = True
    while changed:
        changed = False
        for p in persons:
            for lang in langs:
                if surname(p, lang) or not births(p, lang):
                    continue
                cand: set[str | None] = set()
                if "father_to_child" in rules:
                    for f in parents.get(p["id"], []):
                        if f in by and by[f]["sex"] == "male" and surname(by[f], lang):
                            cand.add(surname_for(surname(by[f], lang), p["sex"], "male"))
                if not cand and "children_to_father" in rules and p["sex"] == "male":
                    ks = [
                        by[k] for k in children.get(p["id"], []) if k in by and surname(by[k], lang)
                    ]
                    cand = {surname_for(surname(k, lang), "male", k["sex"]) for k in ks}
                ru = surname(p, "ru")
                if (not cand or None in cand) and lang != "ru" and ru and p["id"] in filled:
                    cand = {translit_ru(ru)}  # the Russian form decided it
                if len(cand) == 1 and None not in cand:
                    births(p, lang)[0]["surname"] = cand.pop()
                    filled.add(p["id"])
                    changed = True
    return sorted(filled)


def split_patronymics(persons: list[Person], langs: list[str]) -> list[str]:
    """A modern patronymic written after the given name ('Иван Петрович'; GEDCOM has no
    patronymic part) moves to `patronymic` when the name has none. Returns the changed ids."""
    changed = []
    for p in persons:
        for n in p["names"]:
            w = n.get("given", "").split()
            if (
                n["lang"] in langs
                and "patronymic" not in n
                and len(w) >= 2
                and PATRONYMIC.match(w[-1])
            ):
                n["given"], n["patronymic"] = " ".join(w[:-1]), w[-1]
                if p["id"] not in changed:
                    changed.append(p["id"])
    return changed


def add_transliterations(persons: list[Person], src: str, dst: str) -> int:
    """Every name type a person has in `src` gets a `dst` name: a transliterated copy where
    `dst` lacks that type. A `dst` name written in Cyrillic moves to `src` and is replaced by
    its transliteration; `dst` names in `dst` script stay. Returns the persons changed."""
    if (src, dst) != ("ru", "en"):
        raise NameRuleError("transliterate: only ru -> en is supported")

    def tr(x: dict[str, Any], lang: str) -> dict[str, Any]:
        return dict(x, lang=lang, **{k: translit_ru(x[k]) for k in NAME_PARTS if k in x})

    count = 0
    for p in persons:
        names, changed = [], False
        for x in p["names"]:
            if x["lang"] == dst and any(CYRILLIC.search(x.get(k, "")) for k in NAME_PARTS):
                names += [dict(x, lang=src), tr(x, dst)]
                changed = True
            else:
                names.append(x)
        have = {x["type"] for x in names if x["lang"] == dst}
        for x in [x for x in names if x["lang"] == src]:
            if x["type"] not in have:
                names.append(tr(x, dst))
                have.add(x["type"])
                changed = True
        if changed:
            p["names"] = names
            count += 1
    return count
