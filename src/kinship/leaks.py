"""The leak scanner: the second privacy layer, independent of the public filter (R-04).

It reads every public output file and its path, and fails on any ID of a non-public
record or any full name of a non-public person, taken from the bundle's own visibility
rather than from the filter's result. Names of acknowledged namesake pairs are exempt for
exactly the names the two persons share (ADR-010).
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

from kinship import icon
from kinship.media import IMAGE_TYPES
from kinship.names import fold, full_names
from kinship.public import withhold
from kinship.validate import Bundle, public_award_events

TEXT = {".html", ".xml", ".txt", ".json", ".js", ".css"}
MEDIA = {f".{ext}" for _, ext in IMAGE_TYPES.values()} | {".pdf"}  # stripped (R-05)
ID_EDGE = "A-Za-z0-9_-"  # characters of the bundle ID pattern


class LeakError(Exception):
    """Public output contains something non-public; nothing was written."""

    def __init__(self, findings: list[str]):
        self.findings = findings
        super().__init__(
            "leak scanner found non-public data in public output:\n"
            + "\n".join(f"  {f}" for f in findings)
        )


def _pattern(words: list[str], edge: str) -> re.Pattern[str] | None:
    if not words:
        return None
    alternatives = "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))
    return re.compile(f"(?<![{edge}])(?:{alternatives})(?![{edge}])")


def _secrets(bundle: Bundle, placeholders: frozenset[str]):
    """Non-public IDs and folded names, each mapped to its record; and the exempt pairs.
    Persons the public part withholds count as non-public (ADR-050)."""
    bundle = withhold(bundle)
    ids: dict[str, str] = {}
    for kind in ("persons", "families", "documents", "claims", "narratives"):
        for record in getattr(bundle, kind):
            if record["visibility"] != "public":
                ids[record["id"]] = record["id"]
    for record in bundle.media:
        if record["visibility"] != "public":
            ids[record["sha256"]] = f"media {record['sha256']}"
    for placeholder in placeholders:
        ids.pop(placeholder, None)

    persons = {p["id"]: p for p in bundle.persons}
    names: dict[str, set[str]] = {}
    exempt = []
    for person in bundle.persons:
        if person["visibility"] == "public":
            continue
        shared = set()
        for other in person.get("shares_name_with", []):
            shared |= full_names(person) & full_names(persons[other])
            exempt.append((person["id"], other))
        for name in full_names(person) - shared:
            names.setdefault(name, set()).add(person["id"])
    # ADR-067: a family-only award's name, and one only withheld persons hold, like other
    # family-only text
    used = {e["award"] for e in public_award_events(bundle.persons)}
    for award in bundle.awards:
        if award["visibility"] != "public" or award["id"] not in used:
            for text in award["name"].values():
                names.setdefault(fold(text), set()).add(f"award {award['id']}")
    return ids, names, exempt


def _texts(path: Path, rel: str) -> list[str]:
    """What to search in one public file: its path, and for text files the content with
    entities decoded, both as written (attributes included) and with tags removed."""
    if path.suffix in MEDIA and rel.startswith("media/"):
        return [rel]
    # the site icon is drawn from code; only its exact bytes pass unscanned
    if rel in icon.NAMES and path.suffix not in TEXT and path.read_bytes() == icon.files()[rel]:
        return [rel]
    if path.suffix not in TEXT:
        raise LeakError([f"{rel}: cannot scan files of this type"])
    content = path.read_text(encoding="utf-8")
    if path.suffix == ".json":  # decoded, so \u escapes cannot hide a name or ID
        try:
            decoded = json.loads(content)
        except json.JSONDecodeError as exc:
            raise LeakError([f"{rel}: cannot scan invalid JSON ({exc})"]) from exc
        return [rel, content, json.dumps(decoded, ensure_ascii=False)]
    content = html.unescape(content)
    return [rel, content, re.sub(r"<[^>]*>", " ", content)]


def scan(
    site: Path, bundle: Bundle, placeholders: frozenset[str], protected: str = "/family/"
) -> list[tuple[str, str]]:
    """Scan every file outside the protected prefix; raise LeakError listing every finding.

    Returns the exempt namesake pairs (non-public ID, public ID) for the build to report.
    """
    ids, names, exempt = _secrets(bundle, placeholders)
    id_pattern = _pattern(list(ids), ID_EDGE)
    name_pattern = _pattern(list(names), r"\w")
    findings = []
    for path in sorted(p for p in site.rglob("*") if p.is_file()):
        rel = path.relative_to(site).as_posix()
        if ("/" + rel).startswith(protected):
            continue
        found = set()
        for text in _texts(path, rel):
            if id_pattern:
                found |= {(m, ids[m]) for m in id_pattern.findall(text)}
            if name_pattern:
                for m in name_pattern.findall(fold(text)):
                    found |= {(m, record) for record in names[m]}
        findings += [f"{rel}: {m!r} (record {record})" for m, record in sorted(found)]
    if findings:
        raise LeakError(findings)
    return sorted(exempt)
