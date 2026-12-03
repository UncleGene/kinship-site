# kinship-site

A static site generator for family history research: it builds a public site of deceased people, documents and photos, plus a login-protected family area, from a versioned data bundle created by the GEDCOM importer or another exporter. This repository holds code only, never family data.

## Where things live

- Using the tool, from a GEDCOM file to a local site: `README.md`
- Requirements: `docs/requirements.md`
- Design decisions and safeguards: `docs/decisions.md`
- Development priorities: `docs/implementation-plan.md`
- Writing a bundle without the importer (producer guide, minimal example in `examples/bundle/`): `docs/bundles.md`
- First deploy (Cloudflare prerequisites, Access, token, dry run, live check outcomes): `docs/deploying.md`
- Inviting and removing family members (maintainer procedure, Cloudflare dashboard): `docs/inviting.md`
- Contribution and release workflow: `CONTRIBUTING.md`

## Commands

Use Python with venv and pip. `build` writes the tree to serve at `<out>/site/` and `protected-paths.json` beside it; `serve` previews it on 127.0.0.1 with the family area unprotected (R-18).

```sh
python3 -m venv .venv && . .venv/bin/activate   # once per checkout
pip install -e '.[dev]'                          # install
pip install --require-hashes -r requirements.lock && pip install --no-deps 'git+<repo>@<SHA>'  # install a pinned release
pip-compile --generate-hashes --strip-extras --no-header -o requirements.lock pyproject.toml  # after changing dependencies (pip-tools in a Python 3.12 scratch venv)
ruff check . && ruff format --check .            # lint
pytest                                           # all tests
pytest tests/privacy                             # privacy suite (from M1.2)
kinship import gedcom --config FILE --out DIR [--site-out FILE]  # bundle from GEDCOM + JSON config (R-22; src/kinship/schema/import-config-v1.schema.json)
kinship validate --bundle PATH [--site FILE]     # check a bundle (and site configuration) against the contract
kinship build --bundle PATH --site FILE --out dist [--base-url URL]  # build (bundle outside the repo); URL adds sitemap
kinship gate dist --bundle PATH --site FILE      # automated release checks on a build; counts only (--details lists paths, --strict fails on a skipped check)
kinship serve dist [--port 8000]                 # local preview on 127.0.0.1; --host elsewhere warns
kinship deploy dist [--dry-run | --check-live]   # Cloudflare: checks, upload, domain last, live login probe; timestamped progress on stderr; settings from CLOUDFLARE_*/KINSHIP_* env
```

## Invariants (never break)

- **No real family data in this repository**: not in fixtures, examples, screenshots, docs, issues or commit messages. Fixtures use invented names; fixture images and PDFs are generated in code. Real bundles and build output stay outside the repo or in git-ignored `bundle/` and `dist/`.
- **Privacy fails closed** (`docs/decisions.md`): missing or unknown visibility, or a schema mismatch, stops the build. Public templates receive only the filtered public model. The leak scanner runs on every build.
- **Public output never references `/family/`**; family pages are `noindex, nofollow`; every family-only file is under `/family/` and listed in the protected-paths manifest.
- **Published images and PDFs carry no embedded metadata.**
- **The bundle contract changes here first** (schema + fixtures + tests), with a semver bump; a breaking change bumps the major version.
- **The core stays host-agnostic**; host specifics live in adapters, which refuse to deploy unprotected family files.
- Deploy credentials never enter this repository or workflows that forks can trigger.

## Completion checks

Before calling work done or committing:

1. Lint and format check pass.
2. `pytest` passes, including `tests/privacy`. Never skip, weaken or mark a privacy test as expected-to-fail to get green.
3. A change to privacy behaviour adds or updates a privacy test that fails without the change.
4. Requirements, decisions and the plan are updated when behaviour, contract or sequencing changes; the plan's status and next step stay current.

## Working agreement

- Use invented records in bug reports and examples.
- Commit messages carry no AI attribution lines.
