"""The reader view of a person page (ADR-032, ADR-048): fixed head facts, the hourglass
with folds, kinship labels and marks, and the panel's details. It renders from one part's
model: the family area's full model, or the public model, whose households hold anonymous
placeholders (ADR-008). Placeholders become cards keyed by their opaque ID, with no years,
link, mark or details, and count as of unknown sex for labels."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from kinship.fmt import date_sort_key
from kinship.kinship import FORM, Graph, kinship_labels
from kinship.public import Branch, Placeholder, event_versions
from kinship.views import (
    Household,
    Lang,
    chart_box,
    claim_view,
    disputed_events,
    doubts_of,
    is_finding,
    is_question,
    narrative_view,
    subjects,
)

ANCESTOR_DEPTH = 3  # great-grandparents (ADR-017)
LOWEST = 1  # the generation below the root


class Diagram:
    """The generation diagram of a relatives page (ADR-017): the root's ancestors up to the
    great-grandparents with all their descendants down to the generation below the root,
    partners beside each person; a spouse's own family is not shown (ADR-023).
    Every family record is expanded once; a person met again is shown without it."""

    def __init__(self, view: Lang, root: str, graph: Graph, depth: int = ANCESTOR_DEPTH):
        self.view, self.root, self.graph, self.depth = view, root, graph, depth
        self.households = keyed(view.area.households)
        self.hidden = {  # opaque ID -> placeholder (ADR-048)
            m.id: m
            for h in view.area.households
            for m in (*h.partners, *h.children)
            if isinstance(m, Placeholder)
        }
        self.labels: dict[str, str] = {}  # for the people shown, filled by nodes()
        self.cards: list[dict[str, Any]] = []  # every card; a person met twice has two
        self.expanded: set[int] = set()
        self.shown: set[str] = set()  # everyone on the diagram, filled by nodes()
        self.order: list[str] = []  # in the order nodes() meets them
        self.boxes: dict[str, dict[str, Any]] = {}
        # ADR-022: what a reader should look at, per person
        self.flags: dict[str, set[str]] = {}
        self.claimed = {pid for c in view.area.claims for pid in c["persons"]}
        for pid, person in view.area.persons.items():
            if is_finding(person):  # found by the research (ADR-028)
                self.flags.setdefault(pid, set()).add("new")
        # records that disagree about an event mark it too; a hypothesis event does not
        # (ADR-047)
        for pid, person in view.area.persons.items():
            if any(e.get("status") == "conflicting" for e in person.get("events", [])):
                self.flags.setdefault(pid, set()).add("questioned")
        for h in view.area.households:
            if any(e.get("status") == "conflicting" for e in h.events):
                for pid in h.partners:
                    if pid in view.area.persons:
                        self.flags.setdefault(pid, set()).add("questioned")
        for c in view.area.claims:
            # only a claim about the person marks them (ADR-026, ADR-028)
            for pid in subjects(c):
                if is_question(c):
                    self.flags.setdefault(pid, set()).add("questioned")
                if is_finding(c):  # adds or corrects a fact of the tree
                    self.flags.setdefault(pid, set()).add("new")

    def tops(self) -> list[tuple[str, int, int]]:
        """(person, generation, lowest generation shown below them), father's side first."""
        found: list[tuple[str, int, int]] = []

        def walk(pid: str, up: int) -> None:
            parents = self._parents_in_order(pid) if up < self.depth else []
            if not parents:
                found.append((pid, -up, LOWEST))
            for parent in parents:
                walk(parent, up + 1)

        walk(self.root, 0)  # the reader's own family only, not a spouse's (ADR-023)
        return found

    def _parents_in_order(self, pid: str) -> list[str]:
        persons = self.view.area.persons
        # a placeholder comes second, by ID, so no slot implies their sex (ADR-048)
        return sorted(
            self.graph.parents.get(pid, ()),
            key=lambda p: (p in self.hidden, persons.get(p, {}).get("sex") != "male", p),
        )

    def nodes(self) -> list[dict[str, Any]]:
        shown: list[dict[str, Any]] = []
        households = self.households
        for pid, level, lowest in self.tops():
            own = {i for i, h in enumerate(households) if pid in h.partners}
            if own and own <= self.expanded:
                continue  # every family of theirs is already shown
            shown.append(self.node(pid, level, lowest))
        # labels only for the people shown: one diagram per person page stays cheap
        area = self.view.area
        terms = self.view.ui["kinship"]
        # placeholders count as of unknown sex: neutral terms on and through them (ADR-048)
        persons = {**area.persons, **{k: {"sex": "unknown"} for k in self.hidden}}
        self.labels = kinship_labels(self.root, persons, self.households, terms, self.shown)
        for card in self.cards:
            if not card["root"]:
                card["label"] = self.labels.get(card["id"])
        return shown

    def box(self, pid: str) -> dict[str, Any]:
        self.shown.add(pid)
        if pid not in self.boxes:
            self.order.append(pid)
        box = chart_box(self.view, self.hidden.get(pid, pid))
        box["id"] = pid
        box["label"] = self.view.ui["relatives_root"] if pid == self.root else None
        box["root"] = pid == self.root
        box["marks"] = self.marks(pid)
        box["page"] = box["href"]  # every card opens the person's page (ADR-034, ADR-035)
        # without the script, the info link opens their bio, or their facts when the
        # only doubt is records that disagree (ADR-047)
        box["peek"] = "overview" if pid in self.claimed else "facts"
        self.boxes.setdefault(pid, box)
        self.cards.append(box)
        return box

    def marks(self, pid: str) -> list[dict[str, Any]]:
        """Text tags for the person's node: new, then doubts (ADR-024, ADR-028)."""
        flags = self.flags.get(pid, set())
        return [{"kind": k, "label": self.view.ui[MARK_LABELS[k]]} for k in MARKS if k in flags]

    def summary(self) -> list[dict[str, Any]]:
        """How many people on the diagram carry each marker, for the legend and filters."""
        counts = {k: sum(k in self.flags.get(p, set()) for p in self.shown) for k in MARKS}
        return [
            {"kind": k, "label": self.view.ui[MARK_LABELS[k]], "count": counts[k]}
            for k in MARKS
            if counts[k]
        ]

    def hourglass(self, couple: bool = False) -> dict[str, Any]:
        """The reader in the middle, ancestors fanning up, children below; each ancestor's
        other descendants folded under them (experimental layout A). Call after nodes().
        With `couple`, centred on the root's parents instead (ADR-049): their ancestors
        above, the parents' row in the middle, all their children (the root among them) in
        one row below, the children's families folded; rows are named relative to the
        couple and no card is labelled."""
        ui = self.view.ui

        def card(pid: str | None) -> dict[str, Any] | None:
            return self.boxes.get(pid) if pid else None

        def parents(pid: str | None) -> list[str | None]:
            ps = self._parents_in_order(pid) if pid else []
            ps = [p for p in ps if p in self.shown]
            return (ps + [None, None])[:2]

        def family_below(starts: list[str], exclude: set[str]) -> list[str]:
            seen: list[str] = []
            frontier = list(starts)
            while frontier:
                nxt = []
                for pid in frontier:
                    if pid in seen or pid in exclude or pid not in self.shown:
                        continue
                    seen.append(pid)
                    nxt += [s for s in sorted(self.graph.spouses.get(pid, ())) if s in self.shown]
                    nxt += sorted(self.graph.children.get(pid, ()))
                frontier = nxt
            return seen

        def reach(head: str, pool: set[str]) -> list[str]:
            """The head's family within pool (spouses and children, down), taken from pool."""
            found, frontier, seen = [], [head], {head}
            while frontier:
                nxt = []
                for pid in frontier:
                    if pid in pool:
                        found.append(pid)
                        pool.discard(pid)
                    kin = sorted(self.graph.spouses.get(pid, ()))
                    kin += sorted(self.graph.children.get(pid, ()))
                    for x in kin:
                        if x not in seen and x in pool:
                            seen.add(x)
                            nxt.append(x)
                frontier = nxt
            return found

        def split(heads: list[str], pool: set[str], order: list[str]) -> list[dict[str, Any]]:
            """One item per head with the family below them, in order; a family of more
            than FOLD_FLAT is split again by the head's children, the head and their
            partners shown on their own. Each person lands in exactly one item."""
            items = []
            for head in heads:
                found = reach(head, pool)
                if len(found) == 1:
                    items.append({"card": self.boxes[found[0]]})
                elif found:
                    people = [self.boxes[m] for m in found]
                    group = {
                        "head": self.boxes.get(head),
                        "people": people,
                        "doubt": _in_question(people),
                        "items": None,
                    }
                    if len(found) > FOLD_FLAT:
                        partners = set(self.graph.spouses.get(head, ()))
                        own = [m for m in found if m == head or m in partners]
                        inner = set(found) - set(own)
                        kids = sorted(self.graph.children.get(head, ()))
                        group["items"] = [{"card": self.boxes[m]} for m in own] + split(
                            kids, inner, found
                        )
                    items.append(group)
            items += [{"card": self.boxes[m]} for m in order if m in pool]  # reached by no head
            pool.difference_update(order)
            return items

        def folded(title: str, members: list[str], heads: list[str]) -> dict[str, Any]:
            """A fold of members; above FOLD_FLAT people, split by brother or sister (or
            step-parent), and large families within it again by their children."""
            members = [m for m in members if m in self.boxes]
            boxes = [self.boxes[m] for m in members]
            fold = {"title": title, "people": boxes, "doubt": _in_question(boxes), "items": None}
            if len(boxes) > FOLD_FLAT:
                fold["items"] = split(heads, set(members), members)
            return fold

        direct = {self.root}
        rows: list[list[str | None]] = [[self.root]]
        for _ in range(self.depth):
            rows.append([p for pid in rows[-1] for p in parents(pid)])
            direct |= {p for p in rows[-1] if p}

        def side(pid: str | None) -> dict[str, Any] | None:
            """The ancestor's brothers and sisters with everyone below them."""
            if not pid:
                return None
            ps = {p for p in parents(pid) if p}
            siblings = sorted({c for p in ps for c in self.graph.children.get(p, ())} - {pid})
            # a parent's other partners (a step-parent) belong with these half-siblings
            steps = sorted({s for p in ps for s in self.graph.spouses.get(p, ())} - ps - direct)
            members = family_below(steps + siblings, direct)
            if not members:
                return None
            label = self.labels.get(pid) or self.boxes[pid]["name"].text
            return folded(ui["side_family"].format(label), members, steps + siblings)

        names = {1: "-1", 2: "-2", 3: "-3"}
        row_names = ui["branch_generation"] if couple else ui["generation"]
        up = []
        for level in range(self.depth, 0, -1):
            slots = rows[level]
            couples = [
                {
                    "people": [card(slots[i]), card(slots[i + 1])],
                    "sides": [side(slots[i]), side(slots[i + 1])],
                }
                for i in range(0, len(slots), 2)
            ]
            if any(p for c in couples for p in c["people"]):
                up.append({"label": row_names[names[level]], "couples": couples})
        spouses = [
            card(s) for s in sorted(self.graph.spouses.get(self.root, ())) if s in self.boxes
        ]
        siblings = [
            s
            for s in sorted(
                {c for p in rows[1] if p for c in self.graph.children.get(p, ())} - {self.root}
            )
            if s in self.boxes
        ]
        nephews = family_below(
            [x for s in siblings for x in sorted(self.graph.spouses.get(s, ()))]
            + [c for s in siblings for c in sorted(self.graph.children.get(s, ()))],
            direct,
        )
        if couple:  # every child of the couple in one row, their families folded below
            kids = sorted({*siblings, self.root})
            below = family_below(
                [x for k in kids for x in sorted(self.graph.spouses.get(k, ()))]
                + [c for k in kids for c in sorted(self.graph.children.get(k, ()))],
                direct,
            )
            return {
                "up": up,
                "me": None,
                "spouses": [],
                "siblings": [card(k) for k in kids if k in self.boxes],
                "nephews": folded(ui["children_families"], below, kids) if below else None,
                "children": [],
            }
        nephews_side = folded(ui["side_nephews"], nephews, siblings) if nephews else None
        children = family_below(sorted(self.graph.children.get(self.root, ())), direct)
        return {
            "up": up,
            "me": card(self.root),
            "spouses": spouses,
            "siblings": [card(s) for s in siblings],
            "nephews": nephews_side,
            "children": [self.boxes[c] for c in children if c in self.boxes],
        }

    def details(self, own: str | None = None) -> list[dict[str, Any]]:
        """For `own` (a person page's own person) and each marked person, in tree order:
        their birth and death and how many records of this part name them, linked to their
        page's lists
        (ADR-049 addendum), then everything that puts them "in question" (ADR-059), then
        their PANEL_RECENT most recently found other facts, with a link to all their facts
        on their page (ADR-058)."""
        found = []
        for pid in self.order:
            if pid != own and not self.flags.get(pid):
                continue
            # `subject` is a subset of `persons` (validated); claims only naming them stay
            # on their page (ADR-057)
            theirs = [c for c in self.view.area.claims if pid in subjects(c)]
            # their doubts stand apart, all of them (ADR-059); the newest others follow
            newest = sorted(
                (c for c in theirs if not is_question(c)),
                key=lambda c: (c.get("found_on", ""), c["id"]),
                reverse=True,
            )
            facts = head_facts(self.view, pid)
            # a count linking to the person page's lists, not the records themselves
            found_in = self.view.records_of(pid)
            section = "documents" if found_in["documents"] else "photos"
            page = self.boxes[pid]["page"]
            found.append(
                {
                    "id": pid,
                    "box": self.boxes[pid],
                    "born": facts["born"],
                    "died": facts["died"],
                    # every award of theirs as a small image (ADR-067 layout addendum)
                    "awards": [e["award"] for e in facts["other"] if "award" in e],
                    "records": sum(len(links) for links in found_in.values()),
                    "records_href": f"{page}#{section}",
                    "disputed": disputed_events(self.view, pid),
                    "doubts": doubts_of(self.view, theirs),
                    "own": [claim_view(self.view, c) for c in newest[:PANEL_RECENT]],
                    "all": len(theirs),
                    "all_href": f"{page}#overview",
                }
            )
        return found

    def node(self, pid: str, level: int, lowest: int) -> dict[str, Any]:
        unions = []
        for i, h in enumerate(self.households):
            if pid not in h.partners or i in self.expanded:
                continue
            self.expanded.add(i)
            children = (
                [self.node(c, level + 1, lowest) for c in h.children] if level < lowest else []
            )
            partners = [self.box(p) for p in h.partners if p != pid]
            if partners or children:
                unions.append({"partners": partners, "children": children})
        return {"person": self.box(pid), "unions": unions, "level": level}


# narrative kinds by report section (ADR-028, ADR-033)
WRITTEN = {
    "findings": ("finding",),
    "questions": ("question",),
    "status": ("status", "checked-no-result"),
}


def kind(narrative: dict[str, Any]) -> str:
    return narrative.get("kind", "finding")


def is_general_finding(narrative: dict[str, Any]) -> bool:
    """A finding written for everyone: the kind the findings page and person lists show."""
    return kind(narrative) == "finding" and "readers" not in narrative


def written_for(
    narratives: Iterable[dict[str, Any]], pid: str, shown: set[str]
) -> dict[str, list[dict[str, Any]]]:
    """A reader's texts by section (ADR-033): `letter` holds the findings written for them;
    every other section holds texts of its kinds written for them, or written for everyone
    and about someone on their tree or about no one in particular. A person page narrows
    its findings to those naming the person (ADR-056, `reader_view`); the report does not."""
    found: dict[str, list[dict[str, Any]]] = {"letter": [], **{k: [] for k in WRITTEN}}
    for n in sorted(narratives, key=lambda n: n["id"]):
        mine = pid in n.get("readers", ())
        about = set(n["persons"])
        if not mine and ("readers" in n or (about and not shown & about)):
            continue
        section = next(k for k, kinds in WRITTEN.items() if kind(n) in kinds)
        found["letter" if mine and section == "findings" else section].append(n)
    return found


TREE_CHANGES = ("contradicted", "unresolved")  # claim statuses listed as tree changes
PANEL_RECENT = 3  # most recently found facts a panel shows; the rest are on the page (ADR-058)
MARKS = ("new", "questioned")
FOLD_FLAT = 12  # a fold of more people is split by brother or sister (plan item 4)
MARK_LABELS = {"new": "new_mark", "questioned": "in_question"}


def _in_question(boxes: list[dict[str, Any]]) -> int:
    """How many of these people are marked "in question" (a folded group's count)."""
    return sum(any(m["kind"] == "questioned" for m in b["marks"]) for b in boxes)


def head_facts(view: Lang, pid: str) -> dict[str, Any]:
    """The top of a family person page, the same height for everyone (ADR-035): birth and
    death, shown as a dash when unknown, and every other fact folded under one line,
    marriages with the partner's name."""
    person = view.area.persons[pid]
    dated = [(g, None) for g in event_versions(person.get("events", []))]
    for h in view.area.households:
        if pid in h.partners:
            partners = [view.member(m) for m in h.partners if m != pid]
            dated += [(g, partners) for g in event_versions(list(h.events))]
            dated += _child_events(view, h.children)
    dated.sort(key=lambda d: date_sort_key(d[0]["event"].get("date", {})))
    born = died = None
    other = []
    for group, partners in dated:
        e = view.version(group)
        if partners is not None:
            e["with"] = partners
        if "child_label" in group:
            e["label"] = group["child_label"]
            e["alternatives"] = e["versions"] = []  # the child's page carries other versions
        if born is None and partners is None and e["type"] == "birth":
            born = e
        elif died is None and partners is None and e["type"] == "death":
            died = e
        else:
            other.append(e)
    # other versions are folded with the other facts (ADR-047), after their own event
    folded = []
    for e in [*(x for x in (born, died) if x), *other]:
        if e is not born and e is not died:
            folded.append(e)
        label = f"{e['label']} ({view.ui['other_version']})"
        folded += [{**a, "label": label, "with": e.get("with")} for a in e["alternatives"]]
    return {"born": born, "died": died, "other": folded}


YOUNG = 18  # a child's death and burial show on a parent's page under this age


def _bound(date: dict[str, Any], latest: bool) -> tuple[int, int, int] | None:
    """The earliest (or latest) day a date allows, or None when it sets no such bound or is
    approximate; a partial date spans its whole year or month."""
    quality = date.get("quality")
    if latest:
        value = {"exact": "from", "before": "to", "between": "to"}.get(quality)
    else:
        value = {"exact": "from", "after": "from", "between": "from"}.get(quality)
    if value is None or value not in date:
        return None
    if latest and quality == "exact" and "to" in date:
        value = "to"
    year, month, day = (date[value].split("-") + ["", ""])[:3]
    if latest:
        return int(year), int(month or 12), int(day or 31)
    return int(year), int(month or 1), int(day or 1)


def _died_young(person: dict[str, Any]) -> bool:
    """Whether the dates prove the person died before YOUNG: some death or burial (death
    comes first) ends before the earliest birth version allows plus YOUNG years. Vague dates
    prove nothing; bounds are Gregorian, Julian dates included."""
    events = person.get("events", [])
    births = [_bound(e.get("date", {}), latest=False) for e in events if e["type"] == "birth"]
    if not births or None in births:
        return False
    born = min(b for b in births if b)
    ends = [e for e in events if e["type"] in ("death", "burial")]
    last = [b for b in (_bound(e.get("date", {}), latest=True) for e in ends) if b]
    return bool(last) and min(last) < (born[0] + YOUNG, born[1], born[2])


def _child_events(view: Lang, children: Iterable[Any]) -> list[tuple[dict[str, Any], list]]:
    """A household's children's births, and their deaths and burials when they died young,
    as facts of a parent's life (maintainer, 2026-11-18): this part's persons only, so a
    public page never shows a hidden child."""
    found = []
    for c in children:
        if isinstance(c, Placeholder) or c not in view.area.persons:
            continue
        child = view.area.persons[c]
        kinds = ("birth", "death", "burial") if _died_young(child) else ("birth",)
        relation = view.ui["kinship"]["child"][FORM.get(child.get("sex", ""), "n")][1]
        for group in event_versions([e for e in child.get("events", []) if e["type"] in kinds]):
            event = view.ui["event_type"][group["event"]["type"]]
            label = view.ui["child_event"].format(event, relation)
            found.append(({**group, "child_label": label}, [view.member(c)]))
    return found


def keyed(households: Iterable[Household]) -> tuple[Household, ...]:
    """The households with each placeholder replaced by its opaque ID, so a diagram walks
    one kind of key; IDs never collide with person IDs (checked by the public filter)."""

    def key(m: Any) -> str:
        return m.id if isinstance(m, Placeholder) else m

    return tuple(
        Household(tuple(map(key, h.partners)), tuple(map(key, h.children)), h.events, h.id)
        for h in households
    )


def tree_link(view: Lang, pid: str) -> str | None:
    """The interactive tree drawn around this person (ADR-073); None when this part has no
    tree or no family record names them."""
    if any(pid in (*h.partners, *h.children) for h in view.area.households):
        return f"{view.url('/tree/')}#{pid}"
    return None


def reader_view(
    view: Lang, pid: str, graph: Graph, narratives: Iterable[dict[str, Any]]
) -> tuple[Diagram, dict[str, Any]]:
    """A person page's reader view in either part (ADR-032, ADR-048); `graph` is built
    from keyed(households). Returns the diagram too, for the family area's report."""
    diagram = Diagram(view, pid, graph)
    diagram.nodes()
    hourglass = diagram.hourglass()
    written = written_for(narratives, pid, diagram.shown)
    return diagram, {
        "head": head_facts(view, pid),
        "hourglass": hourglass,
        "marked": diagram.summary(),
        "details": diagram.details(own=pid),
        # personal letters written for this person; branch findings moved to findings pages
        # (ADR-056, ADR-071); letters remain on the person page below the bio (ADR-071)
        "overview": [narrative_view(view, n) for n in written["letter"]],
        "report": None,
        "tree": tree_link(view, pid),
        "open": [pid],  # the panel opens on them, marked or not (ADR-058)
    }


def branch_view(view: Lang, branch: Branch, graph: Graph) -> dict[str, Any] | None:
    """A branch page's tree (ADR-049): the hourglass centred on the root's parents, from
    this part's model; None when the root's birth family is not in this part. No card is
    labelled, since labels relative to one child would single out the root, whom public
    pages never name; the family area marks the root's card instead."""
    family = next((h for h in keyed(view.area.households) if h.id == branch.family), None)
    if family is None or not family.children:
        return None
    centre = branch.root or family.children[0]  # any of the couple's children on public pages
    diagram = Diagram(view, centre, graph)
    diagram.nodes()
    diagram.labels = {}
    for card in diagram.cards:
        card["root"] = card["id"] == branch.root
        card["label"] = None  # unnamed (ADR-063)
    return {
        "hourglass": diagram.hourglass(couple=True),
        "marked": diagram.summary(),
        "details": diagram.details(),
        "report": None,
        "tree": tree_link(view, next(iter(branch.parents), centre)),
        "open": list(branch.parents),  # the panel opens on the marked parents
    }
