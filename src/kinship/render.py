"""Render the public site from the public model only (R-10, R-12, ADR-002).

This module must never import the full bundle model: templates see only what make_public
let through. A test enforces the import boundary.
"""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

from kinship import icon
from kinship.kinship import Graph
from kinship.public import PublicSite
from kinship.reader import branch_view, keyed, reader_view
from kinship.tree import tree_pages
from kinship.views import Area, Household, Lang, Writer


def render_public(
    site: PublicSite,
    root: Path,
    title: dict[str, str],
    media_urls: dict[str, str],
    base_url: str | None = None,
    intro: dict[str, str] | None = None,
    sizes: dict[str, dict[str, str]] | None = None,
) -> list[str]:
    """Write the public pages under root (outside root/family) and return their URL paths.

    The title comes from the site configuration. Audiences are never used here (retired, ADR-032).
    Research roots' branches are: their membership runs through the whole family graph,
    an accepted exception to ADR-009 (ADR-046), and lists public persons only."""
    if not isinstance(site, PublicSite):
        raise TypeError("public pages render only from the public model")
    area = Area(
        prefix="",
        noindex=False,
        title=title,
        languages=site.manifest["languages"],
        persons=site.persons,
        households=tuple(Household(f.partners, f.children, f.events, f.id) for f in site.families),
        documents={d["id"]: d for d in site.documents},
        media={m["sha256"]: m for m in site.media},
        claims=site.claims,
        narratives=site.narratives,
        links=site.links,
        branches=site.branches,
        awards={a["id"]: a for a in site.awards},
        solo=site.solo,
        # only what was published for the public part; a shown file without one stops the build
        media_urls={
            m["sha256"]: media_urls[m["sha256"]] for m in site.media if m["sha256"] in media_urls
        },
        media_sizes={
            m["sha256"]: sizes[m["sha256"]] for m in site.media if m["sha256"] in (sizes or {})
        },
    )
    writer = Writer(area, root, confine=root)
    for view in writer.views:
        writer.write(
            view, "landing.html", "/", page=view.landing(view.text(intro) if intro else None)
        )
    graph = Graph(keyed(area.households))

    def reader(view: Lang, pid: str) -> dict:
        """The family area's reader view from the public model only; placeholder cards for
        hidden relatives and no printable report (ADR-048)."""
        return reader_view(view, pid, graph, site.narratives)[1]

    writer.person_pages(reader)
    tree_pages(writer, graph)

    writer.award_pages()
    writer.media_pages()
    writer.index_pages()
    writer.findings_page()
    writer.branch_pages(lambda view, b: branch_view(view, b, graph))
    icon.write(root)  # one icon for both parts, at the site root

    if base_url is not None:
        locs = "".join(f"<url><loc>{escape(base_url + u)}</loc></url>\n" for u in writer.urls)
        (root / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{locs}</urlset>\n",
            encoding="utf-8",
        )
    return writer.urls + writer.files
