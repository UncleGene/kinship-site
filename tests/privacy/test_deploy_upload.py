"""The Cloudflare deploy puts nothing where it could be reached unprotected (R-20, ADR-038).

A stateful fake of the Cloudflare API (no network, invented host names) starts every new
Worker on workers.dev, the worst case, and records each call so the order can be checked.
"""

from __future__ import annotations

import base64
import json
import re

import pytest

from cloudflare_fixtures import ACCOUNT, EMAIL_ONLY, ENV, HOST, SETTINGS, app, protected, site
from kinship.adapters import cloudflare
from kinship.adapters.cloudflare import (
    SCRIPT,
    DeployError,
    asset_manifest,
    deploy,
    probe,
)
from kinship.cli import main

W = f"/accounts/{ACCOUNT}/workers"


class FakeCloudflare:
    def __init__(self, apps=None, exists=False, sticky_subdomain=False):
        self.apps = [protected()] if apps is None else apps
        self.exists = exists
        self.subdomain = {"enabled": True, "previews_enabled": True}
        self.sticky = sticky_subdomain  # ignores requests to turn the addresses off
        self.domains: list[dict] = []
        self.routes: list[dict] = []
        self.uploaded: dict[str, bytes] = {}
        self.versions: list[dict] = []
        self.calls: list[str] = []
        self.detach_fails = False
        self.list_routes = True

    @staticmethod
    def ok(result=None, info=None):
        return 200, {"success": True, "result": result, "result_info": info or {"total_pages": 1}}

    def get(self, path):
        self.calls.append(f"GET {path.split('?')[0]}")
        base = path.split("?")[0]
        if base == f"/accounts/{ACCOUNT}/access/apps":
            return self.ok(self.apps)
        if base == f"{W}/scripts/family-tree/subdomain":
            if not self.exists:
                return 404, {"success": False, "errors": [{"code": 10007, "message": "missing"}]}
            return self.ok(dict(self.subdomain))
        if base == f"{W}/domains":
            return self.ok(self.domains)
        if base == f"{W}/scripts":
            return self.ok([{"id": "family-tree", "routes": None}] if self.exists else [])
        if base == f"{W}/scripts/family-tree/routes" and self.exists:
            return self.ok(self.routes if self.list_routes else None)
        return 404, {"success": False, "errors": [{"code": 7003, "message": "no route"}]}

    def send(self, method, path, body, content_type, bearer=None):
        self.calls.append(f"{method} {path.split('?')[0]}")
        assert (bearer or "secret-token") in ("secret-token", "upload-jwt")
        if method == "PUT" and path == f"{W}/scripts/family-tree":
            parts = multipart(body, content_type)
            metadata = json.loads(parts["metadata"])
            assert parts["worker.js"] == SCRIPT.encode()
            self.versions.append(metadata)
            self.exists = True
            return self.ok({"id": "family-tree"})
        if method == "POST" and path == f"{W}/scripts/family-tree/subdomain":
            if not self.sticky:
                self.subdomain = json.loads(body)
            return self.ok(dict(self.subdomain))
        if method == "POST" and path.endswith("/assets-upload-session"):
            self.manifest = json.loads(body)["manifest"]
            hashes = [entry["hash"] for entry in self.manifest.values()]
            return self.ok({"jwt": "upload-jwt", "buckets": [hashes[:2], hashes[2:]]})
        if method == "POST" and path.startswith(f"{W}/assets/upload"):
            assert bearer == "upload-jwt"
            for name, content in multipart(body, content_type).items():
                self.uploaded[name] = base64.b64decode(content)
            if len(self.uploaded) < len(self.manifest):
                return 202, None  # as Cloudflare answers a batch that is not the last
            return 201, {"success": True, "result": {"jwt": "done-jwt"}}
        if method == "PUT" and path == f"{W}/domains":
            request = json.loads(body)
            assert {"hostname", "service"} <= set(request)  # required by the API reference
            domain = {**request, "id": "d1"}
            self.domains.append(domain)
            return self.ok(domain)
        if method == "DELETE" and path == f"{W}/domains/d1":
            if self.detach_fails:
                return 403, {"success": False, "errors": [{"code": 10000, "message": "no"}]}
            self.domains.clear()
            return 204, None
        return 404, {"success": False, "errors": [{"code": 7003, "message": "no route"}]}


def multipart(body: bytes, content_type: str) -> dict[str, bytes]:
    boundary = content_type.split("boundary=")[1].encode()
    parts = {}
    for chunk in body.split(b"--" + boundary)[1:-1]:
        head, _, content = chunk[2:-2].partition(b"\r\n\r\n")  # parts sit between CRLFs
        name = re.search(rb'name="([^"]+)"', head).group(1).decode()
        parts[name] = content
    return parts


def test_a_new_worker_is_closed_before_any_file_and_the_domain_comes_last(tmp_path):
    out = site(tmp_path)
    cf = FakeCloudflare()
    report = deploy(out, SETTINGS, cf.get, cf.send)
    assert report.problems == []
    writes = [c for c in cf.calls if not c.startswith("GET")]
    assert writes == [
        f"PUT {W}/scripts/family-tree",  # empty: no files yet
        f"POST {W}/scripts/family-tree/subdomain",
        f"POST {W}/scripts/family-tree/assets-upload-session",
        f"POST {W}/assets/upload",
        f"POST {W}/assets/upload",
        f"PUT {W}/scripts/family-tree",
        f"POST {W}/scripts/family-tree/subdomain",
        f"PUT {W}/domains",
    ]
    assert "assets" not in cf.versions[0]
    assert cf.versions[1]["assets"]["jwt"] == "done-jwt"
    assert "run_worker_first" not in json.dumps(cf.versions)
    assert cf.subdomain == {"enabled": False, "previews_enabled": False}
    assert cf.domains == [{"hostname": HOST, "service": "family-tree", "id": "d1"}]


def test_every_file_is_uploaded_as_it_is(tmp_path):
    out = site(tmp_path)
    cf = FakeCloudflare()
    deploy(out, SETTINGS, cf.get, cf.send)
    manifest, by_hash = asset_manifest(out / "site")
    assert set(cf.manifest) == {"/index.html", "/family/index.html", "/family/person/a.jpg"}
    assert cf.uploaded == {h: p.read_bytes() for h, p in by_hash.items()}
    assert all(len(entry["hash"]) == 32 for entry in manifest.values())


def test_an_unprotected_family_area_uploads_nothing(tmp_path):
    cf = FakeCloudflare(apps=[app(f"{HOST}/family/*")])
    report = deploy(site(tmp_path), SETTINGS, cf.get, cf.send)
    assert report.problems and all(c.startswith("GET") for c in cf.calls)


@pytest.mark.parametrize("where", ["domain", "route"])
def test_another_address_for_the_worker_uploads_nothing(tmp_path, where):
    cf = FakeCloudflare(exists=True)
    cf.subdomain = {"enabled": False, "previews_enabled": False}
    if where == "domain":
        cf.domains = [{"hostname": "www.example.org", "service": "family-tree", "id": "d0"}]
    else:
        cf.routes = [{"pattern": "example.org/*"}]
    report = deploy(site(tmp_path), SETTINGS, cf.get, cf.send)
    assert len(report.problems) == 1
    assert all(c.startswith("GET") for c in cf.calls)


def test_addresses_that_stay_on_stop_before_any_file(tmp_path):
    cf = FakeCloudflare(sticky_subdomain=True)
    with pytest.raises(DeployError, match="did not turn off"):
        deploy(site(tmp_path), SETTINGS, cf.get, cf.send)
    assert cf.uploaded == {} and cf.domains == []
    assert not any("assets" in v for v in cf.versions)


def test_an_existing_worker_is_updated_without_an_empty_version(tmp_path):
    cf = FakeCloudflare(exists=True)
    cf.subdomain = {"enabled": False, "previews_enabled": False}
    deploy(site(tmp_path), SETTINGS, cf.get, cf.send)
    assert len(cf.versions) == 1 and "assets" in cf.versions[0]


def test_protection_lost_during_the_upload_leaves_the_domain_off(tmp_path):
    cf = FakeCloudflare()
    real_send = cf.send

    def send(method, path, body, content_type, bearer=None):
        answer = real_send(method, path, body, content_type, bearer)
        if path.endswith("/assets-upload-session"):
            cf.apps = [app(f"{HOST}/family", policies=[EMAIL_ONLY])]  # someone edits Access
        return answer

    with pytest.raises(DeployError, match="domain not attached"):
        deploy(site(tmp_path), SETTINGS, cf.get, send)
    assert cf.domains == []


def test_too_many_or_too_large_files_stop_before_any_upload(tmp_path, monkeypatch):
    out = site(tmp_path)
    monkeypatch.setattr(cloudflare, "MAX_FILES", 2)
    cf = FakeCloudflare()
    with pytest.raises(DeployError, match="3 files"):
        deploy(out, SETTINGS, cf.get, cf.send)
    assert cf.uploaded == {} and cf.domains == []
    monkeypatch.setattr(cloudflare, "MAX_FILES", 20_000)
    monkeypatch.setattr(cloudflare, "MAX_FILE_SIZE", 3)
    with pytest.raises(DeployError, match="larger than"):
        deploy(out, SETTINGS, cf.get, cf.send)


LOGIN = "https://team.cloudflareaccess.com/cdn-cgi/access/login/x"


@pytest.mark.parametrize(
    "answer, verdict",
    [
        ((302, LOGIN), "protected"),
        ((403, ""), "protected"),
        ((200, ""), "unprotected"),
        ((404, ""), "unprotected"),  # the Worker answered: the request got past Access
        ((302, "https://elsewhere.example.org/"), "unprotected"),
        ((302, "https://evil.example.org/x.cloudflareaccess.com"), "unprotected"),
        ((522, ""), "pending"),
    ],
)
def test_the_live_probe_needs_the_access_login(answer, verdict):
    def fetch(url):
        return (200, "") if url.endswith(".org/") else answer

    result = probe(HOST, ["/family", "/family/", "/family/media/x.jpg"], fetch)
    assert bool(result.unprotected) == (verdict == "unprotected")
    assert bool(result.pending) == (verdict == "pending")
    assert result.home == 200


def test_an_open_family_area_on_the_live_site_detaches_the_domain(tmp_path, monkeypatch, capsys):
    out = site(tmp_path)
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    cf = FakeCloudflare()
    monkeypatch.setattr(cloudflare, "http_transport", lambda token: cf.get)
    monkeypatch.setattr(cloudflare, "http_sender", lambda token: cf.send)
    monkeypatch.setattr(cloudflare, "http_fetch", lambda url: (200, ""))
    monkeypatch.setattr("kinship.cli.PROBE_WAITS", (0,))
    assert main(["deploy", str(out)]) == 1
    err = capsys.readouterr().err
    assert "UNPROTECTED: /family: answered 200" in err
    assert cf.domains == [] and f"DELETE {W}/domains/d1" in cf.calls
    assert "secret-token" not in err


def test_a_protected_live_site_passes_and_a_slow_one_says_so(tmp_path, monkeypatch, capsys):
    out = site(tmp_path)
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    cf = FakeCloudflare()
    monkeypatch.setattr(cloudflare, "http_transport", lambda token: cf.get)
    monkeypatch.setattr(cloudflare, "http_sender", lambda token: cf.send)
    monkeypatch.setattr("kinship.cli.PROBE_WAITS", (0, 0))
    answers = iter([(522, "")] * 4 + [(302, LOGIN)] * 3 + [(200, "")])
    monkeypatch.setattr(cloudflare, "http_fetch", lambda url: next(answers))
    assert main(["deploy", str(out)]) == 0
    assert "need a login; the home page answered 200" in capsys.readouterr().out
    monkeypatch.setattr(cloudflare, "http_fetch", lambda url: (522, ""))
    assert main(["deploy", str(out), "--check-live"]) == 3
    assert "run again with --check-live" in capsys.readouterr().out
    assert cf.domains  # pending is not a leak: the domain stays


def test_a_routes_answer_that_is_not_a_list_is_refused(tmp_path):
    cf = FakeCloudflare(exists=True)
    cf.subdomain = {"enabled": False, "previews_enabled": False}
    cf.list_routes = False
    report = deploy(site(tmp_path), SETTINGS, cf.get, cf.send)
    assert report.problems == ["Worker 'family-tree': its routes could not be read"]


def test_a_failed_detach_is_reported_loudly(tmp_path, monkeypatch, capsys):
    out = site(tmp_path)
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    cf = FakeCloudflare()
    cf.detach_fails = True
    monkeypatch.setattr(cloudflare, "http_transport", lambda token: cf.get)
    monkeypatch.setattr(cloudflare, "http_sender", lambda token: cf.send)
    monkeypatch.setattr(cloudflare, "http_fetch", lambda url: (200, ""))
    monkeypatch.setattr("kinship.cli.PROBE_WAITS", (0,))
    assert main(["deploy", str(out)]) == 2
    assert "DOMAIN STILL ATTACHED" in capsys.readouterr().err


def test_one_open_path_detaches_even_while_others_are_pending(tmp_path, monkeypatch):
    out = site(tmp_path)
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    cf = FakeCloudflare()
    monkeypatch.setattr(cloudflare, "http_transport", lambda token: cf.get)
    monkeypatch.setattr(cloudflare, "http_sender", lambda token: cf.send)
    answers = {"/family": (522, ""), "/family/": (200, "")}
    monkeypatch.setattr(
        cloudflare, "http_fetch", lambda url: answers.get(url.split(".org", 1)[1], (522, ""))
    )
    monkeypatch.setattr("kinship.cli.PROBE_WAITS", (0,))
    assert main(["deploy", str(out)]) == 1
    assert cf.domains == []


def test_symbolic_links_in_the_build_are_not_uploaded(tmp_path):
    out = site(tmp_path)
    (out / "site" / "link.html").symlink_to(out / "site" / "index.html")
    cf = FakeCloudflare()
    with pytest.raises(DeployError, match="symbolic link"):
        deploy(out, SETTINGS, cf.get, cf.send)
    assert cf.uploaded == {}


def test_uploads_that_never_complete_stop_before_the_version(tmp_path):
    cf = FakeCloudflare()
    real_send = cf.send

    def send(method, path, body, content_type, bearer=None):
        if path.startswith(f"{W}/assets/upload"):
            real_send(method, path, body, content_type, bearer)
            return 202, None  # never the final 201
        return real_send(method, path, body, content_type, bearer)

    with pytest.raises(DeployError, match="no completion token"):
        deploy(site(tmp_path), SETTINGS, cf.get, send)
    assert not any("assets" in v for v in cf.versions) and cf.domains == []


def test_the_probe_asks_for_a_family_image_rather_than_a_data_file(tmp_path):
    out = site(tmp_path)
    manifest = json.loads((out / "protected-paths.json").read_text())
    manifest["files"].insert(0, "/family/en/search/index.json")
    (out / "protected-paths.json").write_text(json.dumps(manifest))
    assert cloudflare.probe_paths(out) == ["/family", "/family/", "/family/person/a.jpg"]


def test_a_later_release_found_open_is_detached(tmp_path, monkeypatch, capsys):
    out = site(tmp_path)
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    cf = FakeCloudflare(exists=True)  # a release already live on its domain
    cf.subdomain = {"enabled": False, "previews_enabled": False}
    cf.domains = [{"hostname": HOST, "service": "family-tree", "id": "d1"}]
    monkeypatch.setattr(cloudflare, "http_transport", lambda token: cf.get)
    monkeypatch.setattr(cloudflare, "http_sender", lambda token: cf.send)
    monkeypatch.setattr(cloudflare, "http_fetch", lambda url: (200, ""))
    monkeypatch.setattr("kinship.cli.PROBE_WAITS", (0,))
    assert main(["deploy", str(out)]) == 1
    assert cf.domains == [] and "UNPROTECTED" in capsys.readouterr().err


def test_a_deploy_that_cannot_reach_the_site_exits_3(tmp_path, monkeypatch):
    out = site(tmp_path)
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    cf = FakeCloudflare()
    monkeypatch.setattr(cloudflare, "http_transport", lambda token: cf.get)
    monkeypatch.setattr(cloudflare, "http_sender", lambda token: cf.send)
    monkeypatch.setattr(cloudflare, "http_fetch", lambda url: (522, ""))
    monkeypatch.setattr("kinship.cli.PROBE_WAITS", (0,))
    assert main(["deploy", str(out)]) == 3
    assert cf.domains  # not verified is not a leak: the domain stays


def test_a_deploy_reports_each_stage_as_it_goes_without_file_names(tmp_path, monkeypatch, capsys):
    out = site(tmp_path)
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    cf = FakeCloudflare()
    monkeypatch.setattr(cloudflare, "http_transport", lambda token: cf.get)
    monkeypatch.setattr(cloudflare, "http_sender", lambda token: cf.send)
    monkeypatch.setattr("kinship.cli.PROBE_WAITS", (0, 0))
    monkeypatch.setattr("kinship.cli.time.sleep", lambda seconds: None)
    answers = iter([(522, "")] * 4 + [(302, LOGIN)] * 3 + [(200, "")])
    monkeypatch.setattr(cloudflare, "http_fetch", lambda url: next(answers))
    assert main(["deploy", str(out)]) == 0
    lines = capsys.readouterr().err.splitlines()
    assert all(re.match(r"^\[\d\d:\d\d:\d\d\] ", line) for line in lines)
    text = "\n".join(lines)
    stages = [
        "checking the Access protection",
        "creating the Worker family-tree",
        "turning off the workers.dev",
        "files in the build",
        "uploaded batch 1/2",
        "uploaded batch 2/2",
        "publishing the new version",
        "checking the protection again",
        f"attaching the domain {HOST}",
        "live check 1/2: asking",
        "live check 1/2: not ready yet",
        "live check 2/2: asking",
    ]
    positions = [text.index(stage) for stage in stages]
    assert positions == sorted(positions)
    names = {p.name for p in (out / "site").rglob("*") if p.is_file()}
    before_probe = text[: text.index("live check")]  # probe lines name the probed paths
    assert not [name for name in names if name in before_probe]
