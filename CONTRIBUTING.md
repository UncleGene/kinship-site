# Contributing to kinship-site

Use [the README](README.md) to try the sample site. The [requirements](docs/requirements.md)
describe the expected behavior, and the [design decisions](docs/decisions.md) explain the
privacy and deployment model.

## Set up and run checks

Use Python 3.12 or newer and a Node.js version compatible with the packages in the lockfile.
Node.js 24.15 or a later 24.x release is supported.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
npm ci --ignore-scripts --no-audit --no-fund
ruff check .
ruff format --check .
pytest
```

Use invented people and files generated in tests. Keep real family records, generated family
sites, and credentials out of the repository and out of issue reports. Run
`pytest tests/privacy` when working on privacy behavior. Changes to privacy behavior need a test
that fails without the change.

## Prepare a release

Use semantic versions for the Python package. Keep the [bundle schema](src/kinship/schema/bundle-v1.schema.json)
and [import settings schema](src/kinship/schema/import-config-v1.schema.json) independently versioned.
Update their examples and tests when either format changes. Use a new major format version for a
breaking change.

When runtime dependencies change, regenerate the hashed lockfile with `pip-tools` in a Python 3.12 scratch
environment so the lock includes dependencies needed by the oldest supported Python version.

```sh
pip-compile --generate-hashes --strip-extras --no-header -o requirements.lock pyproject.toml
```

Before tagging a release, check that CI passes on both supported test versions of Python. CI builds a
wheel, installs it with the hashed dependencies, and runs the sample workflows outside the checkout.
It also runs the release checks in strict mode so a skipped check fails the run. Tag the verified
commit with the package version prefixed by `v`.

## Publish the sample site

Set the repository's GitHub Pages source to **GitHub Actions**, then run the **Sample site**
workflow on `main`. It generates the bilingual [demo bundle](examples/demo/), runs the strict
checks, and uploads only the public sample pages. The workflow applies the Pages URL prefix to navigation,
assets, and search links. Use the [Cloudflare guide](docs/deploying.md) for a real family site.
