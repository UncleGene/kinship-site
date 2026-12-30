# Use data from another research tool

If you have a GEDCOM export, start with the [README walkthrough](../README.md). If you are writing your own exporter, have it produce a **bundle**, a folder of JSON records and the media files they refer to. The same build command works with bundles from either source.

Start with the [complete sample bundle](../examples/bundle/) and its [site settings](../examples/bundle/site.json). Use the [bundle schema](../src/kinship/schema/bundle-v1.schema.json) for the full list of fields and allowed values.

## Files in a bundle

| File | Required? | Contents |
|---|---|---|
| `manifest.json` | Yes | `schema_version`, `generated_at` (UTC in ISO 8601 format), and `languages` in display order, with the main language first. Optional fields include `counts`, `generator`, and `roots`. |
| `persons.json` | Yes | People with an `id`, `names`, `sex`, and `visibility`. Can also include events, occupations, and research details. |
| `families.json` | Yes | Family relationships with an `id`, `partners`, `children`, and `visibility`. Can also include events. |
| `media.json` | Yes | Photos and scans with `sha256`, `kind`, `mime`, and `visibility`. Can also include titles, captions, dates, people shown (`depicted`), and crops. |
| `documents.json` | No | Documents assembled from media pages. |
| `evidence.json` | No | Research claims, their sources, and their status. |
| `narratives.json` | No | Written findings and other research notes. |
| `awards.json` | No | Awards named in people’s event records. |
| `files/<sha256>` | For each media item | The original file, named with its full SHA-256 hash and no extension. |

For an empty list of people, families, or media, put `[]` in the corresponding required file.

## Link records and add translations

Give each record a unique ID within its file. In `families.json`, use person IDs for `partners` and `children`. To describe who appears in a photo, use person IDs in its `depicted` entries. Refer to documents by ID and to media by SHA-256 hash. Validation stops if a reference points to a missing record or if a media file’s contents don’t match its hash.

An open claim (`hypothesis` or `unresolved`) is shown as a question unless it says otherwise. It can set a `kind`: `estimate`, `note`, `account`, or `derived`. A `derived` claim names the claims it rests on in `depends_on`. It can instead set `accepted` when the tree treats the hypothesis as resolved. A `hypothesis` event can set `kind` to `estimate` or `account`. Claim text uses the same light markup as narratives: blank lines start paragraphs and `**text**` is bold.

For text such as titles and captions, use language keys, for example `{"en": "Family photo", "ru": "Семейная фотография"}`. Each person’s name entry has its own `lang` field.

### Cite a document inside a finding

Set `"inline_documents": true` on a finding in `narratives.json` (or in the GEDCOM import
settings). List the document ID in `documents`, then write `[the school register](doc:register-1912)`
where you want the link in `text`. Each translation can use its own label. The label is plain text
on one line and cannot contain square brackets. Use the exact bundle document ID
after `doc:`. The site generates the link for the current language and audience. Printable reports
and text excerpts show the label as text.

Invalid references in any translation stop validation or import. If a cited document is marked
`family`, set the finding to `family` as well. The GEDCOM importer assigns family visibility
automatically. To publish a separately reviewed version, add a public finding with `public_version_of`
set to the family finding's ID and give it its own approved text and document list.

## Choose what to share

- Set each record’s `visibility` to `public` or `family`. Missing or unknown values stop the build.
- **Set every living person’s visibility to `family`.** When you supply a bundle, the builder uses the visibility you set. It publishes people marked `public` regardless of their dates.
- Public family trees can show anonymous placeholders for private relatives. A public family with a private partner shows that partner as a placeholder, and its events appear publicly only when every partner is public. Documents, claims, and written findings can be withheld when they refer to private people or records. Photos marked `public` can still appear even if they include private people. The site removes their private tags and suppresses the title and caption. Set the photo to `family` if its image should stay private.
- Every invited relative can open the family area. Leave any material that requires a narrower audience out of the bundle.

## Mark documents not shown to be about the family

A document page with no linked person can look like a mistake. Say why it is there with the optional `relevance` field on the document:

- `rejected`: examined and found not to be about the family, such as a record of a namesake.
- `unproven`: the link to the family is still open, neither proven nor ruled out.
- `background`: context for a relative's life that does not name them, such as a unit's war diary.

The site states this under the document's title and adds a short label wherever the document is listed, found or cited. The field is allowed only when `persons` is empty. A public document keeps its label on public pages. An inline citation in a finding shows only the words you wrote, so state the doubt there too. The GEDCOM import settings accept the same field on `documents`; an imported document that names nobody is always family-only.

## Add the site settings

Put `site.json` beside the bundle folder. Set a `title` for each site language and add an optional `intro`. The schema defines these settings under `$defs/site`. Older files with an `audiences` field still load, with a note that the field is ignored.

## Set the bundle version

Use `"schema_version": "1.14.0"` in `manifest.json` for the current format. The builder accepts version numbers in the `1.x` series and validates fields against its own schema. If you use fields added in a newer release, use a builder that understands them. A breaking format change uses a new major version, such as `2.0.0`, which the current builder rejects.

## Check, build, and preview

From your private working folder, with `bundle/` and `site.json` beside each other, run:

```sh
kinship validate --bundle bundle --site site.json
kinship build --bundle bundle --site site.json --out dist
kinship serve dist
```

If validation fails, use the file and record information in the error messages to correct your bundle. Open the preview at [http://127.0.0.1:8000/](http://127.0.0.1:8000/). The local family area opens without a login. Before publishing, [set up and run the release checks](../README.md#check-and-publish-your-site).
