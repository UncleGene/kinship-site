"""`kinship import gedcom` (R-22, ADR-066): a bundle from GEDCOM files and a JSON config.

The config format is a versioned interface of its own (`import-config-v1.schema.json`); the
type lists it shares with the bundle contract are taken from the bundle schema, never copied.
"""

from __future__ import annotations

import collections
import datetime
import hashlib
import json
import mimetypes
import os
import re
import shutil
from importlib import metadata, resources
from pathlib import Path
from typing import Any

from PIL import Image

from kinship import gedcom, ru_names
from kinship.gedcom import Node
from kinship.names import full_names
from kinship.ru_names import CYRILLIC, NAME_PARTS
from kinship.validate import (
    CONTRACT_VERSION,
    BundleError,
    Issue,
    StrictValidator,
    _no_duplicate_keys,
    _pointer,
    load_bundle,
    public_award_events,
)

CONFIG_FILE = "config"
# definitions the config shares with the bundle contract: (config def, bundle file def, field)
FROM_BUNDLE = (
    ("documentType", "documents", "type"),
    ("documentRelevance", "documents", "relevance"),
    ("claimStatus", "evidence", "status"),
    ("narrativeKind", "narratives", "kind"),
)


class ConfigError(Exception):
    def __init__(self, issues: list[Issue]):
        self.issues = issues
        super().__init__("\n".join(str(i) for i in issues))


def _schema_file(name: str) -> dict[str, Any]:
    return json.loads(resources.files("kinship").joinpath(f"schema/{name}").read_text("utf-8"))


def config_schema() -> dict[str, Any]:
    """The config schema with the shared lists filled from the bundle schema."""
    schema = _schema_file("import-config-v1.schema.json")
    bundle = _schema_file("bundle-v1.schema.json")["$defs"]
    for name, file, field in FROM_BUNDLE:
        shared = bundle[file]["items"]["properties"][field]
        schema["$defs"][name] = {"enum": shared["enum"]}
    # config 1.1.0: a claim's arguments in the bundle's own shape (ADR-068)
    schema["$defs"]["points"] = bundle["points"]
    schema["$defs"]["arguments"] = bundle["evidence"]["items"]["properties"]["arguments"]
    # config 1.2.0: an award image's credit in the bundle's own shape (ADR-067)
    schema["$defs"]["credit"] = bundle["media"]["items"]["properties"]["credit"]
    return schema


def load_config(path: Path | str) -> dict[str, Any]:
    """Read and validate an import config; any issue stops the import before a file is read."""
    try:
        data = json.loads(
            Path(path).read_text(encoding="utf-8"), object_pairs_hook=_no_duplicate_keys
        )
    except (OSError, ValueError) as exc:
        raise ConfigError([Issue(CONFIG_FILE, f"cannot read {path}: {exc}")]) from exc
    validator = StrictValidator(config_schema())
    issues = [
        Issue(CONFIG_FILE, error.message, path=_pointer(list(error.absolute_path)))
        for error in sorted(validator.iter_errors(data), key=lambda e: list(map(str, e.path)))
    ]
    if issues:
        raise ConfigError(issues)
    return data


# --- the import ----------------------------------------------------------------------

NAME_TYPES = ("birth", "married", "variant", "nickname")
# a patronymic-like last word of a given name, old style too (Хаимов): replaced only by a
# documented patronymic
TREE_PATRONYMIC = re.compile(r"(вич|вна|ична|ов|ев|ова|ева)$")
EVENT_TAGS = {
    "BIRT": "birth",
    "DEAT": "death",
    "BURI": "burial",
    "RESI": "residence",
    "IMMI": "immigration",
    "EMIG": "emigration",
    "GRAD": "graduation",
    "EDUC": "education",
}
FAMILY_EVENT_TAGS = {"MARR": "marriage", "DIV": "divorce"}
EVENT_STATUS = ("hypothesis", "conflicting")
EVENT_KINDS = ("estimate", "account")  # contract 1.12.0, config 1.4.0
ALTERNATE = re.compile(r"^alternate\s+(\w+)$", re.I)
ID_CHARS = re.compile(r"[^A-Za-z0-9_-]")
NON_LATIN = re.compile(r"[\u0400-\u04ff\u0590-\u05ff]")
MIME_OK = ("application/pdf", "image/jpeg", "image/png")  # what the build publishes (ADR-011)


class ImportFailure(Exception):
    """The inputs cannot make a valid bundle; nothing was written."""


def bundle_id(gedcom_id: str) -> str:
    return ID_CHARS.sub("_", gedcom_id.strip("@"))


def _event(node: Node, lang: str, kind: str) -> dict[str, Any]:
    e: dict[str, Any] = {"type": kind}
    date = gedcom.convert_date(gedcom.value(node, "DATE"))
    place = gedcom.value(node, "PLAC")
    if date:
        e["date"] = date
    if place and place.strip():
        e["place"] = {"text": {lang: place.strip()}}
    status = gedcom.value(node, "_STATUS").strip().lower()  # contract 1.2.0
    if status:
        if status not in EVENT_STATUS:
            raise ImportFailure(
                f"event _STATUS must be one of {', '.join(EVENT_STATUS)}, got {status!r}"
            )
        e["status"] = status
    kind = gedcom.value(node, "_KIND").strip().lower()  # contract 1.12.0, config 1.4.0
    if kind:
        if kind not in EVENT_KINDS:
            allowed = ", ".join(EVENT_KINDS)
            raise ImportFailure(f"event _KIND must be one of {allowed}, got {kind!r}")
        if status != "hypothesis":
            raise ImportFailure(f"event _KIND {kind} needs _STATUS hypothesis")
        e["kind"] = kind
    return e


def _alternates(node: Node, lang: str, kinds: tuple[str, ...]) -> list[dict[str, Any]]:
    """'Alternate <type>' facts (EVEN with that TYPE): another fact of that type, after the
    main one (contract 1.2.0)."""
    out = []
    for k in gedcom.kids(node, "EVEN"):
        m = ALTERNATE.match(gedcom.value(k, "TYPE").strip())
        if m and m.group(1).lower() in kinds:
            e = dict(_event(k, lang, m.group(1).lower()), alternative=True)
            if e.get("status") == "conflicting":
                raise ImportFailure("an alternative event is never conflicting")
            out.append(e)
    return out


AWARD_TYPE = "military award"  # EVEN <award name> with this TYPE (ADR-067), case ignored
EMBLEM_FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg"}  # what the media pipeline takes
EMBLEM_MIN_SIDE = 512  # pixels on the long side (ADR-067)


def _award_names(entries: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    """{lang: {name: award id}} from the config's award list; a repeated id, or one name
    given to two entries in a language, stops the import."""
    ids: set[str] = set()
    by_lang: dict[str, dict[str, str]] = collections.defaultdict(dict)
    for a in entries:
        if a["id"] in ids:
            raise ImportFailure(f"awards: id {a['id']} given twice")
        ids.add(a["id"])
        for lang, name in a["name"].items():
            name = name.strip()
            if by_lang[lang].setdefault(name, a["id"]) != a["id"]:
                raise ImportFailure(f"awards: two entries share the {lang} name {name!r}")
    return by_lang


def _award_facts(node: Node, lang: str, names: dict[str, dict[str, str]], who: str):
    """A person's award facts in one file: (award id, its EVEN node), in file order. The
    EVEN value is matched exactly, after trimming, to an award name in the file's language;
    a value with no entry stops the import (ADR-067)."""
    out = []
    for k in gedcom.kids(node, "EVEN"):
        if gedcom.value(k, "TYPE").strip().lower() != AWARD_TYPE:
            continue
        award = names.get(lang, {}).get(k["val"].strip())
        if award is None:
            raise ImportFailure(
                f"person {who}: award {k['val'].strip()!r} ({lang}) is not in the awards list"
            )
        out.append((award, k))
    return out


def _award_events(
    node: Node, primary_lang: str, others, names: dict[str, dict[str, str]], who: str
) -> list[dict[str, Any]]:
    """A person's award events (contract 1.9.0): DATE, PLAC and _STATUS as for other events,
    the award's id, and the record's own wording from a NOTE under the EVEN as the event's
    `note`. Another language's file adds its place and note when it lists the same awards in
    the same order; any other set of award facts there stops the import."""
    facts = _award_facts(node, primary_lang, names, who)
    events = []
    for award, k in facts:
        e = dict(_event(k, primary_lang, "award"), award=award)
        note = gedcom.value(k, "NOTE")
        if note:
            e["note"] = {primary_lang: note}
        events.append(e)
    for lang, other in others:
        theirs = _award_facts(other, lang, names, who)
        if not theirs:
            continue
        if [a for a, _ in theirs] != [a for a, _ in facts]:
            raise ImportFailure(
                f"person {who}: the {lang} file lists other award facts than the primary file "
                f"({len(theirs)} there, {len(facts)} in the primary file)"
            )
        for e, (_, k) in zip(events, theirs, strict=True):
            place, note = gedcom.value(k, "PLAC"), gedcom.value(k, "NOTE")
            if place and "place" in e:
                e["place"]["text"][lang] = place
            if note:
                e.setdefault("note", {})[lang] = note
    return events


def _emblem(path: str, award: str) -> tuple[str, str]:
    """An award image's sha256 and type: PNG or JPEG, at least 512 px on the long side; any
    other file stops the import (ADR-067)."""
    sha = _file_sha(path, f"award {award} image")
    try:
        with Image.open(path) as im:
            kind, size = im.format, im.size
    except (OSError, Image.UnidentifiedImageError) as exc:
        raise ImportFailure(f"award {award} image is no readable image: {path}") from exc
    if kind not in EMBLEM_FORMATS:
        raise ImportFailure(f"award {award} image must be PNG or JPEG, got {kind}: {path}")
    if max(size) < EMBLEM_MIN_SIDE:
        raise ImportFailure(
            f"award {award} image is {max(size)} px on its long side, "
            f"under {EMBLEM_MIN_SIDE}: {path}"
        )
    return sha, EMBLEM_FORMATS[kind]


def _awards(
    entries: list[dict[str, Any]], persons: list[dict[str, Any]], media: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, str]]:
    """The award list, the emblem media and {sha256: source path} of their files. An entry,
    and its emblem, is public exactly when a public award event uses it, else family (ADR-067,
    fail closed); an image shared by entries is stored once, public when any of them is."""
    used = {e["award"] for e in public_award_events(persons)}
    taken = {m["sha256"] for m in media}
    awards: list[dict[str, Any]] = []
    emblems: dict[str, dict[str, Any]] = {}
    sources: dict[str, str] = {}
    for a in entries:
        vis = "public" if a["id"] in used else "family"
        entry: dict[str, Any] = {"id": a["id"], "name": a["name"], "visibility": vis}
        if "image" in a:
            sha, mime = _emblem(a["image"], a["id"])
            if sha in taken:
                raise ImportFailure(f"award {a['id']} image is also listed in media: {a['image']}")
            if sha not in emblems:
                sources[sha] = a["image"]
                emblems[sha] = {"sha256": sha, "kind": "emblem", "mime": mime}
                emblems[sha].update(credit=a["credit"], visibility=vis)
            elif emblems[sha]["credit"] != a["credit"]:
                raise ImportFailure(f"award {a['id']} image is credited otherwise elsewhere")
            elif vis == "public":
                emblems[sha]["visibility"] = "public"
            entry["image"] = sha
        awards.append(entry)
    return awards, list(emblems.values()), sources


def _add_places(events, primary: Node, others, aligned: bool, tags) -> None:
    """Places from the other-language files: the event with the same tag and position among
    that tag, confirmed by the same non-empty DATE (dates are not translated), or by
    position alone when the files are aligned."""
    nodes = [k for k in primary["kids"] if k["tag"] in tags]
    seen: dict[str, int] = {}
    for e, k in zip(events, nodes, strict=False):
        i = seen.get(k["tag"], 0)
        seen[k["tag"]] = i + 1
        for lang, node in others:
            same = [x for x in node["kids"] if x["tag"] == k["tag"]]
            date = gedcom.value(k, "DATE")
            if i < len(same) and (aligned or (date and gedcom.value(same[i], "DATE") == date)):
                place = gedcom.value(same[i], "PLAC")
                if place and place.strip() and "place" in e:
                    e["place"]["text"][lang] = place.strip()


def _names(node: Node, lang: str) -> list[dict[str, Any]]:
    out = []
    for n in gedcom.kids(node, "NAME"):
        v = n["val"]
        m = re.match(r"^(.*?)/(.*?)/(.*)$", v)
        given = (gedcom.value(n, "GIVN") or (m.group(1).strip() if m else v.strip())).strip()
        surname = (gedcom.value(n, "SURN") or (m.group(2).strip() if m else "")).strip()
        name: dict[str, Any] = {"lang": lang, "type": "birth"}
        if given:
            name["given"] = given
        if surname:
            name["surname"] = surname
        if "given" in name or "surname" in name:
            out.append(name)
        for married in gedcom.kids(n, "_MARNM"):
            if married["val"].strip():
                out.append({"lang": lang, "type": "married", "surname": married["val"].strip()})
        for nick in gedcom.kids(n, "NICK"):
            if nick["val"].strip():
                out.append({"lang": lang, "type": "nickname", "given": nick["val"].strip()})
    return out


def _calendar_day(text: str) -> datetime.date | None:
    try:
        return (
            datetime.date.fromisoformat(text) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) else None
        )
    except ValueError:
        return None


def _found(src: str | dict[str, Any], what: str) -> dict[str, Any]:
    """found_on (a calendar day) and found_on_quality (contract 1.1.0)."""
    if isinstance(src, str):
        src = {"found_on": src}
    day, quality = src.get("found_on"), src.get("found_on_quality")
    if not day:
        return {}
    if not _calendar_day(day):
        raise ImportFailure(f"{what}: found_on is not a calendar day: {day!r}")
    return {"found_on": day, **({"found_on_quality": quality} if quality else {})}


def _fits(lang: str, text: str) -> bool:
    """A value counts in a language only in that language's script (ru and en checked)."""
    if lang == "ru":
        return bool(CYRILLIC.search(text))
    if lang == "en":
        return not NON_LATIN.search(text)
    return True


def _script_check(texts: dict[str, str]) -> None:
    """Cyrillic text filed under another language moves to 'ru' if free; any other value in
    the wrong script is dropped."""
    wrong = {lang: texts.pop(lang) for lang in list(texts) if not _fits(lang, texts[lang])}
    for lang, text in wrong.items():
        if lang != "ru" and CYRILLIC.search(text) and "ru" not in texts:
            texts["ru"] = text


def _most_common(counts: collections.Counter[str] | None) -> str | None:
    top = counts.most_common(2) if counts else []
    return top[0][0] if top and (len(top) == 1 or top[0][1] > top[1][1]) else None


def _translate(persons, family_events, cfg, primary_lang: str, file_langs: list[str]) -> None:
    """Places: the script check, then a place matched in one record supplies the same
    translation wherever its text recurs, then the config's table; occupations: the script
    check and the table."""
    table = cfg.get("translations") or {}
    events = [e for p in persons for e in p.get("events", [])]
    events += [e for evs in family_events.values() for e in evs]
    texts = [e["place"]["text"] for e in events if e.get("place")]
    keys = [t.get(primary_lang) or next(iter(t.values()), None) for t in texts]
    for t in texts:
        _script_check(t)
    seen: dict[tuple[str, str, str], collections.Counter[str]] = {}
    for t in texts:
        for l1, s1 in t.items():
            for l2, s2 in t.items():
                if l1 != l2:
                    seen.setdefault((l1, s1, l2), collections.Counter())[s2] += 1
    for t in texts:
        for l2 in dict.fromkeys(file_langs + list(cfg["languages"])):
            if l2 in t:
                continue
            found = (_most_common(seen.get((l1, s1, l2))) for l1, s1 in list(t.items()))
            text = next((x for x in found if x), None)
            if text:
                t[l2] = text
    for t, key in zip(texts, keys, strict=True):
        _fill(t, key, table.get("place", {}))
    for e in events:
        if e.get("place") is not None and not e["place"]["text"]:
            del e["place"]
    for p in persons:
        for o in p.get("occupations", []):
            key = o.get(primary_lang) or next(iter(o.values()), None)
            _script_check(o)
            _fill(o, key, table.get("occupation", {}))


def _fill(texts: dict[str, str], key: str | None, table: dict[str, dict[str, str]]) -> None:
    for lang, text in (table.get(key) or {}).items():
        if lang not in texts:
            texts[lang] = text


def _check_roots(roots: list[str], known: set[str], families: list[dict[str, Any]]) -> None:
    """Roots are bundle persons and never blood relatives; spouses may both be roots."""
    if len(set(roots)) != len(roots):
        raise ImportFailure("roots: repeated ids")
    unknown = [r for r in roots if r not in known]
    if unknown:
        raise ImportFailure(f"roots: not bundle persons: {unknown}")
    parents: dict[str, set[str]] = {}
    for f in families:
        for c in f["children"]:
            parents.setdefault(c, set()).update(f["partners"])

    def line(person: str) -> set[str]:
        seen, todo = set(), [person]
        while todo:
            x = todo.pop()
            if x not in seen:
                seen.add(x)
                todo += parents.get(x, ())
        return seen

    lines = {r: line(r) for r in roots}
    for i, a in enumerate(roots):
        for b in roots[i + 1 :]:
            if lines[a] & lines[b]:
                raise ImportFailure(f"roots {a} and {b} are blood relatives")


def _living_status(cfg, people: dict[str, Node], families: dict[str, Node]) -> dict[str, str]:
    """Each GEDCOM person's status (R-22): the config's status_overrides; for anyone else
    'living' (fail closed), unless living_years turns the date rule on: a death or burial
    record, or a latest possible birth year at least that many years ago."""
    overrides = {k.strip("@"): v for k, v in cfg.get("status_overrides", {}).items()}
    rule = cfg.get("living_years")
    upper: dict[str, int | None] = {}
    if rule:
        for pid, n in people.items():
            births = gedcom.kids(n, "BIRT")
            upper[pid] = (
                gedcom.latest_year(gedcom.convert_date(gedcom.value(births[0], "DATE")))
                if births
                else None
            )
        born = dict(upper)
        for f in families.values():
            child_years = [born.get(k["val"].strip("@")) for k in gedcom.kids(f, "CHIL")]
            marriages = gedcom.kids(f, "MARR")
            married = (
                gedcom.latest_year(gedcom.convert_date(gedcom.value(marriages[0], "DATE")))
                if marriages
                else None
            )
            bounds = [min(y for y in child_years if y) - 14] if any(child_years) else []
            if married:
                bounds.append(married - 14)
            if not bounds:
                continue
            for tag in ("HUSB", "WIFE"):
                p = gedcom.value(f, tag).strip("@")
                if p in people and born.get(p) is None:
                    if upper.get(p) is None or min(bounds) < upper[p]:
                        upper[p] = min(bounds)
    cutoff = datetime.date.today().year - int(rule) if rule else None

    def status(pid: str) -> str:
        if pid in overrides:
            return overrides[pid]
        if cutoff is None:
            return "living"
        n = people[pid]
        if gedcom.kids(n, "DEAT") or gedcom.kids(n, "BURI"):
            return "deceased"
        if upper.get(pid) is not None and upper[pid] <= cutoff:
            return "deceased"
        return "living"

    return {pid: status(pid) for pid in people}


def _crops(
    items: list[dict[str, Any]], pages: set[str]
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """crop_of names the original's path (contract 0.6.0): both photos, the original in the
    list and no crop itself; or both of kind document, an excerpt of a document page, which
    may also be a page listed only in `documents` (`pages`, real paths; ADR-069). The
    crop's persons are tagged on the original too, so the original's visibility and title
    rules see everyone its crops show. Returns the items (copied) and {crop real path:
    original real path}."""
    items = [dict(m) for m in items]
    by_path = {os.path.realpath(m["path"]): m for m in items}
    target = {}
    for m in items:
        if not m.get("crop_of"):
            continue
        crop, orig = os.path.realpath(m["path"]), os.path.realpath(m["crop_of"])
        kind = m.get("kind", "photo")
        if orig not in by_path and not (kind == "document" and orig in pages):
            raise ImportFailure(f"crop_of: original not in the media list: {m['crop_of']}")
        if orig == crop:
            raise ImportFailure(f"crop_of: item is its own original: {m['path']}")
        if orig in by_path and by_path[orig].get("kind", "photo") != kind:
            raise ImportFailure(f"crop_of: a crop and its original differ in kind: {m['path']}")
        if by_path.get(orig, {}).get("crop_of"):
            raise ImportFailure(f"crop_of: the original is itself a crop: {m['crop_of']}")
        target[crop] = orig
    for crop, orig in target.items():
        if orig not in by_path:  # a page listed only in documents: no persons to tag
            continue
        persons = list(by_path[orig].get("persons", [])) + list(by_path[crop].get("persons", []))
        by_path[orig]["persons"] = list(dict.fromkeys(persons))
    return items, target


def _file_sha(path: str, what: str) -> str:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError as exc:
        raise ImportFailure(f"{what} cannot be read: {path} ({exc.strerror})") from exc


def _media(
    items: list[dict[str, Any]], known: set[str], visibility: dict[str, str], pages: set[str]
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Media records and {sha256: source path} of the files to copy. A photo is public when
    a depicted person is public, and then loses its title if anyone depicted is not (titles
    may name them); a scanned page is public only with public_ok and everyone depicted
    public. The item's visibility only restricts; a crop is never above its original (an
    excerpt of a document page goes where its page goes, ADR-069, clamped by `_clamp_crops`
    once every page is known); a file is stored once, by content."""
    items, crop_target = _crops(items, pages)
    media: list[dict[str, Any]] = []
    sources: dict[str, str] = {}
    sha_of: dict[str, str] = {}
    for m in items:
        path = m["path"]
        sha = _file_sha(path, "media file")
        sha_of[os.path.realpath(path)] = sha
        if sha in sources:
            continue
        sources[sha] = path
        depicted = [p for p in dict.fromkeys(map(bundle_id, m.get("persons", []))) if p in known]
        kind = m.get("kind", "photo")
        public = [p for p in depicted if visibility[p] == "public"]
        if kind == "photo":
            vis = "public" if public else "family"
        elif os.path.realpath(path) in crop_target:  # an excerpt: as its page, clamped later
            vis = "public"
        else:  # pages can name informants, spouses, children: public only when allowed
            ok = m.get("public_ok") and depicted and len(public) == len(depicted)
            vis = "public" if ok else "family"
        if vis == "public" and m.get("visibility"):
            vis = m["visibility"]  # restricts, never widens
        rec: dict[str, Any] = {
            "sha256": sha,
            "kind": kind,
            "mime": mimetypes.guess_type(path)[0] or "application/octet-stream",
            "visibility": vis,
        }
        hides_names = vis == "public" and len(public) < len(depicted)
        if m.get("title") and not hides_names:
            rec["title"] = m["title"]
        date = gedcom.convert_date(m.get("date"))
        if date:
            rec["date"] = date
        if depicted:
            rec["depicted"] = [{"person_id": p, "visibility": visibility[p]} for p in depicted]
        if m.get("research"):
            rec["research"] = m["research"]
        if os.path.realpath(path) in crop_target:
            rec["crop_of"] = crop_target[os.path.realpath(path)]  # a path until all are read
        media.append(rec)
    for rec in media:
        if "crop_of" not in rec:
            continue
        path = rec["crop_of"]
        orig = sha_of.get(path) or _file_sha(path, "document page")
        if orig == rec["sha256"]:
            raise ImportFailure(f"crop_of: media {orig[:12]} is a crop of itself (same file)")
        rec["crop_of"] = orig
    return media, sources


def _clamp_crops(media: list[dict[str, Any]]) -> None:
    """A crop is never above its original, which is no crop itself (ADR-033, ADR-069); run
    after the documents step has added the pages listed only there."""
    by_sha = {x["sha256"]: x for x in media}
    for rec in media:
        if "crop_of" not in rec:
            continue
        orig = by_sha.get(rec["crop_of"])
        if orig is None:
            raise ImportFailure(f"crop_of: media {rec['crop_of'][:12]} is in no document")
        if orig.get("crop_of"):
            raise ImportFailure("crop_of: an original is itself a crop (same file listed twice)")
        if orig["kind"] != rec["kind"]:
            raise ImportFailure(
                f"crop_of: a crop and its original differ in kind: {orig['sha256'][:12]}"
            )
        if rec["visibility"] == "public" and orig["visibility"] != "public":
            rec["visibility"] = orig["visibility"]


def _documents(
    items: list[dict[str, Any]],
    media: list[dict[str, Any]],
    sources: dict[str, str],
    known: set[str],
    visibility: dict[str, str],
) -> list[dict[str, Any]]:
    """Document records; pages not already in the media list are added to it (and to
    `sources`) as scanned pages. A document is public only with public_ok, at least one
    person and every person it names in the bundle and public; a new page is public only
    when every document using it is; a public document showing a non-public page closes."""
    by_sha = {m["sha256"]: m for m in media}
    docs: list[dict[str, Any]] = []
    page_vis: dict[str, list[str]] = {}
    for d in items:
        did = bundle_id(d["id"])
        pages: list[str] = []
        for path in d["pages"]:
            sha = _file_sha(path, f"document {did}: page")
            if sha not in by_sha:
                sources[sha] = path
                by_sha[sha] = {
                    "sha256": sha,
                    "kind": "document",
                    "mime": mimetypes.guess_type(path)[0] or "application/octet-stream",
                    "visibility": None,  # decided once every document is read
                }
                media.append(by_sha[sha])
            if sha not in pages:
                pages.append(sha)
        named = list(dict.fromkeys(map(bundle_id, d.get("persons", []))))
        persons = [p for p in named if p in known]
        public = bool(
            d.get("public_ok")
            and persons
            and len(persons) == len(named)
            and all(visibility[p] == "public" for p in persons)
        )
        rec: dict[str, Any] = {
            "id": did,
            "media": pages,
            "persons": persons,
            "visibility": "public" if public else "family",
        }
        for key in ("title", "transcription", "archive_ref", "source_url"):
            if d.get(key):
                rec[key] = d[key]
        date = d.get("date")
        date = date if isinstance(date, dict) else gedcom.convert_date(date)
        if date:
            rec["date"] = date
        if d.get("place"):
            rec["place"] = {"text": d["place"]}
        for key in ("research", "type", "relevance"):
            if d.get(key):
                rec[key] = d[key]
        principals = [
            p for p in dict.fromkeys(map(bundle_id, d.get("principals", []))) if p in persons
        ]
        if principals:
            rec["principals"] = principals
        rec.update(_found(d, f"document {did}"))
        docs.append(rec)
        for sha in pages:
            page_vis.setdefault(sha, []).append(rec["visibility"])
    for sha, seen in page_vis.items():
        if by_sha[sha]["visibility"] is None:
            by_sha[sha]["visibility"] = next((v for v in seen if v != "public"), "public")
    for rec in docs:
        closed = [
            by_sha[h]["visibility"] for h in rec["media"] if by_sha[h]["visibility"] != "public"
        ]
        if rec["visibility"] == "public" and closed:
            rec["visibility"] = closed[0]
    return docs


def _claims(
    items: list[dict[str, Any]],
    known: set[str],
    visibility: dict[str, str],
    doc_vis: dict[str, str],
) -> list[dict[str, Any]]:
    """Claims (the config's `evidence`). A claim is public only with public_ok, at least one
    person or document, and every person and document it cites in the bundle and public;
    unknown ones are left out and make it family-only. A link given twice is written once."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    ids = {bundle_id(e["id"]) for e in items}
    for e in items:
        cid = bundle_id(e["id"])
        if cid in seen:
            raise ImportFailure(f"duplicate claim id: {cid}")
        seen.add(cid)
        named = list(dict.fromkeys(map(bundle_id, e.get("persons", []))))
        cited = list(dict.fromkeys(map(bundle_id, e.get("documents", []))))
        persons = [p for p in named if p in known]
        documents = [d for d in cited if d in doc_vis]
        public = bool(
            e.get("public_ok")
            and len(persons) == len(named)
            and len(documents) == len(cited)
            and (persons or documents)
            and all(visibility[p] == "public" for p in persons)
            and all(doc_vis[d] == "public" for d in documents)
        )
        rec: dict[str, Any] = {
            "id": cid,
            "text": e["text"],
            "persons": persons,
            "status": e["status"],
            "documents": documents,
            "visibility": "public" if public else "family",
        }
        if e.get("confidence"):
            rec["confidence"] = e["confidence"]
        groups = [
            list(dict.fromkeys(d for d in map(bundle_id, group) if d in doc_vis))
            for group in e.get("independence_groups", [])
        ]
        if any(groups):
            rec["independence_groups"] = [g for g in groups if g]
        for key in ("research", "source_type", "arguments"):
            if e.get(key):
                rec[key] = e[key]
        if e.get("subject"):
            subject = list(dict.fromkeys(map(bundle_id, e["subject"])))
            stray = [x for x in subject if x not in named]
            if stray:
                raise ImportFailure(f"claim {cid}: subject not among its persons: {stray}")
            subject = [x for x in subject if x in persons]
            if subject:
                rec["subject"] = subject
        date = gedcom.claim_date(e.get("date"))
        if date:
            rec["date"] = date
        links: dict[str, dict[str, Any]] = {}
        for link in e.get("links", []):
            if any(not text.strip() for text in link.get("title", {}).values()):
                raise ImportFailure(f"claim {cid}: blank link title for {link['url']}")
            links.setdefault(link["url"], {"url": link["url"], **link})  # url first, as written
        if links:
            rec["links"] = list(links.values())
        rec.update(_found(e, f"claim {cid}"))
        rec.update(_claim_kind(e, cid, ids))
        out.append(rec)
    return out


def _claim_kind(e: dict[str, Any], cid: str, ids: set[str]) -> dict[str, Any]:
    """A claim's kind, depends_on and accepted (contract 1.12.0, config 1.4.0): depends_on
    names other claims of the config, exactly when the kind is derived; accepted is written
    only when true."""
    out: dict[str, Any] = {}
    if e.get("kind"):
        out["kind"] = e["kind"]
    depends = list(dict.fromkeys(map(bundle_id, e.get("depends_on", []))))
    if (e.get("kind") == "derived") != bool(depends):
        raise ImportFailure(f"claim {cid}: depends_on is given exactly when kind is derived")
    unknown = [d for d in depends if d not in ids or d == cid]
    if unknown:
        raise ImportFailure(f"claim {cid}: depends_on names no other claim: {unknown}")
    if depends:
        out["depends_on"] = depends
    if e.get("accepted"):
        out["accepted"] = True
    return out


def _name_overrides(
    persons: list[dict[str, Any]], overrides: dict[str, list[dict[str, Any]]], langs: list[str]
) -> list[str]:
    """Decided name forms: a birth or married entry replaces the person's names of that
    language and type, a variant entry is added unless present; names then go birth, married,
    variant (the site shows a language's first name). Returns the ids changed."""

    def problem(e: dict[str, Any]) -> str | None:
        if e["lang"] not in langs:
            return "language not in languages"
        if any(not e[k] for k in (*NAME_PARTS, "surname_base") if k in e):
            return "empty name part"
        if "surname_base" in e and "surname" not in e:
            return "surname_base needs a surname"
        if not (e.get("given") or e.get("surname")):
            return "needs given name or surname"
        return None

    by_id = {p["id"]: p for p in persons}
    changed = []
    for pid, entries in overrides.items():
        p = by_id.get(bundle_id(pid))
        if p is None:
            raise ImportFailure(f"name_overrides: unknown person {pid}")
        for e in entries:
            why = problem(e)
            if why:
                raise ImportFailure(f"name_overrides: {why} ({pid}): {e}")
        replaced = {(e["lang"], e["type"]) for e in entries if e["type"] != "variant"}
        names = [n for n in p["names"] if (n["lang"], n["type"]) not in replaced]
        for e in entries:
            if e not in names:
                names.append(dict(e))
        names.sort(key=lambda n: NAME_TYPES.index(n["type"]))
        if names != p["names"]:
            p["names"] = names
            changed.append(p["id"])
    return changed


def _patronymics(
    persons: list[dict[str, Any]], patronymics: dict[str, dict[str, str | list[str]]]
) -> tuple[list[str], list[str]]:
    """Documented patronymics, main form first. The main form goes into that language's
    birth names that have none; every other form, and the main one where the tree holds a
    different patronymic (kept, listed as a conflict), becomes a variant name. A
    patronymic-like last word of the given name gives way to the documented one (listed).
    Returns (changed ids, conflicts)."""
    by_id = {p["id"]: p for p in persons}
    changed: set[str] = set()
    conflicts: list[str] = []
    for pid, by_lang in patronymics.items():
        p = by_id.get(bundle_id(pid))
        if p is None:
            raise ImportFailure(f"patronymics: unknown person {pid}")
        for lang, given_forms in by_lang.items():
            forms = [given_forms] if isinstance(given_forms, str) else list(given_forms)
            births = [n for n in p["names"] if n["lang"] == lang and n["type"] == "birth"]
            for n in [n for n in births if "given" in n]:
                w = n["given"].split()
                if (
                    "patronymic" not in n
                    and len(w) >= 2
                    and len(w[-1]) >= 5
                    and TREE_PATRONYMIC.search(w[-1])
                ):
                    conflicts.append(
                        f"{p['id']} {lang}: tree given name {n['given']!r} holds a patronymic,"
                        f" documented {forms[0]}"
                    )
                    n["given"] = " ".join(w[:-1])
                if "patronymic" not in n:
                    n["patronymic"] = forms[0]
                    changed.add(p["id"])
                elif n["patronymic"] != forms[0]:
                    conflicts.append(
                        f"{p['id']} {lang}: tree {n['patronymic']}, documented {forms[0]}"
                    )
                for f in forms:
                    if f == n["patronymic"]:
                        continue
                    v = {k: n[k] for k in ("lang", "given", "surname") if k in n}
                    v.update(type="variant", patronymic=f)
                    if v not in p["names"]:
                        p["names"].append(v)
                        changed.add(p["id"])
    return sorted(changed), conflicts


def _name_options(
    persons: list[dict[str, Any]], cfg: dict[str, Any], gedcom_families: dict[str, Node]
) -> dict[str, Any]:
    """The config's name options, in a fixed order: decided forms, then the Russian rules
    (patronymics split off, documented patronymics, feminine forms, inferred surnames,
    transliteration, surname bases last, once every name is in place). Returns the
    summary's name counts."""
    done: dict[str, Any] = {
        "name_overrides": _name_overrides(
            persons, cfg.get("name_overrides") or {}, cfg["languages"]
        )
    }
    done["split_patronymics"] = ru_names.split_patronymics(
        persons, cfg.get("split_patronymics", [])
    )
    done["documented_patronymics"], done["patronymic_conflicts"] = _patronymics(
        persons, cfg.get("patronymics") or {}
    )
    done["feminised_surnames"] = ru_names.feminine_surnames(
        persons, cfg.get("feminine_surnames", [])
    )
    parents: dict[str, list[str]] = {}
    children: dict[str, list[str]] = {}
    for f in gedcom_families.values():
        partners = [bundle_id(gedcom.value(f, t)) for t in ("HUSB", "WIFE") if gedcom.value(f, t)]
        kids = [bundle_id(k["val"]) for k in gedcom.kids(f, "CHIL")]
        for c in kids:
            parents.setdefault(c, []).extend(partners)
        for partner in partners:
            children.setdefault(partner, []).extend(kids)
    done["inferred_surnames"] = ru_names.infer_surnames(
        persons, parents, children, cfg.get("infer_surnames", [])
    )
    pair = cfg.get("transliterate")
    try:
        done["transliterated_persons"] = (
            ru_names.add_transliterations(persons, pair["from"], pair["to"]) if pair else 0
        )
    except ru_names.NameRuleError as exc:
        raise ImportFailure(str(exc)) from exc
    done["surname_bases"], done["surname_families"] = ru_names.surname_bases(
        persons, cfg.get("surname_bases", [])
    )
    return done


def _narratives(
    items: list[dict[str, Any]],
    known: set[str],
    visibility: dict[str, str],
    doc_vis: dict[str, str],
    roots: list[str],
) -> list[dict[str, Any]]:
    """Findings texts and other narratives (ADR-013). Public only with public_ok, as a
    finding without readers, and every person and document named in the bundle and public;
    unknown references are left out and make it family-only."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for x in items:
        nid = bundle_id(x["id"])
        if nid in seen:
            raise ImportFailure(f"duplicate narrative id: {nid}")
        seen.add(nid)
        named = list(dict.fromkeys(map(bundle_id, x.get("persons", []))))
        cited = list(dict.fromkeys(map(bundle_id, x.get("documents", []))))
        persons = [p for p in named if p in known]
        documents = [d for d in cited if d in doc_vis]
        readers = [bundle_id(p) for p in x.get("readers", [])]
        if len(set(readers)) != len(readers):
            raise ImportFailure(f"narrative {nid}: repeated readers")
        unknown = [p for p in readers if p not in known]
        if unknown:
            raise ImportFailure(f"narrative {nid}: readers not in the bundle: {unknown}")
        public = bool(
            x.get("public_ok")
            and x.get("kind", "finding") == "finding"
            and not readers
            and len(persons) == len(named)
            and len(documents) == len(cited)
            and all(visibility[p] == "public" for p in persons)
            and all(doc_vis[d] == "public" for d in documents)
        )
        rec: dict[str, Any] = {
            "id": nid,
            "title": x["title"],
            "text": x["text"],
            "persons": persons,
            "documents": documents,
            "visibility": "public" if public else "family",
        }
        if x.get("inline_documents"):
            rec["inline_documents"] = True  # the staged bundle validates every citation
        if x.get("kind"):
            rec["kind"] = x["kind"]
        if readers:
            rec["readers"] = readers
        if x.get("roots"):  # contract 1.2.0: the research roots it belongs to
            own = [bundle_id(r) for r in x["roots"]]
            stray = [r for r in own if r not in roots]
            if stray:
                raise ImportFailure(f"narrative {nid}: roots not in the bundle roots: {stray}")
            rec["roots"] = own
        if x.get("week_of"):  # contract 1.1.0: a weekly summary's Monday
            day = _calendar_day(x["week_of"])
            if not day or day.weekday() != 0:
                raise ImportFailure(f"narrative {nid}: week_of is not a Monday: {x['week_of']!r}")
            rec["week_of"] = x["week_of"]
        out.append(rec)
    return out


def _name_pairs(
    persons: list[dict[str, Any]], reviewed: dict[str, list[str]] | str
) -> tuple[int, list[list[str]]]:
    """shares_name_with (ADR-010): reviewed pairs of a non-public and a public person sharing
    a full name are written on the non-public record, or every detected pair with "all"; a
    listed pair that no longer holds stops the import. Returns the number of pairs written
    and the unreviewed candidates, [non-public id, public id], sorted."""
    by_id = {p["id"]: p for p in persons}
    public: dict[str, set[str]] = {}
    for p in persons:
        if p["visibility"] == "public":
            for name in full_names(p):
                public.setdefault(name, set()).add(p["id"])

    def detected() -> set[tuple[str, str]]:
        return {
            (p["id"], q)
            for p in persons
            if p["visibility"] != "public"
            for name in full_names(p)
            for q in public.get(name, ())
            if q not in p.get("shares_name_with", [])
        }

    if reviewed == "all":
        reviewed = {}
        for a, b in sorted(detected()):
            reviewed.setdefault(a, []).append(b)
    errors, count = [], 0
    for nid, listed in reviewed.items():
        p = by_id.get(bundle_id(nid))
        if not p:
            errors.append(f"{nid}: unknown person")
            continue
        if p["visibility"] == "public":
            errors.append(f"{p['id']} is public")
            continue
        ok = []
        for q in dict.fromkeys(map(bundle_id, listed)):
            other = by_id.get(q)
            if not other or other["visibility"] != "public":
                errors.append(f"{p['id']} lists {q}, which is not a public person")
            elif not full_names(p) & full_names(other):
                errors.append(f"{p['id']} and {q} share no full name")
            else:
                ok.append(q)
        if ok:
            p["shares_name_with"] = ok
            count += len(ok)
    if errors:
        raise ImportFailure("shares_name_with no longer holds, review again: " + "; ".join(errors))
    return count, sorted(list(c) for c in detected())


def _check_types(media: list[dict[str, Any]]) -> None:
    rejected = sorted({m["mime"] for m in media} - set(MIME_OK))
    if rejected:
        raise ImportFailure(
            f"media types the site rejects (only {', '.join(MIME_OK)}): {', '.join(rejected)}"
        )


def _dump(obj: Any, path: Path) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def import_gedcom(
    config_path: Path | str,
    out: Path | str,
    site_out: Path | str | None = None,
    now: datetime.datetime | None = None,
) -> dict[str, Any]:
    """Write a bundle into the empty or absent directory `out` (and the site configuration
    into `site_out`); return a summary of counts. Any failure leaves `out` as it was."""
    cfg = load_config(config_path)
    if site_out and not cfg.get("site"):
        raise ImportFailure('--site-out needs a "site" block in the config')
    final = Path(out).resolve()
    if final.exists() and any(final.iterdir()):
        raise ImportFailure(f"output directory is not empty: {final}")
    # paths are read as given (relative ones from the working directory), as the exporter did
    files = [(g["lang"], gedcom.load(g["path"])) for g in cfg["gedcom"]]
    primary_lang, primary = files[0]
    people = {k: v for k, v in primary.items() if v["tag"] == "INDI"}
    gedcom_families = {k: v for k, v in primary.items() if v["tag"] == "FAM"}
    for lang, records in files[1:]:  # names from other files are matched by ID
        theirs = {k for k, v in records.items() if v["tag"] == "INDI"}
        differ = [
            k
            for k in set(people) & theirs
            if gedcom.value(primary[k], "SEX") != gedcom.value(records[k], "SEX")
        ]
        if set(people) != theirs or differ:
            count = len(set(people) ^ theirs) + len(differ)
            raise ImportFailure(
                f"GEDCOM {lang} does not match the primary file (ids or sex differ: {count})"
            )
    aligned = bool(cfg.get("aligned_gedcom"))
    alternates = cfg.get("alternate_events", True)
    statuses = _living_status(cfg, people, gedcom_families)
    visibility = {pid: "public" if s == "deceased" else "family" for pid, s in statuses.items()}
    award_names = _award_names(cfg.get("awards", []))

    persons = []
    for pid, n in people.items():
        names = []
        for lang, records in files:
            if pid in records:
                names += _names(records[pid], lang)
        if not names:
            names = [{"lang": primary_lang, "type": "birth", "given": "?"}]
        sex = {"M": "male", "F": "female"}.get(gedcom.value(n, "SEX").upper(), "unknown")
        person: dict[str, Any] = {
            "id": bundle_id(pid),
            "names": names,
            "sex": sex,
            "visibility": visibility[pid],
        }
        events = [
            _event(k, primary_lang, EVENT_TAGS[k["tag"]])
            for k in n["kids"]
            if k["tag"] in EVENT_TAGS
        ]
        others = [(lang, records[pid]) for lang, records in files[1:] if pid in records]
        _add_places(events, n, others, aligned, EVENT_TAGS)
        if alternates:
            events += _alternates(n, primary_lang, ("birth", "death", "burial"))
        events += _award_events(n, primary_lang, others, award_names, bundle_id(pid))
        if events:
            person["events"] = events
        occupations = [{primary_lang: k["val"]} for k in gedcom.kids(n, "OCCU") if k["val"].strip()]
        for lang, node in others:  # only when both files list the same number
            theirs_occ = [k["val"].strip() for k in gedcom.kids(node, "OCCU") if k["val"].strip()]
            if len(theirs_occ) == len(occupations):
                for o, text in zip(occupations, theirs_occ, strict=True):
                    o[lang] = text
        if occupations:
            person["occupations"] = occupations
        persons.append(person)

    family_events = {}
    for fid, f in gedcom_families.items():
        evs = [
            _event(k, primary_lang, FAMILY_EVENT_TAGS[k["tag"]])
            for k in f["kids"]
            if k["tag"] in FAMILY_EVENT_TAGS
        ]
        others = [(lang, records[fid]) for lang, records in files[1:] if fid in records]
        _add_places(evs, f, others, aligned, FAMILY_EVENT_TAGS)
        if alternates:
            evs += _alternates(f, primary_lang, ("marriage", "divorce"))
        family_events[fid] = evs
    _translate(persons, family_events, cfg, primary_lang, [lang for lang, _ in files])

    research = set(cfg.get("research_persons", []))
    unknown = sorted(research - {bundle_id(k) for k in people})
    if unknown:
        raise ImportFailure(f"research_persons: unknown persons {', '.join(unknown)}")
    for p in persons:
        if p["id"] in research:
            p["research"] = "new"
    for x in cfg.get("extra_persons", []):  # register-only persons
        xid = bundle_id(x["id"])
        if xid in people or any(p["id"] == xid for p in persons):
            raise ImportFailure(f"extra person id clashes: {xid}")
        visibility[xid] = "public" if x.get("status") == "deceased" else "family"
        persons.append(
            {
                "id": xid,
                "names": x["names"],
                "sex": x.get("sex") if x.get("sex") in ("male", "female") else "unknown",
                "visibility": visibility[xid],
                "research": "new",
                # how far the research has established them (config 1.3.0, ADR-070)
                **{k: x[k] for k in ("certainty", "certainty_note") if k in x},
                **_found(x, f"extra person {xid}"),
            }
        )
    found_on = {bundle_id(k): v for k, v in (cfg.get("person_found_on") or {}).items()}
    unknown = sorted(set(found_on) - {p["id"] for p in persons})
    if unknown:
        raise ImportFailure(f"person_found_on: unknown persons {', '.join(unknown)}")
    for p in persons:
        if p["id"] in found_on:
            p.update(_found(found_on[p["id"]], f"person {p['id']}"))
    names_done = _name_options(persons, cfg, gedcom_families)
    known = {p["id"] for p in persons}
    name_pairs, name_candidates = _name_pairs(persons, cfg.get("shares_name_with", {}))
    visibility = {bundle_id(k): v for k, v in visibility.items()}

    families = []
    for fid, f in gedcom_families.items():
        partners = [bundle_id(gedcom.value(f, t)) for t in ("HUSB", "WIFE") if gedcom.value(f, t)]
        children = [bundle_id(k["val"]) for k in gedcom.kids(f, "CHIL")]
        partners = [p for p in dict.fromkeys(partners) if p in known]
        children = [c for c in dict.fromkeys(children) if c in known]
        # public when a partner is: a hidden partner becomes a placeholder and the couple's
        # events stay family-only (R-03, make_public)
        public = any(visibility[p] == "public" for p in partners)
        family: dict[str, Any] = {
            "id": bundle_id(fid),
            "partners": partners,
            "children": children,
            "visibility": "public" if public else "family",
        }
        if family_events.get(fid):
            family["events"] = family_events[fid]
        families.append(family)
    by_partners = {frozenset(f["partners"]): f for f in families if f["partners"]}
    for x in cfg.get("extra_families", []):  # register-only family links
        partners = list(dict.fromkeys(x.get("partners", [])))
        children = list(dict.fromkeys(x.get("children", [])))
        unknown = [i for i in partners + children if i not in known]
        if unknown:
            raise ImportFailure(f"extra family {x['id']}: persons not in the bundle: {unknown}")
        existing = by_partners.get(frozenset(partners))
        if existing:
            existing["children"] += [c for c in children if c not in existing["children"]]
            continue
        if x["id"] in {f["id"] for f in families}:
            raise ImportFailure(f"extra family {x['id']}: id clashes with a family")
        family = {
            "id": x["id"],
            "partners": partners,
            "children": children,
            "visibility": "public"
            if any(visibility[p] == "public" for p in partners)
            else "family",
        }
        families.append(family)
        by_partners[frozenset(partners)] = family
    roots = [bundle_id(r) for r in cfg.get("roots") or []]
    _check_roots(roots, known, families)
    pages = {os.path.realpath(p) for d in cfg.get("documents", []) for p in d["pages"]}
    media, sources = _media(cfg.get("media", []), known, visibility, pages)
    documents = _documents(cfg.get("documents", []), media, sources, known, visibility)
    _clamp_crops(media)
    _check_types(media)
    awards, emblems, emblem_sources = _awards(cfg.get("awards", []), persons, media)
    media += emblems
    sources.update(emblem_sources)
    doc_vis = {d["id"]: d["visibility"] for d in documents}
    claims = _claims(cfg.get("evidence", []), known, visibility, doc_vis)
    narratives = _narratives(cfg.get("narratives", []), known, visibility, doc_vis, roots)

    stamp = (now or datetime.datetime.now(datetime.UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest: dict[str, Any] = {
        "schema_version": CONTRACT_VERSION,
        "generated_at": stamp,
        "languages": cfg["languages"],
        "counts": {
            "persons": len(persons),
            "families": len(families),
            "media": len(media),
            "documents": len(documents),
            **({"claims": len(claims)} if cfg.get("evidence") else {}),
            **({"narratives": len(narratives)} if cfg.get("narratives") else {}),
            **({"awards": len(awards)} if cfg.get("awards") else {}),
        },
        "generator": cfg.get("generator", {"name": "kinship import gedcom", "version": _version()}),
    }
    if roots:
        manifest["roots"] = roots
    bundle = {
        "manifest": manifest,
        "persons": persons,
        "families": families,
        "media": media,
        "documents": documents,
        **({"evidence": claims} if cfg.get("evidence") else {}),
        **({"narratives": narratives} if cfg.get("narratives") else {}),
        **({"awards": awards} if cfg.get("awards") else {}),
    }
    partial = final.with_name(final.name + ".partial")
    if partial.exists():
        raise ImportFailure(f"a previous import's leftover is in the way: {partial}")
    site_partial = Path(f"{site_out}.partial") if site_out else None
    (partial / "files").mkdir(parents=True)
    try:
        for name, obj in bundle.items():
            _dump(obj, partial / f"{name}.json")
        for sha, source in sources.items():
            shutil.copyfile(source, partial / "files" / sha)
        try:
            load_bundle(partial)  # the build's own checks, before anything is kept
        except BundleError as exc:
            raise ImportFailure(f"the import made an invalid bundle:\n{exc}") from exc
        if site_partial:  # written before anything is kept, so its failure leaves nothing
            _dump(
                {k: cfg["site"][k] for k in ("title", "intro") if cfg["site"].get(k)}, site_partial
            )
        if final.exists():
            final.rmdir()
        partial.rename(final)
        if site_partial:
            site_partial.replace(site_out)
    finally:
        shutil.rmtree(partial, ignore_errors=True)
        if site_partial:
            site_partial.unlink(missing_ok=True)
    return {
        "persons": len(persons),
        "public_persons": sum(p["visibility"] == "public" for p in persons),
        "families": len(families),
        "public_families": sum(f["visibility"] == "public" for f in families),
        "extra_persons": len(cfg.get("extra_persons", [])),
        "media": len(media),
        "public_media": sum(m["visibility"] == "public" for m in media),
        "crops": sum("crop_of" in m for m in media),
        "documents": len(documents),
        "public_documents": sum(d["visibility"] == "public" for d in documents),
        "claims": len(claims),
        "public_claims": sum(c["visibility"] == "public" for c in claims),
        "narratives": len(narratives),
        "public_narratives": sum(n["visibility"] == "public" for n in narratives),
        "awards": len(awards),
        "public_awards": sum(a["visibility"] == "public" for a in awards),
        "award_events": sum(e["type"] == "award" for p in persons for e in p.get("events", [])),
        **names_done,
        "shares_name_with": name_pairs,
        "shares_name_candidates": name_candidates,
        "documents_unknown_persons": sorted(
            {bundle_id(x) for d in cfg.get("documents", []) for x in d.get("persons", [])} - known
        ),
    }


def _version() -> str:
    try:
        return metadata.version("kinship-site")
    except metadata.PackageNotFoundError:
        return "unknown"
