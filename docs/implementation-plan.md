# Development priorities

The first release series supports GEDCOM import, a documented bundle format, local preview,
release checks, and Cloudflare hosting. The examples exercise the import and bundle workflows
without private data.

## Implemented — Inline document references in findings

Bundle contract 1.13.0 and GEDCOM import settings 1.5.0 support inline document references in
finding narratives. Readers can open the supporting document from the sentence that cites it.

**Input.** A finding opts in with `inline_documents: true`. In each translation of its `text`,
`[the 1912 school register](doc:school-register-1912)` labels an inline reference to a document
already listed in the finding's `documents` field. The GEDCOM importer accepts the same opt-in and
carries it into the bundle. Existing findings keep their current text interpretation by default.

**Rendering and privacy.** Resolve links through the document map for the current audience and
language. Escape the author-written label and use the site's generated document URL. Printable
reports and text excerpts show the label as text. The existing document list remains available.
The public model still withholds the entire finding if it withholds any cited document, including
a document marked public whose scan is shared with a family-only document.

In a fictional public finding, “Mira Linden appears in the 1912 school register” links the words
“the 1912 school register” to the public scan. If the register is family-only, the full finding
and its inline link belong in the family area. A maintainer can use `public_version_of` in a bundle
to publish a separately reviewed sentence, such as “Mira Linden attended school by 1912,” when
that fact is safe to share. The public version contains only its own approved text and citations.

**Invalid input.** Invalid inline reference syntax, an unlisted document ID, or an ID absent from
the bundle stops validation or import. A GEDCOM-imported finding that cites a family-only document
is family-only even with `public_ok`. A bundle that explicitly marks such a finding public fails
validation. Validate every translation before rendering.

**Acceptance.** Use invented records to check that the public citation links to the public scan
in the current language, and the family citation links to the protected scan. With a reviewed
public version, scan the public output for the private citation label, document ID, and family
URL. Each must be absent. Test rejection of an explicitly public bundle finding with a private
citation and of a missing target in a secondary translation. Check that old findings still render
as before and that excerpts and print reports contain readable labels.

The slice covers bundle validation, GEDCOM import, finding rendering and privacy regression tests
under R-01, R-03, R-06, R-08, R-12, R-17 and R-22. See ADR-071 in the [design decisions](decisions.md).

## Implemented — Marks on documents not shown to be about the family

Bundle contract 1.14.0 and GEDCOM import settings 1.6.0 add an optional `relevance` on documents:
`rejected`, `unproven` or `background`. The document page states it under the title, and lists,
search results, citations and printed reports carry a short label in the site language. Inline
citations show only the author's words. Validation stops on a marked document that links a person.
Public documents keep the mark. Documents without the field are unchanged.

The slice covers R-01, R-08, R-12, R-17 and R-22. See ADR-072 in the [design
decisions](decisions.md). Released in v1.27.0.

## Implemented — Interactive family tree

Each part of the site has a full-window tree at `/tree/`, in every language: a family view with
ancestors, siblings, partners and descendants, a pedigree, and a fan chart of up to six generations.
Readers drag and zoom, unfold branches, search for a person and redraw the tree around them. Person
and branch pages link to it. The bundle contract and import settings are unchanged.

The tree opens branches by itself while it stays within 45 cards, and draws the other partners of
the person’s parents with the half-siblings. Above the person, a side branch opens whole or stays
folded, so no long row of relatives appears without their families. The fan chart writes every name
in full, in smaller type where needed, and leaves research marks to the details. On a phone, upright
or on its side, the site menu becomes one scrolling line, the tree starts at a readable size and
details open over the tree. Person, branch and home pages lead to the tree with a solid button, kept
in the pinned bar where there is one; the tree's own bar always leads back to the page of the person
in the centre.
The slice covers R-03, R-04, R-12, R-15 and R-19. See ADR-073 in the [design
decisions](decisions.md). Released in v1.28.0.

## Later possibilities

Feedback from invited relatives and additional hosting adapters each need an explicit scope and
privacy model. The [requirements](requirements.md) describe current behavior.
