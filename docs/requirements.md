# Requirements

kinship-site builds a static family history website from a GEDCOM export or a versioned bundle.
The public part is for deceased people and material approved for public display. The family area
also serves living relatives and private material through a protected deployment.

| ID | Requirement |
| --- | --- |
| R-01 | Validate the versioned bundle and site settings before building. Report missing files, invalid records, and broken references. |
| R-02 | Require an explicit, valid visibility value on records. Stop if the bundle or its visibility values are invalid. |
| R-03 | Build public pages from a filtered model. Use anonymous placeholders for private relatives when a public family relationship needs them. Apply record-specific publication rules to photos, documents, claims, and narratives. |
| R-04 | Scan generated public output for private content and stop when the scan detects a leak. |
| R-05 | Publish images and PDFs without embedded source metadata. |
| R-06 | Keep the public and family file trees separate. Public output never references family URLs, including in embeds, data, or preloads. Family pages carry `noindex, nofollow`, robots.txt disallows the family area, and the sitemap lists public URLs only. |
| R-07 | Place family-only files under `/family/` and list exactly those files in the protected-paths manifest. Block deployment if the manifest is missing or does not match the output. |
| R-08 | Run privacy regression tests using synthetic data. A change to privacy behavior needs a test that detects the change. |
| R-09 | Keep real family data and generated family sites out of version control. Create example records and test media from invented data. |
| R-10 | Provide pages and family relationships for each eligible public person. |
| R-11 | Show the full family view, including living people, in one area shared by invited relatives. Provide person-centered views and printable family reports. |
| R-12 | Support English and Russian interfaces and link corresponding pages across languages. |
| R-13 | Preserve the genealogical record structure and supported names, events, places, dates, and uncertainty in the bundle. |
| R-14 | Provide record and media pages with links that make published material reachable from the site. |
| R-15 | Generate a person-centered tree for the public and family views from the records eligible for each view. Each part also has an interactive tree, linked from every page’s menu and from the page of each person with a recorded family: a family view, a pedigree and a fan chart that readers can move, zoom, search, unfold and redraw around another person. |
| R-16 | Provide surname browsing and a search index for each part of the site. The public search index contains public entries only. |
| R-17 | Show research findings, claims, and sources according to their visibility and status. Findings can link to listed supporting documents within the text. Validate references in every translation and withhold a public finding if any cited document is withheld. Mark a person “in question” only for open questions: estimates, research notes, family accounts, claims derived from another claim, and accepted hypotheses are labelled instead. Label a document marked as a rejected match, as unproven or as background on its page and wherever it is listed, found or cited, except in an inline citation, which shows only the author’s words. |
| R-18 | Build and preview locally without a hosting account. Preview listens on loopback by default. |
| R-19 | Support small screens, keyboard navigation, and light and dark themes. Include automated accessibility checks. |
| R-20 | Provide a dry run. Before publishing to Cloudflare Workers, verify Access covers both `/family` and `/family/*` and close alternate routes to the family files. Attach the site’s hostname only after upload and a second protection check. Disconnect the hostname if the live check finds a family URL reachable without signing in. Report an unreachable site as unverified. |
| R-21 | Test supported Python versions in CI using invented data. Keep real-site deployment credentials out of workflows. Publish only the public portion of the generated fictional demo bundle on GitHub Pages. Verify the packaged application can build and run strict release checks outside a checkout. |
| R-22 | Import supported GEDCOM records and optional additional research material from a versioned settings file. Unclassified people stay family-only unless an explicit date rule applies. A family is public when at least one partner is public; its private partners become placeholders and its events stay family-only (R-03). |
| R-23 | Import configured award facts and credits, show award facts on eligible person pages, and give each published award a page. |

See the [bundle guide](bundles.md), [deploy guide](deploying.md), and [design decisions](decisions.md)
for the input format and operational safeguards. Collaborative editing and hosted accounts for
creating trees are outside the current scope.
