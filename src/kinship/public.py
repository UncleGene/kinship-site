"""Build the public model from a validated bundle (R-03, ADR-002, ADR-008, ADR-009).

Public templates receive only the PublicSite returned by make_public. Non-public persons
never enter it: in family structure they become Placeholders carrying an opaque ID and
nothing else; everywhere else they are removed, and free text or scans that could name
them are dropped or withheld.
"""

from __future__ import annotations

import copy
import hashlib
import hmac
import json
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Any

from kinship.validate import Bundle, public_award_events

# ADR-019, ADR-068: claims that say the tree is wrong stay in the family area, whatever their
# visibility; open (unresolved) claims follow R-03 like the others.
FAMILY_ONLY_STATUSES = ("contradicted",)
# ADR-028, ADR-033: research markers and a narrative's readers stay in the family area,
# and only findings are public narratives (questions, status and checked-no-result texts
# are not). ADR-041: public persons and claims keep their research marker. ADR-044: a public
# version's link names its family original, so it stays in the family area. ADR-046: a
# narrative's roots name research roots, who may be living.
FAMILY_ONLY_FIELDS = ("research", "readers", "public_version_of", "roots")
PUBLIC_MARKER = ("research",)  # kept by `_public_copy(..., keep=PUBLIC_MARKER)` only
PUBLIC_NARRATIVE_KINDS = ("finding",)


class PrivacyError(Exception):
    """The public model cannot be built safely; the build must stop."""


@dataclass(frozen=True)
class Placeholder:
    """A non-public person shown only as a position in public family structure.

    `surnames` holds (language, surname) pairs only when a public member of a public family
    the placeholder appears in already shows that surname (ADR-020); otherwise it is empty.
    """

    id: str
    surnames: tuple[tuple[str, str], ...] = ()


FEMININE = re.compile(r"(ов|ев|ёв|ин|ын|ov|ev|in|yn)а$|(ов|ев|ёв|ин|ын|ov|ev|in|yn)a$")
ADJECTIVAL = (("ская", "ский"), ("цкая", "цкий"), ("skaya", "sky"), ("tskaya", "tsky"))


def surname_stem(surname: str) -> str:
    """The surname with a Russian feminine ending folded to the masculine one, in Cyrillic
    or transliterated, so Верескова and Вересков (or Vereskova and Vereskov) match."""
    s = surname.strip().lower().replace("ё", "е")
    if len(s) < 5:  # too short to tell an ending from the name ("Ева")
        return s
    for fem, masc in ADJECTIVAL:
        if s.endswith(fem):
            return s[: -len(fem)] + masc
    return FEMININE.sub(lambda m: m.group(1) or m.group(2), s)


Member = str | Placeholder  # a public person ID, or a placeholder


@dataclass(frozen=True)
class Branch:
    """A research root's branch as one part shows it (ADR-046): named from the root's
    parents, father first; its persons; and the narratives anchored to it. `root` is set in
    the family area only: on public pages a root is never named."""

    parents: tuple[str, ...]
    members: frozenset[str]
    narratives: frozenset[str] = frozenset()
    root: str | None = None
    # the family record of the root's birth, which the branch page's tree is centred on
    # (ADR-049); on public pages only when that record is public
    family: str | None = None
    # members joined because this is their nearest branch, not by ADR-046's rule (ADR-050)
    attached: frozenset[str] = frozenset()


def research_branches(bundle: Bundle) -> list[Branch]:
    """Each root's branch over the whole family graph, in the manifest's order: the root,
    their ancestors, everyone descended from these, and the partners of all of them
    (ADR-046). The contract has no step or adoptive links, so a family's children are
    both partners' children. Anyone else with a family link joins their nearest branch,
    counted in family links, ties to the earlier root (ADR-050)."""
    persons = {p["id"]: p for p in bundle.persons}
    parents: dict[str, list[str]] = defaultdict(list)
    kids: dict[str, set[str]] = defaultdict(set)
    partners: dict[str, set[str]] = defaultdict(set)
    for f in bundle.families:
        for c in f["children"]:
            parents[c] += [p for p in f["partners"] if p not in parents[c]]
        for p in f["partners"]:
            kids[p].update(f["children"])
            partners[p].update(q for q in f["partners"] if q != p)

    branches = []
    for root in bundle.manifest.get("roots", []):
        blood = _walk(_walk({root}, parents), kids)
        members = blood | {q for pid in blood for q in partners.get(pid, ())}
        first = next((f for f in bundle.families if root in f["children"]), None)
        couple = sorted(
            first["partners"] if first else (), key=lambda p: persons[p]["sex"] != "male"
        )
        anchored = {n["id"] for n in bundle.narratives if root in n.get("roots", ())}
        branches.append(
            Branch(
                tuple(couple),
                frozenset(members),
                frozenset(anchored),
                root,
                first["id"] if first else None,
            )
        )
    return _attach(branches, _links(bundle.families))


def _walk(start: set[str], step: dict[str, Any]) -> set[str]:
    """Everyone reachable from start along step, start included."""
    seen, todo = set(start), list(start)
    while todo:
        for nxt in step.get(todo.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return seen


def _links(families: list[dict[str, Any]]) -> dict[str, set[str]]:
    """Everyone a person shares a family record with: partners, parents and children."""
    links: dict[str, set[str]] = defaultdict(set)
    for f in families:
        members = set(f["partners"]) | set(f["children"])
        for m in members:
            links[m] |= members - {m}
    return links


def _attach(branches: list[Branch], links: dict[str, set[str]]) -> list[Branch]:
    """Each person in no branch but linked to one joins the nearest, breadth first; at
    equal distance the earlier root wins (ADR-050)."""
    owner: dict[str, int] = {}
    for i, b in enumerate(branches):
        for m in b.members:
            owner.setdefault(m, i)
    frontier = sorted(owner, key=lambda m: (owner[m], m))
    joined: dict[int, set[str]] = defaultdict(set)
    while frontier:
        nxt = []
        for pid in frontier:
            for other in sorted(links.get(pid, ())):
                if other not in owner:
                    owner[other] = owner[pid]
                    joined[owner[pid]].add(other)
                    nxt.append(other)
        frontier = nxt
    return [
        replace(b, members=b.members | joined[i], attached=frozenset(joined[i]))
        for i, b in enumerate(branches)
    ]


def _public_links(bundle: Bundle, public: set[str]) -> dict[str, set[str]]:
    """Family links between public persons through public family records only."""
    shown = [f for f in bundle.families if f["visibility"] == "public"]
    return {pid: ms & public for pid, ms in _links(shown).items() if pid in public}


def withhold(bundle: Bundle) -> Bundle:
    """The bundle with withheld persons made family-only, for everything public (ADR-050):
    a public person in no branch of ADR-046's rule who has family links, none of them
    reaching a branch member through public persons and public family records. Their only
    tie to the researched families runs through living or family-only people, so showing
    them publicly would expose that tie. Without roots nothing is withheld."""
    if not bundle.manifest.get("roots"):
        return bundle
    public = {p["id"] for p in bundle.persons if p["visibility"] == "public"}
    core = set().union(*(b.members - b.attached for b in research_branches(bundle)))
    linked = {pid for pid, ms in _links(bundle.families).items() if ms}
    reached = _walk(core & public, _public_links(bundle, public))
    held = ((public - core) & linked) - reached
    if not held:
        return bundle
    persons = [{**p, "visibility": "family"} if p["id"] in held else p for p in bundle.persons]
    return replace(bundle, persons=persons)


def public_branches(
    branches: list[Branch],
    public_ids: set[str],
    narrative_ids: set[str],
    family_ids: set[str],
    links: dict[str, set[str]],
) -> tuple[Branch, ...]:
    """The same groups on public pages, public persons only (ADR-046): named from public
    parents only, never naming the root; a branch with no public parent is not shown. Its
    tree is centred on the root's birth family only when that record is public (ADR-049).
    People outside ADR-046's membership join their nearest branch again, through public
    persons and public records only (`links`), so no public grouping rests on a tie
    through a hidden person (ADR-050)."""
    core = [replace(b, members=b.members - b.attached, attached=frozenset()) for b in branches]
    branches = _attach(core, links)
    shown = []
    for b in branches:
        couple = tuple(p for p in b.parents if p in public_ids)
        if couple:
            members = b.members & frozenset(public_ids)
            family = b.family if b.family in family_ids else None
            shown.append(
                Branch(couple, members, b.narratives & frozenset(narrative_ids), family=family)
            )
    return tuple(shown)


@dataclass(frozen=True)
class PublicFamily:
    id: str
    partners: tuple[Member, ...]
    children: tuple[Member, ...]
    events: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class PublicSite:
    manifest: dict[str, Any]
    persons: dict[str, dict[str, Any]]
    families: tuple[PublicFamily, ...]
    media: tuple[dict[str, Any], ...]
    documents: tuple[dict[str, Any], ...]
    claims: tuple[dict[str, Any], ...]
    narratives: tuple[dict[str, Any], ...] = ()
    awards: tuple[dict[str, Any], ...] = ()  # only those public award events use (ADR-067)
    # public persons in no public family record -> public persons they share a record with,
    # of any visibility: placement in a branch only, never the record (ADR-043)
    links: dict[str, frozenset[str]] = field(default_factory=dict)
    # research roots' branches over the whole family graph, public persons only (ADR-046)
    branches: tuple[Branch, ...] = ()
    solo: dict[str, str] = field(default_factory=dict)  # of `solo_photos`, what is public

    @property
    def placeholder_ids(self) -> frozenset[str]:
        return frozenset(
            m.id
            for f in self.families
            for m in f.partners + f.children
            if isinstance(m, Placeholder)
        )


def solo_photos(media: Iterable[dict[str, Any]]) -> dict[str, str]:
    """Photos of one person alone, sha256 -> person ID, close-ups cut from a larger photo
    first (ADR-073). Call it with the whole bundle's media: once hidden people are filtered
    out of a photo, one of two people looks alone. A photo with crops is never one itself."""
    photos = [m for m in media if m.get("kind") == "photo"]
    cut = {m["crop_of"] for m in photos if "crop_of" in m}
    found = {}
    for m in sorted(photos, key=lambda m: "crop_of" not in m):
        people = {d["person_id"] for d in m.get("depicted", [])}
        if len(people) == 1 and m["sha256"] not in cut:
            found[m["sha256"]] = people.pop()
    return found


def _bundle_key(bundle: Bundle) -> bytes:
    """SHA-256 over the whole bundle: media files are covered through their hashes."""
    content = {
        "manifest": bundle.manifest,
        "persons": bundle.persons,
        "families": bundle.families,
        "media": bundle.media,
        "documents": bundle.documents,
        "claims": bundle.claims,
    }
    canonical = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).digest()


def _placeholder_id(key: bytes, source_id: str) -> str:
    digest = hmac.new(key, source_id.encode("utf-8"), hashlib.sha256).hexdigest()
    return "private-" + digest[:16]


def _justified_members(public_ids: set[str], families: list[dict[str, Any]]) -> dict[str, set[str]]:
    """Members each public family may show, by the traversal of R-03.

    A member appears in a family only through an edge the traversal used: upward from a
    public person or ancestor who is a child of the family (adds its partners), or downward
    from a public person or descendant who is a partner (adds its partners and children).
    Partner placeholders are not traversed further, so in-laws, siblings reached only
    through placeholder parents, and families linking only such placeholders stay hidden.
    """
    as_child: dict[str, list[dict[str, Any]]] = defaultdict(list)
    as_partner: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for f in families:
        for c in f["children"]:
            as_child[c].append(f)
        for p in f["partners"]:
            as_partner[p].append(f)

    members: dict[str, set[str]] = defaultdict(set)
    up, seen_up = list(public_ids), set(public_ids)
    while up:
        person = up.pop()
        for f in as_child[person]:
            members[f["id"]].update([person, *f["partners"]])
            for p in f["partners"]:
                if p not in seen_up:
                    seen_up.add(p)
                    up.append(p)
    down, seen_down = list(public_ids), set(public_ids)
    while down:
        person = down.pop()
        for f in as_partner[person]:
            members[f["id"]].update([*f["partners"], *f["children"]])
            for c in f["children"]:
                if c not in seen_down:
                    seen_down.add(c)
                    down.append(c)
    return members


def _ordered(
    members: list[str], shown: set[str], public_ids: set[str], placeholders: dict[str, Placeholder]
) -> tuple[Member, ...]:
    """Shown public persons in bundle order, then placeholders ordered by their own IDs."""
    publics = [m for m in members if m in shown and m in public_ids]
    hidden = [placeholders[m] for m in members if m in shown and m not in public_ids]
    return tuple(publics) + tuple(sorted(hidden, key=lambda p: p.id))


NAME_PREFERENCE = {"birth": 0, "married": 1, "variant": 2, "nickname": 3}


def _shared_surnames(
    pid: str, neighbours: set[str], persons: dict[str, dict[str, Any]]
) -> tuple[tuple[str, str], ...]:
    """ADR-020: per language, the person's own surname (birth first) whose stem a public
    neighbour's surname in that language already shows; nothing new is revealed."""
    shown = {
        (n["lang"], surname_stem(n["surname"]))
        for q in neighbours
        for n in persons[q]["names"]
        if "surname" in n
    }
    found: dict[str, str] = {}
    names = sorted(persons[pid]["names"], key=lambda n: NAME_PREFERENCE[n["type"]])
    for n in names:
        if "surname" in n and n["lang"] not in found:
            if (n["lang"], surname_stem(n["surname"])) in shown:
                found[n["lang"]] = n["surname"]
    return tuple(sorted(found.items()))


def _public_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    """Allowlisted manifest: no counts (they reveal non-public totals), no generator."""
    return {
        "schema_version": manifest["schema_version"],
        "languages": list(manifest["languages"]),
    }


def _public_copy(record: dict[str, Any], keep: tuple[str, ...] = ()) -> dict[str, Any]:
    """A deep copy of a record without its family-only fields, but those in `keep`."""
    item = copy.deepcopy(record)
    for key in FAMILY_ONLY_FIELDS:
        if key not in keep:
            item.pop(key, None)
    return item


def event_versions(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Events as versions (ADR-047), in record order: each event that is no alternative,
    with the alternatives after it of its type (`alternatives`) and, when it is
    conflicting, the conflicting events of its type right after it (`versions`, the most
    likely first). Validation rejects an alternative before any event of its type."""
    groups: list[dict[str, Any]] = []
    last: dict[str, dict[str, Any]] = {}
    for event in events:
        kind = event["type"]
        if event.get("alternative"):
            last[kind]["alternatives"].append(event)
            continue
        prev = groups[-1]["event"] if groups else None
        if (
            event.get("status") == "conflicting"
            and prev is not None
            and prev["type"] == kind
            and prev.get("status") == "conflicting"
        ):
            groups[-1]["versions"].append(event)
            continue
        group = {"event": event, "alternatives": [], "versions": []}
        groups.append(group)
        last[kind] = group
    return groups


def public_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """ADR-047: one version of each event. Alternatives stay in the family area; of
    conflicting events of a type only the first, the most likely, is public, as a
    hypothesis, so no public page says that records disagree. Validation keeps the versions
    of one event together; this filter does not rely on it (fail closed)."""
    shown, disputed = [], set()
    for event in events:
        if event.get("alternative"):
            continue
        event = copy.deepcopy(event)
        if event.get("status") == "conflicting":
            if event["type"] in disputed:
                continue
            disputed.add(event["type"])
            event["status"] = "hypothesis"
        shown.append(event)
    return shown


def record_links(bundle: Bundle, ids: set[str], unlinked: set[str]) -> dict[str, frozenset[str]]:
    """For each person of `unlinked`, the persons of `ids` who share a claim, document or
    narrative with them (ADR-043): the research knows how such a person is related, but
    the bundle carries no family record for them."""
    records = (*bundle.claims, *bundle.documents, *bundle.narratives)
    links = {}
    for pid in sorted(unlinked):
        shared = {q for r in records if pid in r["persons"] for q in r["persons"]}
        if shared & ids - {pid}:
            links[pid] = frozenset(shared & ids - {pid})
    return links


def make_public(bundle: Bundle) -> PublicSite:
    bundle = withhold(bundle)  # tied to the families only through hidden people (ADR-050)
    persons = {p["id"]: p for p in bundle.persons}
    public_ids = {pid for pid, p in persons.items() if p["visibility"] == "public"}
    public_families = [f for f in bundle.families if f["visibility"] == "public"]
    # ADR-067: only the awards, and their emblems, that public award events use; after the
    # withholding above, so a withheld person's awards go with them
    used = {e["award"] for e in public_award_events(bundle.persons)}
    awards = [
        _public_copy(a) for a in bundle.awards if a["id"] in used and a["visibility"] == "public"
    ]
    emblems = {a["image"] for a in awards if "image" in a}

    justified = _justified_members(public_ids, public_families)
    hidden_shown = {m for ms in justified.values() for m in ms} - public_ids
    key = _bundle_key(bundle)
    ids = {pid: _placeholder_id(key, pid) for pid in sorted(hidden_shown)}
    source_ids = (
        set(persons)
        | {f["id"] for f in bundle.families}
        | {d["id"] for d in bundle.documents}
        | {c["id"] for c in bundle.claims}
    )
    clashes = sorted(set(ids.values()) & source_ids)
    if clashes or len(set(ids.values())) != len(ids):
        raise PrivacyError(
            f"placeholder ID collides with a source ID or another placeholder: {clashes}"
        )

    neighbours: dict[str, set[str]] = {pid: set() for pid in hidden_shown}
    for f in public_families:
        shown = justified.get(f["id"], set())
        members = (set(f["partners"]) | set(f["children"])) & shown
        for pid in members - public_ids:
            neighbours[pid] |= members & public_ids
    placeholders = {
        pid: Placeholder(ids[pid], _shared_surnames(pid, neighbours[pid], persons))
        for pid in hidden_shown
    }

    families = []
    for f in public_families:
        shown = justified.get(f["id"], set())
        partners = _ordered(f["partners"], shown, public_ids, placeholders)
        children = _ordered(f["children"], shown, public_ids, placeholders)
        if len(partners) + len(children) < 2:
            continue
        all_partners_public = all(p in public_ids for p in f["partners"])
        events = tuple(public_events(f.get("events", []))) if all_partners_public else ()
        families.append(PublicFamily(f["id"], partners, children, events))

    def is_public(person_id: str) -> bool:
        return person_id in public_ids

    def is_public_depicted(entry: dict[str, Any]) -> bool:
        # Non-public if either the person record or the depicted entry is (fail closed).
        return entry["visibility"] == "public" and is_public(entry["person_id"])

    public_media = {m["sha256"] for m in bundle.media if m["visibility"] == "public"}
    kept = {
        d["id"]
        for d in bundle.documents
        if d["visibility"] == "public"
        and all(is_public(p) for p in d["persons"])
        and all(sha in public_media for sha in d["media"])
    }
    # A page shared with a withheld document may show what made it non-public: withhold
    # every document using such a page, until nothing changes.
    while True:
        withheld_pages = {
            sha for d in bundle.documents if d["id"] not in kept for sha in d["media"]
        }
        still = {
            d["id"]
            for d in bundle.documents
            if d["id"] in kept and not withheld_pages & set(d["media"])
        }
        if still == kept:
            break
        kept = still
    documents = [_public_copy(d) for d in bundle.documents if d["id"] in kept]

    # ADR-033: whoever a crop shows, its original shows too
    in_crops: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in bundle.media:
        if "crop_of" in m:
            in_crops[m["crop_of"]] += m.get("depicted", [])
    media = []
    for m in bundle.media:
        if m["visibility"] != "public" or m["sha256"] in withheld_pages:
            continue
        if m["kind"] == "emblem" and m["sha256"] not in emblems:
            continue
        item = _public_copy(m)
        depicted = item.get("depicted", [])
        if not all(is_public_depicted(d) for d in depicted + in_crops[m["sha256"]]):
            item.pop("title", None)
            item.pop("caption", None)
        item["depicted"] = [d for d in depicted if is_public_depicted(d)]
        media.append(item)
    # ADR-033: a crop goes only where its original goes (validation already requires a
    # public original for a public crop; this keeps the rule if a filter above drops one).
    shown = {m["sha256"] for m in media}
    media = [m for m in media if m.get("crop_of", m["sha256"]) in shown]

    claims = [
        _public_copy(c, keep=PUBLIC_MARKER)
        for c in bundle.claims
        if c["visibility"] == "public"
        and c["status"] not in FAMILY_ONLY_STATUSES  # ADR-019
        and all(is_public(p) for p in c["persons"])
        and all(doc in kept for doc in c["documents"])
        and all(doc in kept for g in c.get("independence_groups", []) for doc in g)
    ]
    # contract 1.12.0: a derived claim names only the public claims it rests on; one resting
    # on family-only claims alone keeps its kind and names none
    shown_claims = {c["id"] for c in claims}
    for c in claims:
        depends = [d for d in c.pop("depends_on", []) if d in shown_claims]
        if depends:
            c["depends_on"] = depends
    # ADR-013: with no references, the narrative's own visibility alone decides.
    narratives = [
        _public_copy(n)
        for n in bundle.narratives
        if n["visibility"] == "public"
        and n.get("kind", "finding") in PUBLIC_NARRATIVE_KINDS
        and "readers" not in n  # written for particular relatives: family area only (ADR-033)
        and all(is_public(p) for p in n["persons"])
        and all(doc in kept for doc in n["documents"])
    ]

    public_persons = []
    for pid in persons:
        if pid in public_ids:
            person = _public_copy(persons[pid], keep=PUBLIC_MARKER)
            if "events" in person:
                person["events"] = public_events(person["events"])
            public_persons.append(person)
    return PublicSite(
        manifest=_public_manifest(bundle.manifest),
        persons={p["id"]: p for p in public_persons},
        families=tuple(families),
        media=tuple(media),
        documents=tuple(documents),
        claims=tuple(claims),
        narratives=tuple(narratives),
        awards=tuple(awards),
        links=record_links(
            bundle,
            public_ids,
            public_ids - {m for f in families for m in f.partners + f.children},
        ),
        branches=public_branches(
            research_branches(bundle),
            public_ids,
            {n["id"] for n in narratives},
            {f.id for f in families},
            _public_links(bundle, public_ids),
        ),
        solo={
            sha: pid
            for sha, pid in solo_photos(bundle.media).items()
            if sha in {m["sha256"] for m in media} and pid in public_ids
        },
    )
