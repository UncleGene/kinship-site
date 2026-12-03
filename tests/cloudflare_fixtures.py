"""Shared fixtures for the Cloudflare adapter tests: invented hosts, a minimal build tree."""

from __future__ import annotations

import json
from pathlib import Path

from kinship.adapters.cloudflare import Settings
from kinship.build import MANIFEST

ACCOUNT = "0123456789abcdef0123456789abcdef"
HOST = "tree.example.org"
SETTINGS = Settings("secret-token", ACCOUNT, HOST, "family-tree")
APPS = f"/accounts/{ACCOUNT}/access/apps"
SUBDOMAIN = f"/accounts/{ACCOUNT}/workers/scripts/family-tree/subdomain"
EMAIL_ONLY = {"decision": "allow", "include": [{"email": {"email": "reviewer@example.org"}}]}


def site(tmp_path: Path) -> Path:
    """A minimal build tree with a matching manifest."""
    out = tmp_path / "out"
    (out / "site" / "family" / "person").mkdir(parents=True, exist_ok=True)
    (out / "site" / "index.html").write_text("home")
    (out / "site" / "family" / "index.html").write_text("family")
    (out / "site" / "family" / "person" / "a.jpg").write_bytes(b"x")
    files = ["/family/index.html", "/family/person/a.jpg"]
    (out / MANIFEST).write_text(json.dumps({"protected_prefixes": ["/family/"], "files": files}))
    return out


def app(*uris: str, policies=None, **extra) -> dict:
    return {
        "id": f"app-{'-'.join(uris)}",
        "name": "family area",
        "type": "self_hosted",
        "domain": uris[0],
        "destinations": [{"type": "public", "uri": u} for u in uris],
        "policies": [EMAIL_ONLY] if policies is None else policies,
        **extra,
    }


def protected() -> dict:
    return app(f"{HOST}/family", f"{HOST}/family/*")


ENV = {
    "CLOUDFLARE_API_TOKEN": "secret-token",
    "CLOUDFLARE_ACCOUNT_ID": ACCOUNT,
    "KINSHIP_HOSTNAME": HOST,
    "KINSHIP_WORKER": "family-tree",
}
