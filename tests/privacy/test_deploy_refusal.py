"""The Cloudflare adapter refuses to deploy unless the family area is protected (R-07, R-20).

Every test runs against a fake Cloudflare API (no network) with invented host names.
"""

from __future__ import annotations

import urllib.request

import pytest

from cloudflare_fixtures import (
    ACCOUNT,
    APPS,
    EMAIL_ONLY,
    ENV,
    HOST,
    SETTINGS,
    SUBDOMAIN,
    app,
    protected,
    site,
)
from kinship.adapters import cloudflare
from kinship.adapters.cloudflare import DeployError, check, settings_from
from kinship.build import MANIFEST
from kinship.cli import main
from pages import built


def api(apps: list[dict], subdomain=(404, None), pages: int = 1, extra=None):
    """A fake GET: Access applications (optionally split over pages) and the Worker's addresses."""
    calls: list[str] = []
    per_page = max(1, -(-len(apps) // pages)) if apps else 1

    def get(path: str):
        calls.append(path)
        if extra and path in extra:
            return extra[path]
        if path.startswith(APPS + "?"):
            page = int(path.split("page=")[1].split("&")[0])
            chunk = apps[(page - 1) * per_page : page * per_page]
            info = {"total_pages": pages}
            return 200, {"success": True, "result": chunk, "result_info": info}
        if path == SUBDOMAIN:
            status, result = subdomain
            return status, {"success": status == 200, "result": result, "errors": []}
        return 404, {"success": False, "errors": [{"code": 7003, "message": "no route"}]}

    get.calls = calls
    return get


def problems(tmp_path, apps, **kwargs) -> list[str]:
    return check(site(tmp_path), SETTINGS, api(apps, **kwargs)).problems


def test_a_protected_family_area_passes(tmp_path):
    report = check(site(tmp_path), SETTINGS, api([protected()]))
    assert report.problems == []
    assert any("does not exist yet" in note for note in report.notes)


def test_a_whole_host_application_covers_the_family_area(tmp_path):
    assert problems(tmp_path, [app(HOST)]) == []


def test_no_access_application_is_refused(tmp_path):
    found = problems(tmp_path, [])
    assert len(found) == 2
    assert any(f"{HOST}/family " in p for p in found)
    assert any(f"{HOST}/family/* " in p for p in found)


def test_only_the_wildcard_path_is_refused(tmp_path):
    # Access path rules do not cover their parent: /family/* leaves /family open
    found = problems(tmp_path, [app(f"{HOST}/family/*")])
    assert found == [
        f"no Access application protects {HOST}/family (both /family and /family/* must be covered)"
    ]


def test_only_the_bare_path_is_refused(tmp_path):
    found = problems(tmp_path, [app(f"{HOST}/family")])
    assert len(found) == 1 and f"{HOST}/family/*" in found[0]


def test_an_application_on_another_host_does_not_count(tmp_path):
    other = app("www.example.org/family", "www.example.org/family/*")
    assert len(problems(tmp_path, [other])) == 2


@pytest.mark.parametrize(
    "policy, reason",
    [
        ({"decision": "allow", "include": [{"everyone": {}}]}, "everyone"),
        ({"decision": "allow", "include": [{"email_domain": {"domain": "x.org"}}]}, "email_domain"),
        ({"decision": "bypass", "include": [{"everyone": {}}]}, "'bypass'"),
        ({"decision": "non_identity", "include": [{"everyone": {}}]}, "'non_identity'"),
        ({"decision": "allow", "include": []}, "includes no one"),
    ],
)
def test_a_policy_that_lets_others_in_is_refused(tmp_path, policy, reason):
    weak = app(f"{HOST}/family", f"{HOST}/family/*", policies=[EMAIL_ONLY, policy])
    found = problems(tmp_path, [weak])
    assert any("does not protect it" in p and reason in p for p in found)
    assert any("no Access application protects" in p for p in found)


def test_an_application_without_an_allow_policy_is_refused(tmp_path):
    deny_only = {"decision": "deny", "include": [{"everyone": {}}]}
    found = problems(tmp_path, [app(f"{HOST}/family", f"{HOST}/family/*", policies=[deny_only])])
    assert any("no allow policy" in p for p in found)


def test_a_more_specific_bypass_under_the_family_area_is_refused(tmp_path):
    # the most specific Access application wins, so a bypass on /family/photos opens it
    bypass = app(
        f"{HOST}/family/photos/*", policies=[{"decision": "bypass", "include": [{"everyone": {}}]}]
    )
    found = problems(tmp_path, [protected(), bypass])
    assert len(found) == 1 and "'bypass'" in found[0]


def test_a_wildcard_host_or_path_that_can_match_the_family_area_is_checked(tmp_path):
    everyone = [{"decision": "allow", "include": [{"everyone": {}}]}]
    sub_host = app("*.example.org/fam*", policies=everyone)
    assert any("does not protect it" in p for p in problems(tmp_path, [protected(), sub_host]))
    unrelated = app(f"{HOST}/about/*", policies=everyone)
    assert problems(tmp_path, [protected(), unrelated]) == []


def test_public_overrides_and_preflight_bypass_are_refused(tmp_path):
    overridden = protected()
    overridden["destinations"][1]["overrides"] = [{"behavior": "public", "path_pattern": "x/*"}]
    assert any("public overrides" in p for p in problems(tmp_path, [overridden]))
    preflight = app(f"{HOST}/family", f"{HOST}/family/*", options_preflight_bypass=True)
    assert any("preflight" in p for p in problems(tmp_path, [preflight]))


def test_older_applications_listing_only_domains_are_read(tmp_path):
    legacy = protected()
    del legacy["destinations"]
    legacy["self_hosted_domains"] = [f"{HOST}/family", f"{HOST}/family/*"]
    assert problems(tmp_path, [legacy]) == []


def test_policies_not_listed_inline_are_fetched(tmp_path):
    bare = protected()
    del bare["policies"]
    path = f"{APPS}/{bare['id']}/policies?page=1&per_page=100"
    bypass = {"decision": "bypass", "include": [{"everyone": {}}]}
    answer = (200, {"success": True, "result": [bypass], "result_info": {"total_pages": 1}})
    found = problems(tmp_path, [bare], extra={path: answer})
    assert any("'bypass'" in p for p in found)


def test_applications_on_later_pages_are_read(tmp_path):
    filler = [app(f"other{i}.example.org") for i in range(3)]
    assert problems(tmp_path, [*filler, protected()], pages=4) == []
    bypass = app(f"{HOST}/family/x", policies=[{"decision": "bypass", "include": []}])
    assert problems(tmp_path, [protected(), *filler, bypass], pages=5) != []


@pytest.mark.parametrize(
    "addresses, expected",
    [
        ({"enabled": True, "previews_enabled": False}, ["workers.dev"]),
        ({"enabled": False, "previews_enabled": True}, ["preview"]),
        ({"enabled": True, "previews_enabled": True}, ["workers.dev", "preview"]),
        ({}, ["workers.dev", "preview"]),  # unknown counts as on
        ({"enabled": False, "previews_enabled": False}, []),
    ],
)
def test_worker_addresses_besides_the_domain_are_refused(tmp_path, addresses, expected):
    found = problems(tmp_path, [protected()], subdomain=(200, addresses))
    assert len(found) == len(expected)
    for word, problem in zip(expected, found, strict=True):
        assert word in problem


def test_a_manifest_that_does_not_match_the_build_is_refused_before_any_api_call(tmp_path):
    out = site(tmp_path)
    (out / "site" / "family" / "extra.html").write_text("unlisted")
    get = api([protected()])
    report = check(out, SETTINGS, get)
    assert report.problems == [f"/family/extra.html: not in {MANIFEST}"]
    assert get.calls == []


def test_a_missing_manifest_is_refused(tmp_path):
    out = site(tmp_path)
    (out / MANIFEST).unlink()
    assert check(out, SETTINGS, api([protected()])).problems == [
        f"{MANIFEST}: missing or unreadable"
    ]


def test_api_errors_stop_the_check(tmp_path):
    def failing(path):
        return 403, {
            "success": False,
            "errors": [{"code": 10000, "message": "Authentication error"}],
        }

    with pytest.raises(DeployError, match="403: 10000: Authentication error"):
        check(site(tmp_path), SETTINGS, failing)


@pytest.mark.parametrize(
    "change, message",
    [
        ({"CLOUDFLARE_API_TOKEN": ""}, "missing environment variables: CLOUDFLARE_API_TOKEN"),
        ({"KINSHIP_HOSTNAME": "https://tree.example.org/"}, "KINSHIP_HOSTNAME"),
        ({"KINSHIP_HOSTNAME": "Tree.Example.org"}, "KINSHIP_HOSTNAME"),
        ({"CLOUDFLARE_ACCOUNT_ID": "acct"}, "CLOUDFLARE_ACCOUNT_ID"),
        ({"KINSHIP_WORKER": "Family Tree"}, "KINSHIP_WORKER"),
    ],
)
def test_settings_come_from_the_environment_and_are_checked(change, message):
    with pytest.raises(DeployError, match=message):
        settings_from({**ENV, **change})
    assert settings_from(ENV) == SETTINGS
    assert "secret-token" not in repr(SETTINGS)


def test_the_dry_run_command_never_prints_the_token(tmp_path, monkeypatch, capsys):
    out = built(tmp_path).parent  # a real fixture build and its manifest
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(cloudflare, "http_transport", lambda token: api([protected()]))
    assert main(["deploy", str(out), "--dry-run"]) == 0
    assert capsys.readouterr().out.strip().endswith("protected (dry run)")
    monkeypatch.setattr(cloudflare, "http_transport", lambda token: api([app(f"{HOST}/family/*")]))
    assert main(["deploy", str(out), "--dry-run"]) == 1
    captured = capsys.readouterr()
    assert "deploy refused: 1 problem(s); nothing uploaded" in captured.err
    assert "secret-token" not in captured.out + captured.err


@pytest.mark.parametrize("host", ["*.org", "*example.org", "tree.*.org", "*"])
def test_any_wildcard_host_that_can_match_is_checked(tmp_path, host):
    bypass = app(f"{host}/*", policies=[{"decision": "bypass", "include": [{"everyone": {}}]}])
    assert any("'bypass'" in p for p in problems(tmp_path, [protected(), bypass]))


def test_paths_protect_only_in_their_exact_case_but_overlap_in_any(tmp_path):
    upper = app(f"{HOST}/Family", f"{HOST}/FAMILY/*")
    assert len(problems(tmp_path, [upper])) == 2
    bypass = app(f"{HOST}/FAMILY/x", policies=[{"decision": "bypass", "include": []}])
    assert any("'bypass'" in p for p in problems(tmp_path, [protected(), bypass]))


def test_reusable_policies_given_by_reference_are_fetched(tmp_path):
    ref = app(f"{HOST}/family", f"{HOST}/family/*", policies=[{"id": "p1", "precedence": 1}])
    path = f"/accounts/{ACCOUNT}/access/policies/p1"
    allow = {path: (200, {"success": True, "result": EMAIL_ONLY})}
    assert problems(tmp_path, [ref], extra=allow) == []
    everyone = {"decision": "allow", "include": [{"everyone": {}}]}
    weak = {path: (200, {"success": True, "result": everyone})}
    assert any("everyone" in p for p in problems(tmp_path, [ref], extra=weak))


def test_pages_are_read_on_while_full_when_the_page_count_is_missing(tmp_path):
    filler = [app(f"other{i}.example.org") for i in range(100)]
    bypass = app(f"{HOST}/family/x", policies=[{"decision": "bypass", "include": []}])
    apps = [*filler, protected(), bypass]

    def get(path):
        if path.startswith(APPS + "?"):
            page = int(path.split("page=")[1].split("&")[0])
            return 200, {"success": True, "result": apps[(page - 1) * 100 : page * 100]}
        return 404, {"success": False, "errors": []}

    assert any("'bypass'" in p for p in check(site(tmp_path), SETTINGS, get).problems)


def test_the_api_client_does_not_follow_redirects():
    request = urllib.request.Request("https://api.cloudflare.com/x")
    handler = cloudflare._NoRedirect()
    assert handler.redirect_request(request, None, 302, "Found", {}, "https://elsewhere/") is None
