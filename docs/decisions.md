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

## Run release checks on invented data

CI runs on synthetic bundles and uses no deployment credentials. It verifies that the installed
wheel works outside a checkout and includes every asset required for the release checks. Publishing
a real family site happens separately under the site's operator.

GitHub Pages hosts only the public portion of the invented demonstration bundle. Its workflow
discards the family output and applies the project's Pages URL prefix without changing the
generator's host-independent output.
