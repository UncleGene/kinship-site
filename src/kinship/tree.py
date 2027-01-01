"""The interactive family tree of one part (R-15, ADR-073): a page per language and the data
it draws, built from that part's own records, so the public tree holds nothing the public
model withheld."""

from __future__ import annotations

import json
from importlib import resources
from typing import Any

from kinship.kinship import Graph
from kinship.public import Placeholder
from kinship.reader import MARK_LABELS, MARKS, Diagram
from kinship.views import Lang, Writer, chart_box


def _born(person: dict[str, Any]) -> str:
    """The sortable date of the birth, else the baptism; undated people come last."""
    dates = {
        e["type"]: e["date"]["from"]
        for e in reversed(person.get("events", []))
        if "from" in e.get("date", {}) and not e.get("alternative")
    }
    return dates.get("birth") or dates.get("baptism") or "9999"


def _portraits(view: Lang) -> dict[str, str]:
    """Each person's first photo that shows nobody else, as a small image."""
    found: dict[str, str] = {}
    for sha, pid in view.area.solo.items():
        if src := view.thumb(sha):
            found.setdefault(pid, src)
    return found


def _start(view: Lang, graph: Graph) -> str:
    """Whom the tree opens on: the first branch's root in the family area, a parent of the
    root on public pages, else whoever has most relatives. The page never says why (ADR-046)."""
    persons = view.area.persons
    for branch in view.area.branches:
        for pid in (branch.root, *branch.parents):
            if pid in persons:
                return pid
    links = (graph.parents, graph.children, graph.spouses)
    return max(persons, key=lambda p: sum(len(edges.get(p, ())) for edges in links))


def tree_data(view: Lang, graph: Graph) -> dict[str, Any]:
    """People and families by position in a list. A placeholder has a name and nothing else:
    no ID, sex or dates, and it comes last among partners and children, so its place tells
    neither its sex nor when it was born (ADR-048)."""
    area = view.area
    flags = Diagram(view, next(iter(area.persons)), graph)
    portraits = _portraits(view)
    index: dict[Any, int] = {}
    people: list[dict[str, Any]] = []
    for pid, person in area.persons.items():
        box = chart_box(view, pid)
        entry = {"id": pid, "n": box["name"].text, "y": box["years"], "u": box["href"]}
        if person.get("sex") in ("male", "female"):
            entry["s"] = person["sex"]
        if pid in portraits:
            entry["i"] = portraits[pid]
        if marks := [m["kind"] for m in flags.marks(pid)]:
            entry["m"] = marks
        if box["uncertain"]:
            entry["q"] = box["uncertain"]
        index[pid] = len(people)
        people.append(entry)

    def order(member: Any) -> tuple[Any, ...]:
        hidden = isinstance(member, Placeholder)
        return (hidden, member.id if hidden else _born(area.persons[member]))

    def father_first(member: Any) -> tuple[Any, ...]:
        hidden = isinstance(member, Placeholder)
        return (hidden, member.id if hidden else area.persons[member].get("sex") != "male")

    def places(members: Any, key: Any) -> list[int]:
        found = []
        for m in sorted(members, key=key):
            pid = m.id if isinstance(m, Placeholder) else m
            if pid not in index:  # a placeholder in two families is one person in both
                index[pid] = len(people)
                people.append({"n": view.member(m)["name"].text, "y": ""})
            found.append(index[pid])
        return found

    families = [
        {"p": places(h.partners, father_first), "c": places(h.children, order)}
        for h in area.households
    ]
    return {
        "start": index[_start(view, graph)],
        "people": people,
        "families": families,
        "marks": {k: view.ui[MARK_LABELS[k]] for k in MARKS},
        "ui": view.ui["tree"],
    }


def tree_pages(writer: Writer, graph: Graph) -> None:
    """The tree page and its data per language, and one script for the part."""
    if not writer.area.has_tree:
        return
    script = writer.area.prefix + "/tree/tree.js"
    source = resources.files("kinship").joinpath("static/tree.js").read_text("utf-8")
    writer.write_file(script, source)
    for view in writer.views:
        data = view.url("/tree/data.json")
        text = json.dumps(tree_data(view, graph), ensure_ascii=False, separators=(",", ":"))
        writer.write_file(data, text + "\n")
        writer.write(
            view,
            "tree.html",
            "/tree/",
            data_url=data,
            script_url=script,
            surnames_url=view.url("/surnames/"),
        )
