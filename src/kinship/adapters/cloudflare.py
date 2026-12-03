"""Cloudflare adapter (R-20, ADR-038): refuse to deploy unless the family area is protected.

Before anything is uploaded, `check` verifies through the Cloudflare API that:

- the build's protected-paths manifest lists exactly the files under `/family/` (R-07);
- Cloudflare Access protects both `/family` and `/family/*` on the configured hostname
  (a `/family/*` rule does not cover `/family` itself), with policies that only allow
  listed e-mail addresses;
- no other Access application on that hostname that could match a family path weakens
  it (a bypass, an "everyone" rule, a public override), since the most specific one wins;
  wildcard hosts and whole-host applications count too, read broadly, so a public site
  with its own whole-host application needs e-mail-only policies there as well;
- the Worker has no `workers.dev` or preview address that would serve the files unprotected.

`deploy` runs the same checks, refuses when another custom domain or route serves the Worker,
creates a new Worker empty and closes its other addresses
before any file is uploaded, uploads the files with a stub script that only answers paths
matching no file, checks again and attaches the domain last. `probe` then asks for family
paths without a login (also alone, as `kinship deploy --check-live`): an answer from past
the login detaches the domain; an unreachable site is not verified (exit 3, repeat it).

Settings come only from the environment, never from the repository: CLOUDFLARE_API_TOKEN,
CLOUDFLARE_ACCOUNT_ID, KINSHIP_HOSTNAME, KINSHIP_WORKER. Account permissions: the dry run
needs "Access: Apps and Policies Read" and "Workers Scripts Read"; deploying needs
"Workers Scripts Edit" in place of the latter.
"""

from __future__ import annotations

import base64
import fnmatch
import hashlib
import json
import mimetypes
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kinship.build import PROTECTED, manifest_problems

API = "https://api.cloudflare.com/client/v4"
ENV = ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "KINSHIP_HOSTNAME", "KINSHIP_WORKER")
HOSTNAME = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
WORKER = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
ACCOUNT = re.compile(r"^[0-9a-f]{32}$")

# GET an API path; returns the HTTP status and the decoded JSON body.
Transport = Callable[[str], tuple[int, Any]]
# Send (method, path, body, content type, bearer token instead of the API token).
Sender = Callable[[str, str, bytes, str, "str | None"], tuple[int, Any]]
# Receives one line per deploy stage; counts and stages only, never file names.
Progress = Callable[[str], None]


def _quiet(line: str) -> None:
    pass


class DeployError(Exception):
    """The adapter cannot run: settings are missing or the API cannot be read."""


@dataclass(frozen=True)
class Settings:
    token: str = field(repr=False)
    account: str
    hostname: str
    worker: str


@dataclass
class Report:
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def settings_from(env: Mapping[str, str]) -> Settings:
    """Read the settings from the environment, naming (never printing) what is wrong."""
    missing = [name for name in ENV if not env.get(name, "").strip()]
    if missing:
        raise DeployError(f"missing environment variables: {', '.join(missing)}")
    token, account, hostname, worker = (env[name].strip() for name in ENV)
    if not ACCOUNT.match(account):
        raise DeployError("CLOUDFLARE_ACCOUNT_ID is not a 32-character account ID")
    if not HOSTNAME.match(hostname):
        raise DeployError("KINSHIP_HOSTNAME is not a lower-case host name (no scheme or path)")
    if not WORKER.match(worker):
        raise DeployError("KINSHIP_WORKER is not a Worker name (lower case, digits, hyphens)")
    return Settings(token, account, hostname, worker)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # never re-send the token elsewhere
        return None


def _call(
    token: str, method: str, path: str, body: bytes | None = None, content_type: str | None = None
) -> tuple[int, Any]:
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    if content_type:
        headers["Content-Type"] = content_type
    request = urllib.request.Request(API + path, data=body, headers=headers, method=method)
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=120) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw.strip() else None
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.load(exc)
        except ValueError:
            return exc.code, None
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise DeployError(f"Cloudflare API unreachable ({type(exc).__name__})") from exc


def http_transport(token: str) -> Transport:
    return lambda path: _call(token, "GET", path)


def http_sender(token: str) -> Sender:
    def send(method, path, body, content_type, bearer=None):
        return _call(bearer or token, method, path, body, content_type)

    return send


def _api_error(path: str, status: int, body: Any) -> DeployError:
    errors = body.get("errors") if isinstance(body, dict) else None
    detail = "; ".join(
        f"{e.get('code')}: {e.get('message')}" for e in errors or [] if isinstance(e, dict)
    )
    return DeployError(f"Cloudflare API {path.split('?')[0]} answered {status}: {detail or '-'}")


def _ok(status: int, body: Any) -> bool:
    return status in (200, 201) and isinstance(body, dict) and body.get("success") is True


def _list(get: Transport, path: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    page = 1
    while True:
        joiner = "&" if "?" in path else "?"
        status, body = get(f"{path}{joiner}page={page}&per_page=100")
        if not _ok(status, body):
            raise _api_error(path, status, body)
        result = body.get("result") or []
        items += result
        pages = (body.get("result_info") or {}).get("total_pages")
        if (page >= pages) if isinstance(pages, int) else len(result) < 100:
            return items
        page += 1


def _destinations(app: dict[str, Any]) -> list[tuple[str, str, bool]]:
    """(host pattern, path pattern, has public overrides) for each public address of an app."""
    found = []
    for d in app.get("destinations") or []:
        if d.get("type", "public") == "public" and isinstance(d.get("uri"), str):
            found.append((d["uri"], bool(d.get("overrides"))))
    if not found:  # older applications list their addresses as domains only
        uris = [app.get("domain"), *(app.get("self_hosted_domains") or [])]
        found = [(u, False) for u in uris if isinstance(u, str)]
    result = []
    for uri, overrides in found:
        host, _, path = uri.strip().partition("/")
        result.append((host.lower(), path, overrides))  # paths keep their case
    return result


def _host_matches(pattern: str, hostname: str) -> bool:
    # any wildcard may match the host: read broadly, so no application escapes the check
    return fnmatch.fnmatchcase(hostname, pattern) if "*" in pattern else pattern == hostname


def _whole_host(path: str) -> bool:
    return path in ("", "*", "/*")


def _overlaps(path: str, name: str) -> bool:
    """Whether a path pattern can match `/<name>` or anything under it, ignoring case."""
    path = path.lower()
    if _whole_host(path) or path == name or path.startswith(name + "/"):
        return True
    if "*" not in path:
        return False
    head = path.split("*", 1)[0]
    return any(c.startswith(head) or head.startswith(c) for c in (name, name + "/"))


def _covers(path: str, need: str) -> bool:
    return _whole_host(path) or path == need  # exact case: only a sure match protects


def _policy_problem(policy: dict[str, Any]) -> str | None:
    decision = policy.get("decision")
    if decision == "deny":
        return None
    if decision != "allow":
        return f"a policy with decision {decision!r} lets requests through without a login"
    include = policy.get("include") or []
    if not include:
        return "an allow policy includes no one explicitly"
    for rule in include:
        kinds = set(rule) if isinstance(rule, dict) else {"?"}
        if kinds != {"email"}:
            return f"an allow policy includes {'/'.join(sorted(kinds))}, not only e-mail addresses"
    return None


def _app_problem(app: dict[str, Any], policies: list[dict[str, Any]]) -> str | None:
    if app.get("type") != "self_hosted":
        return f"type {app.get('type')!r}, not self_hosted"
    if any(overrides for _, _, overrides in _destinations(app)):
        return "an address has public overrides"
    if app.get("options_preflight_bypass"):
        return "preflight requests bypass Access"
    for policy in policies:
        problem = _policy_problem(policy)
        if problem:
            return problem
    if not any(p.get("decision") == "allow" for p in policies):
        return "no allow policy"
    return None


def _policies(get: Transport, settings: Settings, app: dict[str, Any]) -> list[dict[str, Any]]:
    """An application's policies in full: listed inline, by reference, or fetched."""
    account = f"/accounts/{settings.account}/access"
    policies = app.get("policies")
    if not isinstance(policies, list):
        return _list(get, f"{account}/apps/{app['id']}/policies")
    full = []
    for policy in policies:
        if "decision" not in policy and isinstance(policy.get("id"), str):
            path = f"{account}/policies/{policy['id']}"
            status, body = get(path)
            if not _ok(status, body):
                raise _api_error(path, status, body)
            policy = body.get("result") or {}
        full.append(policy)
    return full


def check_access(get: Transport, settings: Settings, prefixes: list[str]) -> list[str]:
    apps = _list(get, f"/accounts/{settings.account}/access/apps")
    problems = []
    for prefix in prefixes:
        name = prefix.strip("/")
        needs = {name: False, name + "/*": False}
        for app in apps:
            relevant = [
                path
                for host, path, _ in _destinations(app)
                if _host_matches(host, settings.hostname) and _overlaps(path, name)
            ]
            if not relevant:
                continue
            policies = _policies(get, settings, app)
            label = f"Access application {app.get('name') or app.get('id')!r}"
            problem = _app_problem(app, policies)
            if problem:
                problems.append(f"{label} matches {prefix} but does not protect it: {problem}")
                continue
            for need in needs:
                needs[need] = needs[need] or any(_covers(path, need) for path in relevant)
        for need, covered in needs.items():
            if not covered:
                problems.append(
                    f"no Access application protects {settings.hostname}/{need} "
                    f"(both /{name} and /{name}/* must be covered)"
                )
    return problems


def check_worker_addresses(get: Transport, settings: Settings) -> Report:
    report = Report()
    path = f"/accounts/{settings.account}/workers/scripts/{settings.worker}/subdomain"
    status, body = get(path)
    if status == 404:
        report.notes.append(
            f"Worker {settings.worker!r} does not exist yet; the first deploy creates it "
            "with workers.dev and previews off"
        )
        return report
    if not _ok(status, body):
        raise _api_error(path, status, body)
    result = body.get("result") or {}
    if result.get("enabled") is not False:
        report.problems.append(f"Worker {settings.worker!r} is served on workers.dev, unprotected")
    if result.get("previews_enabled") is not False:
        report.problems.append(f"Worker {settings.worker!r} has preview addresses, unprotected")
    return report


def check(out: Path, settings: Settings, get: Transport) -> Report:
    """Run every pre-deploy check; any problem means the deploy must not happen."""
    problems = manifest_problems(out)
    if problems:  # without a trustworthy manifest there is nothing safe to check against
        return Report(problems=problems)
    report = check_worker_addresses(get, settings)
    report.problems[:0] = check_access(get, settings, [PROTECTED])
    return report


# --- Deploy (M3 slice 2) -------------------------------------------------------------

# Cloudflare documents no upload without a script, so every version carries this one. It
# runs only for paths that match no file: assets are served first, never through it.
SCRIPT = 'export default { fetch() { return new Response("Not found", { status: 404 }); } };\n'
COMPATIBILITY_DATE = "2025-09-01"
ASSET_CONFIG = {"html_handling": "auto-trailing-slash", "not_found_handling": "none"}
MAX_FILES = 20_000  # Workers Free, per version (ADR-038)
MAX_FILE_SIZE = 25 * 1024 * 1024


def _send(send: Sender, method: str, path: str, payload: Any, bearer: str | None = None) -> Any:
    if isinstance(payload, tuple):
        body, content_type = payload
    else:
        body, content_type = json.dumps(payload).encode(), "application/json"
    status, answer = send(method, path, body, content_type, bearer)
    if not _ok(status, answer):
        raise _api_error(path, status, answer)
    return answer.get("result")


def _multipart(parts: list[tuple[str, str, str, bytes]]) -> tuple[bytes, str]:
    """(field name, file name, content type, content) parts as multipart/form-data."""
    boundary = "kinship-" + hashlib.sha256(b"".join(p[3] for p in parts)).hexdigest()[:24]
    chunks = []
    for name, filename, content_type, content in parts:
        head = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; '
            f'filename="{filename}"\r\nContent-Type: {content_type}\r\n\r\n'
        )
        chunks += [head.encode(), content, b"\r\n"]
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def asset_manifest(site: Path) -> tuple[dict[str, dict[str, Any]], dict[str, Path]]:
    """The upload manifest of every served file, and each hash's file."""
    links = [p for p in site.rglob("*") if p.is_symlink()]
    if links:
        raise DeployError(f"{links[0].relative_to(site)}: a symbolic link; not uploaded")
    files = sorted(p for p in site.rglob("*") if p.is_file())
    if len(files) > MAX_FILES:
        raise DeployError(f"{len(files)} files; Workers Free allows {MAX_FILES} per version")
    manifest, by_hash = {}, {}
    for path in files:
        content = path.read_bytes()
        rel = "/" + path.relative_to(site).as_posix()
        if len(content) > MAX_FILE_SIZE:
            raise DeployError(f"{rel}: larger than Cloudflare's 25 MiB per file")
        digest = hashlib.sha256(content + path.suffix.encode()).hexdigest()[:32]
        manifest[rel] = {"hash": digest, "size": len(content)}
        by_hash[digest] = path
    return manifest, by_hash


def _version(assets_jwt: str | None) -> tuple[bytes, str]:
    metadata: dict[str, Any] = {
        "main_module": "worker.js",
        "compatibility_date": COMPATIBILITY_DATE,
    }
    if assets_jwt:  # no run_worker_first: a request matching a file never runs the script
        metadata["assets"] = {"jwt": assets_jwt, "config": ASSET_CONFIG}
    return _multipart(
        [
            ("metadata", "blob", "application/json", json.dumps(metadata).encode()),
            ("worker.js", "worker.js", "application/javascript+module", SCRIPT.encode()),
        ]
    )


def _upload_assets(send: Sender, settings: Settings, site: Path, progress: Progress) -> str:
    manifest, by_hash = asset_manifest(site)
    base = f"/accounts/{settings.account}/workers"
    session = _send(
        send,
        "POST",
        f"{base}/scripts/{settings.worker}/assets-upload-session",
        {"manifest": manifest},
    )
    token, completion = session["jwt"], None
    buckets = session.get("buckets") or []
    total, done = sum(len(b) for b in buckets), 0
    progress(
        f"{len(manifest)} files in the build; {total} new or changed, "
        f"to upload in {len(buckets)} batch(es)"
    )
    for number, bucket in enumerate(buckets, 1):
        parts = [
            (
                h,
                h,
                mimetypes.guess_type(by_hash[h].name)[0] or "application/octet-stream",
                base64.b64encode(by_hash[h].read_bytes()),
            )
            for h in bucket
        ]
        body, content_type = _multipart(parts)
        path = f"{base}/assets/upload?base64=true"
        status, answer = send("POST", path, body, content_type, token)
        done += len(bucket)
        progress(f"uploaded batch {number}/{len(buckets)} ({done}/{total} files)")
        if status == 202:  # batch accepted; the last one answers 201 with the completion token
            continue
        if not _ok(status, answer):
            raise _api_error(path, status, answer)
        completion = (answer.get("result") or {}).get("jwt") or completion
    if buckets and not completion:
        raise DeployError("Cloudflare accepted the files but sent no completion token; stopped")
    return completion or token  # nothing to upload: the session token completes it


def _addresses_off(get: Transport, send: Sender, settings: Settings) -> None:
    path = f"/accounts/{settings.account}/workers/scripts/{settings.worker}/subdomain"
    _send(send, "POST", path, {"enabled": False, "previews_enabled": False})
    report = check_worker_addresses(get, settings)
    if report.problems or report.notes:
        raise DeployError("workers.dev or preview addresses did not turn off; stopped")


def other_addresses(get: Transport, settings: Settings) -> list[str]:
    """Custom domains and routes that serve the Worker anywhere but the configured host."""
    acc = f"/accounts/{settings.account}/workers"
    domains = _list(get, f"{acc}/domains?service={settings.worker}")
    problems = [
        f"Worker {settings.worker!r} is also served on {d.get('hostname')}"
        for d in domains
        if d.get("service") == settings.worker and d.get("hostname") != settings.hostname
    ]
    if not _worker_exists(get, settings):
        return problems
    path = f"{acc}/scripts/{settings.worker}/routes"
    status, body = get(path)
    if not _ok(status, body):
        raise _api_error(path, status, body)
    routes = body.get("result")
    if not isinstance(routes, list):  # unknown is not "none"
        return [*problems, f"Worker {settings.worker!r}: its routes could not be read"]
    return problems + [f"Worker {settings.worker!r} has route {r.get('pattern')}" for r in routes]


def _worker_exists(get: Transport, settings: Settings) -> bool:
    path = f"/accounts/{settings.account}/workers/scripts"
    status, body = get(path)
    if not _ok(status, body):
        raise _api_error(path, status, body)
    return any(s.get("id") == settings.worker for s in body.get("result") or [])


def deploy(
    out: Path, settings: Settings, get: Transport, send: Sender, progress: Progress = _quiet
) -> Report:
    """Check, upload and attach the domain last; any problem stops before it goes public."""
    progress("checking the Access protection and the Worker's addresses")
    report = check(out, settings, get)
    report.problems += [] if report.problems else other_addresses(get, settings)
    if report.problems:
        return report
    scripts = f"/accounts/{settings.account}/workers/scripts/{settings.worker}"
    if not _worker_exists(get, settings):  # create it empty, then close its other addresses
        progress(f"creating the Worker {settings.worker} (empty)")
        _send(send, "PUT", scripts, _version(None))
    progress("turning off the workers.dev and preview addresses")
    _addresses_off(get, send, settings)
    assets = _upload_assets(send, settings, out / "site", progress)
    progress("publishing the new version")
    _send(send, "PUT", scripts, _version(assets))
    _addresses_off(get, send, settings)
    progress("checking the protection again")
    again = check(out, settings, get).problems + other_addresses(get, settings)
    if again:
        raise DeployError("protection changed during the upload; domain not attached: " + again[0])
    progress(f"attaching the domain {settings.hostname}")
    domain = _send(
        send,
        "PUT",
        f"/accounts/{settings.account}/workers/domains",
        {"hostname": settings.hostname, "service": settings.worker},
    )
    report.notes.append(f"deployed to {settings.hostname} (domain {domain.get('id')})")
    return report


# --- Live probe ----------------------------------------------------------------------

Fetch = Callable[[str], tuple[int, str]]  # GET a URL without credentials: status, Location


def http_fetch(url: str) -> tuple[int, str]:
    request = urllib.request.Request(url, headers={"User-Agent": "kinship-deploy-check"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=30) as response:
            return response.status, response.headers.get("Location", "")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Location", "")
    except (urllib.error.URLError, TimeoutError) as exc:
        raise DeployError(f"{url} unreachable ({type(exc).__name__})") from exc


def probe_paths(out: Path) -> list[str]:
    """The family index, its bare prefix and one family file that is not a page."""
    listed = json.loads((out / "protected-paths.json").read_text(encoding="utf-8"))["files"]
    media = [f for f in listed if f.endswith((".jpg", ".jpeg", ".png", ".pdf"))]
    media = media or [f for f in listed if not f.endswith((".html", "/"))]
    return [PROTECTED.rstrip("/"), PROTECTED, *media[:1]]


@dataclass
class Probe:
    unprotected: list[str] = field(default_factory=list)  # answered past the login
    pending: list[str] = field(default_factory=list)  # not reachable yet (DNS, certificate)
    home: int | None = None


def probe(hostname: str, paths: list[str], fetch: Fetch) -> Probe:
    """Ask for family paths without logging in: each must be sent to the Access login."""
    result = Probe()
    for path in paths:
        try:
            status, location = fetch(f"https://{hostname}{path}")
        except DeployError:
            result.pending.append(f"{path}: unreachable")
            continue
        login = urllib.parse.urlsplit(location).hostname or ""
        if status in (301, 302, 303, 307, 308) and login.endswith(".cloudflareaccess.com"):
            continue
        if status in (401, 403):
            continue
        if status >= 500:
            result.pending.append(f"{path}: answered {status}")
        else:  # any other answer came from past the login, data or not
            result.unprotected.append(f"{path}: answered {status} without a login")
    try:
        result.home = fetch(f"https://{hostname}/")[0]
    except DeployError:
        result.pending.append("/: unreachable")
    return result


def detach(get: Transport, send: Sender, settings: Settings) -> None:
    """Remove the Worker's custom domain: used when the live probe finds family files open."""
    acc = f"/accounts/{settings.account}/workers/domains"
    for d in _list(get, f"{acc}?service={settings.worker}"):
        if d.get("hostname") == settings.hostname:
            status, body = send("DELETE", f"{acc}/{d['id']}", b"", "application/json", None)
            if status != 204 and not _ok(status, body):
                raise _api_error(acc, status, body)
