"""Automated release-gate checks over a built site and its bundle (`kinship gate`).

Every check prints PASS, FAIL or SKIP with counts only, so real data never reaches the
terminal unless `details` is asked for (then failing paths are listed). Checks that need
Node (search, accessibility) are skipped without it; `--strict` makes a skip fail. Layout
at phone width needs a real browser and stays outside this module.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from PIL import Image

from kinship.build import MANIFEST, PROTECTED, manifest_problems
from kinship.fmt import catalogue
from kinship.leaks import LeakError, scan
from kinship.public import FAMILY_ONLY_STATUSES, make_public
from kinship.validate import Bundle, Site, load_bundle, load_site

ROOT = Path(__file__).resolve().parents[2]  # the checkout, when kinship runs from one
NODE_PACKAGES = ("axe-core", "jsdom")  # the axe runner's, from package.json
CONTENT = re.compile(r"/(person|document|photo)/[^/]+/$")
ALLOWED_IMAGE_INFO = {
    *("dpi", "jfif", "jfif_version", "jfif_unit", "jfif_density", "progressive"),
    *("progression", "gamma", "srgb", "transparency", "aspect", "interlace"),
}
PERSON_LINK = re.compile(r'<a\b[^>]*\bhref="[^"]*/person/([^/"]+)/"[^>]*>(.*?)</a>', re.S)
ALTERNATE = re.compile(r'<link\b(?=[^>]*\brel="alternate")[^>]*\bhref="([^"]+)"[^>]*>')
PDF_FORBIDDEN = (b"/Info", b"/Metadata", b"xmpmeta", b"/EmbeddedFile", b"/JavaScript")


@dataclass
class Result:
    name: str
    status: str  # PASS, FAIL or SKIP
    summary: str
    details: list[str] = field(default_factory=list)


@dataclass
class Built:
    """The served tree, read once: URL -> HTML for every page."""

    out: Path
    site: Path
    bundle: Bundle
    config: Site
    pages: dict[str, str]
    languages: list[str]

    def part(self, url: str) -> str:
        return "family" if url.startswith(PROTECTED) else "public"

    def lang(self, url: str) -> str:
        rest = url[len(PROTECTED) - 1 :] if self.part(url) == "family" else url
        for lang in self.languages[1:]:
            if rest.startswith(f"/{lang}/"):
                return lang
        return self.languages[0]

    def homes(self, part: str) -> list[str]:
        prefix = PROTECTED.rstrip("/") if part == "family" else ""
        return [f"{prefix}/"] + [f"{prefix}/{lang}/" for lang in self.languages[1:]]


def load(out: Path, bundle_path: Path, site_path: Path) -> Built:
    out = out.resolve()  # Node's require reads a relative "dir/x.js" as a package name
    site = out / "site"
    bundle = load_bundle(bundle_path)
    pages = {}
    for p in site.rglob("index.html"):
        rel = p.parent.relative_to(site).as_posix()
        pages["/" if rel == "." else f"/{rel}/"] = p.read_text(encoding="utf-8")
    config = load_site(site_path, bundle)
    return Built(out, site, bundle, config, pages, bundle.manifest["languages"])


def _result(name: str, failures: list[str], summary: str, matched: int = 1) -> Result:
    """FAIL on any failure, and also when the check matched nothing it could judge, so a
    template change cannot turn a check vacuously green."""
    if not matched:
        failures = [*failures, "the check matched nothing on the built pages"]
    status = "FAIL" if failures else "PASS"
    return Result(name, status, f"{summary}; {len(failures)} failing", sorted(failures))


def _links(html: str) -> Iterator[str]:
    for value in re.findall(r'(?:href|src)="(/[^"]*)"', html):
        yield value.split("#")[0].split("?")[0]


def _target(site: Path, url: str) -> Path:
    return site / url.strip("/") / "index.html" if url.endswith("/") else site / url.lstrip("/")


class _Text(HTMLParser):
    """Text nodes not inside an element marked with another language."""

    VOID = {"meta", "link", "br", "img", "input", "hr"}

    def __init__(self, lang: str):
        super().__init__()
        self.lang, self.stack, self.nodes = lang, [], []

    def handle_starttag(self, tag, attrs):
        if tag not in self.VOID:
            inherited = self.stack[-1] if self.stack else None
            self.stack.append(dict(attrs).get("lang", inherited))

    def handle_endtag(self, tag):
        if self.stack:
            self.stack.pop()

    def handle_data(self, data):
        if data.strip() and (not self.stack or self.stack[-1] in (None, self.lang)):
            self.nodes.append(data.strip())


def _strings(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set().union(*(_strings(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_strings(v) for v in value))
    return {value} if isinstance(value, str) and "{}" not in value else set()


# --- Privacy ---------------------------------------------------------------------------


def check_public_persons(b: Built) -> Result:
    public = set(make_public(b.bundle).persons)
    failures = []
    for url in b.pages:
        m = re.fullmatch(r"(?:/[a-z]{2})?/person/([^/]+)/", url)
        if m and m.group(1) not in public:
            failures.append(f"{url}: page of a non-public person")
    for lang in b.languages:
        prefix = "" if lang == b.languages[0] else f"/{lang}"
        failures += [
            f"{prefix}/person/{pid}/: missing"
            for pid in public
            if f"{prefix}/person/{pid}/" not in b.pages
        ]
    return _result(
        "public pages exist for exactly the public persons",
        failures,
        f"{len(public)} public persons",
    )


def check_leaks(b: Built) -> Result:
    model = make_public(b.bundle)
    try:
        exempt = scan(b.site, b.bundle, model.placeholder_ids, PROTECTED)
    except LeakError as exc:
        return Result(
            "leak scanner (re-run)", "FAIL", f"{len(exc.findings)} findings", exc.findings
        )
    return Result(
        "leak scanner (re-run)", "PASS", f"no findings; {len(exempt)} namesake pairs exempt"
    )


def check_public_isolation(b: Built) -> Result:
    terms = {
        catalogue(lang)["claim_status"][s] for lang in b.languages for s in FAMILY_ONLY_STATUSES
    }
    failures = []
    for path in sorted(p for p in b.site.rglob("*") if p.is_file()):
        rel = "/" + path.relative_to(b.site).as_posix()
        if rel.startswith(PROTECTED) or path.suffix not in (
            ".html",
            ".json",
            ".js",
            ".xml",
            ".txt",
        ):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if rel != "/robots.txt" and PROTECTED in text:
            failures.append(f"{rel}: references {PROTECTED}")
        if "/audience/" in rel or "/audience/" in text:
            failures.append(f"{rel}: audience or relatives page reference")
        visible = re.sub(r"<(style|script)\b.*?</\1>|<[^>]*>", " ", text, flags=re.S)
        failures += [
            f"{rel}: family-only claim status"
            for t in terms
            if re.search(rf"(?<![\w-]){re.escape(t)}(?![\w-])", visible)
        ]
    return _result(
        "public output never points into the family area", failures, "public files scanned"
    )


def check_family_protection(b: Built) -> Result:
    failures = manifest_problems(b.out)
    failures += [
        f"{url}: no noindex"
        for url, html in b.pages.items()
        if url.startswith(PROTECTED) and 'content="noindex, nofollow"' not in html
    ]
    count = sum(1 for p in (b.site / PROTECTED.strip("/")).rglob("*") if p.is_file())
    summary = f"{count} family files"
    return _result("family files protected and noindex", failures, summary, count)


def check_media_metadata(b: Built) -> Result:
    """JPEG and PNG by their decoded info, PDFs by a byte search (the build writes them
    uncompressed); the build publishes no other media types (R-05)."""
    failures, count = [], 0
    for path in sorted(b.site.rglob("*")):
        rel = "/" + path.relative_to(b.site).as_posix()
        if path.suffix in (".jpg", ".jpeg", ".png"):
            count += 1
            with Image.open(path) as image:
                extra = set(image.info) - ALLOWED_IMAGE_INFO
                if extra or len(image.getexif()):
                    failures.append(f"{rel}: image metadata {sorted(extra) or ['exif']}")
        elif path.suffix == ".pdf":
            count += 1
            raw = path.read_bytes()
            failures += [f"{rel}: PDF has {key.decode()}" for key in PDF_FORBIDDEN if key in raw]
    return _result("published media carry no metadata", failures, f"{count} media files")


# --- Language --------------------------------------------------------------------------


def check_page_language(b: Built) -> Result:
    failures, alternates = [], 0
    for url, html in b.pages.items():
        lang = b.lang(url)
        m = re.search(r'<html lang="([^"]+)"', html)
        if not m or m.group(1) != lang:
            failures.append(f"{url}: html lang is not {lang}")
        hrefs = ALTERNATE.findall(html)
        alternates += len(hrefs)
        if len(hrefs) != len(b.languages):
            failures.append(f"{url}: {len(hrefs)} language alternates for {len(b.languages)}")
        failures += [
            f"{url}: counterpart missing" for h in hrefs if not _target(b.site, h).is_file()
        ]
    summary = f"{len(b.pages)} pages, {alternates} alternates"
    return _result("page language and counterpart links", failures, summary, alternates)


def check_interface_language(b: Built) -> Result:
    own = {lang: _strings(catalogue(lang)) for lang in b.languages}
    failures = []
    for url, html in b.pages.items():
        lang = b.lang(url)
        foreign = set().union(*(own[o] for o in b.languages if o != lang)) - own[lang]
        parser = _Text(lang)
        parser.feed(html)
        hits = set(parser.nodes) & foreign
        failures += [f"{url}: interface text of another language" for _ in hits]
    return _result("interface text in the page language", failures, f"{len(b.pages)} pages")


def check_name_fallback(b: Built) -> Result:
    names = {p["id"]: {n["lang"] for n in p["names"]} for p in b.bundle.persons}
    failures, fallbacks, links = [], 0, 0
    for url, html in b.pages.items():
        lang = b.lang(url)
        for pid, inner in PERSON_LINK.findall(html):
            links += 1
            m = re.search(r'lang="([^"]+)"', inner)
            if m and m.group(1) != lang:
                fallbacks += 1
                if lang in names.get(pid, set()):
                    failures.append(f"{url}: {pid} shown in {m.group(1)}, has a {lang} name")
    summary = f"{links} person links, {fallbacks} in another language as the bundle has none"
    name = "names in the page language when the bundle has them"
    return _result(name, failures, summary, links)


# --- Links and structure -----------------------------------------------------------------


def check_links(b: Built) -> Result:
    failures, count, exists = [], 0, {}
    for url, html in b.pages.items():
        for link in set(_links(html)):
            count += 1
            if link not in exists:
                exists[link] = _target(b.site, link).is_file()
            if not exists[link]:
                failures.append(f"{url}: broken link {link}")
    return _result("internal links resolve", failures, f"{count} links checked", count)


def check_reachability(b: Built) -> Result:
    failures, deepest = [], 0
    for part in ("public", "family"):
        depth = {home: 0 for home in b.homes(part) if home in b.pages}
        queue = deque(depth)
        while queue:
            url = queue.popleft()
            for link in _links(b.pages[url]):
                if link in b.pages and b.part(link) == part and link not in depth:
                    depth[link] = depth[url] + 1
                    queue.append(link)
        for url in b.pages:
            if b.part(url) != part:
                continue
            if url not in depth:
                failures.append(f"{url}: unreachable from the {part} home pages")
            elif CONTENT.search(url):
                deepest = max(deepest, depth[url])
                if depth[url] > 3:
                    failures.append(f"{url}: {depth[url]} clicks from home")
    return _result(
        "every page reachable; content within 3 clicks",
        failures,
        f"deepest content page {deepest} clicks",
    )


def check_family_pages(b: Built) -> Result:
    failures = []
    for lang in b.languages:
        prefix = "/family" if lang == b.languages[0] else f"/family/{lang}"
        for p in b.bundle.persons:  # each person's page is their reader view (ADR-032)
            for url in (f"{prefix}/person/{p['id']}/", f"{prefix}/person/{p['id']}/report/"):
                if url not in b.pages:
                    failures.append(f"{url}: missing")
    return _result(
        "family page and printable report for every person",
        failures,
        f"{len(b.bundle.persons)} persons",
    )


# --- Kinship labels ------------------------------------------------------------------------


def check_relatives_labels(b: Built) -> Result:
    """Every person on a relatives diagram has a label, and the root's parents, children
    and spouses carry exactly the catalogue term for their sex."""
    sex = {p["id"]: {"male": "m", "female": "f"}.get(p.get("sex"), "n") for p in b.bundle.persons}
    families = b.bundle.families
    failures, shown, checked = [], 0, 0
    for url, html in b.pages.items():
        m = re.search(r"/person/([^/]+)/$", url)  # every family person page (ADR-032)
        if not m or not url.startswith(PROTECTED):
            continue
        root, terms = m.group(1), catalogue(b.lang(url))["kinship"]
        expected, ended = {}, set()
        for f in families:
            if root in f["children"]:
                expected |= {p: "parent" for p in f["partners"]}
            if root in f["partners"]:
                expected |= {c: "child" for c in f["children"]}
                expected |= {p: "spouse" for p in f["partners"] if p != root}
                # read from the bundle, not from the labeller: the gate checks independently
                if any(e.get("type") == "divorce" for e in f.get("events", [])):
                    ended |= {p for p in f["partners"] if p != root}  # "former" (ADR-023)
        node = r'<a class="node[^"]*" href="[^"]*" data-id="([^"]+)"[^>]*>'
        node += r'(?:<span class="label">([^<]*)</span>)?'
        for pid, label in re.findall(node, html):
            shown += 1
            if not label:
                failures.append(f"{url}: {pid} has no label")
            elif pid in expected:
                checked += 1
                term = terms[expected[pid]][sex.get(pid, "n")][0]
                if expected[pid] == "spouse" and pid in ended:
                    term = terms["former"][sex.get(pid, "n")][0].format(term)
                if label != term:
                    failures.append(f"{url}: {pid}, the root's {expected[pid]}, labelled otherwise")
    summary = f"{shown} diagram entries, {checked} direct relations checked"
    name = "relatives diagrams fully and correctly labelled"
    return _result(name, failures, summary, shown or not b.bundle.persons)


# --- Search (Node) -----------------------------------------------------------------------


SEARCH_JS = """
const fs = require("fs");
const s = require(process.argv[1]);
const e = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const qs = JSON.parse(fs.readFileSync(0, "utf8"));
const found = qs.map(([q, u]) => s.search(e, q, 1e9).some((x) => x.u === u));
process.stdout.write(JSON.stringify(found));
"""


def _queries(person: dict[str, Any], url: str) -> list[tuple[str, str]]:
    found = []
    for n in person["names"]:
        query = " ".join(x for x in (n.get("surname"), n.get("given")) if x)
        found.append((query, url))
        if "ё" in query.lower():
            found.append((query.replace("ё", "е").replace("Ё", "Е"), url))
    return found


def check_search(b: Built) -> Result:
    node = shutil.which("node")
    if node is None:
        return Result("search finds every person by every name", "SKIP", "node not installed")
    persons = {p["id"]: p for p in b.bundle.persons}
    public = set(make_public(b.bundle).persons)
    failures, total = [], 0
    for part, ids, script in (
        ("public", public, "/search/search.js"),
        ("family", set(persons), "/family/search/search.js"),
    ):
        for lang in b.languages:
            base = ("/family" if part == "family" else "") + (
                "" if lang == b.languages[0] else f"/{lang}"
            )
            queries = [
                q for pid in sorted(ids) for q in _queries(persons[pid], f"{base}/person/{pid}/")
            ]
            index = _target(b.site, f"{base}/search/index.json")
            run = subprocess.run(
                [node, "-e", SEARCH_JS, str(_target(b.site, script)), str(index)],
                input=json.dumps(queries),
                capture_output=True,
                text=True,
                check=True,
            )
            hits = json.loads(run.stdout)
            total += len(queries)
            failures += [
                f"{u}: not found by one of its names ({base or '/'} search)"
                for (q, u), ok in zip(queries, hits, strict=True)
                if not ok
            ]
    return _result("search finds every person by every name", failures, f"{total} queries")


# --- Accessibility (Node + axe) -----------------------------------------------------------


def _has_node_packages(directory: Path) -> bool:
    return all((directory / "node_modules" / p).is_dir() for p in NODE_PACKAGES)


# CONTENT's records, also matched before a subpage (a person's report); awards and
# branches stay one kind each, as their pages differ (the "other relatives" branch)
RECORD = re.compile(r"/(person|document|photo)/[^/]+/")


def _sample_pages(urls: Iterable[str]) -> list[str]:
    """The first URL of each page kind: a person's, document's or photo's ID is a wildcard,
    its subpages included, so one Node process holds dozens of pages, not one per record
    (jsdom keeps memory per page)."""
    sample: dict[str, str] = {}
    for url in sorted(urls):
        kind = RECORD.sub(r"/\1/*/", url)
        kind = re.sub(r"/audience/[^/]+/[^/]+/$", "/audience/*/*/", kind)
        sample.setdefault(re.sub(r"/audience/[^/]+/", "/audience/*/", kind), url)
    return sorted(sample.values())


def check_accessibility(b: Built) -> Result:
    node = shutil.which("node")
    base = next((d for d in (Path.cwd(), ROOT) if _has_node_packages(d)), None)
    if node is None or base is None:
        return Result(
            "axe finds no violations (one page per kind)",
            "SKIP",
            "needs node, and axe-core and jsdom in node_modules here or in the checkout",
        )
    files = [str(_target(b.site, u)) for u in _sample_pages(b.pages)]
    run = subprocess.run(
        [node, str(Path(__file__).with_name("a11y.cjs")), *files],
        capture_output=True,
        text=True,
        check=True,
        cwd=base,
    )
    report = json.loads(run.stdout)
    failures = [f"{f}: {v['id']} ({v['impact']})" for f, vs in report.items() for v in vs]
    return _result(
        "axe finds no violations (one page per kind)", failures, f"{len(files)} sample pages"
    )


CHECKS: list[Callable[[Built], Result]] = [
    check_public_persons, check_leaks, check_public_isolation, check_family_protection,
    check_media_metadata,
    check_page_language, check_interface_language, check_name_fallback,
    check_links, check_reachability, check_family_pages, check_relatives_labels,
    check_search, check_accessibility,
]  # fmt: skip


def check_fresh(out: Path, bundle_path: Path, site_path: Path) -> Result:
    """Checks compare the bundle with the build, so the build must come from this bundle."""
    built_at = (out / MANIFEST).stat().st_mtime
    inputs = [site_path, *(p for p in bundle_path.rglob("*") if p.is_file())]
    newer = [p for p in inputs if p.stat().st_mtime > built_at]
    failures = [f"{p.name}: changed after the build; rebuild first" for p in newer]
    name = "build is newer than its bundle and site configuration"
    return _result(name, failures, f"{len(inputs)} inputs")


def run(out: Path, bundle_path: Path, site_path: Path) -> list[Result]:
    built = load(out, bundle_path, site_path)
    return [check_fresh(out, bundle_path, site_path)] + [check(built) for check in CHECKS]
