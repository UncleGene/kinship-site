"""Formatting of dates, names and places for pages (R-13), from the translation catalogues.

Dates are rendered from their structured form and never gain precision they do not have:
a year stays a year. Julian dates show the as-written value and the Gregorian equivalent.
"""

from __future__ import annotations

import json
import re
from functools import cache
from importlib import resources
from typing import Any, NamedTuple

from markupsafe import Markup, escape


class Localized(NamedTuple):
    """A piece of record text and the language it is actually in."""

    text: str
    lang: str


class CatalogueError(LookupError):
    """A site language has no interface catalogue; the build must stop."""


@cache
def catalogue(lang: str) -> dict[str, Any]:
    """Interface strings for a language; a missing catalogue is an error (fail closed)."""
    path = resources.files("kinship") / "locales" / f"{lang}.json"
    if not path.is_file():
        raise CatalogueError(f"no interface catalogue for language {lang!r}")
    return json.loads(path.read_text(encoding="utf-8"))


def pick(text: dict[str, str], lang: str, order: list[str]) -> Localized:
    """The text in the page language, else in manifest order, else whatever there is."""
    for candidate in (lang, *order, *sorted(text)):
        if candidate in text:
            return Localized(text[candidate], candidate)
    raise ValueError("empty text")  # the schema requires at least one language


def _point(value: str, case: str, cat: dict[str, Any]) -> str:
    parts = value.split("-")
    if len(parts) == 1:
        return parts[0]
    months = cat["months"]
    if len(parts) == 2:
        return f"{months[case][int(parts[1]) - 1]} {parts[0]}"
    return f"{int(parts[2])} {months[cat['day_case']][int(parts[1]) - 1]} {parts[0]}"


def _needed(quality: str) -> tuple[str, ...]:
    """The bounds a date of this quality states."""
    return {"before": ("to",), "between": ("from", "to")}.get(quality, ("from",))


def _qualified(quality: str, bounds: dict[str, str], cat: dict[str, Any]) -> str | None:
    """Gregorian or Julian bounds under a quality; None when a needed bound is missing."""
    needed = _needed(quality)
    if not all(b in bounds for b in needed):
        return None
    rule = cat["date"][quality]
    return rule["pattern"].format(*(_point(bounds[b], rule["case"], cat) for b in needed))


def format_date(date: dict[str, Any], lang: str) -> str:
    if "quality" not in date:
        return date["text"]  # text-only date: shown as the source states it
    cat = catalogue(lang)
    quality = date["quality"]
    gregorian = _qualified(quality, date, cat)
    if gregorian is None:  # pragma: no cover - the schema requires the needed bounds
        return date["text"]
    if date.get("calendar") != "julian":
        return gregorian
    julian = _qualified(quality, date.get("julian", {}), cat)
    if julian is None:
        return cat["date"]["new_style"].format(gregorian)
    return cat["date"]["julian"].format(julian, gregorian)


def format_year(date: dict[str, Any], lang: str) -> str:
    """A date as its Gregorian year or year range, for the column beside a claim
    (ADR-060): "1912", "c. 1900", "1890–1895"; a text-only date as the source states it."""
    if "quality" not in date:
        return date["text"]
    quality = date["quality"]
    years = [date[b].split("-")[0] for b in _needed(quality)]
    if quality == "between" and years[0] == years[1]:
        quality, years = "exact", years[:1]
    return catalogue(lang)["year"][quality].format(*years)


def format_day(value: str, lang: str) -> str:
    """A calendar day, YYYY-MM-DD, as the language writes it ("2 November 2026")."""
    return _point(value, "", catalogue(lang))


def date_sort_key(date: dict[str, Any]) -> str:
    """The earliest possible Gregorian bound (R-13); dates without bounds sort last."""
    return date.get("from") or date.get("to") or "\uffff"


def format_name(name: dict[str, str]) -> str:
    return " ".join(name[k] for k in ("given", "patronymic", "surname") if k in name)


def format_place(
    place: dict[str, Any], lang: str, order: list[str]
) -> tuple[Localized, Localized | None]:
    """The historical name, and the modern name when there is one that differs."""
    name = pick(place["text"], lang, order)
    modern = pick(place["modern"], lang, order) if "modern" in place else None
    if modern is not None and modern.text == name.text:
        modern = None
    return name, modern


# Russian alphabet order (ё right after е); other characters keep code point order.
_RU = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
_COLLATE = str.maketrans({c: chr(0x0430 + i) for i, c in enumerate(_RU)})


def sort_key(text: str) -> tuple[str, str]:
    """Russian collation for Cyrillic, case-insensitive, ties broken by the original text."""
    return text.casefold().translate(_COLLATE), text


BOLD = re.compile(r"\*\*(.+?)\*\*", re.S)
DOCUMENT_REFERENCE = re.compile(r"\[([^\[\]\r\n]+)\]\(doc:([A-Za-z0-9][A-Za-z0-9_-]*)\)")
DOCUMENT_MARKER = re.compile(r"\(\s*doc\s*:")


def _inline_references(escaped: str, links: dict[str, str]) -> str:
    def render(match: re.Match[str]) -> str:
        label, doc = match.groups()
        # A label is plain text, including asterisks. Bold can wrap a whole link.
        label = label.replace("*", "&#42;")
        href = links.get(doc)
        return f'<a href="{escape(href)}">{label}</a>' if href else label

    return DOCUMENT_REFERENCE.sub(render, escaped)


def prose(text: str, document_links: dict[str, str] | None = None) -> Markup:
    """A narrative's light markup as HTML: paragraphs at blank lines, line breaks kept,
    **bold** strong, and optional document links. An empty map renders citation labels only.
    The text and the generated URLs are escaped before they become HTML."""

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    escaped = [str(escape(p)) for p in paragraphs]
    if document_links is not None:
        escaped = [_inline_references(p, document_links) for p in escaped]
    html = [BOLD.sub(r"<strong>\1</strong>", p).replace("\n", "<br>\n") for p in escaped]
    return Markup("\n".join(f"<p>{p}</p>" for p in html))


def plain(text: str, inline_documents: bool = False) -> str:
    """A narrative's text without its markup, for excerpts."""
    if inline_documents:
        escaped = _inline_references(str(escape(text)), {})
        return Markup(BOLD.sub(r"\1", escaped)).unescape()
    return BOLD.sub(r"\1", text)
