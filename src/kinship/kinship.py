"""Kinship labels relative to a root person, for the family area only (R-11, ADR-017).

Relations are read from family records: partners of a family are its children's parents
and each other's spouses. A person gets one label: the root's own spouse is always their
spouse (ADR-031); anyone else gets the closest blood relationship (fewest generations up
to a common ancestor plus down from it, ties broken by fewer generations up), else the
closest relationship by marriage, in this order: the spouse of a blood relative, a blood
relative of the root's spouse, the partner of anyone with one of those labels. Terms
come from the `kinship` catalogue entry, each a [nominative, genitive] pair per form
(m, f, n); where no single term exists the label is composed from a closer relative
("wife of the great-uncle").
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Protocol

FORM = {"male": "m", "female": "f"}  # anything else, including "unknown", is neutral

BLOOD_TERMS = {  # (generations up, generations down) -> catalogue key
    (0, 1): "child",
    (0, 2): "grandchild",
    (0, 3): "great_grandchild",
    (0, 4): "great2_grandchild",
    (1, 0): "parent",
    (2, 0): "grandparent",
    (3, 0): "great_grandparent",
    (1, 1): "sibling",
    (1, 2): "nephew",
    (1, 3): "grandnephew",
    (1, 4): "great_grandnephew",
    (2, 1): "uncle",
    (2, 2): "cousin",
    (2, 3): "cousin_child",
    (2, 4): "cousin_grandchild",
    (3, 1): "great_uncle",
    (4, 1): "great2_uncle",
    (3, 2): "parent_cousin",
    (3, 3): "second_cousin",
    (3, 4): "second_cousin_child",
}


class Family(Protocol):
    partners: tuple[str, ...]
    children: tuple[str, ...]


class Graph:
    def __init__(self, households: Iterable[Family]):
        self.parents: dict[str, set[str]] = {}
        self.children: dict[str, set[str]] = {}
        self.spouses: dict[str, set[str]] = {}
        self.ended: set[frozenset[str]] = set()  # partners of a family with a divorce event
        for h in households:
            if any(e.get("type") == "divorce" for e in getattr(h, "events", ())):
                self.ended |= {frozenset((a, b)) for a in h.partners for b in h.partners if a != b}
            for child in h.children:
                self.parents.setdefault(child, set()).update(h.partners)
            for p in h.partners:
                self.children.setdefault(p, set()).update(h.children)
                self.spouses.setdefault(p, set()).update(q for q in h.partners if q != p)

    def blood(self, root: str) -> dict[str, tuple[int, int]]:
        """(up, down) of the closest blood relationship of everyone related to root."""
        best: dict[str, tuple[int, int]] = {}
        for ancestor, up in _levels(root, self.parents).items():
            for pid, d in _levels(ancestor, self.children).items():
                rel = (up, d)
                if pid not in best or (sum(rel), up) < (sum(best[pid]), best[pid][0]):
                    best[pid] = rel
        return best


def _levels(start: str, edges: dict[str, set[str]]) -> dict[str, int]:
    """Steps from start to everyone reachable along edges (breadth first)."""
    level = {start: 0}
    frontier = [start]
    while frontier:
        nxt = []
        for pid in frontier:
            for other in sorted(edges.get(pid, ())):
                if other not in level:
                    level[other] = level[pid] + 1
                    nxt.append(other)
        frontier = nxt
    return level


class Labeller:
    """Labels for everyone related to root, in one language."""

    def __init__(
        self, root: str, persons: dict[str, dict[str, Any]], graph: Graph, terms: dict[str, Any]
    ):
        self.root, self.persons, self.graph, self.terms = root, persons, graph, terms
        self.blood = graph.blood(root)
        self.cache: dict[str, tuple[str, str] | None] = {}
        self.spouse_side: dict[str, Labeller] = {}  # one per spouse of root, built on demand

    def form(self, pid: str) -> str:
        return FORM.get(self.persons[pid].get("sex", ""), "n")

    def term(self, key: str, pid: str) -> tuple[str, str]:
        nom, gen = self.terms[key][self.form(pid)]
        return nom, gen

    def former(self, forms: tuple[str, str], pid: str, a: str, b: str) -> tuple[str, str]:
        """'former <label>' when the marriage between a and b ended in divorce."""
        if frozenset((a, b)) not in self.graph.ended:
            return forms
        nom, gen = self.terms["former"][self.form(pid)]
        return nom.format(forms[0]), gen.format(forms[1])

    def join(
        self, head: tuple[str, str] | None, anchor: tuple[str, str] | None
    ) -> tuple[str, str] | None:
        """'<head> of <anchor>' in both cases: the head declines, the anchor stays genitive
        (Russian 'жена двоюродного деда', genitive 'жены двоюродного деда'). None when
        either has no label, which only malformed records (a parent cycle) produce."""
        if not (head and anchor):
            return None
        pattern = self.terms["composite"]
        return pattern.format(head[0], anchor[1]), pattern.format(head[1], anchor[1])

    def label(self, pid: str) -> str | None:
        found = self.forms(pid)
        return found[0] if found else None

    def forms(self, pid: str) -> tuple[str, str] | None:
        if pid not in self.cache:
            self.cache[pid] = None  # a parent cycle in malformed records ends here
            self.cache[pid] = self._forms(pid)
        return self.cache[pid]

    def _forms(self, pid: str) -> tuple[str, str] | None:
        if pid == self.root:
            return None
        return self._direct(pid) or self._partner_of_labelled(pid)

    def _direct(self, pid: str) -> tuple[str, str] | None:
        """A blood or marriage label that never goes through the partner fallback, so it
        does not depend on which labels were asked for first."""
        if pid == self.root:
            return None
        # one's own spouse is a spouse, even when also a blood relative (ADR-031)
        if self.root in self.graph.spouses.get(pid, ()):
            return self.former(self.term("spouse", pid), pid, pid, self.root)
        if pid in self.blood:
            return self._blood(pid, *self.blood[pid])
        return self._by_marriage(pid)

    def _partner_of_labelled(self, pid: str) -> tuple[str, str] | None:
        """The partner of someone with a direct label: a relative of the root's spouse ("wife
        of the brother-in-law") or the spouse's other partner ("husband of the wife")."""
        for partner in sorted(self.graph.spouses.get(pid, ())):
            if (theirs := self._direct(partner)) is not None:
                spouse = self.former(self.term("spouse", pid), pid, pid, partner)
                return self.join(spouse, theirs)
        return None

    def _blood(self, pid: str, up: int, down: int) -> tuple[str, str] | None:
        key = BLOOD_TERMS.get((up, down))
        if key == "sibling":
            key = self._sibling_key(pid)
        if key:
            return self.term(key, pid)
        # composed through the next person on the path: a parent of pid one step closer
        # to the common ancestor, or (straight up) a child of pid one step closer to root
        step = (up, down - 1) if down else (up - 1, 0)
        near = self.graph.parents.get(pid, set()) if down else self.graph.children.get(pid, set())
        anchor = next((p for p in sorted(near) if self.blood.get(p) == step), None)
        if anchor is None:
            return None
        return self.join(self.term("child" if down else "parent", pid), self.forms(anchor))

    def _sibling_key(self, pid: str) -> str:
        mine = self.graph.parents.get(self.root, set())
        theirs = self.graph.parents.get(pid, set())
        shared = mine & theirs
        if len(mine) == 2 and len(theirs) == 2 and len(shared) == 1:
            sex = self.persons[next(iter(shared))].get("sex")
            return {"male": "half_sibling_father", "female": "half_sibling_mother"}.get(
                sex, "half_sibling"
            )
        return "sibling"

    def _by_marriage(self, pid: str) -> tuple[str, str] | None:
        spouses = self.graph.spouses.get(pid, set())  # the root's own spouse is not here
        related = sorted(
            (sum(self.blood[s]), self.blood[s][0], s) for s in spouses if s in self.blood
        )
        if related:
            partner = related[0][2]
            rel = self.blood[partner]
            if rel == (1, 1):
                return self.former(self.term("sibling_spouse", pid), pid, pid, partner)
            if rel == (0, 1):
                return self.former(self.term("child_spouse", pid), pid, pid, partner)
            spouse = self.former(self.term("spouse", pid), pid, pid, partner)
            return self.join(spouse, self.forms(partner))
        return self._spouse_relative(pid)

    def _spouse_relative(self, pid: str) -> tuple[str, str] | None:
        best = None
        for spouse in sorted(self.graph.spouses.get(self.root, ())):
            if spouse not in self.spouse_side:
                self.spouse_side[spouse] = Labeller(spouse, self.persons, self.graph, self.terms)
            rel = self.spouse_side[spouse].blood.get(pid)
            if rel is not None and (best is None or (sum(rel), rel[0]) < best[0]):
                best = ((sum(rel), rel[0]), rel, spouse)
        if best is None:
            return None
        _, rel, spouse = best
        side = {"female": "wife", "male": "husband"}.get(self.persons[spouse].get("sex"))
        if side and rel in ((1, 0), (1, 1)):
            term = self.term(f"spouse_{'parent' if rel == (1, 0) else 'sibling'}_{side}", pid)
            return self.former(term, pid, self.root, spouse)  # "former father-in-law"
        anchor = self.former(self.term("spouse", spouse), spouse, self.root, spouse)
        return self.join(self.spouse_side[spouse].forms(pid), anchor)


def kinship_labels(
    root: str,
    persons: dict[str, dict[str, Any]],
    households: Iterable[Family],
    terms: dict[str, Any],
    ids: Iterable[str],
) -> dict[str, str]:
    """Labels relative to root for ids that have one, in the language of terms."""
    labeller = Labeller(root, persons, Graph(households), terms)
    return {pid: label for pid in ids if (label := labeller.label(pid))}
