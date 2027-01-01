# Design decisions

## Build the public site from filtered data

The builder validates the entire bundle before rendering. It constructs a separate public model and
gives public templates only that model. Every build also scans the public output for private
material. Having both controls catches mistakes in data selection and in generated output.

Private relatives can appear as anonymous relationship placeholders where the public tree needs them.
The importer makes a family public when at least one partner is public: hiding it would leave
public people without their relatives. The placeholder shows that the public person had a partner,
and a surname only when a public relative shares it. The couple's events, a divorce included,
stay in the family area because they describe the private partner too.
Public output never references family URLs. Images are re-encoded and published PDFs are rebuilt
from rendered pages to remove embedded metadata.

## Keep one protected family area

Every invited relative can access the family area. Individual person pages offer a view of the
tree from that person's perspective. Those views organize content within the family area and share
the same access rules.

All family files live under `/family/`. The build lists each protected file in a manifest next to
the site. The deploy adapter checks the manifest and verifies that access rules cover the family
paths before upload. Cloudflare Access manages the list of invited email addresses in the dashboard.

## Keep rendering independent of the hosting provider

The core produces static files and the protected-paths manifest. Provider-specific checks and
deployment live in the adapter. The preview runs on loopback by default and opens the family area
without a login so the researcher can inspect the entire build locally.

## Version input formats separately from the application

Bundle producers and the GEDCOM importer can evolve independently of the renderer. The bundle
schema is the interface between them, and the import settings have their own version. Older
supported versions can continue to work as new optional fields are added. Breaking format changes
require a new major version.

### ADR-071 — Resolve inline citations within the current audience

Accepted 2026-12-20. Readers need to tell which document supports a sentence in a finding.
Contract 1.13.0 lets a finding opt in to inline document references. Each target must also be in
the finding's document list, which already determines whether the public model can show the
finding. Treat citation labels as authored text and build links from the audience's document map.
Use a separately reviewed public version when the full finding cites protected material.

Literal URLs would be easy to author but could bypass the filtered record model. Hiding just the
link would leave the unrevised sentence on the public page. Requiring an opt-in and a document
list entry takes more authoring effort and keeps old prose and the existing visibility rules
intact. Cover both audiences and translations in the build tests and document the markup in the
bundle guide and the importer configuration schema.

### ADR-072 — Mark documents not shown to be about the family

Accepted 2026-12-30. The research keeps some records it examined and rejected, some whose link to
the family is still open, and some that only give context. Their pages link no person, which a
reader took for an error. Contract 1.14.0 adds an optional document field, `relevance`: `rejected`,
`unproven` or `background`. The site states it under the title and labels the document in lists,
search results, citations and printed reports, in the same style as an uncertain person's mark. An
inline citation (ADR-071) shows only the author's words, so the author states the doubt in the
sentence.

The field is allowed only on a document with no persons: a page must not say both that a record is
not shown to be about the family and that it mentions a relative. This can be relaxed later without
breaking bundles. The public model keeps the mark, so a published document never loses it;
visibility rules are unchanged. A prefix in the title would need no new field, but it would be
repeated by every producer and language, and would sort the documents by the mark. Inferring the
mark from an empty person list would label documents whose people are not yet identified.

### ADR-073 — Give each part one interactive tree page

Accepted 2026-12-31. The tree on a person page is fixed: it folds distant relatives into lists and
cannot be explored. Each part gets a page at `/tree/` with three views of the same data: the family
around a person, a sideways pedigree, and a fan chart of ancestors. Person pages keep their own tree,
which works without JavaScript and sits beside the findings, and link to the interactive one.
Replacing it would have crowded the findings panel and made relatives depend on a script.

The build writes one data file per language from that part’s records, and the leak scanner reads it
like the search index. In the public file a private relative has only a placeholder name: no ID, sex
or dates. Placeholders come last among partners and children, in the order of their opaque IDs,
because a place in birth order or in the father’s position would reveal what the name withholds.
The public tree starts from a parent of the first research root, or without one from the person
with most relatives, and never says why. A card’s portrait is a photo of that person alone, a
close-up cut from a larger photo first. Who is alone is decided before hidden people are filtered
out: afterwards a photo of two would pass for a portrait and put a private face under a public name.
People nobody has identified in a photo cannot be counted. The address keeps the person the tree is drawn around after the `#`, which browsers do not send to the server.

Branches open by themselves, nearest first, up to 45 cards: for many people that is the whole tree,
and then there is nothing to fold. A branch that would push two partners apart, with cousins
standing between them, waits for the reader. Brothers, sisters, other partners and further
descendants open with everyone below them, and only if the tree grows by at most three cards in
width; otherwise they stay folded, because a long row with nothing under it costs more room than it
explains. The brothers and sisters of the person in the centre, and the other partners of their
parents with the half-siblings, are always shown. A branch the reader opens unfolds up to 15 cards
further. An open branch offers to fold only if the reader opened it, or if the tree is too large to
show whole and folding would hide at least eight cards. Opening everything would make a larger tree
many screens wide. A parent’s other partners stand on that parent’s side with their children below,
so half-siblings are drawn apart from full ones.

The fan chart writes every name in full, in smaller type where needed, and carries no research marks:
its places are too small for both, and the details panel shows them.

The script has no dependencies. A charting library would bring a second one for drawing and would
still need its own layout for siblings on both sides, so the layouts are our own, tested on a
large invented family for overlapping cards.

## Run release checks on invented data

CI runs on synthetic bundles and uses no deployment credentials. It verifies that the installed
wheel works outside a checkout and includes every asset required for the release checks. Publishing
a real family site happens separately under the site's operator.

GitHub Pages hosts only the public portion of the invented demonstration bundle. Its workflow
discards the family output and applies the project's Pages URL prefix without changing the
generator's host-independent output.
