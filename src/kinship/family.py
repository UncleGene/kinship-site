"""Render the family area from the full model, only under /family/ (R-11, R-06, ADR-004).

Every person, family and event is shown here, living relatives included. The writer is
confined to <site>/family, and every page carries noindex, nofollow.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from kinship.fmt import Localized
from kinship.kinship import Graph
from kinship.public import record_links, research_branches, solo_photos
from kinship.reader import (
    TREE_CHANGES,
    Diagram,
    _in_question,
    branch_view,
    is_general_finding,
    is_question,
    keyed,
    reader_view,
    written_for,
)
from kinship.tree import tree_pages
from kinship.validate import Bundle, Site
from kinship.views import (
    Area,
    Household,
    Lang,
    Writer,
    claim_view,
    is_finding,
    narrative_view,
    subjects,
)

PREFIX = "/family"


REPORT_LINES = ("line_father", "line_mother", "line_own")


def _reader_line(view: Lang, diagram: Diagram, full: dict[str, Any]) -> dict[str, Any]:
    """The hourglass cut to the reader's line: ancestors with only their own brothers and
    sisters, the reader's row and children; no deeper folds (maintainer, 2026-11-08)."""
    graph = diagram.graph

    def siblings(pid: str) -> set[str]:
        parents = {p for p, kids in graph.children.items() if pid in kids}
        return {c for p in parents for c in graph.children.get(p, ())} - {pid}

    def trim(person: dict[str, Any] | None, fold: dict[str, Any] | None) -> dict[str, Any] | None:
        if not person or not fold:
            return None
        own = siblings(person["id"])
        people = [b for b in fold["people"] if b["id"] in own]
        if not people:
            return None
        label = person["label"] or view.ui["relatives_root"]
        title = f"{label}: {view.ui['siblings'].lower()}"
        return {"title": title, "people": people, "doubt": _in_question(people), "items": None}

    up = [
        {
            **row,
            "couples": [
                {**c, "sides": [trim(c["people"][k], c["sides"][k]) for k in (0, 1)]}
                for c in row["couples"]
            ],
        }
        for row in full["up"]
    ]
    return {**full, "up": up, "nephews": None}


def _ids(hourglass: dict[str, Any]) -> set[str]:
    boxes = [hourglass["me"], *hourglass["siblings"], *hourglass["spouses"]]
    boxes += hourglass["children"]
    for row in hourglass["up"]:
        for c in row["couples"]:
            boxes += [b for b in c["people"] if b]
            boxes += [b for f in c["sides"] if f for b in f["people"]]
    return {b["id"] for b in boxes if b}


def report_scans(bundle: Bundle) -> set[str]:
    """First pages of the documents new or corrected claims cite, or a page's first excerpt
    (ADR-069): the only scans a printable report shows (ADR-029)."""
    docs = {d["id"]: d for d in bundle.documents}
    excerpts: dict[str, str] = {}
    for m in bundle.media:
        if "crop_of" in m:
            excerpts.setdefault(m["crop_of"], m["sha256"])
    return {
        excerpts.get(docs[d]["media"][0], docs[d]["media"][0])
        for c in bundle.claims
        if is_finding(c)
        for d in c["documents"]
        if d in docs and docs[d]["media"]
    }


def _evidence(view: Lang, claim: dict[str, Any], previews: dict[str, str]) -> list[dict]:
    """For a new or corrected claim, each cited document as its transcription when the
    bundle has one, else its first page as an image."""
    if not is_finding(claim):
        return []
    found = []
    for d in claim["documents"]:
        doc = view.area.documents.get(d)
        if doc is None:
            continue
        item = {
            "name": view.document_title(doc),
            "relevance": view.relevance_label(doc),
            "ref": doc.get("archive_ref"),
            "text": None,
        }
        if doc.get("transcription"):
            found.append({**item, "text": view.text(doc["transcription"])})
        elif doc["media"]:
            first = (view.area.crops(doc["media"][0]) or doc["media"])[0]  # ADR-069
            src = view.thumb(first, "web") or previews.get(first)
            if src:
                found.append({**item, "src": src})
    return found


def report_page(
    view: Lang,
    diagram: Diagram,
    full: dict[str, Any],
    previews: dict[str, str],
    narratives: Iterable[dict[str, Any]] = (),
) -> dict[str, Any]:
    """A reader's printable report (research handoff 2026-11-07-printable-reports.md):
    the computed sections for the reader's line, and the research's texts for the reader
    by kind (ADR-029, ADR-033)."""
    ui = view.ui
    hourglass = _reader_line(view, diagram, full)
    shown = _ids(hourglass)
    order = [pid for pid in diagram.order if pid in shown]
    # which family line each person on the hourglass belongs to: the first half of every
    # ancestor row is the father's side; the reader's row and children are their own
    line: dict[str, str] = {}
    for row in hourglass["up"]:
        half = len(row["couples"])
        for i, couple in enumerate(row["couples"]):
            for k in (0, 1):
                side = "line_father" if 2 * i + k < half else "line_mother"
                person, fold = couple["people"][k], couple["sides"][k]
                for b in ([person] if person else []) + (fold["people"] if fold else []):
                    line.setdefault(b["id"], side)
    for pid in order:
        line.setdefault(pid, "line_own")

    doubts_first = lambda c: (not is_question(c), c["id"])  # noqa: E731
    listed: set[str] = set()
    lines: dict[str, list[dict[str, Any]]] = {k: [] for k in REPORT_LINES}
    found = [  # photos the research found, shown under the first person they show (ADR-033)
        sha
        for sha, m in view.area.media.items()
        if m["kind"] == "photo" and m.get("research") == "new" and view.thumb(sha)
    ]
    for pid in order:
        about = [
            c
            for c in sorted(view.area.claims, key=doubts_first)
            if c["id"] not in listed and pid in (subjects(c) or c["persons"])
        ]
        photos = [
            sha
            for sha in found
            if sha not in listed
            and pid in {e["person_id"] for e in view.area.media[sha].get("depicted", [])}
        ]
        if not about and not photos:
            continue
        listed |= {c["id"] for c in about} | set(photos)
        lines[line[pid]].append(
            {
                "box": diagram.boxes[pid],
                "claims": [
                    {**claim_view(view, c), "evidence": _evidence(view, c, previews)} for c in about
                ],
                "photos": [
                    {"src": view.thumb(sha, "web"), "name": view.photo_title(view.area.media[sha])}
                    for sha in photos
                ],
            }
        )

    changes = [
        {"box": diagram.boxes[pid], "claim": claim_view(view, c)}
        for pid in order
        for c in sorted(view.area.claims, key=lambda c: c["id"])
        # a claim with a kind is no open question, so no tree change (contract 1.12.0)
        if c["status"] in TREE_CHANGES
        and is_question(c)
        and pid in (subjects(c) or c["persons"][:1])
    ]
    statuses = ("strongly-corroborated", "corroborated", "single-source", "hypothesis")
    written = {
        k: [narrative_view(view, n) for n in v]
        for k, v in written_for(narratives, diagram.root, shown).items()
    }
    return {
        "hourglass": hourglass,
        "letter": written["letter"],
        "overview": written["findings"],
        "questions": written["questions"],
        "status": written["status"],
        "lines": [{"title": ui[k], "people": v} for k, v in lines.items() if v],
        "changes": changes,
        "legend": [ui["claim_status"][s] for s in (*statuses, *TREE_CHANGES)]
        + list(ui["claim_research"].values())
        + [ui["from_family"]],
    }


def render_family(
    bundle: Bundle,
    root: Path,
    site: Site,
    media_urls: dict[str, str],
    previews: dict[str, str] | None = None,
    sizes: dict[str, dict[str, str]] | None = None,
) -> list[str]:
    """Write the family pages under root/family and return their URL paths."""
    ids = [p["id"] for p in bundle.persons]
    # ADR-044: a public version stands in for its original on public pages only
    narratives = [n for n in bundle.narratives if "public_version_of" not in n]
    area = Area(
        prefix=PREFIX,
        noindex=True,
        title=site.title,
        languages=bundle.manifest["languages"],
        persons={p["id"]: p for p in bundle.persons},
        households=tuple(
            Household(
                tuple(f["partners"]), tuple(f["children"]), tuple(f.get("events", [])), f["id"]
            )
            for f in bundle.families
        ),
        documents={d["id"]: d for d in bundle.documents},
        media={m["sha256"]: m for m in bundle.media},
        claims=tuple(bundle.claims),
        narratives=tuple(n for n in narratives if is_general_finding(n)),
        links=record_links(
            bundle,
            set(ids),
            set(ids) - {m for f in bundle.families for m in f["partners"] + f["children"]},
        ),
        media_urls=media_urls,
        media_sizes=sizes or {},
        branches=tuple(research_branches(bundle)),
        awards={a["id"]: a for a in bundle.awards},
        solo=solo_photos(bundle.media),
    )
    writer = Writer(area, root, confine=root / PREFIX.strip("/"))
    graph = Graph(keyed(area.households))
    date = bundle.manifest["generated_at"][:10]

    for view in writer.views:
        # a landing for anyone arriving without a direct link (ADR-030)
        page = view.landing(Localized(view.ui["family_home_note"], view.lang))
        page["title"] = Localized(view.ui["family_area"], view.lang)
        writer.write(view, "landing.html", "/", page=page)

    def reader(view: Lang, pid: str) -> dict[str, Any]:
        """Every person's tree as a reader sees it, and their printable report (ADR-032)."""
        diagram, page = reader_view(view, pid, graph, narratives)
        title = view.name(area.persons[pid])
        page_url = view.url(f"/person/{pid}/")
        report = {
            "title": title,
            **report_page(view, diagram, page["hourglass"], previews or {}, narratives),
            "date": date,
            "reader_page": page_url,
        }
        crumbs = view.crumbs({"name": title, "href": page_url}, view.here(view.ui["report_link"]))
        writer.write(view, "report.html", f"/person/{pid}/report/", crumbs, page=report)
        return {**page, "report": view.url(f"/person/{pid}/report/")}

    writer.person_pages(reader)
    tree_pages(writer, graph)

    writer.award_pages()
    writer.media_pages()
    writer.index_pages()
    writer.findings_page()
    writer.branch_pages(lambda view, b: branch_view(view, b, graph))
    return writer.urls + writer.files
