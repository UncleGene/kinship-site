# kinship-site

Turn a GEDCOM file exported from your family tree software into a family history website. The public site shows people classified as deceased, along with public photos and records. The family area also includes living relatives and private material. When you publish with Cloudflare, invited relatives sign in with a code sent to their email address.

## Try it with a sample tree

Explore the [live Testov and Zoravin family archive](https://unclegene.github.io/kinship-site/). Its [interactive family tree](https://unclegene.github.io/kinship-site/tree/) lets you move around six generations. The demo includes two family branches, illustrated portraits, scanned records, and research findings. See how a living relative appears in [Lev Testov’s public tree](https://unclegene.github.io/kinship-site/person/I9/).

You’ll need Python 3.12 or newer. Open a terminal in the kinship-site checkout (your local copy of this repository) and install the command-line tool.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
```

Copy the sample to a new folder outside the checkout. The command creates a temporary folder and copies in a GEDCOM file with invented people and a ready-to-use settings file.

```sh
workdir=$(mktemp -d)
cp examples/minimal/tree.ged examples/minimal/config.json "$workdir/"
cd "$workdir"
```

Import the tree, check the data, build the site, and run the automated checks.

```sh
kinship import gedcom --config config.json --out bundle --site-out site.json
kinship validate --bundle bundle --site site.json
kinship build --bundle bundle --site site.json --out dist
kinship gate dist --bundle bundle --site site.json
```

The import creates `bundle/` (the family data) and `site.json` (the site settings). The build puts the website in `dist/site/`. The checks can report `SKIP` for search or accessibility if their tools are missing. See [how to run every check before publishing](#check-and-publish-your-site).

```sh
kinship serve dist
```

Open [the local preview](http://127.0.0.1:8000/) in your browser. Open [the family area](http://127.0.0.1:8000/family/) to see what invited relatives would see. **The preview has no login and is available only on your computer by default.** Press Ctrl+C in the terminal to stop it.

## Build a site from your own GEDCOM file

Put your GEDCOM export and a file named `config.json` in a private working folder outside the checkout. Start with these settings and replace the filename, person IDs, and site title with your own.

```json
{
  "config_version": "1.0.0",
  "languages": ["en"],
  "gedcom": [{"lang": "en", "path": "tree.ged"}],
  "status_overrides": {"I1": "deceased", "I2": "deceased"},
  "site": {"title": {"en": "The Testov family"}}
}
```

- **Choose who can appear publicly.** In `status_overrides`, list the people you’ve confirmed are deceased. Use their GEDCOM IDs without the `@` signs (for example, `I1` for `@I1@`). By default, anyone you leave out stays in the family area.
- **Choose the language.** The site interface supports English (`en`) and Russian (`ru`). Use the same language code in `languages`, the GEDCOM entry, and the title.
- **Run the import, validation, build, and preview commands above** from your working folder. Relative paths in the settings are read from the folder where you run the command. To import again, give the new bundle a different folder name or start with an empty folder. A successful build replaces an earlier build at the same output path.

To classify unlisted people by dates, add `"living_years": 110` to the settings. An unlisted person then counts as deceased if they have a death or burial record, or if their latest possible birth year was at least 110 years ago. An explicit status always takes precedence. A couple appears publicly when at least one partner is public. A private partner is shown only as an anonymous placeholder, and the couple’s events, such as their marriage, stay in the family area. Review the public preview before publishing.

**Keep your working files private.** The GEDCOM, settings, bundle, and build output can all contain private family information. The build rejects missing or unknown visibility values and checks the generated public pages for leaks.

### Add photos, records, and translations

The [import settings reference](src/kinship/schema/import-config-v1.schema.json) lists every setting and the GEDCOM tags the importer reads. The importer reads names, sex, occupations, birth, death, burial, residence, migration and education events, and family relationships, including marriages and divorces. It skips tags outside its supported list.

You can also add photos and scanned documents, research claims with their sources, written findings, and people or family relationships recorded outside your GEDCOM. For a bilingual site, supply one GEDCOM per language with matching person IDs. Other options include Russian name forms and transliteration, and credited images for awards recorded as `EVEN <award name>` with `TYPE Military Award`.

To link to a supporting scan from a sentence in a finding, see [inline document citations](docs/bundles.md#cite-a-document-inside-a-finding).

**Review what each photo shows.** The importer can make a group photo public when it includes someone who appears on the public site, even if other people in the photo are private. Set the photo’s `visibility` to `"family"` to keep it in the family area. To allow a document, research claim, or written finding to appear publicly, set `"public_ok": true` in the import settings. The importer still checks who and what the record refers to.

## Check and publish your site

For the release checks, install a Node.js version supported by the accessibility packages. The packages support Node.js 24.15 and later 24.x releases. Run `npm ci` from the kinship-site checkout to install those packages. You can also run `npm ci` in a trusted working folder after copying `package.json` and `package-lock.json` there. The check runs packages from the working folder or the checkout.

From the folder with your bundle and build, run the release checks.

```sh
kinship gate dist --bundle bundle --site site.json --strict
```

The checks cover privacy, search, accessibility, and other aspects of the generated site. Search needs Node.js, and accessibility also needs the packages installed above. The `--strict` flag fails the command if any check is skipped.

Follow the [Cloudflare publishing guide](docs/deploying.md) to set up the family login, run a dry run, and publish. Once the site is live, follow the [guide to inviting relatives](docs/inviting.md).

## More documentation

- [Use data from another research tool](docs/bundles.md)
- [Project requirements](docs/requirements.md)
- [Design decisions](docs/decisions.md)
- [Contributing and cutting a release](CONTRIBUTING.md)

## License

[MIT](LICENSE)
