"""Load a data bundle and the site configuration and validate them (R-01, R-02, R-13).

Validation fails closed: any schema violation, unknown visibility, dangling reference,
file mismatch or broken crop raises BundleError and nothing downstream runs.
"""

from __future__ import annotations

import calendar
import datetime
import hashlib
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, ValidationError, validators

from kinship.fmt import DOCUMENT_MARKER, DOCUMENT_REFERENCE, CatalogueError, catalogue
from kinship.names import full_names

ACCEPTED_MAJORS = (1,)
CONTRACT_VERSION = "1.14.0"  # what this release writes (`kinship import gedcom`, ADR-066)
# Contract 1.0.0 is the 0.6.0 format declared stable (ADR-037); 1.x only adds optional fields
# (1.1.0: ADR-044; 1.2.0: ADR-046, ADR-047; 1.3.0: narrative markup, ADR-051;
# 1.4.0: document type and principals, ADR-052; 1.5.0: claim date, ADR-060;
# 1.6.0: photo and headstone document types, ADR-064; 1.7.0: claim links, ADR-065;
# 1.8.0: claim arguments, ADR-068; 1.9.0: award facts with credited images, ADR-067;
# 1.10.0: uncertain persons, ADR-070; 1.11.0: nickname name type; 1.12.0: claim kind,
# depends_on and accepted, event kind, claim text markup; 1.13.0: inline document references;
# 1.14.0: document relevance, ADR-072).

REQUIRED_FILES = ("persons.json", "families.json", "media.json")
OPTIONAL_FILES = ("documents.json", "evidence.json", "narratives.json", "awards.json")
SCHEMA_DEFS = {
    "manifest.json": "manifest",
    "persons.json": "persons",
    "families.json": "families",
    "media.json": "media",
    "documents.json": "documents",
    "evidence.json": "evidence",
    "narratives.json": "narratives",
    "awards.json": "awards",
}
COUNT_KEYS = {
    "persons": "persons.json",
    "families": "families.json",
    "media": "media.json",
    "documents": "documents.json",
    "claims": "evidence.json",
    "narratives": "narratives.json",
    "awards": "awards.json",
}
VISIBILITY = ("public", "family")
SEMVER = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(-[0-9A-Za-z.-]+)?")


def _strict_regex(pattern: str) -> re.Pattern[str]:
    """Compile a schema pattern so a trailing `$` means end of string.

    The schema keeps ECMA-262 patterns for portability; in Python `$` also matches before
    a trailing newline, which would let "public\\n" pass as "public" (R-02).
    """
    if pattern.endswith("$") and not pattern.endswith("\\$"):
        pattern = pattern[:-1] + r"\Z"
    return re.compile(pattern)


def _pattern(validator, pattern, instance, schema):  # jsonschema keyword signature
    if validator.is_type(instance, "string") and not _strict_regex(pattern).search(instance):
        yield ValidationError(f"{instance!r} does not match {pattern!r}")


StrictValidator = validators.extend(Draft202012Validator, {"pattern": _pattern})


@dataclass(frozen=True)
class Issue:
    file: str
    message: str
    record: str | None = None
    path: str = ""

    def __str__(self) -> str:
        where = self.file
        if self.record is not None:
            where += f" [{self.record}]"
        if self.path:
            where += f" {self.path}"
        return f"{where}: {self.message}"


class BundleError(Exception):
    def __init__(self, issues: list[Issue]):
        self.issues = issues
        super().__init__("\n".join(str(i) for i in issues))


@dataclass
class Bundle:
    root: Path
    manifest: dict[str, Any]
    persons: list[dict[str, Any]]
    families: list[dict[str, Any]]
    media: list[dict[str, Any]]
    documents: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    narratives: list[dict[str, Any]] = field(default_factory=list)
    awards: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)

    @property
    def schema_version(self) -> str:
        return self.manifest["schema_version"]


def _schema() -> dict[str, Any]:
    text = resources.files("kinship").joinpath("schema/bundle-v1.schema.json").read_text("utf-8")
    return json.loads(text)


def _record_label(file: str, data: Any, path: list[Any]) -> str | None:
    if file == "manifest.json" or not path or not isinstance(data, list):
        return None
    index = path[0]
    if not isinstance(index, int) or index >= len(data) or not isinstance(data[index], dict):
        return None
    record = data[index]
    if "id" in record:
        return str(record["id"])
    if "sha256" in record:
        return str(record["sha256"])[:12]
    return f"#{index}"


def _pointer(parts: list[Any]) -> str:
    return "".join(f"/{p}" for p in parts)


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r}")
        result[key] = value
    return result


def _read_json(root: Path, name: str, issues: list[Issue]) -> Any:
    path = root / name
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text("utf-8"), object_pairs_hook=_no_duplicate_keys)
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
        issues.append(Issue(name, f"invalid JSON: {exc}"))
    except OSError as exc:
        issues.append(Issue(name, f"cannot read: {exc.strerror or exc}"))
    return None


def _check_version(manifest: Any) -> list[Issue]:
    version = manifest.get("schema_version") if isinstance(manifest, dict) else None
    if not isinstance(version, str) or not SEMVER.fullmatch(version):
        return [
            Issue("manifest.json", f"{version!r} is not a semantic version", path="/schema_version")
        ]
    major = int(version.split(".")[0])
    if major == 0:
        return [
            Issue(
                "manifest.json",
                f"schema_version {version} predates contract 1.0.0 (ADR-037); a 0.6 bundle needs "
                "only its schema_version set to 1.0.0, an older one must be exported again",
                path="/schema_version",
            )
        ]
    if major not in ACCEPTED_MAJORS:
        accepted = ", ".join(str(m) for m in ACCEPTED_MAJORS)
        return [
            Issue(
                "manifest.json",
                f"schema_version {version} is not supported; accepted major versions: {accepted}",
                path="/schema_version",
            )
        ]
    return []


def _schema_issues(
    schema: dict[str, Any], file: str, data: Any, definition: str | None = None
) -> list[Issue]:
    definition = definition or SCHEMA_DEFS[file]
    validator = StrictValidator({**schema, "$ref": f"#/$defs/{definition}"})
    issues = []
    for error in sorted(validator.iter_errors(data), key=lambda e: list(map(str, e.absolute_path))):
        path = list(error.absolute_path)
        issues.append(Issue(file, error.message, _record_label(file, data, path), _pointer(path)))
    return issues


def _real_day(value: str, julian: bool) -> bool:
    """A full YYYY-MM-DD exists in its calendar (Julian allows 29 Feb in every 4th year)."""
    year, month, day = (int(x) for x in value.split("-"))
    if julian and month == 2 and day == 29:
        return year % 4 == 0
    try:
        datetime.date(year, month, day)
    except ValueError:
        return False
    return True


def _date_bounds(value: str) -> tuple[str, str]:
    """Earliest and latest full dates covered by a partial date."""
    parts = value.split("-")
    year = int(parts[0])
    if len(parts) == 1:
        return f"{year:04d}-01-01", f"{year:04d}-12-31"
    month = int(parts[1])
    if len(parts) == 2:
        last = calendar.monthrange(year, month)[1]
        return f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{last:02d}"
    return value, value


def _dates(file: str, records: list[dict[str, Any]]) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """Yield (record label, JSON path, date) for every date in a file's records."""
    for i, record in enumerate(records):
        label = str(record.get("id") or record.get("sha256", "")[:12])
        if "date" in record:
            yield label, f"/{i}/date", record["date"]
        for j, event in enumerate(record.get("events", [])):
            if "date" in event:
                yield label, f"/{i}/events/{j}/date", event["date"]


def _date_issues(file: str, label: str, path: str, date: dict[str, Any]) -> list[Issue]:
    issues = []
    for scope, values in (("", date), ("julian ", date.get("julian", {}))):
        start, end = values.get("from"), values.get("to")
        for value in (start, end):
            if value and len(value) == 10 and not _real_day(value, julian=bool(scope)):
                issues.append(Issue(file, f"{scope}date {value} does not exist", label, path))
                return issues
        if start and end and _date_bounds(start)[0] > _date_bounds(end)[1]:
            issues.append(Issue(file, f"{scope}from {start} is after to {end}", label, path))
    return issues


def _day_issues(data: dict[str, Any]) -> list[Issue]:
    """ADR-044: found_on and week_of are calendar days, and week_of is a Monday."""
    issues = []
    for file in COUNT_KEYS.values():
        for i, record in enumerate(data[file]):
            label = str(record.get("id") or record["sha256"][:12])
            for name in ("found_on", "week_of"):
                if name not in record:
                    continue
                path = f"/{i}/{name}"
                try:
                    day = datetime.date.fromisoformat(record[name])
                except ValueError:
                    issues.append(Issue(file, f"{name} is not a calendar day", label, path))
                    continue
                if name == "week_of" and day.weekday() != 0:
                    issues.append(Issue(file, "week_of is not a Monday", label, path))
    return issues


def _inline_document_issues(
    narrative: dict[str, Any], index: int, documents: dict[str, str]
) -> Iterator[Issue]:
    if narrative.get("kind", "finding") != "finding":
        yield Issue(
            "narratives.json",
            "inline document references are supported on findings only",
            narrative["id"],
            f"/{index}/inline_documents",
        )
    for lang, text in narrative["text"].items():
        path = f"/{index}/text/{lang}"
        citations = DOCUMENT_REFERENCE.findall(text)
        if DOCUMENT_MARKER.search(DOCUMENT_REFERENCE.sub("[citation]", text)):
            yield Issue(
                "narratives.json", "invalid inline document reference", narrative["id"], path
            )
        for label, doc in citations:
            if not label.strip():
                problem = "invalid inline document reference: empty label"
            elif doc not in documents:
                problem = f"unknown inline document {doc}"
            elif doc not in narrative["documents"]:
                problem = f"inline document {doc} is not listed in documents"
            elif narrative["visibility"] == "public" and documents[doc] == "family":
                problem = f"a public finding cites family-only document {doc}"
            else:
                continue
            yield Issue("narratives.json", problem, narrative["id"], path)


def _semantic_issues(data: dict[str, Any]) -> list[Issue]:
    issues: list[Issue] = []
    manifest = data["manifest.json"]
    ids: dict[str, set[str]] = {}
    for file, key in (
        ("persons.json", "id"),
        ("families.json", "id"),
        ("media.json", "sha256"),
        ("documents.json", "id"),
        ("evidence.json", "id"),
        ("narratives.json", "id"),
        ("awards.json", "id"),
    ):
        seen: set[str] = set()
        for record in data[file]:
            value = record[key]
            if value in seen:
                issues.append(Issue(file, f"duplicate {key} {value}", str(value)[:64]))
            seen.add(value)
        ids[file] = seen

    def visibility(file: str, label: str, path: str, value: str) -> None:
        # Exact comparison, independent of the schema pattern (fail closed, R-02).
        if value not in VISIBILITY:
            issues.append(Issue(file, f"visibility {value!r} is not public or family", label, path))

    def refs(file: str, label: str, path: str, values: list[str], target: str, what: str) -> None:
        for k, value in enumerate(values):
            if value not in ids[target]:
                issues.append(Issue(file, f"unknown {what} {value}", label, f"{path}/{k}"))

    for i, p in enumerate(data["persons.json"]):
        visibility("persons.json", p["id"], f"/{i}/visibility", p["visibility"])
    persons = {p["id"]: p for p in data["persons.json"]}
    for i, p in enumerate(data["persons.json"]):
        issues.extend(_namesake_issues(p, i, persons))
    for i, f in enumerate(data["families.json"]):
        visibility("families.json", f["id"], f"/{i}/visibility", f["visibility"])
        refs("families.json", f["id"], f"/{i}/partners", f["partners"], "persons.json", "person")
        refs("families.json", f["id"], f"/{i}/children", f["children"], "persons.json", "person")
    media = {m["sha256"]: m for m in data["media.json"]}
    pages = {sha for d in data.get("documents.json", []) for sha in d["media"]}
    for i, m in enumerate(data["media.json"]):
        label = m["sha256"][:12]
        visibility("media.json", label, f"/{i}/visibility", m["visibility"])
        for k, d in enumerate(m.get("depicted", [])):
            path = f"/{i}/depicted/{k}"
            visibility("media.json", label, f"{path}/visibility", d["visibility"])
            refs("media.json", label, path, [d["person_id"]], "persons.json", "person")
        # ADR-033: a crop is cut from another item of the same kind that is no crop; a public
        # crop needs a public original (the original is shown wherever the crop is).
        # ADR-069: a document-kind crop is an excerpt, its original a document page.
        if "crop_of" in m:
            original = media.get(m["crop_of"])
            path = f"/{i}/crop_of"
            if original is None or m["crop_of"] == m["sha256"]:
                issues.append(
                    Issue(
                        "media.json",
                        f"crop_of {m['crop_of']} names no other media item",
                        label,
                        path,
                    )
                )
            elif m["kind"] != original["kind"]:
                issues.append(
                    Issue("media.json", "a crop and its original differ in kind", label, path)
                )
            elif m["kind"] == "document" and m["crop_of"] not in pages:
                issues.append(
                    Issue("media.json", "an excerpt's original is no document page", label, path)
                )
            elif "crop_of" in original:
                issues.append(Issue("media.json", "the original is itself a crop", label, path))
            elif m["visibility"] == "public" and original["visibility"] != "public":
                issues.append(
                    Issue("media.json", "a public crop of a non-public original", label, path)
                )
    for i, d in enumerate(data["documents.json"]):
        visibility("documents.json", d["id"], f"/{i}/visibility", d["visibility"])
        refs("documents.json", d["id"], f"/{i}/media", d["media"], "media.json", "media")
        refs("documents.json", d["id"], f"/{i}/persons", d["persons"], "persons.json", "person")
    for i, c in enumerate(data["evidence.json"]):
        visibility("evidence.json", c["id"], f"/{i}/visibility", c["visibility"])
        refs("evidence.json", c["id"], f"/{i}/persons", c["persons"], "persons.json", "person")
        refs(
            "evidence.json",
            c["id"],
            f"/{i}/documents",
            c["documents"],
            "documents.json",
            "document",
        )
        for g, group in enumerate(c.get("independence_groups", [])):
            path = f"/{i}/independence_groups/{g}"
            refs("evidence.json", c["id"], path, group, "documents.json", "document")
        # ADR-028: a claim's subject is among its own persons.
        for k, subject in enumerate(c.get("subject", [])):
            if subject not in c["persons"]:
                message = f"subject {subject} is not among the claim's persons"
                issues.append(Issue("evidence.json", message, c["id"], f"/{i}/subject/{k}"))
        # contract 1.12.0: a derived claim rests on other claims of the bundle.
        depends = c.get("depends_on", [])
        refs("evidence.json", c["id"], f"/{i}/depends_on", depends, "evidence.json", "claim")
        if c["id"] in depends:
            message = "a claim cannot depend on itself"
            issues.append(Issue("evidence.json", message, c["id"], f"/{i}/depends_on"))
    document_visibility = {d["id"]: d["visibility"] for d in data["documents.json"]}
    for i, n in enumerate(data["narratives.json"]):
        visibility("narratives.json", n["id"], f"/{i}/visibility", n["visibility"])
        refs("narratives.json", n["id"], f"/{i}/persons", n["persons"], "persons.json", "person")
        refs(
            "narratives.json",
            n["id"],
            f"/{i}/documents",
            n["documents"],
            "documents.json",
            "document",
        )
        path = f"/{i}/readers"
        refs("narratives.json", n["id"], path, n.get("readers", []), "persons.json", "person")
        if n.get("inline_documents"):
            issues.extend(_inline_document_issues(n, i, document_visibility))
    # ADR-044: a public text stands in for a family original on public pages only.
    narratives = {n["id"]: n for n in data["narratives.json"]}
    for i, n in enumerate(data["narratives.json"]):
        if "public_version_of" not in n:
            continue
        original = narratives.get(n["public_version_of"])
        problem = (
            f"public_version_of {n['public_version_of']} names no other narrative"
            if original is None or original is n
            else "a public version must be public"
            if n["visibility"] != "public"
            else "the original of a public version must be family"
            if original["visibility"] != "family"
            else None
        )
        if problem:
            issues.append(Issue("narratives.json", problem, n["id"], f"/{i}/public_version_of"))

    issues.extend(_root_issues(data, ids["persons.json"]))
    issues.extend(_award_issues(data))
    issues.extend(_certainty_issues(data))
    issues.extend(_version_issues(data))
    issues.extend(_event_type_issues(manifest["languages"], data))
    issues.extend(_day_issues(data))

    for file in ("persons.json", "families.json", "media.json", "documents.json"):
        for label, path, date in _dates(file, data[file]):
            issues.extend(_date_issues(file, label, path, date))

    for key, count in manifest.get("counts", {}).items():
        actual = len(data[COUNT_KEYS[key]])
        if count != actual:
            issues.append(
                Issue(
                    "manifest.json",
                    f"counts.{key} is {count} but {COUNT_KEYS[key]} has {actual}",
                    path=f"/counts/{key}",
                )
            )
    return issues


def _root_issues(data: dict[str, Any], person_ids: set[str]) -> list[Issue]:
    """ADR-046: roots are bundle persons and no two are blood relatives (one an ancestor of
    the other, or both descended from one person); spouses may be. A narrative's roots are
    among them."""
    roots = data["manifest.json"].get("roots", [])
    issues = [
        Issue("manifest.json", f"unknown person {r}", path=f"/roots/{k}")
        for k, r in enumerate(roots)
        if r not in person_ids
    ]
    for i, n in enumerate(data["narratives.json"]):
        for k, r in enumerate(n.get("roots", [])):
            if r not in roots:
                message = f"root {r} is not in manifest.roots"
                issues.append(Issue("narratives.json", message, n["id"], f"/{i}/roots/{k}"))
    parents: dict[str, set[str]] = {}
    for f in data["families.json"]:
        for child in f["children"]:
            parents.setdefault(child, set()).update(f["partners"])

    def line(pid: str) -> set[str]:  # the person and every ancestor
        seen, todo = {pid}, [pid]
        while todo:
            for parent in parents.get(todo.pop(), ()):
                if parent not in seen:
                    seen.add(parent)
                    todo.append(parent)
        return seen

    lines = [line(r) for r in roots]
    for a in range(len(roots)):
        for b in range(a + 1, len(roots)):
            if lines[a] & lines[b]:
                message = f"roots {roots[a]} and {roots[b]} are blood relatives"
                issues.append(Issue("manifest.json", message, path="/roots"))
    return issues


def _certainty_issues(data: dict[str, Any]) -> list[Issue]:
    """ADR-070: an uncertain person (a lead, a candidate or of unresolved kinship) is in no
    family, so the tree never draws an unproven link as a fact."""
    in_family = {pid for f in data["families.json"] for pid in (*f["partners"], *f["children"])}
    return [
        Issue(
            "persons.json",
            f"certainty {p['certainty']} is allowed only on a person in no family",
            p["id"],
            f"/{i}/certainty",
        )
        for i, p in enumerate(data["persons.json"])
        if "certainty" in p and p["id"] in in_family
    ]


def _version_issues(data: dict[str, Any]) -> list[Issue]:
    """ADR-047: an alternative follows an event of its type that it is another version of,
    and is never conflicting itself; the conflicting versions of one event follow one
    another (alternatives may sit between them)."""
    issues = []
    for file in ("persons.json", "families.json"):
        for i, record in enumerate(data[file]):
            seen: set[str] = set()
            disputed: set[str] = set()
            prev: dict[str, Any] | None = None  # the last event that is no alternative
            for j, event in enumerate(record.get("events", [])):
                path = f"/{i}/events/{j}"
                if not event.get("alternative"):
                    kind = event["type"]
                    if event.get("status") == "conflicting":
                        joined = prev is not None and prev["type"] == kind
                        if kind in disputed and not (
                            joined and prev.get("status") == "conflicting"
                        ):
                            message = (
                                f"the conflicting versions of a {kind} event "
                                + "must follow one another"
                            )
                            issues.append(Issue(file, message, record["id"], path))
                        disputed.add(kind)
                    seen.add(kind)
                    prev = event
                elif event["type"] not in seen:
                    message = f"alternative {event['type']} comes before any {event['type']} event"
                    issues.append(Issue(file, message, record["id"], path))
                elif event.get("status") == "conflicting":
                    message = "an alternative cannot be conflicting"
                    issues.append(Issue(file, message, record["id"], path))
    return issues


EMBLEM_TYPES = ("image/png", "image/jpeg")  # what the media pipeline re-encodes (ADR-067)


def public_award_events(persons: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    """Award events the public part may show: on a public person and no alternative
    (ADR-067; alternatives are family-only, ADR-047)."""
    for p in persons:
        if p["visibility"] == "public":
            for e in p.get("events", []):
                if e["type"] == "award" and not e.get("alternative"):
                    yield e


def _award_issues(data: dict[str, Any]) -> list[Issue]:
    """Award facts, the award list and emblems (contract 1.9.0, ADR-067): every reference
    resolves, and visibility is written as the use decides, failing closed (ADR-002): an
    entry or emblem is public exactly when a public award event uses it."""
    issues: list[Issue] = []
    awards = {a["id"]: a for a in data["awards.json"]}
    media = {m["sha256"]: m for m in data["media.json"]}
    for file in ("persons.json", "families.json"):
        for i, record in enumerate(data[file]):
            for j, e in enumerate(record.get("events", [])):
                path, label = f"/{i}/events/{j}", record["id"]
                if file == "families.json" and (e["type"] == "award" or "award" in e):
                    issues.append(Issue(file, "an award is a person's event", label, path))
                elif e["type"] == "award" and "award" not in e:
                    issues.append(Issue(file, "an award event names no award", label, path))
                elif "award" in e and e["type"] != "award":
                    issues.append(Issue(file, "award on an event not of type award", label, path))
                elif "award" in e and e["award"] not in awards:
                    message = f"unknown award {e['award']}"
                    issues.append(Issue(file, message, label, f"{path}/award"))
                if "note" in e and "award" not in e:
                    issues.append(Issue(file, "a note on an event with no award", label, path))
    for i, m in enumerate(data["media.json"]):
        label = m["sha256"][:12]
        if m["kind"] != "emblem":
            continue
        if "credit" not in m:
            issues.append(Issue("media.json", "an emblem needs a credit", label, f"/{i}"))
        if "depicted" in m:
            issues.append(Issue("media.json", "an emblem depicts no one", label, f"/{i}/depicted"))
        if "crop_of" in m:
            issues.append(Issue("media.json", "an emblem is no crop", label, f"/{i}/crop_of"))
        if m["mime"] not in EMBLEM_TYPES:
            issues.append(Issue("media.json", "an emblem is PNG or JPEG", label, f"/{i}/mime"))
    used = {e.get("award") for e in public_award_events(data["persons.json"])} & set(awards)
    for i, a in enumerate(data["awards.json"]):
        if a["visibility"] not in VISIBILITY:
            message = f"visibility {a['visibility']!r} is not public or family"
            issues.append(Issue("awards.json", message, a["id"], f"/{i}/visibility"))
        elif (a["visibility"] == "public") != (a["id"] in used):
            message = (
                "a public award no public award event uses"
                if a["visibility"] == "public"
                else "a family award a public award event uses"
            )
            issues.append(Issue("awards.json", message, a["id"], f"/{i}/visibility"))
        if "image" in a:
            image = media.get(a["image"])
            if image is None or image["kind"] != "emblem":
                message = f"image {a['image']} names no emblem"
                issues.append(Issue("awards.json", message, a["id"], f"/{i}/image"))
    shown = {a["image"] for a in data["awards.json"] if "image" in a and a["id"] in used}
    for i, m in enumerate(data["media.json"]):
        if m["kind"] == "emblem" and (m["visibility"] == "public") != (m["sha256"] in shown):
            message = (
                "a public emblem no public award event uses"
                if m["visibility"] == "public"
                else "a family emblem a public award event uses"
            )
            issues.append(Issue("media.json", message, m["sha256"][:12], f"/{i}/visibility"))
    return issues


def _event_type_issues(languages: list[str], data: dict[str, Any]) -> list[Issue]:
    """Every event type needs a label in each site language's catalogue, so pages show no
    untranslated type (R-12). A language without a catalogue stops the build later."""
    labels = {}
    for lang in languages:
        try:
            labels[lang] = catalogue(lang)["event_type"]
        except CatalogueError:
            continue
    issues = []
    for file in ("persons.json", "families.json"):
        for i, record in enumerate(data[file]):
            for j, event in enumerate(record.get("events", [])):
                missing = [lang for lang, known in labels.items() if event["type"] not in known]
                if missing:
                    message = f"event type {event['type']!r} has no label in {', '.join(missing)}"
                    issues.append(Issue(file, message, record["id"], f"/{i}/events/{j}/type"))
    return issues


def _namesake_issues(
    person: dict[str, Any], index: int, persons: dict[str, dict[str, Any]]
) -> list[Issue]:
    """ADR-010: shares_name_with lists public persons sharing a full name with a
    non-public person; anything else would widen the leak-scanner exemption."""
    listed = person.get("shares_name_with", [])
    path = f"/{index}/shares_name_with"
    if listed and person["visibility"] == "public":
        return [
            Issue(
                "persons.json",
                "shares_name_with is allowed only on non-public persons",
                person["id"],
                path,
            )
        ]
    issues = []
    for k, other_id in enumerate(listed):
        other = persons.get(other_id)
        if other is None:
            message = f"unknown person {other_id}"
        elif other["visibility"] != "public":
            message = f"shares_name_with lists {other_id}, which is not a public person"
        elif not full_names(person) & full_names(other):
            message = f"shares_name_with lists {other_id}, but they share no full name"
        else:
            continue
        issues.append(Issue("persons.json", message, person["id"], f"{path}/{k}"))
    return issues


def _file_issues(root: Path, media: list[dict[str, Any]]) -> tuple[list[Issue], list[Issue]]:
    issues, warnings = [], []
    files_dir = root / "files"
    referenced = {m["sha256"] for m in media}
    for sha in sorted(referenced):
        path = files_dir / sha
        name = f"files/{sha}"
        if not path.is_file():
            issues.append(Issue(name, "missing (referenced by media.json)"))
            continue
        digest = hashlib.sha256()
        try:
            with path.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    digest.update(chunk)
        except OSError as exc:
            issues.append(Issue(name, f"cannot read: {exc.strerror or exc}"))
            continue
        if digest.hexdigest() != sha:
            issues.append(Issue(name, "content hash does not match its name"))
    try:
        listing = sorted(files_dir.iterdir()) if files_dir.is_dir() else []
    except OSError as exc:
        issues.append(Issue("files/", f"cannot list: {exc.strerror or exc}"))
        listing = []
    for path in listing:
        if path.name not in referenced:
            warnings.append(
                Issue(f"files/{path.name}", "not referenced by media.json; not published")
            )
    return issues, warnings


def _principal_issues(documents: list[dict[str, Any]]) -> list[Issue]:
    """A document's main persons are among its persons (contract 1.4.0, ADR-052)."""
    return [
        Issue(
            "documents.json",
            f"principal {pid} is not among the document's persons",
            d["id"],
            f"/{i}/principals/{k}",
        )
        for i, d in enumerate(documents)
        for k, pid in enumerate(d.get("principals", []))
        if pid not in d["persons"]
    ]


def _relevance_issues(documents: list[dict[str, Any]]) -> list[Issue]:
    """ADR-072: a document marked as rejected, unproven or background links no person, so no
    page says both that it is not shown to be about the family and that it mentions a relative."""
    return [
        Issue(
            "documents.json",
            f"relevance {d['relevance']} is allowed only on a document with no persons",
            d["id"],
            f"/{i}/relevance",
        )
        for i, d in enumerate(documents)
        if "relevance" in d and d["persons"]
    ]


def _photo_pages(media: list[dict[str, Any]], documents: list[dict[str, Any]]) -> list[Issue]:
    """Documents with a page typed `photo`: likely a photograph attached in place of the
    scan (maintainer, 2026-11-17). A warning by record ID only; the build goes on."""
    photos = {m["sha256"] for m in media if m["kind"] == "photo"}
    return [
        Issue("documents.json", "a page is media typed photo; check it is the scan", d["id"])
        for d in documents
        if photos & set(d["media"])
    ]


def load_bundle(root: Path | str) -> Bundle:
    """Load and validate a bundle directory; raise BundleError listing every problem found."""
    root = Path(root)
    issues: list[Issue] = []

    manifest = _read_json(root, "manifest.json", issues)
    if manifest is None:
        if not issues:
            issues.append(Issue("manifest.json", "missing"))
        raise BundleError(issues)
    issues.extend(_check_version(manifest))
    if issues:
        raise BundleError(issues)

    schema = _schema()
    data: dict[str, Any] = {"manifest.json": manifest}
    for name in REQUIRED_FILES + OPTIONAL_FILES:
        content = _read_json(root, name, issues)
        if content is None and not (root / name).is_file():
            if name in REQUIRED_FILES:
                issues.append(Issue(name, "missing"))
            else:
                content = []
        data[name] = content
    if issues:
        raise BundleError(issues)

    for name, content in data.items():
        issues.extend(_schema_issues(schema, name, content))
    if issues:
        raise BundleError(issues)

    file_errors, warnings = _file_issues(root, data["media.json"])
    warnings.extend(_photo_pages(data["media.json"], data["documents.json"]))
    issues.extend(_semantic_issues(data) + _principal_issues(data["documents.json"]))
    issues.extend(_relevance_issues(data["documents.json"]) + file_errors)
    if issues:
        raise BundleError(issues)

    return Bundle(
        root=root,
        manifest=manifest,
        persons=data["persons.json"],
        families=data["families.json"],
        media=data["media.json"],
        documents=data["documents.json"],
        claims=data["evidence.json"],
        narratives=data["narratives.json"],
        awards=data["awards.json"],
        warnings=warnings,
    )


@dataclass(frozen=True)
class Site:
    """The site configuration (ADR-012): presentation choices outside the bundle."""

    title: dict[str, str]
    intro: dict[str, str] | None = None
    retired: tuple[str, ...] = ()  # keys accepted but ignored, for a note (ADR-033)


def load_site(path: Path | str, bundle: Bundle) -> Site:
    """Load and validate the site configuration against a loaded bundle; raise BundleError."""
    path = Path(path)
    name = path.name
    issues: list[Issue] = []
    data = _read_json(path.parent, name, issues)
    if data is None:
        raise BundleError(issues or [Issue(name, "missing")])
    issues.extend(_schema_issues(_schema(), name, data, definition="site"))
    if issues:
        raise BundleError(issues)
    # audiences are retired (ADR-032): every person page is a reader view, and a narrative
    # names its readers by person ID (ADR-033)
    retired = tuple(k for k in ("audiences",) if k in data)
    return Site(title=data["title"], intro=data.get("intro"), retired=retired)
