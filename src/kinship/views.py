"""Page views and page writing shared by the public site and the family area.

Works on neutral data (an Area); it never decides what is public. render.py builds a
public Area from PublicSite only; family.py builds the family Area from the full model.
"""

from __future__ import annotations

import datetime
import hashlib
import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import cached_property
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from jinja2 import Environment, PackageLoader, StrictUndefined

from kinship.fmt import (
    Localized,
    catalogue,
    date_sort_key,
    format_date,
    format_day,
    format_name,
    format_place,
    format_year,
    pick,
    plain,
    prose,
    sort_key,
)
from kinship.public import Branch, Member, Placeholder, event_versions


def search_fold(text: str) -> str:
    """Search keywords as static/search.js folds queries: lower case, ё as е, single spaces.

    Not names.fold: casefold has no JavaScript counterpart, and index and query must match
    exactly. A test runs both on the same strings."""
    # str.split() whitespace plus what JavaScript's \s also covers (the byte-order mark)
    return " ".join(text.lower().replace("ё", "е").replace("\ufeff", " ").split())


# the landing page of each part: how much of each kind it shows
LANDING_FOUNDERS = 6
LANDING_SURNAMES = 12
LANDING_FINDINGS = 3
LANDING_PHOTOS = 8

# document types listed with the photos rather than the records, headstones in a group of
# their own; their pages and citations stay those of documents (contract 1.6.0, ADR-064)
PHOTO_TYPES = ("photo", "headstone")


@dataclass(frozen=True)
class Household:
    partners: tuple[Member, ...]
    children: tuple[Member, ...]
    events: tuple[dict[str, Any], ...]
    id: str = ""  # the family record's ID


@dataclass(frozen=True)
class Area:
    """One part of the site: its URL prefix, records and robots policy."""

    prefix: str  # "" for the public site, "/family" for the family area
    noindex: bool
    title: dict[str, str]
    languages: list[str]
    persons: dict[str, dict[str, Any]]
    households: tuple[Household, ...]
    documents: dict[str, dict[str, Any]] = field(default_factory=dict)
    media: dict[str, dict[str, Any]] = field(default_factory=dict)  # by source sha256
    media_urls: dict[str, str] = field(default_factory=dict)  # source sha256 -> file URL
    # source sha256 -> smaller copies of an image ("thumb", "web") -> URL; absent: full file
    media_sizes: dict[str, dict[str, str]] = field(default_factory=dict)
    claims: tuple[dict[str, Any], ...] = ()  # evidence claims visible in this part (R-17)
    narratives: tuple[dict[str, Any], ...] = ()  # findings visible in this part (ADR-022)
    # persons in no family record -> persons they share a record with (ADR-043)
    links: dict[str, frozenset[str]] = field(default_factory=dict)
    branches: tuple[Branch, ...] = ()  # research roots' branches in this part (ADR-046)
    awards: dict[str, dict[str, Any]] = field(default_factory=dict)  # by id (ADR-067)
    solo: dict[str, str] = field(default_factory=dict)  # photos of one person alone (ADR-073)

    @property
    def has_tree(self) -> bool:
        """Whether this part has an interactive tree: people and families (ADR-073)."""
        return bool(self.persons and self.households)

    @property
    def has_findings(self) -> bool:
        """Whether this part has a findings page: narratives or research marks (ADR-041)."""
        return bool(self.narratives) or any(
            is_finding(r) for r in (*self.persons.values(), *self.claims)
        )

    @cached_property
    def recent_from(self) -> datetime.date | None:
        """The first day a finding's mark still shows (ADR-055): the Monday RECENT_WEEKS - 1
        weeks before the week of this part's newest marked record, confirmations included as
        the research weeks list them, so builds stay reproducible."""
        days = [
            r["found_on"]
            for r in (*self.persons.values(), *self.claims)
            if r.get("research") and "found_on" in r
        ]
        if not days:
            return None
        return monday(max(days)) - datetime.timedelta(weeks=RECENT_WEEKS - 1)

    @property
    def records(self) -> list[dict[str, Any]]:
        """Documents that are records, not photographs (ADR-064)."""
        return [d for d in self.documents.values() if d.get("type") not in PHOTO_TYPES]

    @property
    def pictured(self) -> int:
        """How many documents are photographs or headstones, listed as photos (ADR-064)."""
        return len(self.documents) - len(self.records)

    def typed(self, kind: str) -> list[dict[str, Any]]:
        """Documents of one type, e.g. the photographs among them (ADR-064)."""
        return [d for d in self.documents.values() if d.get("type") == kind]

    @property
    def pages_of_documents(self) -> set[str]:
        return {sha for d in self.documents.values() for sha in d["media"]}

    @property
    def photos(self) -> list[str]:
        """Media with a page of their own: every item that is not a document page or a crop
        here (of a photo, ADR-033, or an excerpt of a page, ADR-069). The build has dropped
        loose items not typed `photo` (ADR-030), so these are photographs."""
        pages = self.pages_of_documents
        return [
            sha
            for sha, item in self.media.items()
            if sha not in pages
            and item.get("crop_of") not in self.media
            and item["kind"] != "emblem"  # an award's image, shown with its award (ADR-067)
        ]

    @cached_property
    def _crops(self) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for sha, item in self.media.items():
            if "crop_of" in item:
                found.setdefault(item["crop_of"], []).append(sha)
        return found

    def crops(self, sha: str) -> list[str]:
        """Crops cut from this item (of a photo, ADR-033, or excerpts of a page, ADR-069), shown
        with it rather than on their own."""
        return self._crops.get(sha, [])

    def depicts(self, sha: str, pid: str) -> bool:
        """Whether the photo, or a crop of it, shows the person."""
        return any(
            pid in {e["person_id"] for e in self.media[s].get("depicted", [])}
            for s in (sha, *self.crops(sha))
        )


class Lang:
    """URL and text helpers for one language tree of an area; the first language is at its root."""

    def __init__(self, area: Area, lang: str):
        self.area = area
        self.lang = lang
        self.order = area.languages
        self.ui = catalogue(lang)

    def url(self, path: str, lang: str | None = None) -> str:
        lang = lang or self.lang
        return self.area.prefix + (path if lang == self.order[0] else f"/{lang}{path}")

    def text(self, value: dict[str, str]) -> Localized:
        return pick(value, self.lang, self.order)

    def primary_name(self, person: dict[str, Any]) -> dict[str, str]:
        for lang in (self.lang, *self.order):
            for name in person["names"]:
                if name["lang"] == lang:
                    return name
        return person["names"][0]

    def name(self, person: dict[str, Any]) -> Localized:
        name = self.primary_name(person)
        return Localized(format_name(name), name["lang"])

    def member(self, member: Member) -> dict[str, Any]:
        if isinstance(member, Placeholder):
            surnames = dict(member.surnames)
            for lang in (self.lang, *self.order):
                if lang in surnames:  # a surname public relatives already show (ADR-020)
                    text = self.ui["private_with_surname"].format(surnames[lang])
                    return {"name": Localized(text, lang), "href": None}
            return {"name": Localized(self.ui["private_person"], self.lang), "href": None}
        person = self.area.persons[member]
        return {
            "name": self.name(person),
            "href": self.url(f"/person/{member}/"),
            # an uncertain person is tagged wherever they are linked (ADR-070)
            "uncertain": self.certainty_label(person),
        }

    def certainty_label(self, person: dict[str, Any]) -> str | None:
        return self.ui["certainty"][person["certainty"]] if "certainty" in person else None

    def document_title(self, doc: dict[str, Any]) -> Localized:
        """ "Type: main persons" when the bundle gives both (contract 1.4.0, ADR-052), else
        the exporter's title."""
        principals = [p for p in doc.get("principals", []) if p in self.area.persons]
        if "type" in doc and principals:
            names = [self.name(self.area.persons[p]).text for p in principals]
            joined = (
                names[0]
                if len(names) == 1
                else (", ".join(names[:-1]) + f" {self.ui['and']} " + names[-1])
            )
            label = self.ui["document_type"][doc["type"]]  # every type labelled (tested)
            return Localized(f"{label}: {joined}", self.lang)
        if "title" in doc:
            return self.text(doc["title"])
        return Localized(self.ui["document_n"].format(doc["id"]), self.lang)

    def relevance_label(self, doc: dict[str, Any]) -> str | None:
        """The label of a document not shown to be about the family, wherever it is listed,
        found or cited (ADR-072)."""
        return self.ui["relevance"][doc["relevance"]] if "relevance" in doc else None

    def photo_title(self, item: dict[str, Any]) -> Localized:
        if "title" in item:
            return self.text(item["title"])
        if "date" in item:
            return Localized(format_date(item["date"], self.lang), self.lang)
        return Localized(self.ui["photo"], self.lang)

    def thumb(self, sha: str, size: str = "thumb") -> str | None:
        """The published image at a size ("thumb" for cards, "web" for pages), or None for a
        PDF or a file not shown here."""
        if sha in self.area.media_urls and self.area.media[sha]["mime"].startswith("image/"):
            return self.area.media_sizes.get(sha, {}).get(size, self.area.media_urls[sha])
        return None

    def document_link(self, doc: dict[str, Any]) -> dict[str, Any]:
        first = doc["media"][0] if doc["media"] else None
        if first and self.area.crops(first):  # the first page's first excerpt (ADR-069)
            first = self.area.crops(first)[0]
        return {
            "name": self.document_title(doc),
            "href": self.url(f"/document/{doc['id']}/"),
            "thumb": self.thumb(first) if first else None,
            "new": doc.get("research") == "new",  # family area only: the public model drops it
            "relevance": self.relevance_label(doc),
        }

    def photo_link(self, sha: str) -> dict[str, Any]:
        item = self.area.media[sha]
        return {
            "name": self.photo_title(item),
            "href": self.url(f"/photo/{sha}/"),
            "thumb": self.thumb(sha),
            "new": any(
                self.area.media[s].get("research") == "new" for s in (sha, *self.area.crops(sha))
            ),
        }

    def records_of(self, pid: str) -> dict[str, list[dict[str, Any]]]:
        """This part's documents naming the person, photos showing them, and their
        headstones, as links; photographs typed as documents join the photos (ADR-064)."""

        def naming(docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [self.document_link(d) for d in docs if pid in d["persons"]]

        return {
            # their own records first (contract 1.4.0, ADR-052)
            "documents": naming(
                sorted(self.area.records, key=lambda d: pid not in d.get("principals", ()))
            ),
            "photos": [
                self.photo_link(sha) for sha in self.area.photos if self.area.depicts(sha, pid)
            ]
            + naming(self.area.typed("photo")),
            "headstones": naming(self.area.typed("headstone")),
        }

    def crumbs(self, *trail: dict[str, Any]) -> list[dict[str, Any]]:
        """Breadcrumbs from this area's home; the last item, the current page, has no href."""
        return [{"name": self.text(self.area.title), "href": self.url("/")}, *trail]

    def here(self, name: Localized | str) -> dict[str, Any]:
        text = name if isinstance(name, Localized) else Localized(name, self.lang)
        return {"name": text, "href": None}

    def surname_groups(self, only: set[str] | None = None) -> list[dict[str, Any]]:
        """Persons (all, or `only` these), with life years, under every family name they bear
        in this language (R-16): a surname's base form when the bundle gives one (ADR-033),
        Russian order."""
        groups: dict[str, list[str]] = {}
        for pid, person in self.area.persons.items():
            if only is not None and pid not in only:
                continue
            names = [n for n in person["names"] if n["lang"] == self.lang] or [
                self.primary_name(person)
            ]
            surnames = {n.get("surname_base", n["surname"]) for n in names if "surname" in n} or {
                self.ui["no_surname"]
            }
            for surname in surnames:
                groups.setdefault(surname, []).append(pid)
        none = self.ui["no_surname"]
        order = sorted((s for s in groups if s != none), key=sort_key) + [none] * (none in groups)
        return [
            {
                "surname": s,
                "persons": [
                    {**self.member(pid), "years": _years(self.area.persons[pid])}
                    for pid in self.members_ids(groups[s])
                ],
            }
            for s in order
        ]

    def founders(self, limit: int = LANDING_FOUNDERS) -> list[dict[str, Any]]:
        """Couples (or single parents) with no known parents in this part, by how many
        descendants of this part they have: where the family begins (landing page)."""
        return [
            {"people": self._founder_people(partners), "count": len(line)}
            for partners, line in self.lines()[:limit]
        ]

    def surname(self, pid: str) -> str | None:
        """The person's birth surname in this language (else any surname they bear)."""
        person = self.area.persons[pid]
        names = [n for n in person["names"] if n["lang"] == self.lang] or [
            self.primary_name(person)
        ]
        names = sorted(names, key=lambda n: n["type"] != "birth")
        return next((n["surname"] for n in names if "surname" in n), None)

    def branch_title(self, branch: Branch) -> Localized:
        """A root's branch named by the father's surname and the mother's birth surname,
        "Иванов — Петрова"; one parent known gives one surname (ADR-046). A root with no
        known parents, family area only, is named by their own surname."""
        people = branch.parents or ((branch.root,) if branch.root else ())
        names = [n for n in (self.surname(p) for p in people) if n]
        return Localized(" — ".join(names) or self.ui["no_surname"], self.lang)

    def branch_cards(self) -> list[dict[str, Any]]:
        """The home page's branches (ADR-046): one card per root, in the manifest's order."""
        persons = self.area.persons
        marked = self.marked_ids()
        cards = []
        for i, b in enumerate(self.area.branches, 1):
            members = b.members & persons.keys()
            cards.append(
                {
                    "title": self.branch_title(b),
                    "href": self.url(f"/branch/{i}/"),
                    "parents": self._founder_people(b.parents),
                    "count": len(members),
                    "new": len(members & marked),
                }
            )
        return cards

    def marked_ids(self) -> set[str]:
        """Persons a research mark concerns: marked themselves, or the subject of a marked
        claim (ADR-026, ADR-041)."""
        persons = self.area.persons
        found = {pid for pid, p in persons.items() if is_finding(p)}
        for c in self.area.claims:
            if is_finding(c):
                found |= {pid for pid in subjects(c) if pid in persons}
        return found

    def _founder_people(self, partners: tuple[str, ...]) -> list[dict[str, Any]]:
        return [{**self.member(p), "years": _years(self.area.persons[p])} for p in partners]

    def lines(self) -> list[tuple[tuple[str, ...], set[str]]]:
        """Founder couples (or single parents) with no known parents in this part and the
        persons of this part descended from them, the largest line first."""
        has_parents = {c for h in self.area.households for c in h.children}
        kids: dict[Member, set[Member]] = {}
        for h in self.area.households:
            for p in h.partners:
                kids.setdefault(p, set()).update(h.children)

        def descendants(roots: tuple[Member, ...]) -> set[str]:
            seen: set[Member] = set()
            frontier = [c for r in roots for c in kids.get(r, ())]
            while frontier:
                m = frontier.pop()
                if m not in seen:
                    seen.add(m)
                    frontier += kids.get(m, ())
            return {m for m in seen if m in self.area.persons}  # placeholders not counted

        found = []
        for h in self.area.households:
            partners = tuple(sorted(p for p in h.partners if p in self.area.persons))
            if not partners or not h.children or any(p in has_parents for p in h.partners):
                continue
            line = descendants(h.partners)
            if line:  # otherwise every descendant is outside this part
                found.append((partners, line))
        found.sort(key=lambda f: (-len(f[1]), f[0]))
        return found

    def branch_findings(self) -> dict[str, Any]:
        """Findings by founder line, as "where the family begins" lists them: each line's
        narratives first, then the persons research marks concern, with their marked claims.
        A line is its founders, their descendants and those people's partners, and marked
        persons with no family record who appear with them; a person in two lines is listed
        in both. A narrative is written out in the line holding most of
        its persons (the first on a tie) and linked from the other lines holding any; those
        in no line stay at the top of the page, and marked persons in no line come last.
        `placed` maps a placed narrative's ID to its line's label and anchor."""
        persons = self.area.persons
        new = {pid for pid, p in persons.items() if is_finding(p)}
        claims: dict[str, list[dict[str, Any]]] = {}
        for c in sorted(self.area.claims, key=lambda c: c["id"]):
            if is_finding(c):
                for pid in subjects(c):
                    if pid in persons:
                        claims.setdefault(pid, []).append(c)
        marked = self.marked_ids()
        branches = self.area.branches
        layout = []
        for b in branches:  # research roots' branches replace founder lines (ADR-046)
            layout.append((b.parents, set(b.members & persons.keys())))
        for partners, descendants in [] if branches else self.lines():
            blood = descendants | set(partners)
            members = blood | {
                p
                for h in self.area.households
                if blood & set(h.partners)
                for p in h.partners
                if p in persons
            }
            layout.append((partners, members))
        # a marked person with no family record joins every line whose persons share a
        # record with them (ADR-043)
        lined = set().union(*(m for _, m in layout))
        for pid in [] if branches else sorted(marked - lined):  # roots: no such placement
            for _, members in layout:
                if self.area.links.get(pid, frozenset()) & lined & members:
                    members.add(pid)
        narratives = self.branch_narratives()
        home: dict[str, int] = {}
        for n in narratives:
            anchored = [i for i, b in enumerate(branches) if n["id"] in b.narratives]
            if anchored:  # the research anchors it to roots (ADR-046)
                home[n["id"]] = anchored[0]
                continue
            counts = [(len(m & set(n["persons"])), -i) for i, (_, m) in enumerate(layout)]
            best = max(counts, default=(0, 0))
            if best[0]:
                home[n["id"]] = -best[1]

        def entries(pids: set[str]) -> list[dict[str, Any]]:
            """The records with no found date; dated ones sit in their week (ADR-054)."""
            rows = []
            for pid in self.members_ids(pids):
                undated = [c for c in claims.get(pid, []) if "found_on" not in c]
                found = pid in new and "found_on" not in persons[pid]
                if undated or found:
                    rows.append(
                        {
                            **self.member(pid),
                            "years": _years(persons[pid]),
                            "new": found,
                            "claims": [claim_view(self, c) for c in undated],
                        }
                    )
            return rows

        findings = self.url("/findings/")  # links that work from branch pages too
        groups, placed, listed = [], {}, set()  # listed: marked persons shown in a line
        for i, (partners, members) in enumerate(layout):
            people = self._founder_people(partners)
            anchor = f"line-{i + 1}"
            title = self.branch_title(branches[i]) if branches else None
            label = title.text if title else " & ".join(m["name"].text for m in people)
            texts = [n for n in narratives if home.get(n["id"]) == i]
            also = [
                {"title": self.text(n["title"]), "href": f"{findings}#finding-{n['id']}"}
                for n in narratives
                if n["id"] in home
                and home[n["id"]] != i
                and (
                    members & set(n["persons"]) or (branches and n["id"] in branches[i].narratives)
                )
            ]
            here = marked & members
            listed |= here
            # every line, even a quiet one: its weeks may hold dated records (ADR-054); the
            # page leaves out a group with nothing to show
            placed |= {n["id"]: {"label": label, "anchor": anchor} for n in texts}
            groups.append(
                {
                    "title": title,
                    "href": self.url(f"/branch/{i + 1}/") if branches else None,
                    "people": people,
                    "anchor": anchor,
                    "narratives": [narrative_view(self, n) for n in texts],
                    "also": also,
                    "entries": entries(here),
                    "members": members,
                    "summaries": branches[i].narratives if branches else frozenset(),
                }
            )
        lined = set().union(*(m for _, m in layout))
        if marked - listed or persons.keys() - lined:
            groups.append(
                {
                    "title": None,
                    "href": None,
                    "people": [],
                    "anchor": "other",
                    "narratives": [],
                    "also": [],
                    "entries": entries(marked - listed),
                    "members": set(persons) - lined | (marked - listed),
                    "summaries": frozenset(),
                }
            )
        return {"lines": groups, "placed": placed}

    def group_weeks(
        self, weeks: list[dict[str, Any]], members: set[str], summaries: frozenset[str], anchor: str
    ) -> list[dict[str, Any]]:
        """The research weeks of one branch (ADR-054): its summaries and its persons found,
        corrected or confirmed that week, newest first; weeks with nothing of it are left out."""
        hrefs = {self.member(pid)["href"] for pid in members}
        mine = [
            {
                **w,
                "anchor": f"{anchor}-{w['anchor']}",
                "summaries": [n for n in w["summaries"] if n["id"] in summaries],
                "entries": [e for e in w["entries"] if e["href"] in hrefs],
                "confirmed": [e for e in w["confirmed"] if e["href"] in hrefs],
            }
            for w in weeks
        ]
        return [w for w in mine if w["summaries"] or w["entries"] or w["confirmed"]]

    def weeks_by_branch(self, found: dict[str, Any]) -> list[dict[str, Any]]:
        """Adds each group of `branch_findings` its research weeks (ADR-054); returns the
        whole-week block: the weeks' summaries that no branch shown in this part holds."""
        weeks = self.week_findings()
        placed: set[str] = set()
        for g in found["lines"]:
            g["weeks"] = self.group_weeks(weeks, g["members"], g["summaries"], g["anchor"])
            placed |= g["summaries"]
        whole = [
            {
                **w,
                "summaries": [n for n in w["summaries"] if n["id"] not in placed],
                "entries": [],
                "confirmed": [],
            }
            for w in weeks
        ]
        return [w for w in whole if w["summaries"]]

    def others(self) -> set[str]:
        """This part's persons in no research root's branch; none without roots (ADR-046).
        Everyone linked to a branch joins its nearest, so only people with no family record
        remain; the family area lists none of them from its home, where they stay reachable
        through the surname index and search (ADR-050)."""
        if not self.area.branches or self.area.prefix:
            return set()
        return self.area.persons.keys() - set().union(*(b.members for b in self.area.branches))

    def branch_narratives(self) -> list[dict[str, Any]]:
        """This part's narratives for the branch section: all but weekly summaries (ADR-045)."""
        return sorted(
            (n for n in self.area.narratives if "week_of" not in n), key=lambda n: n["id"]
        )

    def summary_weeks(self) -> list[dict[str, Any]]:
        """The weeks with summaries, newest first, for the home page (ADR-051): each summary
        labelled with its branches and linking to its first branch's week on the findings
        page, else to the whole-week block (ADR-054); each week links to where it starts."""
        findings = self.url("/findings/")
        out = []
        for w in self.week_findings():
            if not w["summaries"]:
                continue
            summaries = []
            for n in w["summaries"]:
                at = [i for i, b in enumerate(self.area.branches, 1) if n["id"] in b.narratives]
                summaries.append(
                    {
                        **n,
                        "branches": [self.branch_title(self.area.branches[i - 1]) for i in at],
                        "href": f"{findings}#" + (f"line-{at[0]}-" if at else "") + w["anchor"],
                    }
                )
            whole = [x for x in summaries if not x["branches"]]
            href = (whole or summaries)[0]["href"]
            out.append({**w, "summaries": summaries, "href": href})
        return out

    def week_findings(self) -> list[dict[str, Any]]:
        """Dated findings by research week, newest first (ADR-045): the week's summaries
        (narratives with `week_of`), the persons found that week or with claims found or
        corrected that week, and the claims that week confirmed what was known. A record
        without `found_on` shows by branch only."""
        persons = self.area.persons
        weeks: dict[str, dict[str, Any]] = {}

        def week(day: str) -> dict[str, Any]:
            start = monday(day).isoformat()
            return weeks.setdefault(start, {"summaries": [], "found": {}, "confirmed": {}})

        def entry(bucket: dict[str, Any], pid: str, record: dict[str, Any]) -> dict[str, Any]:
            e = bucket.setdefault(pid, {"new": False, "claims": [], "records": []})
            e["records"].append(record)
            return e

        for n in self.area.narratives:
            if "week_of" in n:
                week(n["week_of"])["summaries"].append(n)
        for pid, p in persons.items():
            if is_finding(p) and "found_on" in p:
                entry(week(p["found_on"])["found"], pid, p)["new"] = True
        for c in sorted(self.area.claims, key=lambda c: c["id"]):
            if c.get("research") and "found_on" in c:
                side = "found" if is_finding(c) else "confirmed"
                for pid in subjects(c):
                    if pid in persons:
                        entry(week(c["found_on"])[side], pid, c)["claims"].append(c)

        def entries(bucket: dict[str, Any]) -> list[dict[str, Any]]:
            rows = []
            for pid in self.members_ids(bucket):
                e = bucket[pid]
                last = max(e["records"], key=lambda r: r["found_on"])
                rows.append(
                    {
                        **self.member(pid),
                        "years": _years(persons[pid]),
                        "new": e["new"],
                        "day": last["found_on"],
                        "found": self.found_day(last),
                        "claims": [claim_view(self, c) for c in e["claims"]],
                    }
                )
            return sorted(rows, key=lambda r: r["day"], reverse=True)  # stable: names kept

        return [
            {
                "anchor": f"week-{monday}",
                "title": Localized(
                    self.ui["week_of"].format(format_day(monday, self.lang)), self.lang
                ),
                "summaries": [
                    narrative_view(self, n) for n in sorted(w["summaries"], key=lambda n: n["id"])
                ],
                "entries": entries(w["found"]),
                "confirmed": entries(w["confirmed"]),
            }
            for monday, w in sorted(weeks.items(), reverse=True)
        ]

    def found_day(self, record: dict[str, Any]) -> str:
        """When the research found a record: its day, approximate ones marked (ADR-044)."""
        day = format_day(record["found_on"], self.lang)
        if record.get("found_on_quality") == "approximate":
            return self.ui["found_approx"].format(day)
        return self.ui["found_on"].format(day)

    def landing(self, intro: Localized | None) -> dict[str, Any]:
        """The home page of a part, for someone arriving without a direct link: what the
        site is, search, where the family begins, surnames, the research weeks (else
        findings) and photographs."""
        surnames = self.surname_groups()
        index = self.url("/surnames/")
        chips = [
            {"surname": g["surname"], "count": len(g["persons"]), "href": f"{index}#s{i}"}
            for i, g in enumerate(surnames, 1)
        ]
        chips = sorted(chips, key=lambda c: -c["count"])[:LANDING_SURNAMES]
        placed = self.branch_findings()["placed"] if self.area.narratives else {}
        teasers = [
            {
                **narrative_view(self, n),
                "excerpt": _excerpt(
                    _plain(text, inline_documents=n.get("inline_documents", False))
                ),
                "branch": placed.get(n["id"]),
            }
            for n in sorted(self.area.narratives, key=lambda n: n["id"])
            for text in (self.text(n["text"]),)
            if n.get("kind", "finding") == "finding"
        ]
        # every narrative placed in a family line (ADR-043), then others up to the limit
        findings = [f for f in teasers if f["branch"]]
        findings += [f for f in teasers if not f["branch"]][
            : max(0, LANDING_FINDINGS - len(findings))
        ]
        photos, seen = [], set()
        for sha in self.area.photos:  # one photo per set of depicted people: no near-copies
            people = frozenset(d["person_id"] for d in self.area.media[sha].get("depicted", []))
            if self.thumb(sha) and (not people or people not in seen):
                seen.add(people)
                photos.append(self.photo_link(sha))
        for doc in self.area.typed("photo"):  # photographs typed as documents (ADR-064)
            link, people = self.document_link(doc), frozenset(doc["persons"])
            if link["thumb"] and (not people or people not in seen):
                seen.add(people)
                photos.append(link)
        return {
            "title": self.text(self.area.title),
            "intro": intro,
            "tree_url": self.url("/tree/") if self.area.has_tree else None,
            "search_url": self.url("/search/"),
            "search_index": self.url("/search/index.json"),
            "search_script": self.area.prefix + "/search/search.js",
            # research roots' branches replace "where the family begins" (ADR-046)
            "branches": self.branch_cards(),
            "founders": [] if self.area.branches else self.founders(),
            "others": len(self.others()),
            "others_url": self.url("/branch/other/"),
            "surnames": chips,
            "surnames_url": index,
            "surnames_total": len(surnames),
            # weekly summaries replace the findings teasers (maintainer, 2026-11-17): the
            # newest week in full, earlier ones linked
            "weeks": self.summary_weeks(),
            "findings": findings,
            "findings_url": self.url("/findings/"),
            "has_findings": self.area.has_findings,
            "photos": photos[:LANDING_PHOTOS],
            "photos_url": self.url("/photos/"),
            "photos_total": len(self.area.photos) + self.area.pictured,
            "documents_url": self.url("/documents/"),
            "documents_total": len(self.area.records),
        }

    def members_ids(self, pids: Iterable[str]) -> list[str]:
        """Person IDs sorted as `members` sorts them."""

        def key(pid: str) -> tuple[tuple[str, str], ...]:
            name = self.primary_name(self.area.persons[pid])
            return tuple(sort_key(name.get(k, "")) for k in ("surname", "given", "patronymic"))

        return sorted(pids, key=key)

    def search_entries(self) -> list[dict[str, Any]]:
        """The search index of this language (R-16): what each page can be found by, and
        for a person their life years, branches and other names, which a result shows."""
        entries = []
        for pid, person in self.area.persons.items():
            words = [format_name(n) for n in person["names"]]
            words += [n["surname_base"] for n in person["names"] if "surname_base" in n]
            for event in person.get("events", []):
                if event.get("alternative"):  # the preferred version only (ADR-047)
                    continue
                if "place" in event:
                    words += list(event["place"]["text"].values())
                    words += list(event["place"].get("modern", {}).values())
                if "date" in event:
                    words.append(event["date"]["text"])
            title = self.name(person).text
            entry = self._entry(title, f"/person/{pid}/", words, "p")
            entry["y"] = _years(person)
            if "certainty" in person:  # a result tags an uncertain person (ADR-070)
                entry["q"] = self.certainty_label(person)
            entry["b"] = [self.branch_title(b).text for b in self.area.branches if pid in b.members]
            names = dict.fromkeys(format_name(n) for n in person["names"])
            entry["n"] = [n for n in names if n != title]
            entries.append(entry)
        for doc in self.area.documents.values():
            words = [*doc.get("title", {}).values(), doc.get("archive_ref", "")]
            words += list(doc.get("transcription", {}).values())
            kind = "f" if doc.get("type") in PHOTO_TYPES else "d"  # with the photos (ADR-064)
            title = self.document_title(doc).text
            entry = self._entry(title, f"/document/{doc['id']}/", words, kind)
            if "relevance" in doc:  # a result carries the document's mark (ADR-072)
                entry["q"] = self.relevance_label(doc)
            entries.append(entry)
        for sha in self.area.photos:
            item = self.area.media[sha]
            words = [*item.get("title", {}).values(), *item.get("caption", {}).values()]
            entries.append(self._entry(self.photo_title(item).text, f"/photo/{sha}/", words, "f"))
        return entries

    def _entry(self, title: str, path: str, words: list[str], kind: str) -> dict[str, Any]:
        """An index entry: title, URL, folded keywords and the kind of page, `p` person,
        `d` document or `f` photo."""
        k = search_fold(" ".join([title, *words]))
        return {"t": title, "u": self.url(path), "k": k, "c": kind}

    def nav(self) -> list[dict[str, Any]]:
        """Index pages of this area, linked from every page (R-14 reachability, R-16)."""
        links = [
            {"label": self.ui["surnames"], "href": self.url("/surnames/")},
            {"label": self.ui["search"], "href": self.url("/search/")},
        ]
        if self.area.has_tree:
            links.append({"label": self.ui["family_tree"], "href": self.url("/tree/")})
        if self.area.records:
            links.append({"label": self.ui["documents"], "href": self.url("/documents/")})
        if self.area.photos or self.area.pictured:
            links.append({"label": self.ui["photos"], "href": self.url("/photos/")})
        if self.area.has_findings:
            links.append({"label": self.ui["findings"], "href": self.url("/findings/")})
        return links

    def members(self, pids: Iterable[str]) -> list[dict[str, Any]]:
        """Persons sorted by surname, given name and patronymic in Russian collation."""
        return [self.member(pid) for pid in self.members_ids(pids)]

    def events(self, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Each event with its other versions (ADR-047), by date."""
        groups = event_versions(events)
        groups.sort(key=lambda g: date_sort_key(g["event"].get("date", {})))
        return [self.version(g) for g in groups]

    def version(self, group: dict[str, Any]) -> dict[str, Any]:
        """An event of `event_versions` with its alternatives and conflicting versions."""
        return {
            **self.event(group["event"]),
            "alternatives": [self.event(e) for e in group["alternatives"]],
            "versions": [self.event(e) for e in group["versions"]],
        }

    def event(self, event: dict[str, Any]) -> dict[str, Any]:
        place = event.get("place")
        return {
            "type": event["type"],
            "label": self.ui["event_type"][event["type"]],  # validated (R-12)
            "date": format_date(event["date"], self.lang) if "date" in event else None,
            "place": format_place(place, self.lang, self.order) if place else None,
            "mark": self.event_mark(event),
            **({"award": self.award(event)} if "award" in event else {}),
        }

    def event_mark(self, event: dict[str, Any]) -> str | None:
        """An event's status mark; a hypothesis with a kind says why instead, and an estimate
        whose date already carries a quality (about, before ...) needs no mark (contract
        1.12.0)."""
        status, kind = event.get("status"), event.get("kind")
        if not status:
            return None
        if status != "hypothesis" or not kind:
            return self.ui["event_status"][status]
        if kind == "estimate" and event.get("date", {}).get("quality", "exact") != "exact":
            return None
        return self.ui["event_kind"][kind]

    def award(self, event: dict[str, Any]) -> dict[str, Any]:
        """An award fact's award (ADR-067, R-23): its name, its emblem's small image, its page,
        and the fact's own note."""
        entry = self.area.awards[event["award"]]
        return {
            **self.award_entry(entry),
            "note": self.text(event["note"]) if "note" in event else None,
        }

    def award_entry(self, entry: dict[str, Any]) -> dict[str, Any]:
        image = entry.get("image")
        return {
            "name": self.text(entry["name"]),
            "href": self.url(f"/award/{entry['id']}/"),
            "icon": self.thumb(image) if image else None,
            "src": self.thumb(image, "web") if image else None,
            "credit": self.area.media[image]["credit"] if image else None,
        }


def _excerpt(text: Localized, limit: int = 220) -> Localized:
    """The start of a text, cut at a word and marked with an ellipsis."""
    if len(text.text) <= limit:
        return text
    return Localized(text.text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…", text.lang)


def _years(person: dict[str, Any]) -> str:
    """Birth and death years for a chart box: a birth (else baptism) year and a death (else
    burial) year, from the first dated event of each type that is no other version (for
    conflicting versions, the most likely), whatever their order."""
    first: dict[str, str] = {}
    for event in person.get("events", []):
        if "from" in event.get("date", {}) and not event.get("alternative"):  # ADR-047
            first.setdefault(event["type"], event["date"]["from"][:4])
    born = first.get("birth") or first.get("baptism")
    died = first.get("death") or first.get("burial")
    if died:
        return f"{born or '?'}–{died}"
    return born or ""


def chart_box(view: Lang, member: Member) -> dict[str, Any]:
    box = view.member(member)
    box["years"] = "" if isinstance(member, Placeholder) else _years(view.area.persons[member])
    return box


def claim_view(view: Lang, claim: dict[str, Any]) -> dict[str, Any]:
    """A claim with its status, confidence and the documents of this part it cites."""
    confidence = claim.get("confidence")
    kind = claim.get("kind")
    return {
        "id": claim["id"],
        # an open claim that is no open question says why (contract 1.12.0)
        "kind": view.ui["claim_kind"][kind] if kind else None,
        "accepted": view.ui["claim_accepted"] if claim.get("accepted") else None,
        "depends": depends_on(view, claim),
        "research": research_label(view, claim),
        "found": is_finding(claim),
        # the year or range of the fact it states (contract 1.5.0, ADR-060)
        "when": format_year(claim["date"], view.lang) if "date" in claim else None,
        # a family account says so by its kind (contract 1.12.0)
        "from_family": view.ui["from_family"]
        if claim.get("source_type") == "family" and kind != "account"
        else None,
        "status": view.ui["claim_status"][claim["status"]],
        "confidence": view.ui["confidence"][confidence] if confidence else None,
        # light markup, as in narratives (contract 1.12.0)
        "text": view.text(claim["text"]),
        # a long text shows its start on screen, the rest on request (ADR-034); print is full
        "short": _shortened(_plain(view.text(claim["text"]))),
        "documents": [
            view.document_link(view.area.documents[d])
            for d in claim["documents"]
            if d in view.area.documents
        ],
        # the points for and against an open claim (contract 1.8.0, ADR-068)
        "arguments": [
            (view.ui[f"arguments_{side}"], view.text(points))
            for side, points in sorted(
                claim.get("arguments", {}).items(), key=lambda kv: kv[0] != "for"
            )
        ],
        # online records cited by address, not held as documents (contract 1.7.0, ADR-065)
        "links": [
            {
                "url": link["url"],
                "title": view.text(link["title"])
                if "title" in link
                else Localized(urlsplit(link["url"]).hostname or link["url"], view.lang),
            }
            for link in claim.get("links", [])
        ],
    }


def depends_on(view: Lang, claim: dict[str, Any]) -> list[dict[str, Any]]:
    """The claims a derived claim rests on that this part shows (contract 1.12.0), each as
    the start of its text linked to where it is listed: the page of its subject, else of its
    first person. A claim this part does not hold is left out (the public filter has already
    dropped it there; fail closed)."""
    held = {c["id"]: c for c in view.area.claims}
    out = []
    for cid in claim.get("depends_on", []):
        target = held.get(cid)
        if target is None:
            continue
        on = (subjects(target) or target["persons"])[:1]
        out.append(
            {
                "text": _excerpt(_plain(view.text(target["text"])), DEPENDS_EXCERPT),
                "href": view.url(f"/person/{on[0]}/") + f"#claim-{cid}" if on else None,
            }
        )
    return out


def _plain(text: Localized, *, inline_documents: bool = False) -> Localized:
    """A text without its light markup, for excerpts."""
    return Localized(plain(text.text, inline_documents=inline_documents), text.lang)


def research_label(view: Lang, claim: dict[str, Any]) -> str | None:
    """A claim's research mark (public claims keep it too, ADR-041). A finding, new or
    corrected, reads "new" or "updated" with its week while recent and has no mark after;
    one without an exact found day reads "new" or "updated" alone, since its age is
    unknown (ADR-055)."""
    research = claim.get("research")
    if not research:
        return None
    exact = "found_on" in claim and claim.get("found_on_quality") != "approximate"
    if research not in FINDING_MARKS or not exact:
        return view.ui["claim_research"][research]
    start = monday(claim["found_on"])
    if start < view.area.recent_from:
        return None
    return view.ui["research_week"][research].format(format_day(start.isoformat(), view.lang))


def monday(day: str) -> datetime.date:
    """The Monday of a calendar day's week: research weeks start on Monday (ADR-044)."""
    d = datetime.date.fromisoformat(day)
    return d - datetime.timedelta(days=d.weekday())


RECENT_WEEKS = 4  # weeks an `updated` mark shows, counted back from the newest find (ADR-055)
CLAIM_SHORT = 280  # characters of a claim shown before "more" (ADR-034)
DEPENDS_EXCERPT = 90  # characters of a claim a derived claim names (contract 1.12.0)


def _shortened(text: Localized) -> Localized | None:
    """The start of a long claim text, or None when it is short enough to show whole."""
    if len(text.text) <= CLAIM_SHORT + 80:  # not worth folding a few words
        return None
    return _excerpt(text, CLAIM_SHORT)


def narrative_view(view: Lang, narrative: dict[str, Any]) -> dict[str, Any]:
    """A finding with the persons and documents of this part it refers to."""
    docs = {
        d: view.document_link(view.area.documents[d])
        for d in narrative["documents"]
        if d in view.area.documents
    }
    return {
        "id": narrative["id"],
        "title": view.text(narrative["title"]),
        "text": view.text(narrative["text"]),
        "persons": view.members(p for p in narrative["persons"] if p in view.area.persons),
        "documents": list(docs.values()),
        "inline_documents": (
            {doc: link["href"] for doc, link in docs.items()}
            if narrative.get("inline_documents")
            else None
        ),
    }


def narratives_about(view: Lang, key: str, ref: str) -> list[dict[str, Any]]:
    """This part's narratives whose `key` list (persons or documents) holds ref, by ID."""
    found = sorted((n for n in view.area.narratives if ref in n[key]), key=lambda n: n["id"])
    return [narrative_view(view, n) for n in found]


FINDING_MARKS = ("new", "corrected")  # confirmed supports the tree: not a finding (ADR-044)


def is_finding(record: dict[str, Any]) -> bool:
    """Whether the research marks this record as found or corrected (ADR-028)."""
    return record.get("research") in FINDING_MARKS


QUESTIONED = ("contradicted", "unresolved", "hypothesis")  # a doubt on the reader's tree


def is_question(claim: dict[str, Any]) -> bool:
    """Whether a claim puts its subject "in question" (ADR-059): an open status, unless the
    claim says it is no open question, by a kind or as accepted (contract 1.12.0)."""
    return claim["status"] in QUESTIONED and not claim.get("kind") and not claim.get("accepted")


def disputed_events(view: Lang, pid: str) -> list[dict[str, Any]]:
    """The person's events, and those of their marriages, whose records disagree, with
    every version (ADR-047); each marks the person "in question" (ADR-059)."""
    own = list(view.area.persons[pid].get("events", []))
    theirs = [list(h.events) for h in view.area.households if pid in h.partners]
    return [
        view.version(g)
        for events in (own, *theirs)
        for g in event_versions(events)
        if g["event"].get("status") == "conflicting"
    ]


def by_fact_date(claims: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Claims in the order of the facts they state (ADR-060): by their date's earliest
    bound, undated ones last, each by ID."""
    return sorted(claims, key=lambda c: (date_sort_key(c.get("date", {})), c["id"]))


def doubts_of(view: Lang, claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Those of a person's own claims that mark them "in question" (ADR-059), in the order
    of the facts they state (ADR-060)."""
    return [claim_view(view, c) for c in by_fact_date(claims) if is_question(c)]


def subjects(claim: dict[str, Any]) -> list[str]:
    """Whom a claim is about: its `subject` (ADR-028), else its one person; a claim naming
    several people without a subject is about none of them alone (ADR-026)."""
    if "subject" in claim:
        return claim["subject"]
    return claim["persons"] if len(claim["persons"]) == 1 else []


def claims_about(view: Lang, key: str, ref: str) -> list[dict[str, Any]]:
    """This part's claims whose `key` list (persons or documents) holds ref, by ID."""
    found = sorted((c for c in view.area.claims if ref in c[key]), key=lambda c: c["id"])
    return [claim_view(view, c) for c in found]


def person_view(view: Lang, pid: str) -> dict[str, Any]:
    person = view.area.persons[pid]
    title = view.name(person)
    other_names = []
    for n in person["names"]:
        text = format_name(n)
        if n["lang"] != view.lang:  # no transliterations on the other language's page (ADR-023)
            continue
        if text != title.text and text not in (o["name"].text for o in other_names):
            kind = view.ui["name_type"][n["type"]] if n["type"] != "birth" else None
            other_names.append({"name": Localized(text, n["lang"]), "type": kind})
    # a biography: in the order of the facts they state (ADR-060)
    named = by_fact_date(c for c in view.area.claims if pid in c["persons"])
    own = [c for c in named if pid in subjects(c)]
    # estimates, notes, family accounts and derived claims fold into a group of their own;
    # accepted claims stay with the others (contract 1.12.0)
    others = [c for c in own if not is_question(c) and not c.get("kind")]
    certainty = person.get("certainty")
    return {
        "title": title,
        # stated under the name before anything else on the page (ADR-070)
        "certainty": {
            "label": view.ui["certainty"][certainty],
            "notice": view.ui["certainty_notice"][certainty],
            "note": view.text(person["certainty_note"]) if "certainty_note" in person else None,
        }
        if certainty
        else None,
        "other_names": other_names,
        "occupations": [view.text(o) for o in person.get("occupations", [])],
        "summary": view.text(person["summary"]) if "summary" in person else None,
        **view.records_of(pid),
        # what puts them "in question" leads their claims (ADR-059)
        "disputed": disputed_events(view, pid),
        "doubts": doubts_of(view, own),
        "kinds": [claim_view(view, c) for c in own if c.get("kind")],
        # their other claims; those only naming them fold apart on the page (ADR-057)
        "claims": [claim_view(view, c) for c in others if "date" in c],
        "undated": [claim_view(view, c) for c in others if "date" not in c],
        "shared": [claim_view(view, c) for c in named if pid not in subjects(c)],
    }


def _file(view: Lang, sha: str, alt: str) -> dict[str, Any]:
    """A published file: an image to show, or a PDF to open."""
    if sha not in view.area.media_urls:
        raise RuntimeError(f"media {sha} is shown but was not published in this area")
    return {
        "href": view.area.media_urls[sha],
        "src": view.thumb(sha, "web"),  # shown at web size, linked to the full file
        "image": view.area.media[sha]["mime"].startswith("image/"),
        "alt": alt,
    }


def _excerpt_alt(view: Lang, page: int, n: int, of: int) -> str:
    """An excerpt's alt text: what it is cut from, numbered when its page has several."""
    if of == 1:
        return view.ui["excerpt_of_page"].format(page=page)
    return view.ui["excerpt_n_of_page"].format(n=n, page=page)


def document_view(view: Lang, doc: dict[str, Any]) -> dict[str, Any]:
    title = view.document_title(doc)
    pages = []
    for n, sha in enumerate(doc["media"], 1):
        page = _file(view, sha, view.ui["page_n"].format(n))
        # a page's excerpts are shown instead of it, each opening the full page (ADR-069)
        crops = view.area.crops(sha)
        page["excerpts"] = [
            dict(_file(view, crop, _excerpt_alt(view, n, i, len(crops))), href=page["href"])
            for i, crop in enumerate(crops, 1)
        ]
        pages.append(page)
    relevance = doc.get("relevance")
    return {
        "title": title,
        # stated under the title before anything else on the page (ADR-072)
        "relevance": {
            "label": view.relevance_label(doc),
            "notice": view.ui["relevance_notice"][relevance],
        }
        if relevance
        else None,
        "date": format_date(doc["date"], view.lang) if "date" in doc else None,
        "place": format_place(doc["place"], view.lang, view.order) if "place" in doc else None,
        "archive_ref": doc.get("archive_ref"),
        "source_url": doc.get("source_url"),
        "transcription": view.text(doc["transcription"]) if "transcription" in doc else None,
        "persons": view.members(p for p in doc["persons"] if p in view.area.persons),
        "pages": pages,
        "claims": claims_about(view, "documents", doc["id"]),
        "findings": narratives_about(view, "documents", doc["id"]),
    }


def photo_view(view: Lang, sha: str) -> dict[str, Any]:
    item = view.area.media[sha]
    title = view.photo_title(item)
    depicted = [e["person_id"] for e in item.get("depicted", [])]
    for crop in view.area.crops(sha):  # who a crop shows, the original shows too (ADR-033)
        depicted += [e["person_id"] for e in view.area.media[crop].get("depicted", [])]
    depicted = list(dict.fromkeys(depicted))
    return {
        "title": title,
        "caption": view.text(item["caption"]) if "caption" in item else None,
        "date": format_date(item["date"], view.lang) if "date" in item else None,
        "persons": view.members(p for p in depicted if p in view.area.persons),
        "file": _file(view, sha, title.text),
        "crops": [
            _file(view, c, view.photo_title(view.area.media[c]).text) for c in view.area.crops(sha)
        ],
    }


class Writer:
    """Writes the pages of one area, in every language, and only inside `confine`."""

    def __init__(self, area: Area, root: Path, confine: Path):
        self.area = area
        self.root = root
        self.confine = confine.resolve()
        self.views = [Lang(area, lang) for lang in area.languages]  # fails without catalogue
        self.env = Environment(
            loader=PackageLoader("kinship", "templates"),
            autoescape=True,
            undefined=StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
            keep_trailing_newline=True,
        )
        self.env.filters["prose"] = prose  # narratives' light markup (maintainer, 2026-11-17)
        self.urls: list[str] = []  # pages, for the sitemap
        self.files: list[str] = []  # other files: search indexes, script and stylesheet
        # one stylesheet per part, named by its content so browsers may cache it for good
        css = resources.files("kinship").joinpath("static/site.css").read_text("utf-8")
        digest = hashlib.sha256(css.encode("utf-8")).hexdigest()[:12]
        self.stylesheet = f"{area.prefix}/site-{digest}.css"
        self.write_file(self.stylesheet, css)

    def write(
        self, view: Lang, template: str, path: str, crumbs: list | None = None, **context: Any
    ) -> None:
        url = view.url(path)
        target = (self.root / url.strip("/") / "index.html").resolve()
        if not target.is_relative_to(self.confine):
            raise RuntimeError(f"page {url} would be written outside {self.confine}")
        html = self.env.get_template(template).render(
            lang=view.lang,
            ui=view.ui,
            noindex=self.area.noindex,
            site_title=view.text(self.area.title),
            home=view.url("/"),
            nav=view.nav(),
            stylesheet=self.stylesheet,
            crumbs=crumbs or [],
            alternates=[
                (v.lang, v.ui["language_name"], view.url(path, v.lang)) for v in self.views
            ],
            **context,
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(html, encoding="utf-8")
        self.urls.append(url)

    def write_file(self, url: str, content: str) -> None:
        target = (self.root / url.strip("/")).resolve()
        if not target.is_relative_to(self.confine):
            raise RuntimeError(f"file {url} would be written outside {self.confine}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        self.files.append(url)

    def index_pages(self) -> None:
        """Surname index and search per language, one search script per area (R-16)."""
        script = self.area.prefix + "/search/search.js"
        source = resources.files("kinship").joinpath("static/search.js").read_text("utf-8")
        self.write_file(script, source)
        for view in self.views:
            crumbs = view.crumbs(view.here(view.ui["surnames"]))
            groups = view.surname_groups()
            self.write(view, "surnames.html", "/surnames/", crumbs=crumbs, groups=groups)
            index = view.url("/search/index.json")
            entries = json.dumps(view.search_entries(), ensure_ascii=False, indent=0)
            self.write_file(index, entries + "\n")
            crumbs = view.crumbs(view.here(view.ui["search"]))
            self.write(view, "search.html", "/search/", crumbs, index_url=index, script_url=script)

    def award_pages(self) -> None:
        """A page per award this part's persons hold, with its image, credit and holders,
        and a credits page (ADR-067 layout addendum, R-23). The public part holds only
        public persons, so its pages name public holders only."""
        holders: dict[str, list[str]] = {}
        for pid, person in self.area.persons.items():
            for e in person.get("events", []):
                if "award" in e and pid not in holders.setdefault(e["award"], []):
                    holders[e["award"]].append(pid)
        if not holders:
            return
        used = [a for aid, a in self.area.awards.items() if aid in holders]
        for view in self.views:
            credits_title = Localized(view.ui["award_credits"], view.lang)
            for entry in used:
                award = view.award_entry(entry)
                crumbs = view.crumbs(view.here(award["name"]))
                persons = view.members(holders[entry["id"]])
                self.write(
                    view,
                    "award.html",
                    f"/award/{entry['id']}/",
                    crumbs,
                    award=award,
                    holders=persons,
                    credits_href=view.url("/awards/"),
                )
            awards = sorted(
                (view.award_entry(a) for a in used), key=lambda a: sort_key(a["name"].text)
            )
            self.write(
                view,
                "award.html",
                "/awards/",
                view.crumbs(view.here(credits_title)),
                award=None,
                credits=awards,
                title=credits_title,
            )

    def person_pages(self, reader: Callable[[Lang, str], dict[str, Any]]):
        """Person pages, each the person's tree as a reader sees it (ADR-032, ADR-048)."""
        for view in self.views:
            for pid in self.area.persons:
                person = person_view(view, pid)
                person["reader"] = reader(view, pid)
                # no breadcrumbs: the name and section bar are pinned under the site header
                self.write(view, "person.html", f"/person/{pid}/", None, person=person, wide=True)

    def findings_page(self) -> None:
        """Every narrative of this part on one page, so none is unreachable (ADR-022): dated
        findings by research week first, newest on top (ADR-045); then by founder line with
        the persons research marks concern (ADR-041, ADR-043), and before the lines the
        narratives that refer to no one in a line."""
        if not self.area.has_findings:
            return
        for view in self.views:
            found = view.branch_findings()
            items = [
                narrative_view(view, n)
                for n in view.branch_narratives()
                if n["id"] not in found["placed"]
            ]
            title = Localized(view.ui["findings"], view.lang)
            crumbs = view.crumbs(view.here(title))
            page = {
                "title": title,
                "weeks": view.weeks_by_branch(found),
                "entries": items,
                "lines": found["lines"],
            }
            self.write(view, "findings.html", "/findings/", crumbs, page=page)

    def branch_pages(self, tree: Callable[[Lang, Branch], dict[str, Any] | None]) -> None:
        """A page per research root's branch (ADR-046): its parents, its tree centred on
        them (ADR-049), the narratives placed there, the persons research marks concern,
        and everyone in it by surname."""
        persons = self.area.persons
        for view in self.views:
            found = view.branch_findings()
            view.weeks_by_branch(found)  # gives each group its weeks; no whole-week block here
            groups = {g["anchor"]: g for g in found["lines"]}
            for i, b in enumerate(self.area.branches, 1):
                group = groups[f"line-{i}"]
                title = view.branch_title(b)
                page = {
                    "title": title,
                    "parents": group["people"],
                    "narratives": group["narratives"],
                    "also": group["also"],
                    "weeks": group["weeks"],
                    "entries": group["entries"],
                    "people": view.surname_groups(only=set(b.members & persons.keys())),
                    "count": len(b.members & persons.keys()),
                    "tree": tree(view, b),
                }
                wide = page["tree"] is not None  # the title is pinned, no breadcrumbs (ADR-063)
                self.write(view, "branch.html", f"/branch/{i}/", None, page=page, wide=wide)
            others = view.others()
            if others:  # the people in no branch, which the home page counts (ADR-046)
                title = Localized(view.ui["other_relatives_title"], view.lang)
                other = groups.get("other")
                page = {
                    "title": title,
                    "parents": [],
                    "tree": None,
                    "narratives": [],
                    "also": [],
                    "weeks": [],
                    "entries": other["entries"] if other else [],
                    "people": view.surname_groups(only=others),
                    "count": len(others),
                    "people_title": view.ui["other_relatives"].format(len(others)),
                }
                self.write(view, "branch.html", "/branch/other/", None, page=page)

    def document_indexes(self, view: Lang, docs: list[dict[str, Any]], title: Localized) -> None:
        """The documents index by year, and by research root's branch when the bundle names
        roots, each linking to the other (maintainer, 2026-11-17). A document is placed by its
        main persons, else by everyone it names (ADR-052): under every branch they belong to,
        or under other relatives. Both list by date, then title."""
        docs = sorted(docs, key=lambda d: date_sort_key(d.get("date", {})))  # stable: by title
        by_year: dict[str, list[dict[str, Any]]] = {}
        for doc in docs:
            year = date_sort_key(doc.get("date", {}))[:4]
            by_year.setdefault(year, []).append(doc)
        undated = Localized(view.ui["undated"], view.lang)
        pages = {
            "/documents/": [
                {
                    "anchor": f"y-{year}" if year != "\uffff" else "undated",
                    "heading": Localized(year, view.lang) if year != "\uffff" else undated,
                    "entries": [view.document_link(d) for d in group],
                }
                for year, group in by_year.items()
            ]
        }
        if self.area.branches:

            def placed(d: dict[str, Any]) -> set[str]:  # main persons, else everyone named
                return set(d.get("principals") or d["persons"])

            groups = []
            for i, b in enumerate(self.area.branches, 1):
                mine = [d for d in docs if b.members & placed(d)]
                if mine:
                    entries = [view.document_link(d) for d in mine]
                    groups.append(
                        {"anchor": f"b-{i}", "heading": view.branch_title(b), "entries": entries}
                    )
            members = set().union(*(b.members for b in self.area.branches))
            rest = [d for d in docs if not members & placed(d)]
            if rest:
                groups.append(
                    {
                        "anchor": "other",
                        "heading": Localized(view.ui["other_relatives_title"], view.lang),
                        "entries": [view.document_link(d) for d in rest],
                    }
                )
            pages["/documents/branches/"] = groups
        labels = {"/documents/": "documents_by_year", "/documents/branches/": "documents_by_branch"}
        crumbs = view.crumbs(view.here(title))
        for path, groups in pages.items():
            views = [
                {"label": view.ui[labels[p]], "href": view.url(p), "current": p == path}
                for p in pages
            ]
            page = {"title": title, "views": views if len(views) > 1 else [], "groups": groups}
            self.write(view, "list.html", path, crumbs, page=page)

    def media_pages(self) -> None:
        """Document and photo pages with their index pages (R-14)."""
        for view in self.views:
            docs = sorted(
                self.area.documents.values(), key=lambda d: sort_key(view.document_title(d).text)
            )
            docs_title = Localized(view.ui["documents"], view.lang)
            photos_title = Localized(view.ui["photos"], view.lang)
            docs_crumb = {"name": docs_title, "href": view.url("/documents/")}
            photos_crumb = {"name": photos_title, "href": view.url("/photos/")}
            for doc in docs:
                page = document_view(view, doc)
                up = photos_crumb if doc.get("type") in PHOTO_TYPES else docs_crumb  # ADR-064
                crumbs = view.crumbs(up, view.here(page["title"]))
                self.write(view, "document.html", f"/document/{doc['id']}/", crumbs, doc=page)
            for sha in self.area.photos:
                page = photo_view(view, sha)
                crumbs = view.crumbs(photos_crumb, view.here(page["title"]))
                self.write(view, "photo.html", f"/photo/{sha}/", crumbs, photo=page)
            records = [d for d in docs if d.get("type") not in PHOTO_TYPES]
            if records:
                self.document_indexes(view, records, docs_title)
            # photographs typed as documents follow the photos, headstones apart (ADR-064)
            items = [view.photo_link(sha) for sha in self.area.photos]
            items += [view.document_link(d) for d in docs if d.get("type") == "photo"]
            headstones = [view.document_link(d) for d in docs if d.get("type") == "headstone"]
            if items or headstones:
                title = photos_title
                heading = Localized(view.ui["headstones"], view.lang)
                groups = [{"anchor": "headstones", "heading": heading, "entries": headstones}]
                page = {"title": title, "entries": items, "groups": groups if headstones else []}
                self.write(view, "list.html", "/photos/", view.crumbs(view.here(title)), page=page)
