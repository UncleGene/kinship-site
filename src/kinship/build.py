"""`kinship build`: validate, filter and render into a temporary directory, then swap it
into place. Any failure leaves the output directory as it was (R-02, ADR-002).

Output layout (R-07): <out>/site/ is the tree to serve, with the family area under
site/family/; <out>/protected-paths.json and the build marker sit outside the served tree.
Staging happens inside <out>, so it is covered by whatever ignores <out> (R-09).
"""

from __future__ import annotations

import dataclasses
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

from kinship import icon
from kinship.family import render_family, report_scans
from kinship.leaks import scan
from kinship.media import publish as publish_media
from kinship.media import publish_previews, publish_sizes
from kinship.public import make_public
from kinship.render import render_public
from kinship.validate import Bundle, load_bundle, load_site

# Marks a directory as kinship build output, so a rebuild may replace it.
MARKER = ".kinship-build"
MANIFEST = "protected-paths.json"
PROTECTED = "/family/"


class BuildError(Exception):
    """The build arguments are unsafe or invalid; nothing was written."""


def _base_url(base_url: str | None) -> str | None:
    if base_url is None:
        return None
    parts = urlsplit(base_url)
    if (
        parts.scheme not in ("http", "https")
        or not parts.netloc
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
    ):
        # Pages link from the origin root, so the site cannot live under a path prefix.
        raise BuildError(
            f"--base-url must be an http(s) origin, such as https://example.org: {base_url!r}"
        )
    return base_url.rstrip("/")


def _check_output(bundle: Path, out: Path) -> None:
    if out == bundle or out.is_relative_to(bundle) or bundle.is_relative_to(out):
        raise BuildError(f"output {out} overlaps the bundle {bundle}")
    if out.exists():
        if not out.is_dir():
            raise BuildError(f"output {out} is not a directory")
        if any(out.iterdir()) and not (out / MARKER).is_file():
            raise BuildError(
                f"output {out} is not empty and is not a previous build; not replacing it"
            )


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "LC_ALL": "C"}  # stable messages for the "not a git repository" check
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, env=env)


def _check_repository(out: Path) -> None:
    """R-09: refuse output inside a git work tree unless it is ignored and holds no tracked
    files. Without git, refuse any output below a .git directory (fail closed)."""
    probe = out
    while not probe.exists():
        probe = probe.parent
    try:
        top = _git(probe, "rev-parse", "--show-toplevel")
    except FileNotFoundError:
        if any((p / ".git").exists() for p in (probe, *probe.parents)):
            raise BuildError(
                f"output {out} may be in a git repository; git is needed to check"
            ) from None
        return
    if top.returncode != 0:
        if "not a git repository" in top.stderr:
            return
        raise BuildError(f"cannot check whether output {out} is in a git repository: {top.stderr}")
    root = Path(top.stdout.strip()).resolve()
    rel = out.relative_to(root).as_posix() if out != root else ""
    if rel and _git(root, "ls-files", "--", rel).stdout.strip():
        raise BuildError(f"output {out} contains files tracked by git")
    if not rel or _git(root, "check-ignore", "--no-index", "-q", rel + "/").returncode != 0:
        raise BuildError(f"output {out} is inside the git repository {root} and not ignored")


def _without_unsorted_media(bundle: Bundle) -> Bundle:
    """Drop media items in no document record that are not typed `photo`, an excerpt of a
    document page (ADR-069) nor an award's image (ADR-067): their type is unreliable, so they
    are published nowhere until the export categorises them (ADR-030)."""
    pages = {sha for d in bundle.documents for sha in d["media"]}
    emblems = {a["image"] for a in bundle.awards if "image" in a}  # award images, ADR-067
    media = [
        m
        for m in bundle.media
        if m["sha256"] in pages
        or m.get("kind") == "photo"
        or m.get("crop_of") in pages
        or m["sha256"] in emblems
    ]
    return dataclasses.replace(bundle, media=media)


def _check_layout(site: Path, public: list[str], public_media: list[str]) -> None:
    """Only public pages, files and media, robots.txt, the sitemap and the site icon may
    exist outside /family/. A URL ending in / is a page (its index.html); any other URL is
    a file."""
    expected = {
        site / u.strip("/") / "index.html" if u.endswith("/") else site / u.lstrip("/")
        for u in public
        if not u.startswith(PROTECTED)
    }
    expected |= {site / u.lstrip("/") for u in public_media if not u.startswith(PROTECTED)}
    expected |= {site / "robots.txt", site / "sitemap.xml", *(site / n for n in icon.NAMES)}
    family = site / PROTECTED.strip("/")
    stray = [
        p
        for p in site.rglob("*")
        if p.is_file() and not p.is_relative_to(family) and p not in expected
    ]
    misplaced = [u for u in public + public_media if u.startswith(PROTECTED)]
    if stray or misplaced:
        names = [p.relative_to(site).as_posix() for p in stray] + misplaced
        raise BuildError(f"unexpected public output: {names}")


def _protected_files(site: Path) -> list[str]:
    family = site / PROTECTED.strip("/")
    return sorted("/" + p.relative_to(site).as_posix() for p in family.rglob("*") if p.is_file())


def _protected_manifest(site: Path) -> dict[str, list[str]]:
    return {"protected_prefixes": [PROTECTED], "files": _protected_files(site)}


def manifest_problems(out: Path) -> list[str]:
    """Compare <out>/protected-paths.json with the files under the protected prefix (R-07).

    Returns one line per problem (paths only); an empty list means the manifest lists
    exactly the protected files and only the protected prefix.
    """
    try:
        manifest = json.loads((out / MANIFEST).read_text(encoding="utf-8"))
        prefixes, listed = manifest["protected_prefixes"], set(manifest["files"])
    except (OSError, ValueError, KeyError, TypeError):
        return [f"{MANIFEST}: missing or unreadable"]
    if prefixes != [PROTECTED]:
        return [f"{MANIFEST}: protected prefixes {prefixes!r}, expected [{PROTECTED!r}]"]
    actual = set(_protected_files(out / "site"))
    problems = [f"{f}: not in {MANIFEST}" for f in sorted(actual - listed)]
    problems += [f"{f}: listed but absent or outside {PROTECTED}" for f in sorted(listed - actual)]
    return problems


def _install(staging: Path, out: Path) -> None:
    """Move the staged site and manifest into out, restoring the previous ones on failure.

    The manifest leaves first and arrives last: an install interrupted in between leaves
    no manifest, and adapters refuse to deploy without one (R-07).
    """
    old = Path(tempfile.mkdtemp(prefix=".kinship-old-", dir=out))
    try:
        try:
            for name in (MANIFEST, "site"):
                if (out / name).exists():
                    (out / name).rename(old / name)
            for name in ("site", MANIFEST):
                (staging / name).rename(out / name)
        except BaseException:
            for name in ("site", MANIFEST):
                if (old / name).exists():
                    if (out / name).is_dir():
                        shutil.rmtree(out / name)
                    elif (out / name).exists():
                        (out / name).unlink()
                    (old / name).rename(out / name)
            raise
    finally:
        shutil.rmtree(old, ignore_errors=True)


class Built(NamedTuple):
    public: list[str]
    family: list[str]
    media: dict[str, str]  # source sha256 -> published URL path
    exempt: list[tuple[str, str]]  # namesake pairs exempt from the leak scan (ADR-010)


def build(
    bundle_path: Path | str,
    out: Path | str,
    site_path: Path | str,
    base_url: str | None = None,
) -> Built:
    """Build the site into out/site and the manifest beside it; return the URL paths."""
    bundle_path, out = Path(bundle_path).resolve(), Path(out).resolve()
    base = _base_url(base_url)
    _check_output(bundle_path, out)
    _check_repository(out)
    bundle = load_bundle(bundle_path)
    site_config = load_site(site_path, bundle)
    bundle = _without_unsorted_media(bundle)
    public_model = make_public(bundle)

    created = not out.exists()
    out.mkdir(parents=True, exist_ok=True)
    marked = (out / MARKER).exists()
    for leftover in out.glob(".kinship-*-*"):  # from an interrupted earlier build
        shutil.rmtree(leftover, ignore_errors=True)
    staging = Path(tempfile.mkdtemp(prefix=".kinship-new-", dir=out))
    try:
        site = staging / "site"
        site.mkdir()
        shown = {m["sha256"] for m in public_model.media}
        media = publish_media(
            bundle.media, bundle_path / "files", site, shown, PROTECTED.rstrip("/")
        )
        sizes = publish_sizes(bundle.media, site, media)
        public_media = {sha: media[sha] for sha in shown}  # the public part sees no other
        public_sizes = {sha: sizes[sha] for sha in shown if sha in sizes}
        public = render_public(
            public_model,
            site,
            site_config.title,
            public_media,
            base,
            site_config.intro,
            public_sizes,
        )
        previews = publish_previews(
            bundle.media, bundle_path / "files", site, PROTECTED.rstrip("/"), report_scans(bundle)
        )
        family = render_family(bundle, site, site_config, media, previews, sizes)
        robots = f"User-agent: *\nDisallow: {PROTECTED}\n"
        if base is not None:
            robots += f"Sitemap: {base}/sitemap.xml\n"
        (site / "robots.txt").write_text(robots, encoding="utf-8")
        published = [media[sha] for sha in sorted(shown)]
        published += [u for sha in sorted(public_sizes) for u in public_sizes[sha].values()]
        _check_layout(site, public, published)
        exempt = scan(site, bundle, public_model.placeholder_ids, PROTECTED)  # R-04, every build
        manifest = json.dumps(_protected_manifest(site), indent=2, ensure_ascii=False)
        (staging / MANIFEST).write_text(manifest + "\n", encoding="utf-8")
        if not marked:  # before install, so an installed build is always recognised
            (out / MARKER).write_text("kinship-site build output\n", encoding="utf-8")
        _install(staging, out)
    except BaseException:
        if created:
            shutil.rmtree(out, ignore_errors=True)
        elif not marked:
            (out / MARKER).unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return Built(public, family, media, exempt)
